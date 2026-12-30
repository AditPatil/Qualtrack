from functools import lru_cache
from io import BytesIO
import os
from pathlib import Path
from textwrap import wrap

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.units import pixels_to_EMU
from PIL import ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Emu, Pt

from app.features.qualtrack.one_pager.layout import PHOTO_LABELS, SECTIONS

TEMPLATE = Path(__file__).with_name("one_pager_template.pptx")
HEADER = "B4C7E7"
GRAY = "F2F2F2"
WHITE = "FFFFFF"
BORDER = "808080"
TEXT = "000000"

# The first slide of the supplied template is the authoritative grid. Row and
# column coordinates refer to the merge origins of its seven-row main table.
BLOCKS = {
    (1, 1): (
        ("model", ""), ("customer_name", "Customer Name"), ("vin", "Chassis No"),
        ("production_batch", "Production batch"), ("plant", "Production plant"),
        ("sale_date", "Date of Sale"), ("mileage", "KM"), ("dealer", "Dealership"),
        ("dealer_city", "Dealership city"), ("escalation_date", "Tracker escalation date"),
        ("complaint_date", "Complaint Dt"), ("plant_report_date", "Plant rep. Dt"),
        ("escalated_to", "Escalated to"),
    ),
    (1, 2): (("voc", "VOC"), ("reason", "Administrative Reason"), ("background", "Background")),
    (1, 3): (("dealer_observations", "Dealer Observations"),),
    (4, 3): (("vehicle_action", "Action Taken on Car"),),
    (6, 3): (
        ("plant_action", "Plant Actions"), ("planned_action", "Planned actions"),
        ("root_cause", "Root cause"), ("ica", "Interim corrective action (ICA)"),
        ("pca", "Permanent corrective action (PCA)"),
    ),
    (1, 4): (
        (None, "Vehicle History Plant"), ("vin_generated", "VIN Generation Date"),
        ("dropping_date", "Dropping Date"), ("rollout_date", "Roll Out Date"), ("iok_date", "IOK Date"),
    ),
    (1, 5): (("abp_bbp", "ABP/BBP"),),
    (2, 5): (("failure_mode", "Failure mode"),),
    (3, 5): (("fy26_complaints", "No of Complaints reported in FY26"),),
    (5, 5): (("faf", "FAF/FAF"),),
    (6, 5): (("vehicle_status", "Veh Status"), ("remarks", "Other remarks")),
}


def clean(value):
    return ILLEGAL_CHARACTERS_RE.sub("", value)


def template_shapes(presentation):
    slide = presentation.slides[0]
    return slide, slide.shapes[0], slide.shapes[1], slide.shapes[2], slide.shapes[3]


def report_title(values):
    issue = " ".join(clean(values["voc"]).split())
    return f"Escalated Complaint: {clean(values['model'])}: {issue}"


