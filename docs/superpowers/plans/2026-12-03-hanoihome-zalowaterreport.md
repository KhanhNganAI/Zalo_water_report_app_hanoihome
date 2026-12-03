# HanoiHome_ZaloWaterReport Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Xây dựng ứng dụng Desktop Python (`HanoiHome_ZaloWaterReport`) tự động quét tin nhắn giao nước của thợ từ nhóm Zalo Web, bóc tách dữ liệu (Gemini API + Regex fallback), cho phép đối soát/chỉnh sửa trên UI và xuất báo cáo Excel chuẩn mẫu `Chi tiết chi phí theo Tòa`.

**Architecture:** Ứng dụng chia thành 5 module độc lập theo trách nhiệm: `config_manager.py` (cấu hình & bảng giá/tòa nhà), `zalo_scraper.py` (Playwright + chiến lược bắt DOM đa tầng an toàn), `water_parser.py` (Gemini `gemini-2.5-flash` + Regex/Alias fallback), `excel_exporter.py` (xuất `openpyxl` đúng 100% ảnh mẫu + sheet đối soát), và `app_ui.py` (`customtkinter` giao diện chính + bảng Preview chỉnh sửa được + modal Cài đặt). Đóng gói kèm icon `.ico`, `create_desktop_shortcut.py`, `requirements.txt`, `run_app.bat`.

**Tech Stack:** Python 3, `customtkinter`, `playwright` (Chromium persistent context), `openpyxl`, `google-genai`, `Pillow` (tạo `.ico`), `pywin32` / VBS fallback (shortcut Desktop), `pytest`.

## Global Constraints

- Thư mục lưu báo cáo mặc định: `E:\Cho Thuê Chung Cư\Báo Cáo Thu Chi\Tùng Lavie` (tự động tạo nếu chưa tồn tại).
- Tên file Excel xuất: `Bao_Cao_Nuoc_Tung_Lavie_Thang_MM_YYYY.xlsx`.
- Tên nhóm Zalo mặc định: `Tùng lavie - HNH` (lưu trong `config.json`).
- Chỉ lọc tin nhắn của 1 nick thợ chở nước cấu hình trong `config.json`.
- Excel Sheet 1: `Chi tiết chi phí theo Tòa`, 10 cột chuẩn (`STT | Tòa nhà | Loại | Ngày | Công việc | Phòng/khách | Hạng mục | Ghi chú | Nguồn tiền | Số tiền (VND)`), công thức `=SUM(...)` thật, màu pastel luân phiên theo 4 tòa.
- Excel Sheet 2: `Doi_Soat_Tin_Nhan` chứa toàn bộ tin nhắn gốc đã lọc và kết quả bóc tách.

## Review Focus

- **Tin nhắn gộp (consecutive messages) trên Zalo Web:** Khi thợ nhắn 2-3 tin liên tiếp, Zalo Web chỉ hiện tên người gửi ở tin đầu tiên; scraper phải kế thừa `current_sender` cho các tin liền kề cùng block/sender.
- **Mốc ngày trên Zalo Web (`Hôm nay`, `Hôm qua`, `DD/MM/YYYY`, `T2..CN`):** Phải quy đổi chính xác sang `datetime.date` để so sánh khoảng `Từ ngày - Đến ngày` và dừng scroll-up đúng lúc.
- **Thay đổi DOM Zalo Web:** Dùng multi-selector fallback + kiểm tra sanity check; nếu không tìm thấy khung chat hoặc tin nhắn, lưu HTML snapshot vào `logs/` và báo lỗi rõ ràng thay vì crash hoặc trả về rỗng âm thầm.
- **Tin nhắn không phải đơn giao nước (chat thường của thợ):** Ví dụ "ok sếp", "đã nhận", "mai em giao" — cả Gemini và Regex phải bỏ qua (không tạo dòng rác với `so_luong = 0`).
- **Tòa nhà không phát sinh hoặc phát sinh tòa mới:** Tòa trong cấu hình không có đơn vẫn giữ block trống (3 dòng dự phòng như `157 Nhật Chiêu` trong ảnh mẫu); tòa mới ngoài cấu hình tự động thêm block ở cuối với màu pastel xoay vòng.

---

## Cấu trúc thư mục & File dự kiến

