from datetime import date
from io import BytesIO
import unittest

from openpyxl import Workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import models as database_models
from app.database.session import Base
from app.features.qualtrack.advanced_insights import advanced_analysis
from app.features.qualtrack.complaints import ComplaintFilters, filtered_complaints, route_complaints, refresh_task
from app.features.qualtrack.insights import InsightFilters
from app.features.qualtrack.intake.parser import complaint_values, read_complaints
from app.features.qualtrack.intake.workbooks import apply_snapshot, resolve_review, upload_tracker
from app.features.qualtrack.models import ComplaintSourceRow, ImportedComplaint
from app.features.qualtrack.vehicle_history import vehicle_history, vehicle_summaries


HEADERS = ["Escalation date", "Model", "VIN No.", "Aggregate", "Escalation Summary-VOC-Complaint Description",
           "Administrative Reasons - Categories", "VOC/Failure Mode", "New Failure Mode or Known", "ASD", "RAYBG",
           "Software - Non software", "MCE - PRE-MCE", "Out of warranty cases", "KM", "Additional tracker field"]


def workbook_bytes(sheets):
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets.items():
        sheet = workbook.create_sheet(name)
        sheet.append(HEADERS)
        for row in rows:
            sheet.append(row)
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def raw_row(day, model, serial, mode, new, asd, raybg, mce, warranty, software="Non-Software"):
    return [day, model, f"MAT{serial:014d} REG123", "Battery", "Vehicle not starting", "Repeat complaint",
            mode, new, asd, raybg, software, mce, warranty, 1000, "Stored custom value"]


class AdvancedInsightsTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_report_counts_modes_and_links_complaints(self):
        content = workbook_bytes({
            "Nexon": [
                raw_row(date(2026, 4, 1), "Nexon XZA", 1, "Battery discharge", "New", "A", "R", "Pre MCE2", "Out of warranty"),
                raw_row(date(2026, 6, 1), "Nexon XZ", 2, " battery  DISCHARGE ", "Known", "S", "B", "MCE2", "Within warranty"),
                raw_row(date(2026, 6, 2), "Nexon XZ", 3, "Connector failure", "New", "A/D", "Y", "-", None, "Software"),
            ],
            "Punch": [raw_row(date(2026, 6, 3), "Punch Adventure", 4, "Battery discharge", "Known", "D", "G", "MCE", None)],
        })
        rows = read_complaints(content, "trackers.xlsx")
        self.assertEqual([row["model"] for row in rows], ["Nexon", "Nexon", "Nexon", "Punch"])
        self.assertEqual(rows[0]["vin"], "MAT00000000000001")
        self.assertEqual(rows[0]["fields"]["Additional tracker field"], "Stored custom value")
        self.assertEqual(rows[0]["mileage_km"], 1000)
        self.db.add_all(ImportedComplaint(**{key: value for key, value in row.items() if key != "skipped"}) for row in rows)
        self.db.commit()

        report, selections = advanced_analysis(self.db, InsightFilters())
        self.assertEqual(report["coverage"]["failure_modes"], 3)
        self.assertEqual(report["coverage"]["classified_complaints"], 4)
        self.assertEqual([(row["new"], row["other"], row["cumulative"]) for row in report["failure_trend"]],
                         [(1, 0, 1), (None, None, 1), (1, 1, 3)])
        self.assertEqual({row["key"]: row["count"] for row in report["asd"]}["supplier"], 1)
        self.assertEqual(report["raybg"][1]["b"], 1)
        self.assertEqual(report["mce"][0]["pre-mce"], 1)
        self.assertEqual(report["mce"][2]["mce"], 2)
        self.assertEqual(report["warranty"][2]["unknown"], 2)
        self.assertEqual(len(selections["failure_modes", "new", "2026-04"]), 2)
        self.assertEqual(len(selections["failure_modes", "cumulative", "2026-05"]), 1)
        self.assertEqual(len(selections["asd", "supplier", ""]), 2)
        detail = self.db.execute(filtered_complaints(self.db, ComplaintFilters(p2_metric="asd", p2_bucket="supplier"))).all()
        self.assertEqual(len(detail), 2)

        filtered, _ = advanced_analysis(self.db, InsightFilters(date_from=date(2026, 6, 1), vehicle="nexon"))
        self.assertEqual(filtered["failure_trend"][0]["new"], 1)
        self.assertEqual(filtered["failure_trend"][0]["other"], 1)
        self.assertEqual(filtered["coverage"]["failure_modes"], 2)

    def test_detailed_import_review_and_classification_retention(self):
        initial = {"Model": "Nexon", "Car line": "Nexon", "VOC": "Battery issue", "Administrative Reason": "Repeat complaint",
                   "Escalation date": "2026-04-02", "VIN": "MAT00000000000001", "Aggregate": "Battery"}
        complaint = ImportedComplaint(fingerprint="original", source_file="basic.xlsx", source_sheet="Sheet", source_row=2,
                                      **complaint_values(initial))
        self.db.add(complaint)
        self.db.commit()
        content = workbook_bytes({"Nexon": [raw_row(date(2026, 4, 1), "Nexon XZA", 1, "Battery discharge", "New", "A", "R", "Pre-MCE2", "Out of warranty")]})
        result = upload_tracker(self.db, "detailed.xlsx", content, route_complaints, refresh_task)
        self.assertEqual(result["review"], 1)
        self.assertEqual(result["imported"], 0)
        row = self.db.scalar(select(ComplaintSourceRow))
        self.assertEqual(row.candidate_ids, [complaint.id])
        row_id, complaint_id, fingerprint = row.id, complaint.id, complaint.fingerprint
        self.db.commit()
        self.assertEqual(resolve_review(self.db, row_id, complaint_id, fingerprint, refresh_task, route_complaints)["complaint_id"], complaint_id)
        # The same classification survives a subsequent basic-tracker snapshot.
        apply_snapshot(complaint, complaint_values(initial))
        self.db.commit()
        report, _ = advanced_analysis(self.db, InsightFilters())
        self.assertEqual(report["coverage"]["failure_modes"], 1)
        self.assertEqual(report["coverage"]["warranty_complaints"], 1)

    def test_waterfall_historical_totals_new_known_and_raybg_matrix(self):
        content = workbook_bytes({"Nexon": [
            raw_row(date(2024, 4, 1), "Nexon XZA", 11, "Battery discharge", "New", "A", "R", "MCE", None),
            raw_row(date(2025, 4, 1), "Nexon XZA", 12, "Terminal corrosion", "Known", "S", "B", "MCE", None),
            raw_row(date(2026, 4, 1), "Nexon XZA", 13, "Battery discharge", "New", "A", "A", "MCE", None),
            raw_row(date(2026, 4, 2), "Nexon XZA", 14, "Connector failure", "New", "D", "Y", "MCE", None, "Software"),
            raw_row(date(2026, 4, 3), "Nexon XZA", 15, "Connector failure", "Known", "D", "B", "MCE", None, "Software"),
            raw_row(date(2026, 4, 4), "Nexon XZA", 16, "Intermittent warning", None, None, None, "MCE", None, None),
            raw_row(date(2026, 5, 1), "Nexon XZA", 17, "Connector failure", "New", "D", "B", "MCE", None, "Software"),
            raw_row(date(2026, 5, 2), "Nexon XZA", 18, "Intermittent warning", None, None, None, "MCE", None, None),
            raw_row(date(2026, 5, 3), "Nexon XZA", 19, "Sensor warning", "Known", "D", "R", "MCE", None, None),
            raw_row(date(2026, 5, 4), "Nexon XZA", 20, "Connector failure", "Known", "D", "B", "MCE", None, "Software"),
        ]})
        rows = read_complaints(content, "trackers.xlsx")
        self.db.add_all(ImportedComplaint(**{key: value for key, value in row.items() if key != "skipped"}) for row in rows)
        self.db.commit()
        filters = InsightFilters(vehicle="nexon", date_from=date(2026, 4, 1), date_to=date(2026, 9, 30))
        report, selections = advanced_analysis(self.db, filters)
        waterfall = report["failure_waterfall"]
        self.assertEqual(waterfall["total"], 5)
        self.assertEqual([(row["key"], row["count"], row["offset"], row["cumulative"]) for row in waterfall["periods"][:4]],
                         [("fy2025", 1, 0, 1), ("fy2026", 1, 0, 2), ("2026-04", 2, 2, 4), ("2026-05", 1, 4, 5)])
        self.assertIsNone(waterfall["periods"][4]["count"])
        self.assertEqual(waterfall["periods"][-1]["key"], "2027-03")
        detail = self.db.execute(filtered_complaints(self.db, ComplaintFilters(**filters.model_dump(),
                                 p2_metric="failure_waterfall", p2_bucket="introduced", p2_period="fy2025"))).all()
        self.assertEqual(len(detail), 1)
        self.assertEqual(detail[0][0].escalated_on, date(2024, 4, 1))
        self.assertEqual(report["new_known_trend"], [
            {"month": "2026-04", "new": 1, "known": 1, "unknown": 1},
            {"month": "2026-05", "new": 0, "known": 3, "unknown": 0},
        ])
        self.assertEqual(len(selections["new_known", "known", "2026-05"]), 4)
        self.assertEqual(len(selections["new_known", "new", "2026-04"]), 2)
        self.assertEqual(report["coverage"]["failure_modes"], 4)
        self.assertEqual(report["coverage"]["raybg_modes"], 3)
        self.assertEqual(len(selections["raybg", "total", "all"]), 6)
        self.assertEqual(len(selections["raybg", "unknown", "all"]), 2)
        self.assertEqual(len(selections["raybg", "total", "unknown"]), 1)
        self.assertEqual(len(selections["raybg", "any_status", "unknown"]), 3)

    def test_new_known_respects_partial_month_cutoff(self):
        content = workbook_bytes({"Nexon": [
            raw_row(date(2026, 4, 1), "Nexon XZA", 21, "Connector failure", None, "D", "R", "MCE", None),
            raw_row(date(2026, 4, 10), "Nexon XZA", 22, "Connector failure", "New", "D", "B", "MCE", None),
        ]})
        rows = read_complaints(content, "trackers.xlsx")
        self.db.add_all(ImportedComplaint(**{key: value for key, value in row.items() if key != "skipped"}) for row in rows)
        self.db.commit()
        report, _ = advanced_analysis(self.db, InsightFilters(date_to=date(2026, 4, 5)))
        self.assertEqual(report["new_known_trend"], [{"month": "2026-04", "new": 0, "known": 0, "unknown": 1}])
        report, _ = advanced_analysis(self.db, InsightFilters())
        self.assertEqual(report["new_known_trend"], [{"month": "2026-04", "new": 1, "known": 0, "unknown": 0}])

    def test_vehicle_history_orders_occurrences_and_excludes_pending_review(self):
        content = workbook_bytes({"Nexon": [
            raw_row(date(2026, 6, 1), "Nexon XZ", 1, "Battery discharge", "Known", "S", "B", "MCE2", "Within warranty"),
            raw_row(date(2026, 4, 1), "Nexon XZA", 1, "Battery discharge", "New", "A", "R", "Pre MCE2", "Out of warranty"),
            raw_row(date(2026, 5, 1), "Nexon XZ", 2, "Connector failure", "New", "D", "Y", "MCE", None),
        ]})
        rows = read_complaints(content, "trackers.xlsx")
        self.db.add_all(ImportedComplaint(**{key: value for key, value in row.items() if key != "skipped"}) for row in rows)
        self.db.commit()
        pending = workbook_bytes({"Nexon": [raw_row(date(2026, 7, 1), "Nexon XZ", 1, "Battery discharge", "Known", "S", "B", "MCE2", None)]})
        result = upload_tracker(self.db, "new.xlsx", pending, route_complaints, refresh_task)
        self.assertEqual(result["review"], 1)
        vin = rows[0]["vin"]
        history = vehicle_history(self.db, vin)
        self.assertEqual(history["summary"], vehicle_summaries(self.db, [vin])[vin])
        self.assertEqual(history["summary"]["total"], 2)
        self.assertEqual(history["summary"]["repeated_modes"], 1)
        self.assertEqual([item["date"] for item in history["complaints"]], [date(2026, 4, 1), date(2026, 6, 1)])
        self.assertEqual([item["recurrence"] for item in history["complaints"]], ["first", "recurring"])
        self.assertEqual(len(history["pending_review"]), 1)


if __name__ == "__main__":
    unittest.main()
