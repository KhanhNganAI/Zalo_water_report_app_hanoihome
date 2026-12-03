import sys
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config_manager import DEFAULT_CONFIG
from excel_exporter import export_water_report


def test_export_creates_monthly_sheet_with_exact_structure(tmp_path):
    out_file = tmp_path / "Bao_Cao_Nuoc_Tung_Lavie.xlsx"
    records = [
        {
            "toa_nha": "14/19 Tô Ngọc Vân",
            "ngay": "04/11/2026",
            "loai_nuoc": "Bình Lavie",
            "so_luong": 10,
            "cong_viec": "10 Bình Lavie",
            "don_gia": 60000,
            "thanh_tien": 600000,
            "tin_nhan_goc": "14/19 10 bình lavie",
            "selected": True,
        },
        {
            "toa_nha": "2B/25 Tây Hồ",
            "ngay": "05/11/2026",
            "loai_nuoc": "Bình Lavie",
            "so_luong": 10,
            "cong_viec": "10 Bình Lavie",
            "don_gia": 60000,
            "thanh_tien": 600000,
            "tin_nhan_goc": "2b 10 lavie",
            "selected": True,
        },
        {
            "toa_nha": "680 Từ Hoa",
            "ngay": "25/10/2026",
            "loai_nuoc": "Bình nước rẻ",
            "so_luong": 10,
            "cong_viec": "10 bình nước rẻ",
            "don_gia": 20000,
            "thanh_tien": 200000,
            "tin_nhan_goc": "680 10 bình rẻ",
            "selected": True,
        },
    ]
    raw_messages = [
        {"date": "04/11/2026", "time": "09:15", "sender": "Tùng Lavie", "text": "14/19 10 bình lavie"},
        {"date": "05/11/2026", "time": "14:00", "sender": "Tùng Lavie", "text": "2b 10 lavie"},
        {"date": "25/10/2026", "time": "16:30", "sender": "Tùng Lavie", "text": "680 10 bình rẻ"},
    ]

    result_path = export_water_report(
        records=records,
        raw_messages=raw_messages,
        config=DEFAULT_CONFIG,
        month=11,
        year=2026,
        output_path=out_file,
    )
    assert result_path.exists()

    wb = load_workbook(result_path, data_only=False)
    assert "Báo cáo-T11-2026" in wb.sheetnames
    assert "DoiSoat-T11-2026" in wb.sheetnames

    ws = wb["Báo cáo-T11-2026"]
    assert ws["A1"].value == "Báo cáo nhập nước Tháng 11 - 2026"

    headers = [ws.cell(row=2, column=c).value for c in range(1, 11)]
    assert headers == [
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
    assert ws.cell(row=2, column=1).fill.start_color.rgb.endswith("1F4E78")

    # Verify all 4 configured buildings have subtotal rows with =SUM(...)
    subtotal_labels = []
    grand_total_formula = None
    grand_total_color = None
    for row in range(3, ws.max_row + 1):
        label = str(ws.cell(row=row, column=7).value or "")
        if label.startswith("Cộng chi Tòa "):
            subtotal_labels.append(label)
            assert str(ws.cell(row=row, column=10).value).startswith("=SUM(")
        elif label == "TỔNG CỘNG TẤT CẢ KHOẢN CHI (VNĐ):":
            grand_total_formula = ws.cell(row=row, column=10).value
            grand_total_color = ws.cell(row=row, column=10).font.color.rgb

    assert subtotal_labels == [
        "Cộng chi Tòa 14/19 Tô Ngọc Vân",
        "Cộng chi Tòa 2B/25 Tây Hồ",
        "Cộng chi Tòa 680 Từ Hoa",
        "Cộng chi Tòa 157 Nhật Chiêu",
        "Cộng chi Tòa 2E 32/12 Tô Ngọc Vân",
        "Cộng chi Tòa 128 Vũ Miên",
    ]
    assert grand_total_formula is not None and grand_total_formula.startswith("=SUM(")
    assert grand_total_color is not None and grand_total_color.endswith("FF0000")


def test_export_appends_new_month_and_new_building_to_same_workbook(tmp_path):
    out_file = tmp_path / "Bao_Cao_Nuoc_Tung_Lavie.xlsx"
    export_water_report([], [], DEFAULT_CONFIG, month=11, year=2026, output_path=out_file)

    dec_records = [
        {
            "toa_nha": "99 Xuân Diệu",
            "ngay": "02/12/2026",
            "loai_nuoc": "Bình Lavie",
            "so_luong": 5,
            "cong_viec": "5 Bình Lavie",
            "don_gia": 60000,
            "thanh_tien": 300000,
            "tin_nhan_goc": "99 xuân diệu 5 lavie",
            "selected": True,
        }
    ]
    export_water_report(dec_records, [], DEFAULT_CONFIG, month=12, year=2026, output_path=out_file)

    wb = load_workbook(out_file, data_only=False)
    assert "Báo cáo-T11-2026" in wb.sheetnames
    assert "Báo cáo-T12-2026" in wb.sheetnames

    ws_dec = wb["Báo cáo-T12-2026"]
    assert ws_dec["A1"].value == "Báo cáo nhập nước Tháng 12 - 2026"
    labels = [str(ws_dec.cell(row=r, column=7).value or "") for r in range(3, ws_dec.max_row + 1)]
    assert "Cộng chi Tòa 99 Xuân Diệu" in labels


def test_export_embeds_payment_images_and_transfer_summary(tmp_path):
    from PIL import Image

    img1 = tmp_path / "pay_1.png"
    img2 = tmp_path / "pay_2.png"
    Image.new("RGB", (200, 400), color="blue").save(img1)
    Image.new("RGB", (200, 400), color="green").save(img2)

    out_file = tmp_path / "Bao_Cao_Nuoc_Tung_Lavie.xlsx"
    export_water_report(
        [],
        [],
        DEFAULT_CONFIG,
        month=12,
        year=2026,
        output_path=out_file,
        payment_images=[img1, img2],
        payment_amounts=[1400000, 1830000],
    )
    wb = load_workbook(out_file, data_only=False)
    ws = wb["Báo cáo-T12-2026"]
    assert len(ws._images) == 2
    assert ws["L18"].value == "Tổng tiền đã chuyển khoản:"
    assert ws["P18"].value == "=1400000+1830000"
