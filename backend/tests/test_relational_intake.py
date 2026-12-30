"""Regression coverage for the import, investigation and evidence boundaries."""
from io import BytesIO
import json
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from PIL import Image
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.migrations import initialize_database
from app.database.master_data import resolve_master
from app.database.models import Agency
from app.database.session import enable_sqlite_foreign_keys, get_db
from app.features.qualtrack.chat.queries import ChatFilters, complaint_records
from app.features.qualtrack.models import Complaint, ComplaintOnePagerPhoto, Vehicle
from app.main import create_app


class RelationalIntakeTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        self.addCleanup(self.engine.dispose)
        event.listen(self.engine, "connect", enable_sqlite_foreign_keys)
        initialize_database(self.engine)

        def database():
            with Session(self.engine, autoflush=False) as db:
                yield db

        app = create_app()
        app.dependency_overrides[get_db] = database
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.url = "/api/qualtrack/complaints"

    def upload(self, rows):
        book = Workbook()
        sheet = book.active
        sheet.append(["Complaint ID", "VIN", "Car line", "Model", "VOC", "Administrative Reason",
                      "Escalation date", "Root Cause", "KM", "Days", "Prod Batch"])
        for key, vin, model, root, mileage in rows:
            sheet.append([key, vin, model, model, "Low power", "Safety", "2026-01-08",
                          root, mileage, 100, "Feb-25"])
        data = BytesIO()
        book.save(data)
        return data.getvalue()

    def submit(self, data):
        response = self.client.post(self.url + "/import", files={"file": ("input.xlsx", data)})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_manual_investigation_survives_revisions_and_retries(self):
        vin = "MAT00000000000001"
        first = self.upload([("A", vin, "Nexon", "Original", 500)])
        self.assertEqual(self.submit(first)["assigned"], 1)
        self.assertEqual(self.submit(first)["status"], "duplicate")
        issue = self.client.get(self.url).json()["items"][0]
        task = self.client.get("/api/qualtrack/tasks?shop=nexon").json()[0]
        path = f"/api/qualtrack/tasks/{task['id']}"
        patch = {"version": task["version"], "status": "in_progress"}
        self.assertEqual(self.client.patch(path, json=patch).status_code, 204)
        self.assertEqual(self.client.patch(path, json=patch).status_code, 409)
        self.assertEqual(len(self.client.get(path + "/history").json()), 2)
        pager = f"{self.url}/{issue['id']}/one-pager"
        work = {"request_id": str(uuid4()), "version": 0, "shop": "nexon", "task_id": issue["task_id"],
                "changes": {"root_cause": "Shop finding", "ica": "Checked wiring"}, "selected_existing": []}
        saved = self.client.post(pager + "/shop-work", data={"payload": json.dumps(work)})
        self.assertEqual(saved.status_code, 201, saved.text)
        updated = self.upload([("A", vin, "Nexon", "Revised tracker", 700), ("B", vin, "Nexon", "New", 900)])
        counts = self.submit(updated)
        self.assertEqual((counts["updated"], counts["imported"]), (1, 1))
        self.assertEqual(self.client.get(pager).json()["values"]["root_cause"], "Shop finding")
        self.assertEqual(self.client.get(f"{self.url}/{issue['id']}").json()["status"], "in_progress")
        self.assertEqual(self.client.get(self.url + "?production_batch=2025-02").json()["total"], 2)
        self.assertEqual(self.submit(self.upload([("A", vin, "Nexon", "Original", 500),
                                                 ("B", vin, "Nexon", "New", 900)]))["duplicates"], 2)
        with Session(self.engine) as db:
            records = db.scalars(select(Complaint).order_by(Complaint.id)).all()
            self.assertEqual([row.mileage_km for row in records], [700, 900])
            self.assertEqual(records[0].vehicle_id, records[1].vehicle_id)
            self.assertEqual(records[0].tracker.root_cause, "Revised tracker")
            result = complaint_records(db, ChatFilters(complaint_id=issue["id"]))
            self.assertIn("Shop finding", result[0]["search_text"])
            db.add(ComplaintOnePagerPhoto(complaint_id=records[1].id, id=1, work_id=1,
                                          filename="invalid", category="plant_action", width=1, height=1, image=b"x"))
            with self.assertRaises(IntegrityError):
                db.flush()

    def test_vehicle_conflicts_and_provisional_identity(self):
        vin = "MAT00000000000001"
        result = self.submit(self.upload([("A", vin, "Nexon", None, 500), ("B", vin, "Punch", None, 900),
                                          ("C", None, "Nexon", None, 300), ("D", None, "Nexon", None, 400)]))
        self.assertEqual((result["imported"], result["review"]), (3, 1))
        review = self.client.get(self.url + "/review").json()["items"][0]
        resolve = self.client.post(f"{self.url}/review/{review['id']}", json={"action": "keep_separate"})
        self.assertEqual(resolve.status_code, 200, resolve.text)
        with Session(self.engine) as db:
            self.assertEqual(len(db.scalars(select(Vehicle)).all()), 3)
            self.assertEqual(db.scalar(select(Vehicle).filter_by(vin=vin)).model.name, "Nexon")
            self.assertEqual(db.get(Complaint, resolve.json()["complaint_id"]).exception_model.name, "Punch")
            self.assertFalse(db.connection().exec_driver_sql("PRAGMA foreign_key_check").all())

    def test_draft_and_evidence_round_trip(self):
        self.submit(self.upload([("A", None, "Punch", None, 500)]))
        key = self.client.get(self.url).json()["items"][0]["id"]
        path = f"{self.url}/{key}"
        pager = path + "/one-pager"
        edit = {"version": 0, "overrides": {"remarks": "Report note"}}
        self.assertEqual(self.client.put(pager, json=edit).json()["values"]["remarks"], "Report note")
        self.assertEqual(self.client.put(pager, json=edit).status_code, 409)
        image = BytesIO()
        Image.new("RGB", (40, 30), "red").save(image, format="PNG")
        photo = self.client.post(pager + "/photos/complaint", files={"file": ("photo.png", image.getvalue())})
        self.assertEqual(photo.status_code, 201, photo.text)
        photo_path = pager + "/photos/" + str(photo.json()["id"])
        self.assertEqual(self.client.get(photo_path).headers["content-type"], "image/jpeg")
        self.assertEqual(self.client.delete(photo_path).status_code, 204)
        self.assertEqual(self.client.get(photo_path).status_code, 404)
        location = {"side": "front", "x": 0.35, "y": 0.5}
        payload = {"version": 0, "vehicle_model": "Tata_Punch", "defect_position": location}
        mark = self.client.put(path + "/vehicle-position", json=payload)
        self.assertEqual(mark.status_code, 200, mark.text)
        self.assertEqual(mark.json()["defect_position"], location)
        self.assertEqual(self.client.get(mark.json()["marked_image_url"]).headers["content-type"], "image/png")
        self.assertEqual(self.client.put(path + "/vehicle-position", json=payload).status_code, 409)

    def test_master_aliases_and_integer_relationships(self):
        headers = ["Complaint ID", "VIN", "Car line", "Model", "VOC", "Administrative Reason",
                   "Escalation date", "Aggregate", "Plant", "Dealership", "Dealership Location", "Failure Mode"]
        book = Workbook()
        sheet = book.active
        sheet.append(headers)
        variants = [
            ["A", "MAT00000000000001", "Punch / Altroz", "Tata Punch", "Battery issue", "Early KM Issue",
             "2026-01-08", "BATTERY", "tcf1", "Auto Vikas", "Banglore", "Battery Failure"],
            ["B", "MAT00000000000002", "Altroz Punch", "punch", "Battery warning", "Early KMS Issue",
             "2026-01-09", "Battery", "TCF1", "Autovikas", "Bengaluru", "battery failure."],
            ["C", "MAT00000000000003", "Altroz / Punch", "Punch", "Battery noise", "Early KM Failure",
             "2026-01-10", " battery ", " TCF1 ", "AUTOVIKAS", "Bangalore", "Battery failure"],
            ["D", "MAT00000000000004", "Punch", "Punch", "Battery charging issue", "Early KM Failure & Delay in repair",
             "2026-01-11", "Electrical/Battery", "TCF2", "Auto Vikas", "Delhi", "Battery Discharged"],
        ]
        for row in variants:
            sheet.append(row)
        data = BytesIO()
        book.save(data)
        self.assertEqual(self.submit(data.getvalue())["imported"], 4)
        self.assertEqual(self.submit(data.getvalue())["status"], "duplicate")
        with Session(self.engine) as db:
            complaints = db.scalars(select(Complaint).order_by(Complaint.id)).all()
            for attribute in ("reason_id", "car_line_id", "aggregate_id", "dealership_id"):
                self.assertEqual(len({getattr(c, attribute) for c in complaints[:3]}), 1)
                self.assertIsInstance(getattr(complaints[0], attribute), int)
            self.assertEqual(len({c.vehicle.model_id for c in complaints}), 1)
            self.assertEqual(len({c.vehicle.plant_id for c in complaints[:3]}), 1)
            self.assertEqual(len({c.classification.failure_mode_id for c in complaints[:3]}), 1)
            self.assertEqual(complaints[0].reason, "Early KMS Failure")
            self.assertEqual(complaints[0].fields["Administrative Reason"], "Early KM Issue")
            self.assertNotEqual(complaints[0].reason_id, complaints[3].reason_id)
            self.assertNotEqual(complaints[0].aggregate_id, complaints[3].aggregate_id)
            self.assertNotEqual(complaints[0].dealership_id, complaints[3].dealership_id)
            self.assertNotEqual(complaints[0].classification.failure_mode_id, complaints[3].classification.failure_mode_id)
            self.assertEqual(resolve_master(db, Agency, "Service  Team").id,
                             resolve_master(db, Agency, "service team").id)
            self.assertEqual(len({c.task.shop_id for c in complaints}), 1)
            self.assertFalse(db.connection().exec_driver_sql("PRAGMA foreign_key_check").all())
        self.assertEqual(self.client.get(self.url + "?reason=Early%20KMS%20Issue").json()["total"], 3)
        self.assertEqual(self.client.get(self.url + "?aggregate=BATTERY").json()["total"], 3)
        self.assertEqual(self.client.get("/api/qualtrack/tasks?shop=punch_altroz").status_code, 200)
        export = self.client.get(self.url + "/export.xlsx")
        sheet = load_workbook(BytesIO(export.content), read_only=True).active
        rows = list(sheet.values)
        by_reason = {row[rows[0].index("Administrative Reason")]: row for row in rows[1:]}
        self.assertEqual(by_reason["Early KM Issue"][rows[0].index("QualTrack Administrative Reason")],
                         "Early KMS Failure")

    def test_manual_issue_retry_and_failed_import(self):
        body = {"request_id": str(uuid4()), "model": "Nexon", "shop": "nexon", "complaint": "Noise",
                "escalation_date": "2026-01-08", "priority": "early_failure"}
        first = self.client.post(self.url, json=body)
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(self.client.post(self.url, json=body).json()["id"], first.json()["id"])
        invalid = self.client.post(self.url + "/import", files={"file": ("bad.xlsx", b"invalid")})
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(self.client.get(self.url + "/imports").json()[0]["status"], "failed")
        self.assertEqual(self.client.get(self.url).json()["total"], 1)
