"""Local parsers for Ask QualTrack attachments."""

import csv
import logging
import math
import os
import re
from dataclasses import dataclass, field
from io import BytesIO, StringIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

from PIL import Image

log = logging.getLogger(__name__)
MAX_BYTES = 20 * 1024 * 1024
MAX_CELLS = 50_000
MAX_PAGES = 150
OFFICE_PARTS = {
    ".xlsx": "xl/workbook.xml",
    ".docx": "word/document.xml",
    ".pptx": "ppt/presentation.xml",
}
EXTENSIONS = {*OFFICE_PARTS, ".csv", ".pdf"}


@dataclass
class Extraction:
    elements: list = field(default_factory=list)
    tables: list = field(default_factory=list)
    assets: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    warnings: set = field(default_factory=set)
    asset_bytes: int = 0
    cells: int = 0

    def element(self, kind, source, text, **metadata):
        if text or metadata:
            self.elements.append((kind, source, text, metadata))

    def table(self, source, rows, *, marked_header=False, spreadsheet=False):
        """Keep the raw table regardless of whether its rows qualify for SQL."""
        self.cells += sum(len(values) for _, values in rows)
        if self.cells > MAX_CELLS:
            raise ValueError("This document exceeds the 50,000-cell limit.")
        self.element("TableRows", source, "", rows=rows)
        if spreadsheet:
            normalized = spreadsheet_table(rows, marked_header)
            if normalized is not None:
                header_row, header, body = normalized
                self.tables.append((source, header_row, header, body))
            else:
                self.warnings.add("Some tables are available as extracted text only.")
            return
        if len(rows) < 2 or not ((1 if marked_header else 2) <= len(rows[0][1]) <= 80):
            self.warnings.add("Some tables are available as extracted text only.")
            return
        header = rows[0][1]
        body = rows[1:]
        reliable = (
            all(isinstance(name, str) and 0 < len(name.strip()) <= 100
                and any(char.isalpha() for char in name) for name in header)
            and len({str(name).strip().casefold() for name in header}) == len(header)
            and all(len(values) == len(header) for _, values in body)
            and (marked_header or any(
                numeric(value) is not None for _, values in body for value in values
            ))
        )
        if not reliable:
            self.warnings.add("Some tables are available as extracted text only.")
            return
        self.tables.append((source, rows[0][0], [name.strip() for name in header], body))

    def image(self, source, data, *, scan=False):
        try:
            with Image.open(BytesIO(data)) as image:
                if image.width * image.height > 24_000_000:
                    raise ValueError("Image is too large.")
                image.thumbnail((2000, 2000))
                output = BytesIO()
                image.convert("RGB").save(output, format="JPEG", quality=90)
            preview = output.getvalue()
        except (OSError, ValueError, Image.DecompressionBombError):
            self.warnings.add("Some images could not be prepared for OCR or vision.")
            preview = b""
        if len(self.assets) >= 150 or self.asset_bytes + len(data) + len(preview) > 64 * 1024 * 1024:
            self.warnings.add("Some images exceeded the attachment image limits.")
            return
        self.asset_bytes += len(data) + len(preview)
        self.assets.append((source, data, preview))
        if scan and preview:
            try:
                from app.shared.vision.ocr import format_ocr_lines, read_image_text

                text = format_ocr_lines(read_image_text(BytesIO(preview)))
                self.element("OCR", source, text)
                if not text:
                    self.warnings.add("Local OCR found no readable text on some scanned pages.")
            except Exception:
                log.exception("Attachment OCR failed")
                self.warnings.add("Local OCR was unavailable for some scanned pages.")


def numeric(value):
    if isinstance(value, bool):
        return None
    number = value
    if isinstance(value, str):
        value = value.strip()
        # Keep identifiers such as 00037 as text.
        if len(value) > 60 or not re.fullmatch(r"[+-]?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", value):
            return None
        number = float(value) if "." in value else int(value)
    if isinstance(number, int):
        return number if -(2**63) <= number < 2**63 else None
    return number if isinstance(number, float) and math.isfinite(number) else None


