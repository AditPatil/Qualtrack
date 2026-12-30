import io
import json
import re
from datetime import date, datetime
from hashlib import sha256
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from xml.etree.ElementTree import ParseError

from app.database.master_rules_v1 import canonical_label, reason_priority

MAX_UPLOAD_BYTES = 16 * 1024 * 1024
MAX_UNPACKED_BYTES = 512 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLUMNS = 96
REQUIRED = {"car line", "model", "administrative reason", "voc"}
VOC_HEADERS = ("voc", "escalation summary voc complaint description", "voice of customer", "complaint description")
REASON_HEADERS = ("administrative reason", "administrative reasons categories", "administrative reason categories")
FAILURE_MODE_HEADERS = ("voc failure mode", "failure mode", "failure mode description", "fm")
NEW_KNOWN_HEADERS = ("new failure mode or known", "new known", "failure mode type")
ASD_HEADERS = ("asd", "asd classification", "assembly supplier design")
RAYBG_HEADERS = ("raybg", "raybg status", "action implementation status")
SOFTWARE_HEADERS = ("software non software", "software classification", "software status")
MCE_HEADERS = ("mce pre mce", "mce status", "mce classification", "mce")
WARRANTY_FLAG_HEADERS = ("out of warranty cases", "out of warranty")
WARRANTY_STATUS_HEADERS = ("warranty status",)
ANALYSIS_HEADERS = (
    FAILURE_MODE_HEADERS, NEW_KNOWN_HEADERS, ASD_HEADERS, RAYBG_HEADERS, SOFTWARE_HEADERS, MCE_HEADERS,
    WARRANTY_FLAG_HEADERS + WARRANTY_STATUS_HEADERS,
)


def normalized(value):
    return " ".join(re.findall(r"[a-z0-9]+", str(value or "").replace("\u200b", "").casefold()))


def display(value):
    if isinstance(value, datetime):
        return value.date().isoformat() if not any((value.hour, value.minute, value.second)) else value.isoformat(" ")
    if isinstance(value, date):
        return value.isoformat()
    return "" if value is None else str(value).strip()


def suggested_priority(reason):
    return reason_priority(canonical_label("administrative_reasons", reason))


CAR_LINE_SHOPS = {
    "altroz punch": "punch_altroz", "punch altroz": "punch_altroz",
    "altroz": "punch_altroz", "punch": "punch_altroz",
    "harrier safari": "harrier_safari", "safari harrier": "harrier_safari",
    "harrier": "harrier_safari", "safari": "harrier_safari",
    "nexon": "nexon", "curvv": "curvv",
    "tiago tigor": "tiago_tigor", "tigor tiago": "tiago_tigor",
    "tiago": "tiago_tigor", "tigor": "tiago_tigor",
    "sierra": "sierra",
}


def car_line_shop(car_line):
    words = normalized(car_line).split()
    return CAR_LINE_SHOPS.get(" ".join(word for word in words if word not in {"ev", "electric"}))


def find_trackers(workbook):
    for sheet in workbook.worksheets:
        for row_number, row in enumerate(
            sheet.iter_rows(max_row=15, max_col=MAX_COLUMNS, values_only=True), 1
        ):
            headers = {normalized(value) for value in row}
            if REQUIRED.issubset(headers) or ({"model", "escalation date"}.issubset(headers)
                    and headers.intersection(VOC_HEADERS) and headers.intersection(REASON_HEADERS)):
                yield sheet, row_number, [display(value) for value in row]
                break


def first_value(values, *names):
    return next((values[name] for name in names if values.get(name)), "")


def detailed_tracker(fields):
    keys = {normalized(header) for header in fields}
    return "escalation summary voc complaint description" in keys or bool(keys.intersection(FAILURE_MODE_HEADERS))


def complaint_values(fields):
    keys = {normalized(header): value for header, value in fields.items()}
    raw_model = keys.get("model", "")
    car_line = keys.get("car line", "")
    model = raw_model
    # The detailed trackers often put the full variant in Model, and group two car lines together.
    # Keep the original value in fields and use the actual model for reporting and routing.
    if detailed_tracker(fields):
        matches = re.findall(r"\b(altroz|punch|harrier|safari|nexon|curvv|tiago|tigor|sierra)\b", normalized(raw_model))
        if matches:
            model = matches[0].title()
        if not car_line_shop(car_line) and car_line_shop(model):
            car_line = model
    reason = canonical_label("administrative_reasons", first_value(keys, *REASON_HEADERS))
    car_line = canonical_label("car_lines", car_line)
    model = canonical_label("vehicle_models", model)
    return {
        "fields": fields, "complaint": first_value(keys, *VOC_HEADERS),
        "car_line": car_line, "model": model, "reason": reason, "aggregate": canonical_label("aggregates", keys.get("aggregate", "")),
        "excel_priority": suggested_priority(reason), "escalation_date": keys.get("escalation date", ""),
        **typed_fields(fields),
    }


