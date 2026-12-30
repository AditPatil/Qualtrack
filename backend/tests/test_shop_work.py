from io import BytesIO
import json
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.migrations import initialize_database
from app.database.session import enable_sqlite_foreign_keys, get_db
from app.features.qualtrack.tasks import route_complaints
from app.features.qualtrack.intake.parser import complaint_values
from app.features.qualtrack.models import Complaint, ComplaintSourceRow
from app.features.qualtrack.intake.records import apply_snapshot, accept_source
from app.main import create_app


class ShopWorkTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        event.listen(self.engine, "connect", enable_sqlite_foreign_keys)
        initialize_database(self.engine)
        with Session(self.engine) as db:
            fields = {"Car line": "Nexon", "Model": "Nexon", "VIN": "MAT00000000000001", "VOC": "Battery issue",
                      "Aggregate": "Battery", "Administrative Reason": "Repeat complaint", "Escalation date": "2026-04-02",
                      "Plant Action": "Initial action", "VOC/Failure Mode": "Battery discharge"}
            complaint = apply_snapshot(db, Complaint(), complaint_values(fields))
            accept_source(db, complaint, ComplaintSourceRow(fields=fields, outcome="manual", fingerprint="test"))
            route_complaints(db)
            self.complaint_id, self.task_id = complaint.id, complaint.task_id
            db.commit()
        app = create_app()

        def database():
            with Session(self.engine) as db:
                yield db

        app.dependency_overrides[get_db] = database
        self.client = TestClient(app)
        self.path = f"/api/qualtrack/complaints/{self.complaint_id}/one-pager"
        stream = BytesIO()
        Image.new("RGB", (40, 30), "blue").save(stream, format="PNG")
        self.image = stream.getvalue()

    def tearDown(self):
        self.client.close()
        self.engine.dispose()

    def submit(self, version=0, changes=None, photos=None, selected=None, request_id=None, shop="nexon"):
        metadata = photos or []
        payload = {"request_id": request_id or str(uuid4()), "version": version, "task_id": self.task_id,
                   "shop": shop, "author": "Test technician", "changes": changes or {},
                   "selected_existing": selected or [], "photos": metadata}
        return self.client.post(self.path + "/shop-work", data={"payload": json.dumps(payload)},
                                files=[("files", (f"photo-{i}.png", self.image, "image/png")) for i in range(len(metadata))])

    def test_shop_work_updates_one_pager_and_vehicle_history(self):
        token = str(uuid4())
        photos = [{"caption": "Before repair", "stage": "before", "included": True},
                  {"caption": "After repair", "stage": "after", "included": False}]
        first = self.submit(changes={"plant_action": "Connector repaired", "root_cause": "Loose terminal", "ica": "Reseated connector"},
                            photos=photos, request_id=token)
        self.assertEqual(first.status_code, 201, first.text)
        data = first.json()
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["values"]["plant_action"], "Connector repaired")
        self.assertEqual(data["values"]["failure_mode"], "Battery discharge")
        self.assertEqual(len(data["photos"]), 1)
        record = data["work_history"][0]
        self.assertEqual(record["shop"], "nexon")
        self.assertEqual(record["author"], "Test technician")
        self.assertEqual(len(record["photos"]), 2)
        self.assertEqual(next(x["previous"] for x in record["changes"] if x["key"] == "plant_action"), "Initial action")
        before, after = [photo["id"] for photo in record["photos"]]
        self.assertEqual(self.client.get(self.path + f"/photos/{after}").status_code, 200)
        duplicate = self.submit(changes={"plant_action": "Connector repaired", "root_cause": "Loose terminal", "ica": "Reseated connector"},
                                photos=photos, request_id=token)
        self.assertEqual(duplicate.status_code, 201)
        self.assertEqual(len(duplicate.json()["work_history"]), 1)
        self.assertEqual(self.submit(version=0, changes={"pca": "Stale"}).status_code, 409)
        self.assertEqual(self.submit(version=1, changes={"pca": "Wrong shop"}, shop="curvv").status_code, 409)
        second = self.submit(version=1, changes={"pca": "Replace terminal"}, selected=[after])
        self.assertEqual(second.status_code, 201, second.text)
        self.assertEqual(second.json()["values"]["root_cause"], "Loose terminal")
        self.assertEqual([p["id"] for p in second.json()["photos"]], [after])

        pager = self.client.get(self.path).json()
        self.assertEqual(pager["values"]["pca"], "Replace terminal")
        self.assertEqual(pager["photos"][0]["caption"], "After repair")
        timeline = self.client.get(f"/api/qualtrack/complaints/{self.complaint_id}/vehicle-history").json()
        self.assertEqual(len(timeline["complaints"][0]["shop_work"]), 2)
        self.assertEqual(len(timeline["complaints"][0]["shop_work"][0]["photos"]), 2)
        xlsx = self.client.get(self.path + "/export.xlsx")
        workbook = load_workbook(BytesIO(xlsx.content))
        self.assertEqual(workbook["Photo details"]["D2"].value, "After repair")
        self.assertTrue(any(cell.value and "After repair" in str(cell.value) for row in workbook["One-pager"].iter_rows() for cell in row))
        pptx = self.client.get(self.path + "/export.pptx")
        presentation = Presentation(BytesIO(pptx.content))
        self.assertIn("After repair", presentation.slides[0].notes_slide.notes_text_frame.text)
        self.assertEqual(self.client.delete(self.path + f"/photos/{after}?version=2").status_code, 204)
        updated = self.client.get(self.path).json()
        self.assertEqual(updated["photos"], [])
        self.assertEqual(updated["version"], 3)
        self.assertEqual(self.client.get(self.path + f"/photos/{before}").status_code, 200)
        self.assertEqual(self.client.get(self.path + f"/photos/{after}").status_code, 200)

    def test_photo_limit_and_invalid_upload_are_atomic(self):
        photos = [{"caption": str(i), "included": True} for i in range(5)]
        self.assertEqual(self.submit(changes={"plant_action": "Cannot partially save"}, photos=photos).status_code, 409)
        pager = self.client.get(self.path).json()
        self.assertEqual(pager["version"], 0)
        self.assertEqual(pager["values"]["plant_action"], "Initial action")
        self.assertEqual(pager["work_history"], [])
        payload = {"request_id": str(uuid4()), "version": 0, "task_id": self.task_id, "shop": "nexon",
                   "changes": {"plant_action": "Cannot partially save"}, "selected_existing": [], "photos": [{}, {}]}
        response = self.client.post(self.path + "/shop-work", data={"payload": json.dumps(payload)},
                                    files=[("files", ("valid.png", self.image, "image/png")), ("files", ("bad.png", b"not image", "image/png"))])
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.client.get(self.path).json()["work_history"], [])