def has_value(value):
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def header_labels(row, *, minimum=2, allow_duplicates=False):
    labels = [value.strip() if isinstance(value, str) else value for value in row]
    named = [value for value in labels if has_value(value)]
    if len(named) < minimum or not all(
        isinstance(value, str) and len(value) <= 100 and any(char.isalpha() for char in value)
        for value in named
    ):
        return None
    if not allow_duplicates and len({value.casefold() for value in named}) != len(named):
        return None
    return labels


def spreadsheet_table(rows, marked_header):
    if len(rows) < 2:
        return None
    if marked_header:
        candidates = rows[:1]
    else:
        # A title or note can precede a header, but don't reinterpret a data row
        # as a header when the block starts with several populated cells.
        first = sum(has_value(value) for value in rows[0][1])
        candidates = rows[:min(8, len(rows) - 1)] if first < 2 else rows[:1]
    for index, (number, values) in enumerate(candidates):
        header = header_labels(values, minimum=1 if marked_header else 2, allow_duplicates=marked_header)
        if header is None:
            continue
        body = [(row, [value if has_value(value) else None for value in data])
                for row, data in rows[index + 1:] if any(map(has_value, data))]
        if not body:
            return None
        width = max(len(header), *(len(data) for _, data in body))
        if width > 512:
            return None
        used = set()
        labels = []
        for offset in range(width):
            label = header[offset] if offset < len(header) and header[offset] else f"Column {offset + 1}"
            base = label
            number_suffix = 2
            while label.casefold() in used:
                label = f"{base} ({number_suffix})"
                number_suffix += 1
            labels.append(label)
            used.add(label.casefold())
        return number, labels, [(row, data + [None] * (width - len(data))) for row, data in body]
    return None


def validate_office(data, extension):
    try:
        with ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            if (OFFICE_PARTS[extension] not in archive.namelist() or len(members) > 4000
                or sum(part.file_size for part in members) > 96 * 1024 * 1024
                or len({part.filename for part in members}) != len(members)):
                raise ValueError("This Office file is invalid or exceeds the expanded size limit.")
            cells = 0
            for part in members:
                path = PurePosixPath(part.filename)
                if part.flag_bits & 1 or path.is_absolute() or ".." in path.parts or "\\" in part.filename:
                    raise ValueError("The Office file contains an invalid or encrypted entry.")
                if path.suffix in {".xml", ".rels"}:
                    content = archive.read(part).replace(b"\0", b"")
                    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", content, re.I):
                        raise ValueError("The Office file contains an unsupported XML declaration.")
                    if extension == ".xlsx" and path.parent == PurePosixPath("xl/worksheets"):
                        cells += sum(1 for _ in re.finditer(rb"<(?:[\w.-]+:)?c\b", content))
                        if cells > MAX_CELLS:
                            raise ValueError("This workbook exceeds the 50,000-cell limit.")
    except BadZipFile as exc:
        raise ValueError("The file does not match its Office extension.") from exc


