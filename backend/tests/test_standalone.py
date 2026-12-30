import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.pool import StaticPool

from app.core.paths import APP_DB_PATH
from app.database import session
from app.features.qualtrack.chat import attachment_store
from app.features.qualtrack.chat.analysis import classify_records
from app.features.qualtrack.chat.queries import AskQualtrack, ChatPlan
from app.main import create_app
from app.runtime.model_runtime import qualtrack_runtime, vision_runtime


class StandaloneTests(unittest.TestCase):
    def test_api_and_data(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        event.listen(engine, "connect", session.enable_sqlite_foreign_keys)
        original = session.engine
        session.SessionLocal.configure(bind=engine)
        try:
            if APP_DB_PATH.is_file():
                with closing(sqlite3.connect(APP_DB_PATH.as_uri() + "?mode=ro", uri=True)) as source:
                    target = engine.raw_connection()
                    try:
                        source.backup(target.driver_connection)
                    finally:
                        target.close()
            with (
                patch.object(session, "engine", engine),
                patch.object(attachment_store, "sweep"),
                patch.object(qualtrack_runtime, "close"),
                patch.object(vision_runtime, "close"),
                TestClient(create_app()) as client,
            ):
                for path in (
                    "/api/health", "/api/qualtrack/config", "/api/qualtrack/complaints",
                    "/api/qualtrack/tasks?shop=punch_altroz", "/api/qualtrack/insights", "/api/qualtrack/insights/report",
                    "/api/inspections/vehicles", "/api/qualtrack/complaints/export.xlsx",
                ):
                    self.assertEqual(client.get(path).status_code, 200, path)
                self.assertEqual(client.get("/api/logs").status_code, 404)
                report = client.get("/api/qualtrack/insights/report").json()
                total = client.get("/api/qualtrack/insights").json()["total"]
                dated = sum(value or 0 for value in report["monthly_counts"])
                self.assertEqual(dated + report["missing_dates"], total)
                self.assertEqual(sum(row["count"] for row in report["production_batches"]), total)
                for series, dimension in (("vehicle_trends", "vehicle"), ("aggregate_trends", "aggregate_group")):
                    self.assertEqual(sum(sum(value or 0 for value in row["counts"]) for row in report[series]), dated)
                    for row in report[series][:2]:
                        for month, count in zip(report["months"], row["counts"]):
                            if count is None:
                                continue
                            detail = client.get("/api/qualtrack/complaints", params={dimension: row["key"], "month": month})
                            self.assertEqual(detail.status_code, 200)
                            self.assertEqual(detail.json()["total"], count)
                for row in report["production_batches"][:3]:
                    detail = client.get("/api/qualtrack/complaints", params={"production_batch": row["batch"]})
                    self.assertEqual(detail.status_code, 200)
                    self.assertEqual(detail.json()["total"], row["count"])
                self.assertEqual(sum(q["count"] or 0 for year in report["fiscal_comparison"] for q in year["quarters"]), dated)
                bot = AskQualtrack("test", None)
                with (
                    patch.object(qualtrack_runtime, "call", side_effect=lambda operation, *args, **kwargs: bot.ask(*args)),
                    patch.object(bot, "plan", side_effect=[ChatPlan(action="summarize"), ChatPlan(action="list")]),
                    patch("app.features.qualtrack.chat.queries.classify_with_model", side_effect=lambda rows, *_: classify_records(rows)),
                    patch("app.features.qualtrack.chat.queries.complete", return_value='{"observation_ids":[0],"actions":[]}'),
                ):
                    response = client.post("/api/qualtrack/chat", json={"session_id": str(uuid4()), "question": "Summarize complaints"})
                    self.assertEqual(response.status_code, 200)
                    answer = response.json()
                    total = client.get("/api/qualtrack/insights").json()["total"]
                    self.assertEqual(answer["total"], total)
                    self.assertEqual(len(answer.get("complaints", [])), total)
                    self.assertFalse(answer["show_complaints"])
                    if total:
                        self.assertEqual(sum(item["count"] for item in answer["analysis"]["issues"]), total)
                    listed = client.post("/api/qualtrack/chat", json={"session_id": str(uuid4()), "question": "List complaints"}).json()
                    self.assertEqual(listed["show_complaints"], bool(total))
                    self.assertEqual(len(listed.get("complaints", [])), total)
                with engine.connect() as connection:
                    self.assertEqual(connection.exec_driver_sql("PRAGMA quick_check").scalar_one(), "ok")
        finally:
            session.SessionLocal.configure(bind=original)
            engine.dispose()