```text
E:\Cho Thuê Chung Cư\Báo Cáo Thu Chi\Tùng Lavie\
├── main.py                      # Entry point khởi chạy ứng dụng
├── config_manager.py            # Đọc/ghi config.json, giá trị mặc định tòa nhà & đơn giá
├── zalo_scraper.py              # Kết nối Zalo QR, mở nhóm, scroll-up & trích xuất tin nhắn
├── water_parser.py              # Bóc tách tin nhắn -> JSON (Gemini API + Regex fallback)
├── excel_exporter.py            # Xuất Excel 2 sheet đúng chuẩn mẫu ảnh
├── app_ui.py                    # Giao diện chính customtkinter, bảng Preview & Cài đặt
├── create_desktop_shortcut.py   # Tạo icon .ico và shortcut Desktop (không hiện CMD)
├── requirements.txt             # Danh sách thư viện
├── run_app.bat                  # Script cài đặt nhanh & chạy app
├── assets/
│   └── app_icon.ico             # Icon ứng dụng (tự sinh bằng Pillow nếu chưa có)
├── zalo_profile/                # Persistent Chromium profile cho Zalo Web
├── tests/
│   ├── test_water_parser.py     # Test bóc tách Regex + mock Gemini với tin nhắn thực tế
│   ├── test_excel_exporter.py   # Test xuất Excel với dữ liệu mẫu & verify công thức/màu/cột
│   └── test_zalo_dom_parser.py  # Test logic parse HTML/tin nhắn gộp/ngày tháng Zalo
└── docs/superpowers/plans/
    └── 2026-12-03-hanoihome-zalowaterreport.md
```

---

## Chiến lược bắt DOM Zalo Web an toàn & Xử lý khi DOM đổi

1. **Persistent Session (`./zalo_profile`):**
   - Dùng `playwright.sync_api` với `launch_persistent_context(user_data_dir="./zalo_profile", headless=...)`.
   - Nút `Kết nối Zalo (QR)` luôn mở ở chế độ `headless=False`, chờ người dùng quét QR và phát hiện đăng nhập thành công qua selector danh sách hội thoại (`#conversationListId`, `.conv-item`, `[data-id="div_Main_TabMsg"]`).
2. **Tìm & mở nhóm `Tùng lavie - HNH`:**
   - Thử tìm trực tiếp trong danh sách hội thoại đang hiển thị trước.
   - Nếu không thấy, click ô tìm kiếm (`#contact-search-input`, `input[placeholder*="Tìm kiếm"]`), gõ tên nhóm, đợi kết quả và click vào item khớp tên chính xác (ưu tiên exact match trước partial match).
3. **Scroll-up có điều kiện & Giới hạn an toàn:**
   - Xác định container cuộn khung chat qua danh sách selector ưu tiên (`#messageViewScroll`, `.message-view__scroll`, `[data-testid="message-list"]`).
   - Trước mỗi lần scroll lên (`scrollTop = 0` hoặc `PageUp`), đọc mốc ngày cũ nhất đang hiển thị trên DOM.
   - Dừng khi: (a) gặp mốc ngày `< start_date`, (b) `scrollHeight` không đổi sau 3 lần thử liên tiếp (đã tới đầu lịch sử chat), hoặc (c) vượt ngưỡng an toàn `max_scrolls = 120` để tránh treo vô hạn.
4. **Multi-selector Fallback & Kế thừa Sender:**
   - Tách riêng phần `parse_zalo_messages_from_dom(raw_blocks)` để test độc lập bằng unit test mà không cần mở trình duyệt thật.
   - Mỗi block tin nhắn thử lần lượt các nhóm selector:
     - Sender name: `.card-sender-name`, `[data-testid="sender-name"]`, `.message-sender-name`.
     - Text content: `.text`, `[data-testid="message-text"]`, `span.text-is-selectable`.
     - Time: `.card-send-time__sendTime`, `.message-send-time`.
     - Date divider: `.chat-date`, `.date-divider`, `[data-testid="date-separator"]`.
   - Nếu tin nhắn kế tiếp không có thẻ tên người gửi (do Zalo gộp bubble liên tiếp cùng người), kế thừa `last_sender`.
5. **Xử lý khi Zalo Web đổi DOM:**
   - Nếu mở nhóm thành công nhưng số message trích xuất = 0 dù khung chat có nội dung, tự động dump DOM của `#messageViewContainer` ra `logs/dom_debug_YYYYMMDD_HHMMSS.html` (giới hạn 1 file gần nhất để không rác ổ đĩa) và trả về thông báo lỗi hướng dẫn kiểm tra selector trong `zalo_scraper.py`, tuyệt đối không crash app.

---

## Kế hoạch triển khai theo từng Task (TDD)

### Task 1: `config_manager.py` & `requirements.txt`
- Cấu hình mặc định:
  - `group_name`: `"Tùng lavie - HNH"`
  - `worker_name`: `""` (người dùng nhập tên nick thợ trên Zalo)
  - `output_dir`: `r"E:\Cho Thuê Chung Cư\Báo Cáo Thu Chi\Tùng Lavie"`
  - `gemini_api_key`: `""`
  - `prices`: `{"Bình Lavie": 60000, "Bình nước rẻ": 20000}`
  - `buildings`: 4 tòa mặc định kèm aliases như spec.
