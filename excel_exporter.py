from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from config_manager import resolve_output_dir

HEADERS = [
    "STT",
    "Tòa nhà",
    "Loại",
    "Ngày",
    "Công việc",
    "Phòng/khách",
    "Hạng mục",
    "Ghi chú",
    "Nguồn tiền",
    "Số tiền (VND)",
]

COL_WIDTHS = {
    "A": 6,
    "B": 22,
    "C": 10,
    "D": 13,
    "E": 22,
    "F": 15,
    "G": 14,
    "H": 22,
    "I": 12,
    "J": 16,
}

BLOCK_PALETTES = [
    {"row": "EDF2F8", "sum": "D9E1F2", "sum_text": "1F4E78"},
    {"row": "EBF1DE", "sum": "D8E4BC", "sum_text": "375623"},
    {"row": "FFF2CC", "sum": "FFE699", "sum_text": "7F6000"},
    {"row": "F2EBF8", "sum": "E4DFEC", "sum_text": "403151"},
]

THIN_SIDE = Side(border_style="thin", color="BFBFBF")
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)
HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
TITLE_FONT = Font(name="Calibri", size=14, bold=True, color="1F4E78")
BODY_FONT = Font(name="Calibri", size=11, color="000000")
NUMBER_FORMAT = "#,##0"


def _prepare_sheet(wb: Workbook, title: str):
    if title in wb.sheetnames:
        idx = wb.sheetnames.index(title)
        del wb[title]
        return wb.create_sheet(title=title, index=idx)
    return wb.create_sheet(title=title)


def _group_records_by_building(
    records: list[dict[str, Any]], configured_buildings: list[dict[str, Any]]
) -> list[tuple[str, list[dict[str, Any]]]]:
    ordered_names = [b["name"] for b in configured_buildings]
    grouped: dict[str, list[dict[str, Any]]] = {name: [] for name in ordered_names}

    for rec in records:
        if not rec.get("selected", True):
            continue
        bname = (rec.get("toa_nha") or "").strip()
        if not bname:
            continue
        if bname not in grouped:
            grouped[bname] = []
            ordered_names.append(bname)
        grouped[bname].append(rec)

    return [(name, grouped[name]) for name in ordered_names]


def _style_row(ws, row_idx: int, fill: PatternFill, font: Font) -> None:
    for col_idx in range(1, 11):
        cell = ws.cell(row=row_idx, column=col_idx)
        cell.fill = fill
        cell.font = font
        cell.border = CELL_BORDER


def _attach_payment_images(
    ws, payment_images: list[Path] | None, payment_amounts: list[int] | None
) -> None:
    """Place payment receipt images to the right of the table (col K+) and summary at row 18."""
    valid_imgs = [Path(p) for p in (payment_images or []) if Path(p).exists()]
    if not valid_imgs:
        return

    from PIL import Image as PILImage

    target_height = 380
    for idx, img_path in enumerate(valid_imgs):
        col_idx = 11 + idx * 3  # K=11, N=14, Q=17...
        col_letter = get_column_letter(col_idx)
        xl_img = XLImage(str(img_path))
        with PILImage.open(img_path) as im:
            w, h = im.size
        if h > 0:
            xl_img.height = target_height
            xl_img.width = max(120, int(w * (target_height / h)))
        ws.add_image(xl_img, f"{col_letter}2")

    ws.merge_cells("L18:O18")
    lbl = ws["L18"]
    lbl.value = "Tổng tiền đã chuyển khoản:"
    lbl.font = Font(name="Calibri", size=11, bold=True, color="1F4E78")
    lbl.alignment = Alignment(horizontal="right", vertical="center")

    valid_amts = [int(a) for a in (payment_amounts or []) if int(a) > 0]
    if valid_amts:
        val_cell = ws["P18"]
        val_cell.value = "=" + "+".join(str(a) for a in valid_amts)
        val_cell.font = Font(name="Calibri", size=11, bold=True, color="FF0000")
        val_cell.number_format = NUMBER_FORMAT
        val_cell.alignment = Alignment(horizontal="right", vertical="center")


