from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
import re

from sqlalchemy import select

from app.features.qualtrack.insights import AGGREGATE_GROUP, VEHICLE, InsightFilters, insight_conditions, month_range
from app.features.qualtrack.intake.parser import (
    ASD_HEADERS, FAILURE_MODE_HEADERS, MCE_HEADERS, NEW_KNOWN_HEADERS, RAYBG_HEADERS,
    SOFTWARE_HEADERS, WARRANTY_FLAG_HEADERS, WARRANTY_STATUS_HEADERS, normalized,
)
from app.features.qualtrack.models import ImportedComplaint, QualityTask


UNKNOWN = "unknown"
ASD_CATEGORIES = ("assembly", "supplier", "design", "a/s", "a/d", "s/d", "a/s/d", UNKNOWN)
RAYBG_CATEGORIES = ("r", "a", "y", "b", "g", UNKNOWN)
SOFTWARE_CATEGORIES = ("software", "non-software", UNKNOWN)
MCE_CATEGORIES = ("pre-mce", "mce", UNKNOWN)
WARRANTY_CATEGORIES = ("out", "within", UNKNOWN)


def lookup(fields, *names):
    for name in names:
        value = str(fields.get(name) or "").strip()
        if value and not value.startswith("#") and value.casefold() not in {
            "-", "na", "n/a", "none", "unknown", "not available", "not recorded", "not applicable", "tbd", "0",
        }:
            return value
    return ""


def classification(value, aliases):
    return aliases.get(normalized(value), UNKNOWN)


def asd_category(value):
    parts = normalized(value).split()
    letters = {"a": "a", "assembly": "a", "s": "s", "supplier": "s", "d": "d", "design": "d"}
    if not parts or any(part not in letters for part in parts):
        return UNKNOWN
    codes = "/".join(code for code in "asd" if code in {letters[part] for part in parts})
    return {"a": "assembly", "s": "supplier", "d": "design"}.get(codes, codes)


def mce_category(value):
    key = normalized(value).replace(" ", "")
    if re.fullmatch(r"premce\d*", key):
        return "pre-mce"
    if re.fullmatch(r"mce\d*", key):
        return "mce"
    return UNKNOWN


@dataclass(frozen=True)
class Occurrence:
    id: int
    on: date | None
    mode: tuple[str, str, str] | None
    label: str
    new_known: str
    asd: str
    raybg: str
    software: str
    mce: str
    warranty: str

    @property
    def month(self):
        return self.on.isoformat()[:7] if self.on else None


def occurrence(row):
    complaint_id, on, vehicle, aggregate, raw = row
    fields = {normalized(key): value for key, value in raw.items()}
    label = lookup(fields, *FAILURE_MODE_HEADERS)
    mode_name = " ".join(label.casefold().split())
    # Distinct recorded failure modes are scoped to the vehicle and aggregate.
    mode = (vehicle, aggregate, mode_name) if mode_name else None
    warranty_flag = lookup(fields, *WARRANTY_FLAG_HEADERS)
    warranty_status = lookup(fields, *WARRANTY_STATUS_HEADERS)
    warranty = classification(warranty_flag or warranty_status,
                              {"out of warranty": "out", "out": "out", "ow": "out",
                               "within warranty": "within", "in warranty": "within", "within": "within", "iw": "within"})
    if warranty == UNKNOWN and warranty_flag:
        warranty = classification(warranty_flag, {"yes": "out", "y": "out", "no": "within", "n": "within"})
    return Occurrence(
        complaint_id, on, mode, label,
        classification(lookup(fields, *NEW_KNOWN_HEADERS),
                       {"new": "new", "unique": "new", "known": "known", "existing": "known"}),
        asd_category(lookup(fields, *ASD_HEADERS)),
        classification(lookup(fields, *RAYBG_HEADERS),
                       {"r": "r", "red": "r", "root cause under analysis": "r", "a": "a", "amber": "a",
                        "improvement action identified": "a", "y": "y", "yellow": "y", "ica implemented": "y",
                        "b": "b", "blue": "b", "pca implemented": "b", "g": "g", "green": "g", "action effective": "g"}),
        classification(lookup(fields, *SOFTWARE_HEADERS),
                       {"software": "software", "sw": "software", "non software": "non-software", "nonsoftware": "non-software",
                        "non sw": "non-software", "hardware": "non-software"}),
        mce_category(lookup(fields, *MCE_HEADERS)),
        warranty,
    )


def occurrence_rows(db, filters):
    statement = (select(ImportedComplaint.id, ImportedComplaint.escalated_on, VEHICLE, AGGREGATE_GROUP,
                        ImportedComplaint.fields).select_from(ImportedComplaint)
                 .outerjoin(QualityTask, ImportedComplaint.task_id == QualityTask.id)
                 .where(*insight_conditions(filters)))
    return [occurrence(row) for row in db.execute(statement)]