def parse_date(raw_date):
    if not raw_date:
        return None
    try:
        date_value = datetime.fromisoformat(raw_date).date()
    except ValueError:
        date_value = None
        for pattern in ("%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%d-%b-%y", "%d/%m/%y", "%d.%m.%Y"):
            try:
                date_value = datetime.strptime(raw_date, pattern).date()
                break
            except ValueError:
                continue
    return date_value


def typed_fields(fields):
    values = {normalized(header): value for header, value in fields.items()}
    raw_date = values.get("escalation date", "")
    date_value = parse_date(raw_date)

    def number(*names):
        try:
            value = float(first_value(values, *names).replace(",", ""))
        except ValueError:
            return None
        return value if 0 <= value <= 1e12 else None

    age = number("days", "no of days from sale")
    vin = re.search(r"(?<![A-Z0-9])[A-Z0-9]{17}(?![A-Z0-9])", first_value(values, "vin", "vin no", "vin number").strip().upper())
    external_id = next((values.get(key) for key in ("complaint id", "case id", "escalation id") if values.get(key)), None)
    return {
        "escalated_on": date_value,
        "mileage_km": number("kms", "km", "mileage km"),
        "vehicle_age_days": int(age) if age is not None and age.is_integer() else None,
        "vin": vin.group() if vin else None,
        "external_id": external_id if external_id and not external_id.startswith("#") else None,
    }


def row_fingerprint(keys):
    return sha256(json.dumps(
        {key: value for key, value in keys.items() if key != "sr no" and value},
        sort_keys=True, ensure_ascii=False,
    ).encode()).hexdigest()


def read_complaints(data, filename):
    workbook = None
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > MAX_UNPACKED_BYTES:
                raise HTTPException(413, "The expanded Excel workbook is too large.")
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        rows = []
        valid = 0
        trackers = list(find_trackers(workbook))
        if not trackers:
            raise HTTPException(422, "No individual complaint tracker found. Include Model, Escalation date, Administrative Reason, and VOC headers.")
        for sheet, header_row, headers in trackers:
            width = max(index for index, header in enumerate(headers, 1) if header)
            end = min(sheet.max_row or header_row + MAX_ROWS, header_row + MAX_ROWS)
            for number, row in enumerate(sheet.iter_rows(min_row=header_row + 1, max_row=end, max_col=width, values_only=True), header_row + 1):
                fields = {header: display(value) for header, value in zip(headers, row)
                          if header and value is not None and not normalized(header).startswith("qualtrack ")}
                if not any(fields.values()):
                    continue
                values = complaint_values(fields)
                complaint = values["complaint"]
                skipped = not complaint or complaint.startswith(("#N/A", "#VALUE!", "#REF!", "#ERROR!"))
                valid += not skipped
                rows.append({"fingerprint": row_fingerprint({normalized(header): value for header, value in fields.items()}),
                             "source_file": filename, "source_sheet": sheet.title, "source_row": number,
                             "skipped": skipped, **values})
                if len(rows) > MAX_ROWS:
                    raise HTTPException(413, f"The complaint workbook exceeds {MAX_ROWS} populated rows.")
            # Some Excel trackers have formatting almost to the last Excel row. Check the
            # complaint column beyond the limit so formatting alone does not reject them.
            if sheet.max_row is None or sheet.max_row > end:
                voc_columns = [index for index, header in enumerate(headers, 1) if normalized(header) in VOC_HEADERS]
                for row in sheet.iter_rows(min_row=end + 1, min_col=min(voc_columns), max_col=max(voc_columns), values_only=True):
                    if any(display(row[index - min(voc_columns)]) for index in voc_columns):
                        raise HTTPException(413, f"The complaint sheet {sheet.title} has complaint data beyond row {end}.")
    except (BadZipFile, InvalidFileException, ParseError, KeyError, ValueError, OSError, TypeError) as exc:
        raise HTTPException(422, "The file could not be read as an Excel workbook.") from exc
    finally:
        if workbook is not None:
            workbook.close()
    if not valid:
        raise HTTPException(422, "No complaint rows with a Voice of Customer (VOC) entry were found.")
    return rows
