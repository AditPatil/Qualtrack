from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
import re

from sqlalchemy import select

from app.features.qualtrack.insights import AGGREGATE_GROUP, VEHICLE, InsightFilters, fiscal_year, insight_conditions, month_range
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


def failure_mode_waterfall(db, filters, items, months, recorded_months, selections):
    if not months:
        return {"total": 0, "undated_modes": 0, "periods": []}
    cutoff = months[-1]
    year = fiscal_year(cutoff)
    # The historical baseline follows model/aggregate/shop filters and the reporting
    # cutoff, even when the selected reporting period starts in a later financial year.
    history_scope = filters.model_copy(update={"date_from": None, "month": None})
    history = occurrence_rows(db, history_scope) if filters.date_from or filters.month else items
    linked = defaultdict(list)
    for item in history:
        if item.mode and (not item.month or item.month <= cutoff):
            linked[item.mode].append(item)

    counts = Counter()
    undated = 0
    for occurrences in linked.values():
        first = min((item for item in occurrences if item.month), key=occurrence_order, default=None)
        if first is None:
            undated += 1
            continue
        first_year = fiscal_year(first.month)
        period = f"fy{first_year}" if first_year < year else first.month
        counts[period] += 1
        selections["failure_waterfall", "introduced", period].update(
            item.id for item in occurrences if item.month and
            (fiscal_year(item.month) == first_year if first_year < year else item.month == first.month))

    years = sorted({fiscal_year(month) for month in recorded_months if fiscal_year(month) < year})
    periods = []
    cumulative = 0
    for previous in years:
        key = f"fy{previous}"
        cumulative += counts[key]
        periods.append({"key": key, "year": previous, "count": counts[key], "offset": 0, "cumulative": cumulative})
    for month in month_range(f"{year - 1:04d}-04", f"{year:04d}-03"):
        recorded = month <= cutoff and month in recorded_months
        count = counts[month] if recorded else None
        offset = cumulative if recorded else None
        cumulative += count or 0
        periods.append({"key": month, "month": month, "count": count, "offset": offset, "cumulative": cumulative})
    return {"total": cumulative, "undated_modes": undated, "periods": periods}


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
    first_classified = {}
    for item in sorted(all_items, key=occurrence_order):
        if item.mode and item.on:
            first_global.setdefault(item.mode, item)
            if item.new_known != UNKNOWN and (not filters.date_to or item.on <= filters.date_to):
                first_classified.setdefault((item.mode, item.month), item.new_known)

    first_selected = {}
    selections = defaultdict(set)
    new_count, other_count = Counter(), Counter()
    new_known_counts = Counter()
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

        by_month = defaultdict(list)
        for item in linked:
            if item.month in known_months:
                by_month[item.month].append(item)
        for month, occurrences in by_month.items():
            global_first = first_global[mode]
            if global_first.month < month:
                category = "known"
            else:
                category = first_classified.get((mode, month), UNKNOWN)
            new_known_counts[month, category] += 1
            selections["new_known", category, month].update(item.id for item in occurrences)

        asd = latest_classification(linked, "asd")
        raybg = latest_classification(linked, "raybg")
        software = latest_classification(linked, "software")
        asd_counts[asd] += 1
        raybg_counts[software, raybg] += 1
        selections["asd", asd, ""].update(ids)
        selections["raybg", raybg, software].update(ids)
        selections["raybg", raybg, "all"].update(ids)
        selections["raybg", "any_status", software].update(ids)
        if raybg != UNKNOWN:
            selections["raybg", "total", software].update(ids)
            selections["raybg", "total", "all"].update(ids)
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

    new_known_trend = [{"month": month,
                        **{key: new_known_counts[month, key] if month in recorded_months else None
                           for key in ("new", "known", UNKNOWN)}} for month in months]

    return {
        "coverage": {"complaints": len(items), "classified_complaints": sum(item.mode is not None for item in items),
                     "failure_modes": len(groups), "dated_modes": len(first_selected),
                     "asd_modes": len(groups) - asd_counts[UNKNOWN],
                     "raybg_modes": sum(count for (_, status), count in raybg_counts.items() if status != UNKNOWN),
                     "mce_complaints": sum(item.mce != UNKNOWN for item in items),
                     "warranty_complaints": sum(item.warranty != UNKNOWN for item in items)},
        "failure_trend": failure_trend,
        "failure_waterfall": failure_mode_waterfall(db, filters, items, months, recorded_months, selections),
        "new_known_trend": new_known_trend,
        "asd": [{"key": key, "count": asd_counts[key]} for key in ASD_CATEGORIES],
        "raybg": [{"software": software, **{key: raybg_counts[software, key] for key in RAYBG_CATEGORIES}}
                  for software in SOFTWARE_CATEGORIES],
        "mce": monthly(mce_counts, MCE_CATEGORIES),
        "warranty": monthly(warranty_counts, WARRANTY_CATEGORIES),
        "failure_modes": sorted(mode_rows, key=lambda row: (-row["occurrences"], row["vehicle"], row["label"].casefold())),
    }, selections