def workbook(data, result):
    from openpyxl import load_workbook
    from openpyxl.utils.cell import range_boundaries

    book = load_workbook(BytesIO(data), data_only=True, keep_links=False)
    formulas = load_workbook(BytesIO(data), read_only=True, keep_links=False)
    try:
        result.metadata["properties"] = {key: getattr(book.properties, key) for key in (
            "title", "subject", "creator", "description", "created", "modified",
        )}
        result.metadata["sheets"] = book.sheetnames
        total_cells = 0
        for sheet in book.worksheets:
            total_cells += sheet.max_row * sheet.max_column
            if total_cells > MAX_CELLS:
                raise ValueError("This workbook exceeds the 50,000-cell limit.")
            used = set()
            source = f"Sheet {sheet.title}"
            for table in sheet.tables.values():
                left, top, right, bottom = range_boundaries(table.ref)
                rows = [(number, list(values)) for number, values in enumerate(
                    sheet.iter_rows(min_row=top, max_row=bottom, min_col=left, max_col=right, values_only=True), top)]
                result.table(f"{source}, {table.ref}", rows[:len(rows) - int(table.totalsRowCount or 0)],
                             marked_header=bool(table.headerRowCount), spreadsheet=True)
                if table.totalsRowCount:
                    result.element("TableTotals", f"{source}, row {bottom}", str(rows[-1][1]))
                used.update((row, column) for row in range(top, bottom + 1) for column in range(left, right + 1))
            def styled_header(number, values):
                named = [column for column, value in enumerate(values, 1) if has_value(value)]
                return bool(named) and all(sheet.cell(number, column).font.bold for column in named)

            block = []
            gap = False
            for number, values in enumerate(sheet.values, 1):
                values = [None if (number, column) in used else value for column, value in enumerate(values, 1)]
                while values and values[-1] is None:
                    values.pop()
                if not values:
                    gap = bool(block)
                    continue
                if block and gap and (styled_header(number, values) or values == block[0][1]):
                    result.table(source, block, marked_header=styled_header(*block[0]), spreadsheet=True)
                    block = []
                block.append((number, values))
                gap = False
            if block:
                result.table(source, block, marked_header=styled_header(*block[0]), spreadsheet=True)
            for row in formulas[sheet.title].iter_rows():
                for cell in row:
                    if cell.data_type == "f":
                        result.element("Formula", f"{source}, cell {cell.coordinate}", str(cell.value))
            for image in sheet._images:
                anchor = getattr(image.anchor, "_from", None)
                location = f"{source}, row {anchor.row + 1}" if anchor is not None else source
                try:
                    result.image(location, image._data())
                except (OSError, ValueError):
                    result.warnings.add("Some workbook images could not be extracted.")
    finally:
        book.close()
        formulas.close()


def add_partition(result, elements, location):
    from bs4 import BeautifulSoup

    for number, element in enumerate(elements, 1):
        metadata = element.metadata.to_dict()
        source = location(metadata.get("page_number"), number)
        kind = element.category
        result.element(kind, source, element.text, **metadata)
        html = metadata.get("text_as_html")
        if kind == "Table" and html:
            table = BeautifulSoup(html, "html.parser")
            rows = [(index, [cell.get_text(" ", strip=True) or None for cell in row.find_all(["th", "td"], recursive=False)])
                    for index, row in enumerate(table.find_all("tr"), 1)]
            if not table.find(["th", "td"], attrs={"rowspan": True}) and not table.find(
                ["th", "td"], attrs={"colspan": True}
            ):
                result.table(source, rows, marked_header=table.find("th") is not None)


def word_or_slides(data, extension, result):
    if extension == ".docx":
        from docx import Document
        from docx.oxml.ns import qn
        from docx.parts.image import ImagePart
        from unstructured.partition.docx import partition_docx

        document = Document(BytesIO(data))
        result.metadata.update({key: getattr(document.core_properties, key)
                                for key in ("title", "author", "subject", "created", "modified")})
        add_partition(result, partition_docx(file=BytesIO(data), infer_table_structure=True),
                      lambda page, n: f"Page {page}, element {n}" if page else f"Document element {n}")
        locations = {}
        for number, paragraph in enumerate(document.element.body.xpath(".//w:p"), 1):
            for blip in paragraph.xpath(".//a:blip"):
                relation = document.part.rels.get(blip.get(qn("r:embed")))
                if relation and not relation.is_external:
                    locations.setdefault(relation.target_part.partname, number)
        for part in document.part.package.parts:
            if isinstance(part, ImagePart):
                number = locations.get(part.partname)
                location = f"Word paragraph {number}" if number else f"Word image {part.partname.rsplit('/', 1)[-1]}"
                result.image(location, part.blob)
    else:
        from pptx import Presentation
        from unstructured.partition.pptx import partition_pptx

        presentation = Presentation(BytesIO(data))
        if len(presentation.slides) > MAX_PAGES:
            raise ValueError("Choose a presentation with at most 150 slides.")
        result.metadata.update({key: getattr(presentation.core_properties, key)
                                for key in ("title", "author", "subject", "created", "modified")})
        add_partition(result, partition_pptx(file=BytesIO(data), infer_table_structure=True),
                      lambda page, n: f"Slide {page}, element {n}" if page else f"Presentation element {n}")

        def images(shapes, source):
            for shape in shapes:
                if hasattr(shape, "image"):
                    result.image(source, shape.image.blob)
                if hasattr(shape, "shapes"):
                    images(shape.shapes, source)

        for number, slide in enumerate(presentation.slides, 1):
            images(slide.shapes, f"Slide {number}")


