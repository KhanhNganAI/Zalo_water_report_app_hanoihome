# HanoiHome_ZaloWaterReport

Ứng dụng Desktop Python tự động đọc tin nhắn Zalo nhóm giao bình nước, bóc tách dữ liệu theo tòa nhà và xuất báo cáo Excel chuẩn mẫu theo từng tháng (`Báo cáo-T{MM}-{YYYY}`).

## Cài đặt trên máy mới (sau khi clone từ GitHub)

1. Mở Command Prompt hoặc PowerShell tại thư mục dự án và chạy:
   ```bat
   run_app.bat
   ```
   (Script sẽ tự cài các thư viện trong `requirements.txt`, tải trình duyệt Chromium cho Playwright, tạo shortcut ngoài Desktop và mở ứng dụng.)
2. Hoặc cài thủ công:
   ```bash
   pip install -r requirements.txt
   playwright install chromium
   python create_desktop_shortcut.py
   python main.py
   ```

## Lưu ý cấu hình
- `config.json`, `zalo_profile/`, `logs/` và file `.xlsx` đã được đưa vào `.gitignore` để không lộ Gemini API Key và dữ liệu riêng khi push lên GitHub.
- Nếu máy mới chưa cấu hình `output_dir` (hoặc ổ đĩa cũ không tồn tại), báo cáo mặc định được lưu vào thư mục `reports/` bên trong thư mục ứng dụng.
