import traceback
from pathlib import Path
from tkinter import messagebox

if __name__ == "__main__":
    try:
        from app_ui import ZaloWaterReportApp

        app = ZaloWaterReportApp()
        app.mainloop()
    except Exception:
        log_dir = Path(__file__).resolve().parent / "logs"
        log_dir.mkdir(exist_ok=True)
        log_file = log_dir / "startup_error.log"
        err = traceback.format_exc()
        log_file.write_text(err, encoding="utf-8")
        try:
            messagebox.showerror("Lỗi khởi chạy", f"Ứng dụng gặp lỗi:\n{err}\n\nXem log tại: {log_file}")
        except Exception:
            pass
