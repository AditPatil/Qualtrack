from io import BytesIO
from textwrap import wrap

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.units import pixels_to_EMU
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Inches, Pt

from app.features.qualtrack.one_pager.layout import PHOTO_LABELS, SECTIONS

HEADER = "AFC1E3"
BLUE = "D6DFF0"
WHITE = "F8FAFE"
BORDER = "68768A"
TEXT = "10243C"


def clean(value):
    return ILLEGAL_CHARACTERS_RE.sub("", value)


def field_lines(fields, values, width, line_limit, continuation):
    lines = []
    for key, label in fields:
        value = clean(values[key]).strip()
        text = f"{label}: {value}" if value else f"{label}:"
        for part in text.split("\n"):
            lines.extend(wrap(part, width=width, replace_whitespace=False) or [""])
    if len(lines) > line_limit:
        return lines[:line_limit - 1] + [continuation]
    return lines


def cells_for_photos(photos, width, height):
    """Evenly spaced evidence slots, fitted to each photo without cropping."""
    columns = min(2, len(photos))
    rows = 2 if len(photos) > 2 else 1
    for index, photo in enumerate(photos):
        cell_width = width / columns
        cell_height = height / rows
        scale = min(cell_width / photo.width, cell_height / photo.height) * 0.93
        w, h = photo.width * scale, photo.height * scale
        left = (index % columns) * cell_width + (cell_width - w) / 2
        top = (index // columns) * cell_height + (cell_height - h) / 2
        yield photo, left, top, w, h


def photo_caption(photo):
    stage = photo.stage.title() if photo.stage in {"before", "after"} else ""
    return " · ".join(filter(None, (stage, photo.caption)))


def write_cell_range(sheet, first, last, row, value, fill, header=False):
    if first < last:
        sheet.merge_cells(start_row=row, start_column=first, end_row=row, end_column=last)
    cell = sheet.cell(row, first, clean(value))
    cell.data_type = "s"
    cell.fill = PatternFill("solid", fgColor=fill)
    line = Side(style="thin", color=BORDER)
    cell.border = Border(left=line, right=line, top=line, bottom=line)
    cell.font = Font(name="Calibri", size=11 if header else 10, bold=header, color=TEXT)
    cell.alignment = Alignment(horizontal="center" if header else "left",
                               vertical="center" if header else "top", wrap_text=True, indent=0 if header else 1)
    return cell


def photo_panel(sheet, first_col, last_col, first_row, last_row):
    if first_col != last_col or first_row != last_row:
        sheet.merge_cells(start_row=first_row, start_column=first_col, end_row=last_row, end_column=last_col)
    panel = sheet.cell(first_row, first_col)
    panel.fill = PatternFill("solid", fgColor=BLUE)
    edge = Side(style="thin", color=BORDER)
    panel.border = Border(left=edge, right=edge, top=edge, bottom=edge)
    return panel


def excel_report(complaint_id, values, photos):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "One-pager"
    sheet.sheet_view.showGridLines = False
    sheet.page_setup.orientation = sheet.ORIENTATION_LANDSCAPE
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_area = "A1:AH16"
    for column in range(1, 35):
        sheet.column_dimensions[get_column_letter(column)].width = 5.4
    sheet.row_dimensions[1].height = 25
    sheet.row_dimensions[2].height = 367
    sheet.row_dimensions[3].height = 22
    for row in range(4, 17):
        sheet.row_dimensions[row].height = 14

    write_cell_range(sheet, 1, 1, 1, "#", HEADER, True)
    write_cell_range(sheet, 1, 1, 2, str(complaint_id), BLUE)
    widths = (7, 6, 8, 6, 6)
    first = 2
    for index, ((title, fields), width) in enumerate(zip(SECTIONS, widths)):
        last = first + width - 1
        lines = field_lines(fields, values, width * 5 - 2, 30, "Full text on Draft fields sheet.")
        write_cell_range(sheet, first, last, 1, title, HEADER, True)
        write_cell_range(sheet, first, last, 2, "\n".join(lines), BLUE if index % 2 == 0 else WHITE)
        first = last + 1

    for index, (category, label) in enumerate(PHOTO_LABELS.items()):
        first = 1 + index * 17
        last = first + 16
        write_cell_range(sheet, first, last, 3, label, HEADER, True)
        items = [photo for photo in photos if photo.category == category]
        if any(photo_caption(photo) for photo in items):
            columns = min(2, len(items))
            rows = 2 if len(items) > 2 else 1
            for position, photo in enumerate(items):
                col, row = position % columns, position // columns
                slot_first, slot_last = first + 17 * col // columns, first + 17 * (col + 1) // columns - 1
                row_first, row_last = 4 + 13 * row // rows, 4 + 13 * (row + 1) // rows - 1
                caption = photo_caption(photo)
                caption_rows = 2 if caption else 0
                photo_panel(sheet, slot_first, slot_last, row_first, row_last - caption_rows)
                if caption:
                    cell = photo_panel(sheet, slot_first, slot_last, row_last - 1, row_last)
                    limit = (slot_last - slot_first + 1) * 10
                    cell.value = clean(caption[:limit] + ("…" if len(caption) > limit else ""))
                    cell.data_type = "s"
                    cell.font = Font(name="Calibri", size=9, color=TEXT)
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                width = (slot_last - slot_first + 1) * 42
                height = (row_last - row_first + 1 - caption_rows) * 18
                for item, x, y, w, h in cells_for_photos([photo], width, height):
                    image = ExcelImage(BytesIO(item.image))
                    marker = AnchorMarker(col=slot_first - 1, row=row_first - 1, colOff=pixels_to_EMU(x), rowOff=pixels_to_EMU(y))
                    image.anchor = OneCellAnchor(_from=marker, ext=XDRPositiveSize2D(pixels_to_EMU(w), pixels_to_EMU(h)))
                    sheet.add_image(image)
        else:
            photo_panel(sheet, first, last, 4, 16)
            for photo, left, top, w, h in cells_for_photos(items, 17 * 42, 13 * 18):
                image = ExcelImage(BytesIO(photo.image))
                marker = AnchorMarker(col=first - 1, row=3, colOff=pixels_to_EMU(left), rowOff=pixels_to_EMU(top))
                image.anchor = OneCellAnchor(_from=marker, ext=XDRPositiveSize2D(pixels_to_EMU(w), pixels_to_EMU(h)))
                sheet.add_image(image)

    fields_sheet = workbook.create_sheet("Draft fields")
    fields_sheet.freeze_panes = "C2"
    fields_sheet.append(["Section", "Field", "Value"])
    for column, width in zip("ABC", (28, 34, 104)):
        fields_sheet.column_dimensions[column].width = width
    for row in fields_sheet.iter_rows(max_row=1):
        for cell in row:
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


def slide_box(slide, left, top, width, height, fill, text="", heading=False):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(fill)
    shape.line.color.rgb = RGBColor.from_string(BORDER)
    frame = shape.text_frame
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE if heading else MSO_ANCHOR.TOP
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Inches(0.10)
    frame.margin_top = Inches(0.09)
    for index, line in enumerate(text.split("\n")):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = clean(line)
        paragraph.level = 0
        paragraph.alignment = PP_ALIGN.CENTER if heading else PP_ALIGN.LEFT
        paragraph.space_after = Pt(0)
        paragraph.space_before = Pt(0)
        paragraph.line_spacing = Pt(11.5 if not heading else 15)
        paragraph.font.name = "Calibri"
        paragraph.font.size = Pt(10 if not heading else 13)
        paragraph.font.bold = heading
        paragraph.font.color.rgb = RGBColor.from_string(TEXT)
    return shape


def powerpoint_report(complaint_id, values, photos):
    presentation = Presentation()
    presentation.slide_width = Inches(16)
    presentation.slide_height = Inches(9)
    presentation.core_properties.title = f"QualTrack complaint #{complaint_id}"
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    left = 0.25
    slide_box(slide, left, 0.25, 0.55, 0.4, HEADER, "#", True)
    slide_box(slide, left, 0.65, 0.55, 5.35, BLUE, str(complaint_id))
    left += 0.55
    for index, ((title, fields), width) in enumerate(zip(SECTIONS, (3.25, 2.65, 3.55, 2.75, 2.75))):
        lines = field_lines(fields, values, int((width - .20) * 12), 31, "Full text in speaker notes.")
        slide_box(slide, left, 0.25, width, 0.4, HEADER, title, True)
        slide_box(slide, left, 0.65, width, 5.35, BLUE if index % 2 == 0 else WHITE, "\n".join(lines))
        left += width
    for index, (category, label) in enumerate(PHOTO_LABELS.items()):
        left = 0.25 + index * 7.75
        slide_box(slide, left, 6.08, 7.75, 0.32, HEADER, label, True)
        slide_box(slide, left, 6.40, 7.75, 2.32, BLUE)
        items = [photo for photo in photos if photo.category == category]
        captioned = any(photo_caption(photo) for photo in items)
        if captioned:
            columns = min(2, len(items))
            rows = 2 if len(items) > 2 else 1
            slot_width, slot_height = 7.75 / columns, 2.32 / rows
            for position, photo in enumerate(items):
                caption = photo_caption(photo)
                caption_height = .24 if caption else 0
                scale = min(slot_width / photo.width, (slot_height - caption_height) / photo.height) * .93
                w, h = photo.width * scale, photo.height * scale
                x, y = left + (position % columns) * slot_width, 6.40 + (position // columns) * slot_height
                slide.shapes.add_picture(BytesIO(photo.image), Inches(x + (slot_width - w) / 2),
                                         Inches(y + (slot_height - caption_height - h) / 2), Inches(w), Inches(h))
                if caption:
                    box = slide.shapes.add_textbox(Inches(x + .08), Inches(y + slot_height - caption_height), Inches(slot_width - .16), Inches(caption_height))
                    frame = box.text_frame
                    frame.margin_top = frame.margin_bottom = 0
                    frame.paragraphs[0].text = clean(caption[:95] + ("…" if len(caption) > 95 else ""))
                    frame.paragraphs[0].font.size = Pt(8)
                    frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        else:
            for photo, x, y, w, h in cells_for_photos(items, 7.75, 2.32):
                slide.shapes.add_picture(BytesIO(photo.image), Inches(left + x), Inches(6.40 + y), Inches(w), Inches(h))
    notes = slide.notes_slide.notes_text_frame
    if notes is not None:
        text = "\n\n".join(title + "\n" + "\n".join(f"{label}: {values[key]}" for key, label in fields) for title, fields in SECTIONS)
        if any(photo_caption(photo) for photo in photos):
            text += "\n\nPhoto captions\n" + "\n".join(f"{photo.filename}: {photo_caption(photo)}" for photo in photos if photo_caption(photo))
        notes.text = clean(text)
    stream = BytesIO()
    presentation.save(stream)
    return stream.getvalue()
