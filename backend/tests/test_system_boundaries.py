"""Tests across the HTTP, file, database and chat session boundaries."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.database.migrations import initialize_database
from app.database.session import enable_sqlite_foreign_keys, get_db
from app.features.qualtrack.chat import attachment_store, attachment_qa
from app.features.qualtrack.chat.attachment_extract import extract
from app.features.qualtrack.chat.queries import AskQualtrack
from app.features.qualtrack.intake.parser import MAX_ROWS, MAX_UPLOAD_BYTES
from app.main import create_app
from app.runtime.model_runtime import ServiceModelRuntime


API = "/api/qualtrack"
SHOPS = {"Punch": "punch_altroz", "Harrier": "harrier_safari", "Nexon": "nexon",
         "Curvv": "curvv", "Tiago": "tiago_tigor", "Sierra": "sierra"}


def tracker(count):
    book = Workbook()
    sheet = book.active
    sheet.append(["Complaint ID", "Car line", "Model", "VOC", "Administrative Reason",
                  "VIN", "Escalation date", "Aggregate", "KM"])
    for index in range(count):
        model = list(SHOPS)[index % len(SHOPS)]
        sheet.append([f"TEST-{index}", model, model, f"Synthetic fault {index}", "Safety",
                      f"MAT{index:014d}", "2026-04-15", "Battery", 500 + index])
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


class SystemBoundaryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(prefix="qualtrack-api-")
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.engine = create_engine(f"sqlite:///{(self.directory / 'test.db').as_posix()}",
                                    connect_args={"check_same_thread": False, "timeout": 30})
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

    def upload(self, contents, name="tracker.xlsx"):
        return self.client.post(API + "/complaints/import", files={"file": (name, contents)})

    def test_routing_pagination_filters_and_register_export(self):
        content = tracker(31)
        response = self.upload(content)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["assigned"], 31)
        self.assertEqual(self.upload(content, "renamed.xlsx").json()["status"], "duplicate")
        pages = [self.client.get(API + "/complaints", params={"offset": offset}).json()
                 for offset in (0, 25)]
        self.assertEqual([len(page["items"]) for page in pages], [25, 6])
        self.assertEqual(len({item["id"] for page in pages for item in page["items"]}), 31)
        self.assertEqual(self.client.get(API + "/complaints", params={"view": "unassigned"}).json()["total"], 0)
        for model, shop in SHOPS.items():
            with self.subTest(shop=shop):
                tasks = self.client.get(API + "/tasks", params={"shop": shop}).json()
                self.assertTrue(tasks)
                self.assertTrue(all(task["model"] == model and task["shop"] == shop for task in tasks))
                self.assertEqual(self.client.get(API + "/insights", params={"shop": shop}).json()["total"], len(tasks))
        self.assertEqual(self.client.get(API + "/complaints", params={"date_from": "2026-04-16"}).json()["total"], 0)
        runs = self.client.get(API + "/complaints/imports").json()
        archived = self.client.get(API + f"/complaints/workbooks/{runs[0]['workbook_id']}")
        self.assertEqual(archived.content, content)
        exported = self.client.get(API + "/complaints/export.xlsx")
        self.assertEqual(exported.status_code, 200)
        book = load_workbook(BytesIO(exported.content), read_only=True)
        try:
            self.assertEqual(sum(1 for _ in book.active.values), 32)
        finally:
            book.close()

    def test_validation_and_missing_resources(self):
        self.assertEqual(self.upload(b"bad", "tracker.csv").status_code, 422)
        self.assertEqual(self.upload(b"corrupt workbook").status_code, 422)
        for path in ("/complaints/99999", "/complaints/99999/vehicle-history",
                     "/complaints/99999/vehicle-position", "/complaints/99999/one-pager",
                     "/complaints/workbooks/99999", "/tasks/99999/history"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(API + path).status_code, 404)
        for path in ("/complaints?offset=-1", "/complaints?month=2026-13", "/tasks?shop=invalid"):
            self.assertEqual(self.client.get(API + path).status_code, 422)
        self.assertEqual(self.client.post(API + "/complaints", json={}).status_code, 422)
        self.assertEqual(self.client.post(API + "/chat", json={"session_id": str(uuid4()), "question": " "}).status_code, 422)
        self.assertEqual(self.client.get(API + "/complaints").json()["total"], 0)

    def test_import_limits_and_disabled_service(self):
        self.assertEqual(self.upload(b"x" * (MAX_UPLOAD_BYTES + 1)).status_code, 413)
        self.assertEqual(self.upload(tracker(MAX_ROWS + 1)).status_code, 413)
        self.assertEqual(self.upload(tracker(0)).status_code, 422)
        self.assertEqual(self.client.get(API + "/complaints").json()["total"], 0)
        self.assertEqual(self.client.get("/api/health").json(), {"status": "ok"})
        self.assertIn("status", self.client.get("/api/model-runtime").json())
        with patch.dict(os.environ, {"QA_QUALTRACK_TASKS_ENABLED": "0"}):
            self.assertFalse(self.client.get(API + "/config").json()["enabled"])
            self.assertEqual(self.client.get(API + "/complaints").status_code, 404)
            self.assertEqual(self.client.get(API + "/insights").status_code, 404)

    def test_concurrent_task_updates_and_database_integrity(self):
        self.assertEqual(self.upload(tracker(1)).status_code, 201)
        task = self.client.get(API + "/tasks", params={"shop": "punch_altroz"}).json()[0]
        path = API + f"/tasks/{task['id']}"

        def update(status):
            return self.client.patch(path, json={"status": status, "version": task["version"]}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(update, ["in_progress", "completed"])), [204, 409])
        self.assertEqual(len(self.client.get(path + "/history").json()), 2)
        initialize_database(self.engine)  # Restart migration is idempotent.
        with self.engine.connect() as db:
            self.assertEqual(db.exec_driver_sql("PRAGMA integrity_check").scalar_one(), "ok")
            self.assertEqual(db.exec_driver_sql("PRAGMA foreign_key_check").all(), [])
        self.assertEqual(self.client.get(API + "/complaints").json()["total"], 1)

    def test_vehicle_catalog_and_binary_assets(self):
        vehicles = self.client.get("/api/inspections/vehicles").json()
        self.assertTrue(vehicles)
        for vehicle in vehicles:
            with self.subTest(vehicle=vehicle["id"]):
                for url in vehicle["views"].values():
                    result = self.client.get(url, headers={"Range": "bytes=0-7"})
                    self.assertEqual(result.status_code, 206)
                    self.assertEqual(result.content, b"\x89PNG\r\n\x1a\n")
                if vehicle["model_3d"]:
                    result = self.client.get(vehicle["model_3d"]["url"], headers={"Range": "bytes=0-3"})
                    self.assertEqual(result.status_code, 206)
                    self.assertEqual(result.content, b"glTF")
        self.assertEqual(self.client.get("/api/inspections/vehicles/missing/front").status_code, 404)
        self.assertEqual(self.client.get("/api/inspections/vehicles/missing/models/missing").status_code, 404)

    def test_chat_session_and_attachment_isolation(self):
        runtime = ServiceModelRuntime("test", "Test chat", None)
        runtime.phase = "ready"
        first, second = str(uuid4()), str(uuid4())
        path = API + f"/chat/sessions/{first}"
        other = API + f"/chat/sessions/{second}"
        content = tracker(2)
        with (patch.object(attachment_store, "DATA", self.directory),
              patch("app.features.qualtrack.chat.routes.qualtrack_runtime", runtime),
              patch("app.features.qualtrack.chat.routes.open_chat_session", side_effect=lambda token: runtime.lease(token, open_session=True)),
              patch.object(runtime, "request_start"), patch.object(runtime, "call", return_value={"answer": "Test response"})):
            self.assertEqual(self.client.post(path + "/heartbeat").status_code, 409)
            self.assertEqual(self.client.post(path).status_code, 200)
            self.assertEqual(self.client.post(other).status_code, 200)
            self.assertEqual(self.client.post(path + "/heartbeat").status_code, 200)
            unsupported = self.client.post(path + "/attachments", files={"file": ("bad.exe", b"bad")})
            self.assertEqual(unsupported.status_code, 422)
            uploaded = self.client.post(path + "/attachments", files={"file": ("tracker.xlsx", content)})
            self.assertEqual(uploaded.status_code, 201, uploaded.text)
            document = uploaded.json()["id"]
            duplicate = self.client.post(path + "/attachments", files={"file": ("copy.xlsx", content)})
            self.assertEqual(duplicate.json()["id"], document)
            self.assertTrue(duplicate.json()["duplicate"])
            question = {"session_id": second, "question": "What does the tracker contain?", "attachment_ids": [document]}
            self.assertEqual(self.client.post(API + "/chat", json=question).status_code, 404)
            self.assertEqual(self.client.post(API + "/chat", json={"session_id": first, "question": "Count complaints"}).json()["answer"], "Test response")
            self.assertEqual(self.client.delete(path + "/attachments/" + document).status_code, 204)
            with closing(attachment_store.database(readonly=True)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM documents").fetchone()[0], 0)
            self.assertEqual(self.client.post(path + "/end").status_code, 204)
            self.assertEqual(self.client.post(path + "/heartbeat").status_code, 409)
            self.assertEqual(self.client.post(other + "/end").status_code, 204)


class DocumentExtractionTests(unittest.TestCase):
    def test_csv_and_xlsx_preserve_rows(self):
        csv = extract(b"Part,Count,Code\nBattery,4,0007\nConnector,2,0021\n", ".csv")
        self.assertEqual(csv.tables[0][2], ["Part", "Count", "Code"])
        self.assertEqual(csv.tables[0][3][0][1], ["Battery", "4", "0007"])
        excel = extract(tracker(2), ".xlsx")
        self.assertEqual(len(excel.tables[0][3]), 2)

    def test_pdf_docx_and_pptx_extract_fixture_text(self):
        import pymupdf
        from docx import Document
        from pptx import Presentation

        phrase = "Synthetic battery inspection record"
        with pymupdf.open() as document:
            document.new_page().insert_text((60, 60), phrase)
            pdf = document.tobytes()
        word = Document()
        word.add_paragraph(phrase)
        stream = BytesIO()
        word.save(stream)
        slides = Presentation()
        slides.slides.add_slide(slides.slide_layouts[0]).shapes.title.text = phrase
        deck = BytesIO()
        slides.save(deck)
        for extension, content in ((".pdf", pdf), (".docx", stream.getvalue()), (".pptx", deck.getvalue())):
            with self.subTest(extension=extension):
                result = extract(content, extension)
                self.assertIn(phrase, " ".join(element[2] for element in result.elements))

    def test_corrupt_documents_rejected(self):
        for extension in (".xlsx", ".docx", ".pptx", ".pdf", ".csv", ".exe"):
            with self.subTest(extension=extension), self.assertRaises(ValueError):
                extract(b"\x00\x01", extension)


class DocumentQuestionTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(prefix="qualtrack-document-qa-")
        self.addCleanup(folder.cleanup)
        replacement = patch.object(attachment_store, "DATA", Path(folder.name))
        replacement.start()
        self.addCleanup(replacement.stop)
        self.session = str(uuid4())
        self.bot = AskQualtrack("test", None)
        content = b"Part,Count,Code\nBattery,4,0007\nbattery,2,0008\nConnector,3,0021\n"
        self.document = attachment_store.save(self.session, "parts.csv", ".csv", content, extract(content, ".csv"))["id"]

    def test_parameterized_table_queries(self):
        with closing(attachment_store.database(readonly=True)) as db:
            table = attachment_store.records(db, "document_tables", (self.document,))[0]
            for operation, expected in (("count", 3), ("sum", 9), ("avg", 3.0), ("min", 2), ("max", 4)):
                query = attachment_qa.Query(table=1, operation=operation, measure=None if operation == "count" else "Count")
                _, data = attachment_qa.run_query(db, query, table)
                self.assertEqual(json.loads(data)["rows"], [[expected]])
            query = attachment_qa.Query(table=1, operation="count", group="Part", descending=True)
            _, data = attachment_qa.run_query(db, query, table)
            self.assertEqual(json.loads(data)["rows"][0][1], 2)
            query = attachment_qa.Query(table=1, operation="rows", columns=["Code"], filters=[
                attachment_qa.Filter(column="Count", op="ge", value=4)])
            _, data = attachment_qa.run_query(db, query, table)
            self.assertEqual(json.loads(data)["rows"], [[2, "0007"]])
            query = attachment_qa.Query(table=1, operation="rows", filters=[
                attachment_qa.Filter(column="Part", op="eq", value="' OR 1=1 --")])
            self.assertEqual(json.loads(attachment_qa.run_query(db, query, table)[1])["rows"], [])
            for query in (attachment_qa.Query(table=1, operation="sum", measure="Part"),
                          attachment_qa.Query(table=1, operation="rows", columns=["c1; DROP TABLE documents"]),
                          attachment_qa.Query(table=1, operation="rows", filters=[attachment_qa.Filter(column="Count", op="gt", value="invalid")])):
                with self.subTest(query=query), self.assertRaises(ValueError):
                    attachment_qa.run_query(db, query, table)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM documents").fetchone()[0], 1)

    def test_prepared_document_answer_with_citations_and_scope(self):
        model_responses = [
            '{"columns":[{"id":1,"role":"category"},{"id":2,"role":"measure"},{"id":3,"role":"identifier"}]}',
            '{"queries":[{"table":1,"operation":"sum","measure":"Count"}]}',
            "The total is 9 parts in the unverified attachment [A1].",
        ]
        with patch.object(attachment_qa, "complete", side_effect=model_responses):
            prepared = attachment_qa.prepare(self.bot, self.session, (self.document,), "Total parts?", {}, [])
            self.assertEqual(prepared["evidence"][0]["kind"], "attachment_sql")
            self.assertEqual(json.loads(prepared["evidence"][0]["excerpt"])["rows"], [[9]])
            result = attachment_qa.answer(self.bot, "Total parts?", prepared)
            self.assertIn("9 parts", result["answer"])
            self.assertEqual(result["attachment_sources"][0]["filename"], "parts.csv")
            self.assertEqual(result["attachment_sources"][0]["id"], "A1")
        frequency = attachment_qa.prepare(self.bot, self.session, (self.document,), "Most frequent Part", {}, [])
        self.assertIn("2 rows", frequency["direct_answer"]["answer"])
        self.assertIn("battery", frequency["direct_answer"]["answer"].lower())
        with self.assertRaises(ValueError):
            attachment_qa.prepare(self.bot, str(uuid4()), (self.document,), "Total parts?", {}, [])
