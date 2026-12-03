import calendar
import datetime as dt
import os
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

import customtkinter as ctk

from config_manager import load_config, resolve_output_dir, save_config
from excel_exporter import export_water_report
from water_parser import extract_transfer_amounts_from_images, parse_messages, parse_pasted_chat_text
from zalo_scraper import open_qr_login, scrape_zalo_group_with_payments


class SettingsDialog(ctk.CTkToplevel):
    def __init__(self, parent, config: dict[str, Any], on_save):
        super().__init__(parent)
        self.title("Cài đặt Bảng giá & Tòa nhà")
        self.geometry("620x560")
        self.transient(parent)
        self.grab_set()
        self.config_data = config
        self.on_save = on_save

        frame = ctk.CTkScrollableFrame(self)
        frame.pack(fill="both", expand=True, padx=16, pady=16)

        self.entries: dict[str, ctk.CTkEntry] = {}
        fields = [
            ("group_name", "Tên nhóm Zalo:", config.get("group_name", "")),
            ("worker_name", "Nick thợ chở nước (Zalo):", config.get("worker_name", "")),
            ("payer_name", "Nick người gửi ảnh chuyển khoản (Zalo):", config.get("payer_name", "Anh Nam")),
            ("output_dir", "Thư mục lưu báo cáo:", config.get("output_dir", "")),
            ("gemini_api_key", "Gemini API Key (tùy chọn):", config.get("gemini_api_key", "")),
            ("price_lavie", "Đơn giá Bình Lavie (VNĐ):", str(config.get("prices", {}).get("Bình Lavie", 60000))),
            ("price_viva", "Đơn giá Bình Viva (VNĐ):", str(config.get("prices", {}).get("Bình Viva", 63000))),
            ("price_cheap", "Đơn giá Bình nước rẻ (VNĐ):", str(config.get("prices", {}).get("Bình nước rẻ", 20000))),
        ]
        for key, label, val in fields:
            ctk.CTkLabel(frame, text=label, anchor="w").pack(fill="x", pady=(6, 2))
            ent = ctk.CTkEntry(frame)
            ent.insert(0, val)
            ent.pack(fill="x", pady=(0, 4))
            self.entries[key] = ent

        ctk.CTkLabel(
            frame,
            text="Danh sách Tòa nhà & từ khóa viết tắt (mỗi dòng: Tên tòa | alias1, alias2):",
            anchor="w",
        ).pack(fill="x", pady=(10, 4))

        self.buildings_box = ctk.CTkTextbox(frame, height=130)
        self.buildings_box.pack(fill="x", pady=(0, 12))
        lines = [
            f"{b['name']} | {', '.join(b.get('aliases', []))}"
            for b in config.get("buildings", [])
        ]
        self.buildings_box.insert("1.0", "\n".join(lines))

        ctk.CTkButton(self, text="Lưu cấu hình", command=self._save).pack(pady=(0, 14))

    def _save(self) -> None:
        try:
            p_lavie = int(self.entries["price_lavie"].get().strip() or 60000)
            p_viva = int(self.entries["price_viva"].get().strip() or 63000)
            p_cheap = int(self.entries["price_cheap"].get().strip() or 20000)
        except ValueError:
            messagebox.showerror("Lỗi", "Đơn giá phải là số nguyên.", parent=self)
            return

        buildings = []
        raw_lines = self.buildings_box.get("1.0", "end").strip().splitlines()
        for line in raw_lines:
            if not line.strip():
                continue
            if "|" in line:
                name_part, alias_part = line.split("|", 1)
                aliases = [a.strip() for a in alias_part.split(",") if a.strip()]
            else:
                name_part, aliases = line, []
            name = name_part.strip()
            if name:
                buildings.append({"name": name, "aliases": aliases})

        self.config_data["group_name"] = self.entries["group_name"].get().strip()
        self.config_data["worker_name"] = self.entries["worker_name"].get().strip()
        self.config_data["payer_name"] = self.entries["payer_name"].get().strip() or "Anh Nam"
        self.config_data["output_dir"] = self.entries["output_dir"].get().strip()
        self.config_data["gemini_api_key"] = self.entries["gemini_api_key"].get().strip()
        self.config_data["prices"] = {
            "Bình Lavie": p_lavie,
            "Bình Viva": p_viva,
            "Bình nước rẻ": p_cheap,
        }
        if buildings:
            self.config_data["buildings"] = buildings

        save_config(self.config_data)
        self.on_save(self.config_data)
        self.destroy()