def csv_document(data, result):
    from unstructured.partition.csv import partition_csv

    text = data.decode("utf-8-sig")
    if not text.strip() or any(ord(char) < 32 and char not in "\t\r\n" for char in text):
        raise ValueError("Choose a nonempty UTF-8 CSV file.")
    stream = StringIO(text, newline="")
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t")
    except csv.Error:
        dialect = "excel"
    reader = csv.reader(stream, dialect, strict=True)
    rows = []
    cells = 0
    while True:
        number = reader.line_num + 1
        values = next(reader, None)
        if values is None:
            break
        if values:
            cells += len(values)
            if cells > MAX_CELLS:
                raise ValueError("This CSV exceeds the 50,000-cell limit.")
            rows.append((number, [value if value != "" else None for value in values]))
    result.table("CSV", rows, marked_header=True, spreadsheet=True)
    # Unstructured adds the table element and HTML. Exact row labels and original
    # cell strings come from the CSV reader, including leading zeros and line breaks.
    try:
        elements = partition_csv(file=BytesIO(text.encode("utf-8")), include_header=True, infer_table_structure=True)
        for element in elements:
            result.element(element.category, "CSV", element.text, **element.metadata.to_dict())
    except (ValueError, UnicodeError):
        result.warnings.add("The CSV parser preserved the original rows after table normalization failed.")


def pdf_document(data, result):
    import pymupdf
    from unstructured.partition.text import partition_text

    if not data.startswith(b"%PDF-"):
        raise ValueError("The file does not match its PDF extension.")
    with pymupdf.open(stream=data, filetype="pdf") as document:
        if document.needs_pass or not 0 < len(document) <= MAX_PAGES:
            raise ValueError("Choose an unencrypted PDF with at most 150 pages.")
        result.metadata.update(document.metadata)
        result.metadata["pages"] = len(document)
        for page in document:
            source = f"Page {page.number + 1}"
            # Partition the PDF's native text page by page with Unstructured.
            # PyMuPDF retains physical page locations, image bytes and table geometry.
            text = page.get_text(sort=True).strip()
            if text:
                add_partition(result, partition_text(text=text),
                              lambda _, n: f"{source}, element {n}")
                try:
                    tables = [table.extract() for table in page.find_tables().tables]
                except Exception:
                    log.exception("Attachment PDF table detection failed")
                    result.warnings.add("Some PDF tables are available as extracted text only.")
                    tables = []
                for number, rows in enumerate(tables, 1):
                    if rows and rows[0]:
                        result.table(f"{source}, table {number}", list(enumerate(rows, 1)))
            for number, xref in enumerate(dict.fromkeys(image[0] for image in page.get_images()), 1):
                try:
                    image = document.extract_image(xref)
                    if image:
                        result.image(f"{source}, image {number}", image["image"])
                except (RuntimeError, ValueError):
                    result.warnings.add("Some PDF images could not be extracted.")
            if len(text) < 20:
                scale = min(2, 1800 / max(page.rect.width, page.rect.height, 1))
                pixels = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                result.image(source, pixels.tobytes("png"), scan=True)


def extract(data, extension):
    if not data or extension not in EXTENSIONS:
        raise ValueError("Choose a nonempty XLSX, DOCX, PPTX, PDF or CSV file.")
    if len(data) > MAX_BYTES:
        raise ValueError("Choose a file up to 20 MB.")
    if extension in OFFICE_PARTS:
        validate_office(data, extension)
    # Keep parsing and its metadata on this machine.
    os.environ["SCARF_NO_ANALYTICS"] = "1"
    os.environ["UNSTRUCTURED_DISABLE_NOTICE"] = "1"
    result = Extraction()
    if extension == ".xlsx":
        workbook(data, result)
    elif extension == ".csv":
        csv_document(data, result)
    elif extension == ".pdf":
        pdf_document(data, result)
    else:
        word_or_slides(data, extension, result)
    if not (result.elements or result.assets):
        raise ValueError("No content could be extracted from this document.")
    return result