- Test đọc/ghi/merge cấu hình mặc định khi thiếu key.

### Task 2: `water_parser.py` (Regex + Alias Mapping + Gemini API)
- Chuẩn hóa tên tòa nhà theo bảng alias (không phân biệt hoa/thường, hỗ trợ bỏ dấu tiếng Việt khi so khớp).
- Tách nhiều đơn trong 1 tin nhắn (ví dụ thợ nhắn nhiều dòng: `"14/19 10 lavie\n680 5 bình rẻ"` -> tách thành 2 bản ghi).
- Tính `don_gia` & `thanh_tien` theo bảng giá cấu hình.
- Hỗ trợ Gemini API (`google-genai`, model `gemini-2.5-flash`) trả JSON chuẩn schema, tự động fallback về Regex nếu không có API Key hoặc gọi API lỗi/timeout.
- Viết unit test đầy đủ trong `tests/test_water_parser.py`.

### Task 3: `excel_exporter.py` (Format 100% ảnh mẫu)
- Tạo Sheet 1 `Chi tiết chi phí theo Tòa`:
  - Row 1 header `#1F4E78`, chữ trắng đậm, căn giữa, viền mảnh.
  - 4 bảng màu pastel luân phiên + xoay vòng nếu có tòa phát sinh thêm.
  - Mỗi block luôn có tối thiểu 3 dòng (giống `2B/25 Tây Hồ`, `680 Từ Hoa`, `157 Nhật Chiêu` trong ảnh mẫu) để giữ bố cục đều đẹp và có dòng dự phòng; các dòng có phát sinh hoặc dòng dự phòng của block có dữ liệu điền `Nguồn tiền = "Trả"`.
  - Dòng `Cộng chi Tòa [Tên tòa]` dùng công thức `=SUM(J_start:J_end)`.
  - Dòng `TỔNG CỘNG TẤT CẢ KHOẢN CHI (VNĐ):` dùng công thức `=SUM(J_sub1,J_sub2,...)`, chữ đỏ in đậm, format `#,##0`.
- Tạo Sheet 2 `Doi_Soat_Tin_Nhan`: Ngày, Giờ, Người gửi, Tin nhắn gốc, Tòa nhà bóc tách, Loại nước, Số lượng, Thành tiền, Trạng thái.
- Viết unit test `tests/test_excel_exporter.py` kiểm tra cấu trúc, màu nền, công thức Excel, và tạo file mẫu kiểm chứng trực quan.

### Task 4: `zalo_scraper.py`
- Cài đặt `ZaloScraper` với `open_qr_login()`, `scrape_group_messages(group_name, worker_name, start_date, end_date, headless, log_callback)`.
- Tách hàm thuần `parse_zalo_date_label()` và `filter_messages_by_worker_and_date()` để test unit trong `tests/test_zalo_dom_parser.py`.

### Task 5: `app_ui.py` & `main.py`
- Giao diện `customtkinter` gọn gàng (Light/Dark toggle):
  - Thanh trên: Tiêu đề `HanoiHome - Báo Cáo Nước Tùng Lavie`, nút `Kết nối Zalo (QR)`, nút `Cài đặt Bảng giá & Tòa nhà`.
  - Thanh bộ lọc: Chọn Tháng/Năm (mặc định tháng hiện tại), checkbox `Lọc theo khoảng ngày` (`Từ ngày` - `Đến ngày`), checkbox `Hiện trình duyệt khi quét`, nút chính `Quét và Báo cáo`.
  - Bảng Preview (`ttk.Treeview` style hiện đại): Checkbox/Trạng thái `Chọn`, `Tòa nhà`, `Ngày`, `Loại nước`, `Số lượng`, `Đơn giá`, `Thành tiền`, `Tin nhắn gốc`. Cho phép double-click sửa trực tiếp hoặc bấm toggle chọn/bỏ chọn dòng trùng, nút `Xuất lại Excel từ bảng Preview`.
  - Khung Log trạng thái bên dưới + nút `Mở file Excel` & `Mở thư mục lưu`.

### Task 6: Đóng gói (`create_desktop_shortcut.py`, `run_app.bat`, `assets/app_icon.ico`)
- Tạo icon `.ico` màu xanh nước biển + chữ `HNH` bằng `Pillow`.
- `create_desktop_shortcut.py` tạo shortcut `Báo Cáo Nước - Tùng Lavie.lnk` trên Desktop trỏ qua `pythonw.exe` (hoặc `.vbs` launcher) để chạy ngầm không hiện cửa sổ CMD đen.
- `run_app.bat` kiểm tra/cài đặt dependencies, cài `playwright install chromium` nếu thiếu và khởi chạy app.