def export_water_report(
    records: list[dict[str, Any]],
    raw_messages: list[dict[str, Any]],
    config: dict[str, Any],
    month: int,
    year: int,
    output_path: Path | None = None,
    payment_images: list[Path] | None = None,
    payment_amounts: list[int] | None = None,
) -> Path:
    """Export monthly water delivery report and message audit sheet into Excel workbook."""
    if output_path is None:
        out_dir = resolve_output_dir(config)
        out_dir.mkdir(parents=True, exist_ok=True)
        filename = config.get("output_filename") or "Bao_Cao_Nuoc_Tung_Lavie.xlsx"
        output_path = out_dir / filename
    else:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

    if output_path.exists():
        wb = load_workbook(output_path)
    else:
        wb = Workbook()
        if "Sheet" in wb.sheetnames and len(wb.sheetnames) == 1:
            del wb["Sheet"]

    report_sheet_name = f"Báo cáo-T{month:02d}-{year}"
    audit_sheet_name = f"DoiSoat-T{month:02d}-{year}"

    ws = _prepare_sheet(wb, report_sheet_name)
    ws.views.sheetView[0].showGridLines = True

    # Row 1: Top report title
    ws.merge_cells("A1:J1")
    ws["A1"] = f"Báo cáo nhập nước Tháng {month} - {year}"
    ws["A1"].font = TITLE_FONT
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    # Row 2: Table header
    for col_idx, text in enumerate(HEADERS, start=1):
        cell = ws.cell(row=2, column=col_idx, value=text)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.border = CELL_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = 24

    for col_letter, width in COL_WIDTHS.items():
        ws.column_dimensions[col_letter].width = width

    blocks = _group_records_by_building(records, config.get("buildings", []))
    current_row = 3
    stt = 1
    subtotal_cells: list[str] = []

    for b_idx, (building_name, items) in enumerate(blocks):
        palette = BLOCK_PALETTES[b_idx % len(BLOCK_PALETTES)]
        row_fill = PatternFill(start_color=palette["row"], end_color=palette["row"], fill_type="solid")
        sum_fill = PatternFill(start_color=palette["sum"], end_color=palette["sum"], fill_type="solid")
        sum_font = Font(name="Calibri", size=11, bold=True, color=palette["sum_text"])

        num_rows = max(3, len(items))
        block_start_row = current_row
        has_items = len(items) > 0

        for i in range(num_rows):
            ws.cell(row=current_row, column=1, value=stt).alignment = Alignment(horizontal="center", vertical="center")
            if i == 0:
                ws.cell(row=current_row, column=2, value=building_name)
                ws.cell(row=current_row, column=3, value="bình").alignment = Alignment(horizontal="center", vertical="center")
                ws.cell(row=current_row, column=7, value="nhập nước")

            if i < len(items):
                rec = items[i]
                ws.cell(row=current_row, column=4, value=rec.get("ngay", "")).alignment = Alignment(
                    horizontal="center", vertical="center"
                )
                ws.cell(row=current_row, column=5, value=rec.get("cong_viec", ""))
                ws.cell(row=current_row, column=7, value="nhập nước")
                ws.cell(row=current_row, column=9, value="Trả").alignment = Alignment(
                    horizontal="center", vertical="center"
                )
                amt_cell = ws.cell(row=current_row, column=10, value=int(rec.get("thanh_tien") or 0))
                amt_cell.number_format = NUMBER_FORMAT
                amt_cell.alignment = Alignment(horizontal="right", vertical="center")
            elif has_items:
                ws.cell(row=current_row, column=9, value="Trả").alignment = Alignment(
                    horizontal="center", vertical="center"
                )

            _style_row(ws, current_row, row_fill, BODY_FONT)
            ws.row_dimensions[current_row].height = 20
            stt += 1
            current_row += 1

        block_end_row = current_row - 1

        # Subtotal row for this building
        _style_row(ws, current_row, sum_fill, sum_font)
        ws.merge_cells(start_row=current_row, start_column=7, end_row=current_row, end_column=9)
        lbl_cell = ws.cell(row=current_row, column=7, value=f"Cộng chi Tòa {building_name}")
        lbl_cell.alignment = Alignment(horizontal="right", vertical="center")

        sum_cell = ws.cell(row=current_row, column=10, value=f"=SUM(J{block_start_row}:J{block_end_row})")
        sum_cell.number_format = NUMBER_FORMAT
        sum_cell.alignment = Alignment(horizontal="right", vertical="center")
        ws.row_dimensions[current_row].height = 22
        subtotal_cells.append(f"J{current_row}")
        current_row += 1

        # Blank separator row between building blocks
        ws.row_dimensions[current_row].height = 12
        current_row += 1

    # Grand total row
    ws.merge_cells(start_row=current_row, start_column=7, end_row=current_row, end_column=9)
    gt_label = ws.cell(row=current_row, column=7, value="TỔNG CỘNG TẤT CẢ KHOẢN CHI (VNĐ):")
    gt_label.font = Font(name="Calibri", size=11, bold=True, color="1F4E78")
    gt_label.alignment = Alignment(horizontal="right", vertical="center")

    gt_formula = f"=SUM({','.join(subtotal_cells)})" if subtotal_cells else 0
    gt_cell = ws.cell(row=current_row, column=10, value=gt_formula)
    gt_cell.font = Font(name="Calibri", size=12, bold=True, color="FF0000")
    gt_cell.number_format = NUMBER_FORMAT
    gt_cell.alignment = Alignment(horizontal="right", vertical="center")
    ws.row_dimensions[current_row].height = 24

    _attach_payment_images(ws, payment_images, payment_amounts)

    # Sheet 2: Audit log of raw messages
    ws_audit = _prepare_sheet(wb, audit_sheet_name)
    audit_headers = ["Ngày", "Giờ", "Người gửi", "Tin nhắn gốc"]
    for col_idx, text in enumerate(audit_headers, start=1):
        cell = ws_audit.cell(row=1, column=col_idx, value=text)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.border = CELL_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for r_idx, msg in enumerate(raw_messages, start=2):
        ws_audit.cell(row=r_idx, column=1, value=msg.get("date", ""))
        ws_audit.cell(row=r_idx, column=2, value=msg.get("time", ""))
        ws_audit.cell(row=r_idx, column=3, value=msg.get("sender", ""))
        ws_audit.cell(row=r_idx, column=4, value=msg.get("text", ""))

    ws_audit.column_dimensions["A"].width = 14
    ws_audit.column_dimensions["B"].width = 10
    ws_audit.column_dimensions["C"].width = 22
    ws_audit.column_dimensions["D"].width = 65

    wb.save(output_path)
    return output_path