def occurrence_order(item):
    return item.on or date.min, item.id


def latest_classification(items, field):
    # A blank on another occurrence must not erase an explicitly recorded value.
    candidates = [item for item in items if getattr(item, field) != UNKNOWN]
    return getattr(max(candidates, key=occurrence_order), field) if candidates else UNKNOWN


def advanced_analysis(db, filters, months=None):
    all_items = occurrence_rows(db, InsightFilters())
    items = occurrence_rows(db, filters) if filters.model_dump(exclude_none=True) else all_items
    recorded_months = {item.month for item in all_items if item.month}
    if months is None:
        start = filters.date_from.isoformat()[:7] if filters.date_from else ""
        end = filters.date_to.isoformat()[:7] if filters.date_to else "9999-12"
        available = sorted(month for month in recorded_months if start <= month <= end and
                           (not filters.month or month == filters.month))
        months = list(month_range(available[0], available[-1])) if available else []
    known_months = set(months)

    groups = defaultdict(list)
    for item in items:
        if item.mode:
            groups[item.mode].append(item)

    first_global = {}
    for item in sorted(all_items, key=occurrence_order):
        if item.mode and item.on:
            first_global.setdefault(item.mode, item)

    first_selected = {}
    selections = defaultdict(set)
    new_count, other_count = Counter(), Counter()
    asd_counts, raybg_counts = Counter(), Counter()
    mode_rows = []
    for mode, linked in groups.items():
        ids = {item.id for item in linked}
        first = min((item for item in linked if item.on), key=occurrence_order, default=None)
        if first and first.month in known_months:
            first_selected[mode] = first.month
            global_first = first_global[mode]
            is_new = global_first.month == first.month and global_first.new_known == "new"
            bucket = "new" if is_new else "other"
            (new_count if is_new else other_count)[first.month] += 1
            selections["failure_modes", bucket, first.month].update(ids)

        asd = latest_classification(linked, "asd")
        raybg = latest_classification(linked, "raybg")
        software = latest_classification(linked, "software")
        asd_counts[asd] += 1
        raybg_counts[software, raybg] += 1
        selections["asd", asd, ""].update(ids)
        selections["raybg", raybg, software].update(ids)
        latest = max(linked, key=occurrence_order)
        mode_id = str(min(ids))
        selections["mode", mode_id, ""].update(ids)
        mode_rows.append({"id": mode_id, "vehicle": mode[0], "aggregate": mode[1], "label": latest.label, "occurrences": len(linked),
                          "asd": asd, "raybg": raybg, "software": software})

    cumulative = 0
    failure_trend = []
    for month in months:
        cumulative += new_count[month] + other_count[month]
        failure_trend.append({"month": month, "new": new_count[month] if month in recorded_months else None,
                              "other": other_count[month] if month in recorded_months else None, "cumulative": cumulative})
        for mode, first_month in first_selected.items():
            if first_month <= month:
                selections["failure_modes", "cumulative", month].update(
                    item.id for item in groups[mode] if item.month and item.month <= month)

    mce_counts, warranty_counts, monthly_totals = Counter(), Counter(), Counter()
    for item in items:
        if item.month:
            monthly_totals[item.month] += 1
            mce_counts[item.month, item.mce] += 1
            warranty_counts[item.month, item.warranty] += 1
            for metric, bucket in (("mce", item.mce), ("warranty", item.warranty)):
                selections[metric, bucket, item.month].add(item.id)
                selections[metric, "total", item.month].add(item.id)

    def monthly(counts, categories):
        return [{"month": month, "total": monthly_totals[month] if month in recorded_months else None,
                 **{key: counts[month, key] if month in recorded_months else None for key in categories}} for month in months]

    return {
        "coverage": {"complaints": len(items), "classified_complaints": sum(item.mode is not None for item in items),
                     "failure_modes": len(groups), "dated_modes": len(first_selected),
                     "asd_modes": len(groups) - asd_counts[UNKNOWN],
                     "raybg_modes": sum(count for (_, status), count in raybg_counts.items() if status != UNKNOWN),
                     "mce_complaints": sum(item.mce != UNKNOWN for item in items),
                     "warranty_complaints": sum(item.warranty != UNKNOWN for item in items)},
        "failure_trend": failure_trend,
        "asd": [{"key": key, "count": asd_counts[key]} for key in ASD_CATEGORIES],
        "raybg": [{"software": software, **{key: raybg_counts[software, key] for key in RAYBG_CATEGORIES}}
                  for software in SOFTWARE_CATEGORIES],
        "mce": monthly(mce_counts, MCE_CATEGORIES),
        "warranty": monthly(warranty_counts, WARRANTY_CATEGORIES),
        "failure_modes": sorted(mode_rows, key=lambda row: (-row["occurrences"], row["vehicle"], row["label"].casefold())),
    }, selections
