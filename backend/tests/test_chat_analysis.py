import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock

from app.features.qualtrack.chat.analysis import classify_with_model, previous_period, report
from app.features.qualtrack.chat.queries import ChatFilters, ChatPlan, answer_facts, merge_scope, normalize_vehicle_scope, show_complaint_table
from app.features.qualtrack.insights import InsightFilters


def complaint(voc, *, model="Nexon", aggregate="Engine", priority=None, status=None, mileage=None):
    return {"voc": voc, "aggregate": aggregate, "model": model, "month": "2026-09",
            "priority_key": priority, "status_key": status, "mileage_km": mileage}


class ChatAnalysisTests(unittest.TestCase):
    def test_complaint_table_follows_question_intent(self):
        for action, question, expected in (
            ("count", "How many Nexon complaints?", False),
            ("breakdown", "Compare Nexon and Punch", False),
            ("summarize", "Summarize Nexon issues", False),
            ("list", "List Nexon complaints", True),
            ("search", "Oil leak complaints in Nexon", True),
            ("search", "How many oil leak complaints?", False),
            ("search", "What plant actions were recorded for oil leak complaints?", False),
        ):
            with self.subTest(action=action, question=question):
                self.assertEqual(show_complaint_table(ChatPlan(action=action), question), expected)
        self.assertFalse(show_complaint_table(ChatPlan(action="search", show_complaints=False), "Oil leak trend"))
        self.assertTrue(show_complaint_table(ChatPlan(action="summarize", show_complaints=True), "Summarize and export complaints"))

    def test_counts_comparison_and_uncertain_categories(self):
        records = [complaint("Oil and coolant mixing", mileage=999),
                   complaint("Engine coolant and oil mixing", priority="repetitive"),
                   complaint("Unclear symptom", priority="safety", status="in_progress", mileage=1000)]
        previous = [complaint("Oil-coolant mixing"), complaint("Engine overheating")]
        result = report(records, previous, {"from": "2026-08-01", "to": "2026-08-31"})
        issues = {item["label"]: item for item in result["issues"]}
        self.assertEqual(issues["Oil and coolant mixing"]["count"], 2)
        self.assertEqual(issues["Oil and coolant mixing"]["change_percent"], 100)
        self.assertEqual(issues["Engine overheating"]["change_percent"], -100)
        self.assertEqual(sum(item["count"] for item in result["issues"]), len(records))
        self.assertEqual(result["metrics"], {"total": 3, "repeat_flagged": 1, "under_1000_km": 1,
                                             "open_safety": 1, "unclassified": 1})
        plan = ChatPlan(action="summarize", filters={"model": "Nexon", "month": "2026-09"})
        overview, observations = answer_facts(plan, plan.filters, result, [])
        self.assertIn("Nexon recorded 3 matching complaints", overview)
        self.assertIn("Oil and coolant mixing: 2 reports in the selected period, compared with 1 previously.", observations)
        self.assertIn("1 complaint was flagged as a repeat complaint in the tracker.", observations)

    def test_full_month_and_partial_month_comparisons(self):
        filters = ChatFilters(month="2026-09")
        self.assertEqual(previous_period(filters, date(2026, 10, 1)), (date(2026, 8, 1), date(2026, 8, 31)))
        self.assertEqual(previous_period(filters, date(2026, 9, 12)), (date(2026, 8, 1), date(2026, 8, 12)))
        self.assertIsNone(previous_period(ChatFilters(month="2026-12"), date(2026, 9, 30)))

    def test_cached_model_classification_and_unknown(self):
        from app.features.qualtrack.chat.analysis import LABELS

        label = LABELS.index("Engine vibration") + 1
        model = Mock(return_value=json.dumps({"categories": {"0": label, "1": 0}}))
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder) / "cache.db"
            for _ in range(2):
                rows = [complaint("Vehicle vibrates under load"), complaint("No further details")]
                classify_with_model(rows, model, "local", cache)
                self.assertEqual(rows[0]["issue_category"], "Engine vibration")
                self.assertFalse(rows[1]["classified"])
            self.assertEqual(model.call_count, 1)

    def test_model_filters_keep_shop_scope(self):
        result = merge_scope(InsightFilters(shop="punch_altroz"), ChatFilters(models=["Punch", "Altroz"]))
        self.assertEqual(result.shop, "punch_altroz")
        self.assertEqual(result.models, ["Punch", "Altroz"])
        with self.assertRaises(ValueError):
            merge_scope(InsightFilters(shop="punch_altroz"), ChatFilters(shop="nexon", model="Nexon"))
        plan = ChatPlan(action="summarize", filters={"shop": "nexon"})
        normalized = normalize_vehicle_scope(plan, "Nexon issues this month", ["Nexon", "Punch"])
        self.assertEqual(normalized.filters.model, "Nexon")
        self.assertIsNone(normalized.filters.shop)
        self.assertEqual(normalize_vehicle_scope(plan, "Nexon shop issues", ["Nexon"]).filters.shop, "nexon")