class EditRowDialog(ctk.CTkToplevel):
    def __init__(self, parent, record: dict[str, Any], on_apply):
        super().__init__(parent)
        self.title("Chỉnh sửa dòng đối soát")
        self.geometry("420x360")
        self.transient(parent)
        self.grab_set()
        self.record = record
        self.on_apply = on_apply

        frame = ctk.CTkFrame(self)
        frame.pack(fill="both", expand=True, padx=16, pady=16)

        self.e_building = self._add_field(frame, "Tòa nhà:", record.get("toa_nha", ""))
        self.e_date = self._add_field(frame, "Ngày (DD/MM/YYYY):", record.get("ngay", ""))
        self.e_type = self._add_field(frame, "Loại nước:", record.get("loai_nuoc", "Bình Lavie"))
        self.e_qty = self._add_field(frame, "Số lượng:", str(record.get("so_luong", 1)))
        self.e_price = self._add_field(frame, "Đơn giá (VNĐ):", str(record.get("don_gia", 60000)))

        ctk.CTkButton(frame, text="Cập nhật", command=self._apply).pack(pady=(12, 0))

    @staticmethod
    def _add_field(parent, label: str, value: str) -> ctk.CTkEntry:
        ctk.CTkLabel(parent, text=label, anchor="w").pack(fill="x", pady=(4, 1))
        ent = ctk.CTkEntry(parent)
        ent.insert(0, value)
        ent.pack(fill="x", pady=(0, 4))
        return ent

    def _apply(self) -> None:
        try:
            qty = int(self.e_qty.get().strip())
            price = int(self.e_price.get().strip())
        except ValueError:
            messagebox.showerror("Lỗi", "Số lượng và đơn giá phải là số nguyên.", parent=self)
            return

        w_type = self.e_type.get().strip() or "Bình Lavie"
        lower_t = w_type.lower()
        if "viva" in lower_t:
            label = "Bình Viva"
        elif "lavie" in lower_t:
            label = "Bình Lavie"
        else:
            label = "bình nước rẻ"
        self.record["toa_nha"] = self.e_building.get().strip()
        self.record["ngay"] = self.e_date.get().strip()
        self.record["loai_nuoc"] = w_type
        self.record["so_luong"] = qty
        self.record["cong_viec"] = f"{qty} {label}"
        self.record["don_gia"] = price
        self.record["thanh_tien"] = qty * price
        self.on_apply()
        self.destroy()


class ZaloWaterReportApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.title("HanoiHome - Báo Cáo Nước Tùng Lavie")
        self.geometry("1120x720")

        self.config_data = load_config()
        self.records: list[dict[str, Any]] = []
        self.raw_messages: list[dict[str, Any]] = []
        self.last_payment_images: list[Path] = []
        self.last_payment_amounts: list[int] = []
        self.last_excel_path: Path | None = None

        self._build_ui()

    def _build_ui(self) -> None:
        top = ctk.CTkFrame(self)
        top.pack(fill="x", padx=14, pady=(12, 6))

        ctk.CTkLabel(
            top,
            text="HanoiHome - Báo Cáo Nước Tùng Lavie",
            font=ctk.CTkFont(size=18, weight="bold"),
        ).pack(side="left", padx=12, pady=10)

        ctk.CTkButton(top, text="Cài đặt Bảng giá & Tòa nhà", command=self._open_settings).pack(
            side="right", padx=6, pady=10
        )
        ctk.CTkButton(top, text="Kết nối Zalo (QR)", command=self._run_qr_login).pack(
            side="right", padx=6, pady=10
        )

        # Filter bar
        flt = ctk.CTkFrame(self)
        flt.pack(fill="x", padx=14, pady=6)

        now = dt.date.today()
        ctk.CTkLabel(flt, text="Tháng:").pack(side="left", padx=(12, 4), pady=10)
        self.month_var = ctk.StringVar(value=str(now.month))
        ctk.CTkComboBox(
            flt,
            width=70,
            values=[str(m) for m in range(1, 13)],
            variable=self.month_var,
            command=lambda val: self.paste_month_var.set(val),
        ).pack(side="left", padx=4)

        ctk.CTkLabel(flt, text="Năm:").pack(side="left", padx=(10, 4))
        self.year_var = ctk.StringVar(value=str(now.year))
        ctk.CTkEntry(flt, width=75, textvariable=self.year_var).pack(side="left", padx=4)

        self.custom_range_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            flt, text="Từ ngày - Đến ngày:", variable=self.custom_range_var, command=self._toggle_date_inputs
        ).pack(side="left", padx=(14, 4))

        self.start_entry = ctk.CTkEntry(flt, width=105, placeholder_text="DD/MM/YYYY", state="disabled")
        self.start_entry.pack(side="left", padx=4)
        self.end_entry = ctk.CTkEntry(flt, width=105, placeholder_text="DD/MM/YYYY", state="disabled")
        self.end_entry.pack(side="left", padx=4)

        self.show_browser_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(flt, text="Hiện trình duyệt", variable=self.show_browser_var).pack(side="left", padx=12)

        self.scan_btn = ctk.CTkButton(
            flt,
            text="Quét và Báo cáo",
            fg_color="#1F4E78",
            hover_color="#163A59",
            command=self._run_scan_and_report,
        )
        self.scan_btn.pack(side="right", padx=12, pady=10)

        # Main workspace tabs: Preview & Manual Paste
        self.tabs = ctk.CTkTabview(self)
        self.tabs.pack(fill="both", expand=True, padx=14, pady=6)
        tab_preview = self.tabs.add("Bảng Preview đối soát")
        tab_paste = self.tabs.add("Dán đoạn chat thủ công")

        self.preview_label = ctk.CTkLabel(
            tab_preview,
            text="Bảng Preview đối soát (chưa có dữ liệu — bấm 'Quét và Báo cáo' hoặc dán đoạn chat thủ công)",
            font=ctk.CTkFont(size=13, weight="bold"),
            anchor="w",
        )
        self.preview_label.pack(fill="x", padx=6, pady=(4, 2))

        style = ttk.Style(self)
        style.configure("Water.Treeview", font=("Segoe UI", 10), rowheight=28, background="#FFFFFF", foreground="#111111", fieldbackground="#FFFFFF")
        style.configure("Water.Treeview.Heading", font=("Segoe UI", 10, "bold"))

        tree_wrap = ctk.CTkFrame(tab_preview, fg_color="transparent")
        tree_wrap.pack(fill="both", expand=True, padx=4, pady=(2, 4))

        cols = ("sel", "building", "date", "type", "qty", "price", "total", "raw")
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings", height=12, style="Water.Treeview")
        headings = [
            ("sel", "Chọn", 55),
            ("building", "Tòa nhà", 170),
            ("date", "Ngày", 95),
            ("type", "Loại nước", 120),
            ("qty", "SL", 50),
            ("price", "Đơn giá", 95),
            ("total", "Thành tiền", 110),
            ("raw", "Tin nhắn gốc", 360),
        ]
        for col_id, text, w in headings:
            self.tree.heading(col_id, text=text)
            self.tree.column(col_id, width=w, anchor="center" if col_id in ("sel", "date", "qty") else "w")

        vsb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<Double-1>", self._on_tree_double_click)

        # Tab 2: Manual paste chat analyzer
        paste_bar = ctk.CTkFrame(tab_paste)
        paste_bar.pack(fill="x", padx=6, pady=(4, 6))

        ctk.CTkLabel(paste_bar, text="Ngày chat:").pack(side="left", padx=(10, 4), pady=8)
        self.paste_day_var = ctk.StringVar(value="5")
        ctk.CTkComboBox(
            paste_bar, width=65, values=[str(d) for d in range(1, 32)], variable=self.paste_day_var
        ).pack(side="left", padx=2)
        ctk.CTkLabel(paste_bar, text="/").pack(side="left")
        self.paste_month_var = ctk.StringVar(value=str(now.month))
        ctk.CTkComboBox(
            paste_bar, width=65, values=[str(m) for m in range(1, 13)], variable=self.paste_month_var
        ).pack(side="left", padx=2)
        ctk.CTkLabel(paste_bar, text="/").pack(side="left")
        self.paste_year_var = ctk.StringVar(value=str(now.year))
        ctk.CTkEntry(paste_bar, width=70, textvariable=self.paste_year_var).pack(side="left", padx=(2, 8))

        ctk.CTkButton(
            paste_bar, text="+ Chèn ngày vào ô chat", width=155, command=self._insert_date_to_paste_box
        ).pack(side="left", padx=4)

        self.merge_preview_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(paste_bar, text="Gộp thêm vào bảng Preview", variable=self.merge_preview_var).pack(
            side="left", padx=10
        )

        self.analyze_paste_btn = ctk.CTkButton(
            paste_bar,
            text="Phân tích đoạn chat",
            fg_color="#1F4E78",
            hover_color="#163A59",
            command=self._run_paste_analysis,
        )
        self.analyze_paste_btn.pack(side="right", padx=(4, 10), pady=8)
        ctk.CTkButton(paste_bar, text="Xóa ô nhập", width=90, command=lambda: self.paste_box.delete("1.0", "end")).pack(
            side="right", padx=4
        )

        ctk.CTkLabel(
            tab_paste,
            text=(
                "Chọn ngày rồi dán câu chat của Tony Phạm vào ô dưới (có thể dán nhiều ngày cùng lúc bằng cách "
                "bấm '+ Chèn ngày' hoặc gõ '05/11/2026: ...' ở đầu dòng)."
            ),
            anchor="w",
        ).pack(fill="x", padx=8, pady=(0, 4))

        self.paste_box = ctk.CTkTextbox(tab_paste, font=ctk.CTkFont(size=13))
        self.paste_box.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        # Action & Log bar
        bottom = ctk.CTkFrame(self)
        bottom.pack(fill="x", padx=14, pady=(6, 12))

        btns = ctk.CTkFrame(bottom, fg_color="transparent")
        btns.pack(fill="x", padx=8, pady=(8, 4))

        ctk.CTkButton(btns, text="Xuất lại Excel từ bảng Preview", command=self._export_from_preview).pack(
            side="left", padx=4
        )
        ctk.CTkButton(btns, text="Mở file Excel", command=self._open_excel).pack(side="left", padx=4)
        ctk.CTkButton(btns, text="Mở thư mục lưu", command=self._open_output_dir).pack(side="left", padx=4)

        self.log_box = ctk.CTkTextbox(bottom, height=110)
        self.log_box.pack(fill="x", padx=8, pady=(4, 8))
        self.log("Sẵn sàng. Nếu lần đầu sử dụng, hãy nhấn 'Kết nối Zalo (QR)' và nhập nick thợ trong Cài đặt.")

    def log(self, msg: str) -> None:
        def _append():
            ts = dt.datetime.now().strftime("%H:%M:%S")
            self.log_box.insert("end", f"[{ts}] {msg}\n")
            self.log_box.see("end")

        self.after(0, _append)

    def _toggle_date_inputs(self) -> None:
        state = "normal" if self.custom_range_var.get() else "disabled"
        self.start_entry.configure(state=state)
        self.end_entry.configure(state=state)

    def _open_settings(self) -> None:
        SettingsDialog(self, self.config_data, on_save=self._on_config_saved)

    def _on_config_saved(self, new_cfg: dict[str, Any]) -> None:
        self.config_data = new_cfg
        self.log("Đã lưu cấu hình mới.")

    def _run_qr_login(self) -> None:
        def _worker():
            try:
                open_qr_login(log_fn=self.log)
            except Exception as exc:
                self.log(f"LỖI KẾT NỐI ZALO: {exc}")
                self.after(0, lambda err=str(exc): messagebox.showerror("Lỗi mở Zalo Web", err))

        threading.Thread(target=_worker, daemon=True).start()

    def _resolve_date_range(self) -> tuple[int, int, dt.date, dt.date]:
        month = int(self.month_var.get())
        year = int(self.year_var.get())
        if self.custom_range_var.get():
            s_dt = dt.datetime.strptime(self.start_entry.get().strip(), "%d/%m/%Y").date()
            e_dt = dt.datetime.strptime(self.end_entry.get().strip(), "%d/%m/%Y").date()
            return month, year, s_dt, e_dt
        last_day = calendar.monthrange(year, month)[1]
        return month, year, dt.date(year, month, 1), dt.date(year, month, last_day)

    def _run_scan_and_report(self) -> None:
        worker = (self.config_data.get("worker_name") or "").strip()
        if not worker:
            messagebox.showwarning("Thiếu cấu hình", "Vui lòng nhập 'Nick thợ chở nước' trong mục Cài đặt trước.")
            return
        try:
            month, year, start_d, end_d = self._resolve_date_range()
        except ValueError:
            messagebox.showerror("Sai định dạng ngày", "Vui lòng nhập ngày đúng định dạng DD/MM/YYYY.")
            return

        self.scan_btn.configure(state="disabled")
        self.preview_label.configure(text="Đang quét tin nhắn Zalo và bóc tách dữ liệu...")
        headless = not self.show_browser_var.get()
        cfg_snapshot = dict(self.config_data)

        def _worker():
            try:
                payer = (cfg_snapshot.get("payer_name") or "Anh Nam").strip()
                msgs, pay_imgs = scrape_zalo_group_with_payments(
                    group_name=cfg_snapshot.get("group_name", "Tùng lavie - HNH"),
                    worker_name=worker,
                    start_date=start_d,
                    end_date=end_d,
                    payer_name=payer,
                    headless=headless,
                    log_fn=self.log,
                )
                records, mode = parse_messages(msgs, cfg_snapshot)
                self.log(f"Đã bóc tách {len(records)} đơn giao nước (chế độ: {mode}).")

                kept_imgs, pay_amts = extract_transfer_amounts_from_images(pay_imgs, cfg_snapshot)
                if kept_imgs:
                    self.log(f"Đã gắn {len(kept_imgs)} ảnh chuyển khoản của '{payer}' vào báo cáo.")

                out_path = export_water_report(
                    records,
                    msgs,
                    cfg_snapshot,
                    month,
                    year,
                    payment_images=kept_imgs,
                    payment_amounts=pay_amts,
                )
                self.log(f"Xuất Excel thành công: {out_path}")

                def _apply_results():
                    self.raw_messages = msgs
                    self.records = records
                    self.last_payment_images = kept_imgs
                    self.last_payment_amounts = pay_amts
                    self.last_excel_path = out_path
                    self._refresh_table()
                    total_amt = sum(int(r.get("thanh_tien") or 0) for r in records if r.get("selected", True))
                    img_note = f"\nẢnh chuyển khoản ({payer}): {len(kept_imgs)} ảnh" if kept_imgs else ""
                    messagebox.showinfo(
                        "Hoàn tất",
                        f"Đã bóc tách {len(records)} đơn ({mode}).\nTổng tiền: {total_amt:,} VNĐ{img_note}\n\nĐã lưu: {out_path}",
                    )

                self.after(0, _apply_results)
            except Exception as exc:
                err = str(exc)
                self.log(f"LỖI: {err}")
                self.after(0, lambda e=err: (self.preview_label.configure(text="Bảng Preview đối soát (gặp lỗi khi quét)"), messagebox.showerror("Lỗi thực thi", e)))
            finally:
                self.after(0, lambda: self.scan_btn.configure(state="normal"))

        threading.Thread(target=_worker, daemon=True).start()

    def _refresh_table(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        selected_count = 0
        total_amount = 0
        for idx, rec in enumerate(self.records):
            is_sel = rec.get("selected", True)
            if is_sel:
                selected_count += 1
                total_amount += int(rec.get("thanh_tien") or 0)
            mark = "☑" if is_sel else "☐"
            self.tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    mark,
                    rec.get("toa_nha", ""),
                    rec.get("ngay", ""),
                    rec.get("loai_nuoc", ""),
                    rec.get("so_luong", 0),
                    f"{rec.get('don_gia', 0):,}",
                    f"{rec.get('thanh_tien', 0):,}",
                    rec.get("tin_nhan_goc", "").replace("\n", " | "),
                ),
            )
        if not self.records:
            self.preview_label.configure(
                text="Bảng Preview đối soát: Không tìm thấy đơn giao nước nào trong khoảng thời gian đã chọn"
            )
        else:
            self.preview_label.configure(
                text=f"Bảng Preview đối soát: {selected_count}/{len(self.records)} đơn được chọn | Tổng tiền: {total_amount:,} VNĐ (double-click để sửa)"
            )

    def _on_tree_click(self, event) -> None:
        col = self.tree.identify_column(event.x)
        row_id = self.tree.identify_row(event.y)
        if col == "#1" and row_id:
            idx = int(row_id)
            self.records[idx]["selected"] = not self.records[idx].get("selected", True)
            self._refresh_table()

    def _on_tree_double_click(self, event) -> None:
        row_id = self.tree.identify_row(event.y)
        if not row_id:
            return
        idx = int(row_id)
        EditRowDialog(self, self.records[idx], on_apply=self._refresh_table)

    def _insert_date_to_paste_box(self) -> None:
        try:
            d = int(self.paste_day_var.get())
            m = int(self.paste_month_var.get())
            y = int(self.paste_year_var.get())
            date_line = f"{d:02d}/{m:02d}/{y:04d}: "
        except ValueError:
            messagebox.showerror("Sai ngày", "Ngày/Tháng/Năm không hợp lệ.")
            return
        cur = self.paste_box.get("1.0", "end").strip()
        prefix = "\n" if cur else ""
        self.paste_box.insert("end", f"{prefix}{date_line}")
        self.paste_box.focus_set()

    def _run_paste_analysis(self) -> None:
        raw_text = self.paste_box.get("1.0", "end").strip()
        if not raw_text:
            messagebox.showwarning("Trống nội dung", "Vui lòng dán câu chat của Tony Phạm vào ô nhập trước.")
            return
        try:
            d = int(self.paste_day_var.get())
            m = int(self.paste_month_var.get())
            y = int(self.paste_year_var.get())
            dt.date(y, m, d)
            default_date = f"{d:02d}/{m:02d}/{y:04d}"
            report_month = int(self.month_var.get())
            report_year = int(self.year_var.get())
        except ValueError:
            messagebox.showerror("Sai ngày", "Vui lòng kiểm tra lại Ngày/Tháng/Năm.")
            return

        worker = (self.config_data.get("worker_name") or "Tony Phạm").strip() or "Tony Phạm"
        cfg_snapshot = dict(self.config_data)
        merge_mode = self.merge_preview_var.get()
        self.analyze_paste_btn.configure(state="disabled")
        self.log("Đang phân tích đoạn chat dán thủ công...")

        def _worker():
            try:
                msgs = parse_pasted_chat_text(raw_text, default_date, default_year=y, worker_name=worker)
                new_records, mode = parse_messages(msgs, cfg_snapshot)
                self.log(f"Đã phân tích đoạn chat thủ công: {len(new_records)} đơn ({mode}).")

                def _apply():
                    if merge_mode:
                        self.raw_messages = list(self.raw_messages) + msgs
                        self.records = list(self.records) + new_records
                    else:
                        self.raw_messages = msgs
                        self.records = new_records

                    out_path = export_water_report(
                        self.records,
                        self.raw_messages,
                        cfg_snapshot,
                        report_month,
                        report_year,
                        payment_images=self.last_payment_images,
                        payment_amounts=self.last_payment_amounts,
                    )
                    self.last_excel_path = out_path
                    self._refresh_table()
                    self.tabs.set("Bảng Preview đối soát")
                    total_amt = sum(int(r.get("thanh_tien") or 0) for r in self.records if r.get("selected", True))
                    self.log(f"Đã cập nhật Excel cho tháng {report_month:02d}/{report_year}: {out_path}")
                    messagebox.showinfo(
                        "Phân tích hoàn tất",
                        f"Đã thêm {len(new_records)} đơn từ đoạn chat ({mode}).\n"
                        f"Tổng đơn trên bảng: {len(self.records)} | Tổng tiền: {total_amt:,} VNĐ\n\n"
                        f"Đã xuất báo cáo tháng {report_month:02d}/{report_year}: {out_path}",
                    )

                self.after(0, _apply)
            except Exception as exc:
                err = str(exc)
                self.log(f"LỖI PHÂN TÍCH ĐOẠN CHAT: {err}")
                self.after(0, lambda e=err: messagebox.showerror("Lỗi phân tích", e))
            finally:
                self.after(0, lambda: self.analyze_paste_btn.configure(state="normal"))

        threading.Thread(target=_worker, daemon=True).start()

    def _export_from_preview(self) -> None:
        try:
            month = int(self.month_var.get())
            year = int(self.year_var.get())
            out_path = export_water_report(
                self.records,
                self.raw_messages,
                self.config_data,
                month,
                year,
                payment_images=self.last_payment_images,
                payment_amounts=self.last_payment_amounts,
            )
            self.last_excel_path = out_path
            self.log(f"Đã cập nhật file Excel từ bảng Preview: {out_path}")
            messagebox.showinfo("Hoàn tất", f"Đã xuất báo cáo:\n{out_path}")
        except Exception as exc:
            messagebox.showerror("Lỗi xuất Excel", str(exc))

    def _open_excel(self) -> None:
        target = self.last_excel_path
        if target is None:
            out_dir = resolve_output_dir(self.config_data)
            target = out_dir / (self.config_data.get("output_filename") or "Bao_Cao_Nuoc_Tung_Lavie.xlsx")
        if target.exists():
            os.startfile(str(target))
        else:
            messagebox.showinfo("Thông báo", "Chưa có file Excel nào được tạo.")

    def _open_output_dir(self) -> None:
        out_dir = resolve_output_dir(self.config_data)
        out_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(str(out_dir))