@lru_cache(maxsize=64)
def measuring_font(size):
    font_path = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / "calibrib.ttf"
    for name in (str(font_path), "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, round(size * 4))
        except OSError:
            continue
    return None


def text_width(text, size):
    font = measuring_font(size)
    return font.getlength(text) / 4 if font else len(text) * size * .65


def wrapped_lines(text, width, size):
    chars = max(1, int(width / (size * .56)))
    while True:
        lines = [line for paragraph in text.split("\n")
                 for line in (wrap(paragraph, width=chars, replace_whitespace=False) or [""])]
        if chars == 1 or all(text_width(line, size) <= width for line in lines):
            return lines
        chars -= 1


def shortened(line, width, size):
    while line and text_width(line.rstrip() + "\u2026", size) > width:
        line = line[:-1]
    return line.rstrip() + "\u2026"


def field_text(key, label, values):
    value = clean(values.get(key, "")).strip() if key is not None else ""
    if not label:
        return value or "Model Variant:"
    if not value:
        return f"{label}:"
    if key in {"voc", "reason", "background", "dealer_observations", "vehicle_action", "plant_action", "planned_action", "root_cause", "ica", "pca"}:
        return f"{label}:\n{value}"
    return f"{label}: {value}"


def fit_block(fields, values, width, height, largest=10.5, line_factor=1.12):
    """Fit a template cell without resizing its rows or hiding another field."""
    strings = [field_text(key, label, values) for key, label in fields]
    size = largest
    while True:
        capacity = max(1, int(height / (size * line_factor)))
        groups = [wrapped_lines(value, width, size) for value in strings]
        if sum(map(len, groups)) <= capacity:
            break
        if size <= 7:
            # Keep at least one line for every field. Complete text is retained
            # in the report notes or the Excel draft-fields sheet.
            counts = [1] * len(groups)
            remaining = max(0, capacity - len(groups))
            while remaining and any(count < len(group) for count, group in zip(counts, groups)):
                for index, group in enumerate(groups):
                    if remaining and counts[index] < len(group):
                        counts[index] += 1
                        remaining -= 1
            for index, (group, count) in enumerate(zip(groups, counts)):
                if len(group) > count:
                    groups[index] = group[:count - 1] + [shortened(group[count - 1], width, size)]
            break
        size = max(7, size - .5)
    lines = []
    for (_, label), group in zip(fields, groups):
        for index, line in enumerate(group):
            bold = min(len(line), len(label) + 1) if index == 0 and label else 0
            lines.append((line, bold))
    return size, lines


def photo_caption(photo):
    stage = photo.stage.title() if photo.stage in {"before", "after"} else ""
    return " \u00b7 ".join(filter(None, (stage, photo.caption)))


def cells_for_photos(photos, width, height):
    """Evenly spaced evidence slots, fitted to each photo without cropping."""
    columns = min(2, len(photos))
    rows = 2 if len(photos) > 2 else 1
    for index, photo in enumerate(photos):
        cell_width = width / columns
        cell_height = height / rows
        scale = min(cell_width / photo.width, cell_height / photo.height) * .93
        w, h = photo.width * scale, photo.height * scale
        left = (index % columns) * cell_width + (cell_width - w) / 2
        top = (index // columns) * cell_height + (cell_height - h) / 2
        yield photo, left, top, w, h


def cell_dimensions(table, row, column):
    cell = table.cell(row, column)
    width = sum(table.columns[i].width for i in range(column, column + cell.span_width))
    height = sum(table.rows[i].height for i in range(row, row + cell.span_height))
    return (width - cell.margin_left - cell.margin_right) / 12700, (height - cell.margin_top - cell.margin_bottom) / 12700


def fill_powerpoint_cell(table, row, column, fields, values):
    frame = table.cell(row, column).text_frame
    width, height = cell_dimensions(table, row, column)
    size, lines = fit_block(fields, values, width - 2, height - 1)
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    for index, (line, bold) in enumerate(lines):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.alignment = PP_ALIGN.LEFT
        paragraph.space_before = paragraph.space_after = Pt(0)
        paragraph.line_spacing = Pt(size * 1.12)
        for content, emphasis in ((line[:bold], True), (line[bold:], False)):
            if content:
                run = paragraph.add_run()
                run.text = content
                run.font.name = "Calibri"
                run.font.size = Pt(size)
                run.font.bold = emphasis
                run.font.color.rgb = RGBColor.from_string(TEXT)


def powerpoint_report(complaint_id, values, photos):
    presentation = Presentation(TEMPLATE)
    presentation.core_properties.title = f"QualTrack complaint #{complaint_id}"
    slide, main, title, evidence, marker = template_shapes(presentation)
    table = main.table
    identifier = table.cell(1, 0)
    identifier.text = str(complaint_id)
    identifier.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    identifier.text_frame.paragraphs[0].font.size = Pt(8)
    for (row, column), fields in BLOCKS.items():
        fill_powerpoint_cell(table, row, column, fields, values)

    # Keep the original title bar and its style, fitting only the title text.
    text = report_title(values)
    width = (title.width - title.text_frame.margin_left - title.text_frame.margin_right) / 12700
    size = 24
    while size > 14 and text_width(text, size) > width:
        size -= 1
    if text_width(text, size) > width:
        text = shortened(text, width, size)
    run = title.text_frame.paragraphs[0].runs[0]
    run.text = text
    run.font.size = Pt(size)

    for index, category in enumerate(PHOTO_LABELS):
        photo_table = evidence.table
        left = evidence.left + sum(photo_table.columns[i].width for i in range(index))
        top = evidence.top + photo_table.rows[0].height
        width = photo_table.columns[index].width
        height = photo_table.rows[1].height
        items = [photo for photo in photos if photo.category == category]
        if any(photo_caption(photo) for photo in items):
            columns = min(2, len(items))
            rows = 2 if len(items) > 2 else 1
            slot_width, slot_height = width / columns, height / rows
            for position, photo in enumerate(items):
                caption = photo_caption(photo)
                reserved = Pt(11) if caption else 0
                slot_left = left + (position % columns) * slot_width
                slot_top = top + (position // columns) * slot_height
                for item, x, y, w, h in cells_for_photos([photo], slot_width, slot_height - reserved):
                    slide.shapes.add_picture(BytesIO(item.image), Emu(round(slot_left + x)), Emu(round(slot_top + y)),
                                             Emu(round(w)), Emu(round(h)))
                if caption:
                    box = slide.shapes.add_textbox(Emu(round(slot_left)), Emu(round(slot_top + slot_height - reserved)),
                                                   Emu(round(slot_width)), reserved)
                    frame = box.text_frame
                    frame.margin_top = frame.margin_bottom = 0
                    frame.margin_left = frame.margin_right = Pt(3)
                    caption_width = slot_width / 12700 - 6
                    if text_width(caption, 8) > caption_width:
                        caption = shortened(caption, caption_width, 8)
                    paragraph = frame.paragraphs[0]
                    paragraph.text = clean(caption)
                    paragraph.font.name = "Calibri"
                    paragraph.font.size = Pt(8)
                    paragraph.alignment = PP_ALIGN.CENTER
        else:
            for photo, x, y, w, h in cells_for_photos(items, width, height):
                slide.shapes.add_picture(BytesIO(photo.image), Emu(round(left + x)), Emu(round(top + y)),
                                         Emu(round(w)), Emu(round(h)))
    notes = slide.notes_slide.notes_text_frame
    if notes is not None:
        text = "\n\n".join(title + "\n" + "\n".join(f"{label}: {values[key]}" for key, label in fields)
                            for title, fields in SECTIONS)
        if any(photo_caption(photo) for photo in photos):
            text += "\n\nPhoto captions\n" + "\n".join(
                f"{photo.filename}: {photo_caption(photo)}" for photo in photos if photo_caption(photo)
            )
        notes.text = clean(text)
    stream = BytesIO()
    presentation.save(stream)
    return stream.getvalue()


def write_range(sheet, first, last, top, bottom, value, fill, size=10.5, header=False, centered=False, bordered=True):
    cell = sheet.cell(top, first, clean(value))
    cell.data_type = "s"
    cell.fill = PatternFill("solid", fgColor=fill)
    line = Side(style="thin", color=BORDER)
    if bordered:
        cell.border = Border(left=line, right=line, top=line, bottom=line)
    cell.font = Font(name="Calibri", size=size, bold=header, color=TEXT)
    cell.alignment = Alignment(horizontal="center" if header or centered else "left",
                               vertical="center" if header or centered else "top", wrap_text=True)
    if first != last or top != bottom:
        sheet.merge_cells(start_row=top, start_column=first, end_row=bottom, end_column=last)
    return cell


def add_excel_image(sheet, data, column, row, x, y, width, height):
    image = ExcelImage(BytesIO(data))
    # Excel anchors are relative to a single column, so carry the horizontal
    # offset into the following columns when positioning across a merged panel.
    while get_column_letter(column + 1) in sheet.column_dimensions:
        dimension = sheet.column_dimensions[get_column_letter(column)].width
        column_pixels = max(1, round(dimension * 7 + 5) if dimension >= 1 else round(dimension * 12))
        if x < column_pixels:
            break
        x -= column_pixels
        column += 1
    while row + 1 in sheet.row_dimensions:
        row_pixels = max(1, sheet.row_dimensions[row].height * 96 / 72)
        if y < row_pixels:
            break
        y -= row_pixels
        row += 1
    anchor = AnchorMarker(col=column - 1, row=row - 1, colOff=pixels_to_EMU(x), rowOff=pixels_to_EMU(y))
    image.anchor = OneCellAnchor(_from=anchor, ext=XDRPositiveSize2D(pixels_to_EMU(width), pixels_to_EMU(height)))
    sheet.add_image(image)


def excel_report(complaint_id, values, photos):
    presentation = Presentation(TEMPLATE)
    _, main, title, evidence, marker = template_shapes(presentation)
    table = main.table
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "One-pager"
    sheet.sheet_view.showGridLines = False
    sheet.page_setup.orientation = sheet.ORIENTATION_LANDSCAPE
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
    sheet.page_setup.fitToWidth = sheet.page_setup.fitToHeight = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True

    # Split the Excel column grid wherever either of the template tables has
    # an edge. This keeps the upper six columns and the lower two photo panels.
    edges = [0]
    for column in table.columns:
        edges.append(edges[-1] + column.width)
    middle = edges[-1] // 2
    title_end = title.left + title.width - main.left
    caption_start = marker.left - main.left
    caption_end = caption_start + marker.width
    captioned = any(photo_caption(photo) for photo in photos)
    additional_edges = [middle // 2, (middle + edges[-1]) // 2] if captioned else []
    boundaries = sorted(set(edges + [middle, title_end, caption_start, caption_end] + additional_edges))
    for index, (left, right) in enumerate(zip(boundaries, boundaries[1:]), 1):
        pixels = (right - left) / 9525
        sheet.column_dimensions[get_column_letter(index)].width = max(.25, (pixels - 5) / 7)

    def columns(left, right):
        return boundaries.index(left) + 1, boundaries.index(right)

    sheet.row_dimensions[1].height = title.height / 12700
    sheet.row_dimensions[2].height = (main.top - title.top - title.height) / 12700
    for i, row in enumerate(table.rows, 3):
        sheet.row_dimensions[i].height = row.height / 12700
    sheet.row_dimensions[10].height = max(5, (evidence.top - main.top - sum(r.height for r in table.rows)) / 12700)
    sheet.row_dimensions[11].height = evidence.table.rows[0].height / 12700
    body_height = evidence.table.rows[1].height / 12700
    if captioned:
        caption_height = 12
        for row in (12, 14):
            sheet.row_dimensions[row].height = body_height / 2 - caption_height
            sheet.row_dimensions[row + 1].height = caption_height
        body_end = 15
    else:
        sheet.row_dimensions[12].height = body_height
        body_end = 12
    footer_row = body_end + 1
    sheet.row_dimensions[footer_row].height = 43
    sheet.print_area = f"A1:{get_column_letter(len(boundaries) - 1)}{footer_row}"

    first, last = columns(0, title_end)
    heading = report_title(values)
    heading_size = 18
    while heading_size > 12 and text_width(heading, heading_size) > title.width / 12700 - 8:
        heading_size -= 1
    if text_width(heading, heading_size) > title.width / 12700 - 8:
        heading = shortened(heading, title.width / 12700 - 8, heading_size)
    heading_cell = write_range(sheet, first, last, 1, 1, heading, WHITE, heading_size, bordered=False)
    heading_cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    first, last = columns(caption_start, caption_end)
    write_range(sheet, first, last, 1, 1, marker.text, "FFFF00", 14, centered=True, bordered=False)

    master = presentation.slide_masters[0]
    logo = next(shape for shape in master.shapes if shape.name == "Picture 11")
    footer = next(shape for shape in master.shapes if shape.name == "Picture 12")
    first, _ = columns(caption_end, edges[-1])
    logo_area = (edges[-1] - caption_end) / 9525
    logo_height = min(logo.height / 9525, (sheet.row_dimensions[1].height + sheet.row_dimensions[2].height) * 96 / 72)
    logo_width = min(logo_area, logo_height * logo.width / logo.height)
    add_excel_image(sheet, logo.image.blob, first, 1, logo_area - logo_width, 0,
                    logo_width, logo_width * logo.height / logo.width)
    add_excel_image(sheet, footer.image.blob, 1, footer_row, (footer.left - main.left) / 9525, 0,
                    footer.width / 9525, footer.height / 9525)
    first, last = columns(middle, edges[-1])
    copyright_group = next(shape for shape in master.shapes if shape.name == "Group 26")
    copyright_text = next(shape.text for shape in copyright_group.shapes if shape.has_text_frame and shape.text)
    write_range(sheet, first, last, footer_row, footer_row, copyright_text, WHITE, 10, centered=True, bordered=False)

    for column in range(len(table.columns)):
        first, last = columns(edges[column], edges[column + 1])
        write_range(sheet, first, last, 3, 3, table.cell(0, column).text.strip(), HEADER, 11, True)
    first, last = columns(edges[0], edges[1])
    write_range(sheet, first, last, 4, 9, str(complaint_id), GRAY, 8, centered=True)
    for (row, column), fields in BLOCKS.items():
        first, last = columns(edges[column], edges[column + 1])
        cell = table.cell(row, column)
        width, height = cell_dimensions(table, row, column)
        size, lines = fit_block(fields, values, width - 3, height - 3, line_factor=1.37)
        write_range(sheet, first, last, row + 3, row + 2 + cell.span_height,
                    "\n".join(line for line, _ in lines), WHITE, size)

    for index, category in enumerate(PHOTO_LABELS):
        left, right = (0, middle) if index == 0 else (middle, edges[-1])
        first, last = columns(left, right)
        write_range(sheet, first, last, 11, 11, evidence.table.cell(0, index).text.strip(), GRAY, 10, True)
        items = [photo for photo in photos if photo.category == category]
        if any(photo_caption(photo) for photo in items):
            count = min(2, len(items))
            rows = 2 if len(items) > 2 else 1
            slot_edges = [left, (left + right) // 2, right] if count == 2 else [left, right]
            for position, photo in enumerate(items):
                slot_column, slot_row = position % count, position // count
                slot_first, slot_last = columns(slot_edges[slot_column], slot_edges[slot_column + 1])
                row_first = 12 + slot_row * 2
                row_last = row_first + 1 if rows == 2 else body_end
                caption = photo_caption(photo)
                image_end = row_last - 1 if caption else row_last
                write_range(sheet, slot_first, slot_last, row_first, image_end, "", WHITE)
                width = (slot_edges[slot_column + 1] - slot_edges[slot_column]) / 9525
                height = sum(sheet.row_dimensions[row].height for row in range(row_first, image_end + 1)) * 96 / 72
                for item, x, y, w, h in cells_for_photos([photo], width, height):
                    add_excel_image(sheet, item.image, slot_first, row_first, x, y, w, h)
                if caption:
                    caption_width = width * 72 / 96 - 6
                    if text_width(caption, 8) > caption_width:
                        caption = shortened(caption, caption_width, 8)
                    write_range(sheet, slot_first, slot_last, row_last, row_last, caption, WHITE, 8, centered=True)
        else:
            write_range(sheet, first, last, 12, body_end, "", WHITE)
            width = (right - left) / 9525
            height = evidence.table.rows[1].height / 9525
            for photo, x, y, w, h in cells_for_photos(items, width, height):
                add_excel_image(sheet, photo.image, first, 12, x, y, w, h)

    fields_sheet = workbook.create_sheet("Draft fields")
    fields_sheet.freeze_panes = "C2"
    fields_sheet.append(["Section", "Field", "Value"])
    for column, width in zip("ABC", (28, 34, 104)):
        fields_sheet.column_dimensions[column].width = width
    for cell in fields_sheet[1]:
        cell.font = Font(bold=True, color=TEXT)
        cell.fill = PatternFill("solid", fgColor=HEADER)
    for title, fields in SECTIONS:
        for key, label in fields:
            fields_sheet.append([title, label, clean(values[key])])
            value = fields_sheet.cell(fields_sheet.max_row, 3)
            value.data_type = "s"
            value.alignment = Alignment(wrap_text=True, vertical="top")
            lines = sum(max(1, len(wrap(line, 95))) for line in values[key].split("\n"))
            fields_sheet.row_dimensions[fields_sheet.max_row].height = min(407, max(18, lines * 15))
    if any(photo_caption(photo) for photo in photos):
        captions = workbook.create_sheet("Photo details")
        captions.append(["Section", "Filename", "Stage", "Caption"])
        for photo in photos:
            captions.append([PHOTO_LABELS[photo.category], clean(photo.filename), photo.stage.title(), clean(photo.caption)])
            for cell in captions[captions.max_row]:
                cell.data_type = "s"
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        for column, width in zip("ABCD", (24, 36, 14, 95)):
            captions.column_dimensions[column].width = width
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()
