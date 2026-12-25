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

MAX_UPLOAD_BYTES = 12 * 1024 * 1024
MAX_UNPACKED_BYTES = 96 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLUMNS = 96
REQUIRED = {"car line", "model", "administrative reason", "voc"}


def normalized(value):
    return " ".join(re.findall(r"[a-z0-9]+", str(value or "").replace("\u200b", "").casefold()))


def display(value):
    if isinstance(value, datetime):
        return value.date().isoformat() if not any((value.hour, value.minute, value.second)) else value.isoformat(" ")
    if isinstance(value, date):
        return value.isoformat()
    return "" if value is None else str(value).strip()


def suggested_priority(reason):
    key = normalized(reason)
    if re.search(r"\bsafety\b", key):
        return "safety"
    if re.search(r"\bearly\b", key) and re.search(r"\b(km|kms|failure|failures)\b", key):
        return "early_failure"
    if re.search(r"\b(repeat|repeated|repetitive)\b", key):
        return "repetitive"
    return None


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


def find_tracker(workbook):
    for sheet in workbook.worksheets:
        for row_number, row in enumerate(
            sheet.iter_rows(max_row=15, max_col=MAX_COLUMNS, values_only=True), 1
        ):
            if REQUIRED.issubset({normalized(value) for value in row}):
                return sheet, row_number, [display(value) for value in row]
    raise HTTPException(422, "No complaint tracker found. Include Car line, Model, Administrative Reason, and VOC headers.")


def typed_fields(fields):
    values = {normalized(header): value for header, value in fields.items()}
    raw_date = values.get("escalation date", "")
    try:
        date_value = datetime.fromisoformat(raw_date).date()
    except ValueError:
        date_value = None
        for pattern in ("%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y"):
            try:
                date_value = datetime.strptime(raw_date, pattern).date()
                break
            except ValueError:
                continue

    def number(key):
        try:
            value = float(values.get(key, "").replace(",", ""))
        except ValueError:
            return None
        return value if 0 <= value <= 1e12 else None

    age = number("days")
    vin = values.get("vin", "").strip().upper()
    external_id = next((values.get(key) for key in ("complaint id", "case id", "escalation id") if values.get(key)), None)
    return {
        "escalated_on": date_value,
        "mileage_km": number("kms"),
        "vehicle_age_days": int(age) if age is not None and age.is_integer() else None,
        "vin": vin if re.fullmatch(r"[A-Z0-9]{17}", vin) else None,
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
        sheet, header_row, headers = find_tracker(workbook)
        width = max(index for index, header in enumerate(headers, 1) if header)
        rows = []
        valid = 0
        for number, row in enumerate(sheet.iter_rows(min_row=header_row + 1, max_col=width, values_only=True), header_row + 1):
            if number > header_row + MAX_ROWS:
                raise HTTPException(413, f"The complaint sheet exceeds {MAX_ROWS} rows.")
            fields = {header: display(value) for header, value in zip(headers, row)
                      if header and value is not None and not normalized(header).startswith("qualtrack ")}
            if not any(fields.values()):
                continue
            keys = {normalized(header): value for header, value in fields.items()}
            complaint = keys.get("voc", "")
            skipped = not complaint or complaint.startswith(("#N/A", "#VALUE!", "#REF!", "#ERROR!"))
            valid += not skipped
            fingerprint = row_fingerprint(keys)
            rows.append({
                "fingerprint": fingerprint, "source_file": filename, "source_sheet": sheet.title,
                "source_row": number, "fields": fields, "complaint": complaint,
                "car_line": keys.get("car line", ""), "model": keys.get("model", ""),
                "reason": keys.get("administrative reason", ""), "aggregate": keys.get("aggregate", ""),
                "excel_priority": suggested_priority(keys.get("administrative reason", "")),
                "escalation_date": keys.get("escalation date", ""), "skipped": skipped, **typed_fields(fields),
            })
    except (BadZipFile, InvalidFileException, ParseError, KeyError, ValueError, OSError, TypeError) as exc:
        raise HTTPException(422, "The file could not be read as an Excel workbook.") from exc
    finally:
        if workbook is not None:
            workbook.close()
    if not valid:
        raise HTTPException(422, "No complaint rows with a Voice of Customer (VOC) entry were found.")
    return rows
