import datetime as dt
import re
from pathlib import Path
from typing import Any, Callable

APP_DIR = Path(__file__).resolve().parent
DEFAULT_PROFILE_DIR = APP_DIR / "zalo_profile"

# Selectors matched against verified Zalo Web DOM:
# - Sender sits in .message-sender-name-wrapper .truncate (may contain &nbsp; \u00a0)
# - Self messages have class 'me' and no sender wrapper (must not inherit worker as sender)
# - Image/sticker messages with empty text still carry sender for subsequent text bubbles
JS_EXTRACT_SCRIPT = """
() => {
  const items = [];
  const root = document.querySelector('#messageViewScroll') || document;
  const nodes = root.querySelectorAll('.chat-date, .chat-item');
  for (const el of nodes) {
    if (el.classList.contains('chat-date')) {
      const t = (el.innerText || '').trim();
      if (t) items.push({ kind: 'date', text: t });
      continue;
    }
    const isMe = el.classList.contains('me');
    const senderEl = el.querySelector(
      '.message-sender-name-wrapper .truncate, .message-sender-name-content, .card-sender-name, [data-testid="sender-name"]'
    );
    let sender = senderEl ? (senderEl.innerText || '').replace(/\\u00a0/g, ' ').trim() : '';
    if (isMe && !sender) sender = '__ME__';

    const textEl = el.querySelector(
      '[data-component="text-container"], .text-message__container, .text, [data-testid="message-text"], .card-content'
    );
    const text = textEl ? (textEl.innerText || '').replace(/\\u00a0/g, ' ').trim() : '';

    const timeEl = el.querySelector('.card-send-time__sendTime, .message-send-time, .send-time');
    const time = timeEl ? (timeEl.innerText || '').trim() : '';

    const msgIdEl = el.querySelector('[id^="bb_msg_id_"], [data-qid]');
    const msgId = msgIdEl ? (msgIdEl.id || msgIdEl.getAttribute('data-qid') || '') : '';

    const photoEl = el.querySelector('.photo-message-v2, [data-id*="Photo"]');
    const photoQid = photoEl ? (photoEl.getAttribute('data-qid') || photoEl.id || '') : '';

    if (sender || text || photoQid) {
      items.push({ kind: 'msg', msgId, photoQid, sender, time, text });
    }
  }
  return items;
}
"""

JS_CHECK_SYNC_NEEDED = """
() => {
  const hasPopup = !!document.querySelector('.sync-message-popup');
  const syncBtn = document.querySelector('.tds-bubble-info-ecard__action-wrapper .z--btn--v2');
  const hasSyncBtn = !!(syncBtn && (syncBtn.innerText || '').includes('Đồng bộ'));
  return { hasPopup, hasSyncBtn };
}
"""

JS_SCROLL_UP_CONTAINER = """
() => {
  let el = document.querySelector('#messageViewScroll');
  while (el) {
    if (el.scrollHeight > el.clientHeight + 10) {
      if (el.scrollTop === 0) {
        el.scrollTop = Math.min(180, el.scrollHeight - el.clientHeight);
      }
      el.scrollTop = 0;
      el.dispatchEvent(new Event('scroll', { bubbles: true }));
      const r = el.getBoundingClientRect();
      return { sh: el.scrollHeight, ch: el.clientHeight, x: r.left + r.width / 2, y: r.top + r.height / 2 };
    }
    el = el.parentElement;
  }
  return { sh: -1, ch: 0, x: 0, y: 0 };
}
"""

JS_STEP_SCROLL_DOWN = """
() => {
  let el = document.querySelector('#messageViewScroll');
  while (el) {
    if (el.scrollHeight > el.clientHeight + 10) {
      const next = Math.min(el.scrollHeight - el.clientHeight, el.scrollTop + Math.floor(el.clientHeight * 0.75));
      const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 4;
      if (!atBottom) {
        el.scrollTop = next;
        el.dispatchEvent(new Event('scroll', { bubbles: true }));
      }
      return { atBottom, stop: el.scrollTop, sh: el.scrollHeight };
    }
    el = el.parentElement;
  }
  return { atBottom: true, stop: 0, sh: 0 };
}
"""


def parse_zalo_date_label(label: str, today: dt.date | None = None) -> dt.date | None:
    """Convert Zalo Web date divider text into a concrete date."""
    ref = today or dt.date.today()
    s = (label or "").strip().lower()
    if not s:
        return None
    if "hôm nay" in s or "today" in s:
        return ref
    if "hôm qua" in s or "yesterday" in s:
        return ref - dt.timedelta(days=1)

    m_full = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m_full:
        d, m, y = int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3))
        return dt.date(y, m, d)

    m_short = re.search(r"(\d{1,2})/(\d{1,2})", s)
    if m_short:
        d, m = int(m_short.group(1)), int(m_short.group(2))
        year = ref.year if m <= ref.month else ref.year - 1
        return dt.date(year, m, d)

    return None


def filter_messages_by_worker_and_date(
    raw_items: list[dict[str, Any]],
    worker_name: str,
    start_date: dt.date,
    end_date: dt.date,
    today: dt.date | None = None,
    include_context: bool = False,
) -> list[dict[str, Any]]:
    """Filter DOM items by worker display name and date range, preserving grouped sender state."""
    target = " ".join((worker_name or "").replace("\u00a0", " ").split()).lower()
    current_date: dt.date | None = None
    last_sender = ""
    results: list[dict[str, Any]] = []

    for item in raw_items:
        if item.get("kind") == "date":
            parsed = parse_zalo_date_label(item.get("text", ""), today)
            if parsed:
                current_date = parsed
            continue

        sender = " ".join((item.get("sender") or "").replace("\u00a0", " ").split())
        if sender:
            last_sender = sender
        else:
            sender = last_sender

        text = (item.get("text") or "").strip()
        if not text:
            continue

        if current_date is None or not (start_date <= current_date <= end_date):
            continue

        is_worker = sender != "__ME__" and (not target or target in sender.lower())
        if not is_worker and not include_context:
            continue

        results.append(
            {
                "date": current_date.strftime("%d/%m/%Y"),
                "time": (item.get("time") or "").strip(),
                "sender": "Tôi" if sender == "__ME__" else sender,
                "text": text,
                "is_worker": is_worker,
            }
        )
    return results


def filter_payment_photos_by_payer_and_date(
    raw_items: list[dict[str, Any]],
    payer_name: str,
    start_date: dt.date,
    end_date: dt.date,
    today: dt.date | None = None,
) -> list[dict[str, Any]]:
    """Filter DOM items to extract photo messages sent by payer_name within date range."""
    target = " ".join((payer_name or "").replace("\u00a0", " ").split()).lower()
    if not target:
        return []
    current_date: dt.date | None = None
    last_sender = ""
    photos: list[dict[str, Any]] = []

    for item in raw_items:
        if item.get("kind") == "date":
            parsed = parse_zalo_date_label(item.get("text", ""), today)
            if parsed:
                current_date = parsed
            continue

        sender = " ".join((item.get("sender") or "").replace("\u00a0", " ").split())
        if sender:
            last_sender = sender
        else:
            sender = last_sender

        photo_qid = (item.get("photoQid") or "").strip()
        if not photo_qid or current_date is None or not (start_date <= current_date <= end_date):
            continue
        if sender == "__ME__" or target not in sender.lower():
            continue

        photos.append(
            {
                "date": current_date.strftime("%d/%m/%Y"),
                "sender": sender,
                "photoQid": photo_qid,
            }
        )
    return photos


def _launch_persistent_browser(p, prof: Path, headless: bool, log: Callable[[str], None]):
    """Launch Playwright Chromium, falling back to system Chrome/Edge if Playwright binary is missing."""
    import os

    exe_path = p.chromium.executable_path
    if os.path.exists(exe_path):
        return p.chromium.launch_persistent_context(user_data_dir=str(prof), headless=headless)

    for channel in ("chrome", "msedge"):
        try:
            log(f"Chưa có Chromium của Playwright, thử mở bằng {channel} trên máy...")
            return p.chromium.launch_persistent_context(
                user_data_dir=str(prof), headless=headless, channel=channel
            )
        except Exception:
            continue

    raise RuntimeError(
        "Chưa cài trình duyệt Chromium cho Playwright và không tìm thấy Chrome/Edge. "
        "Hãy chạy run_app.bat hoặc lệnh: python -m playwright install chromium"
    )


def merge_scan_snapshots(snapshots: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Merge DOM snapshots collected top-to-bottom without losing grouped senders or duplicating msgs."""
    merged: list[dict[str, Any]] = []
    seen_msg_keys: set[str] = set()
    last_date_text = ""
    last_sender = ""

    for snap in snapshots:
        cur_date_label = ""
        for item in snap:
            if item.get("kind") == "date":
                cur_date_label = (item.get("text") or "").strip()
                if cur_date_label and cur_date_label != last_date_text:
                    merged.append({"kind": "date", "text": cur_date_label})
                    last_date_text = cur_date_label
                continue

            sender = " ".join((item.get("sender") or "").replace("\u00a0", " ").split())
            if sender:
                last_sender = sender
            else:
                sender = last_sender

            text = (item.get("text") or "").strip()
            time_str = (item.get("time") or "").strip()
            msg_id = (item.get("msgId") or "").strip()
            photo_qid = (item.get("photoQid") or "").strip()
            key = msg_id if msg_id else (photo_qid if photo_qid else f"{cur_date_label}|{time_str}|{sender}|{text}")
            if key in seen_msg_keys:
                continue
            seen_msg_keys.add(key)
            merged.append(
                {
                    "kind": "msg",
                    "msgId": msg_id,
                    "photoQid": photo_qid,
                    "sender": sender,
                    "time": time_str,
                    "text": text,
                }
            )
    return merged


def _wait_for_sync_if_needed(
    page, headless: bool, log: Callable[[str], None], require_empty: bool = False
) -> bool:
    """Detect Zalo Web mobile-sync prompt and wait for user confirmation if present. Returns True if synced."""
    state = page.evaluate(JS_CHECK_SYNC_NEEDED)
    if not (state.get("hasPopup") or state.get("hasSyncBtn")):
        return False

    if headless:
        raise RuntimeError(
            "Zalo Web chưa đồng bộ hết tin nhắn cũ từ điện thoại (đang dừng ở nút 'Đồng bộ ngay'). "
            "Hãy giữ tick 'Hiện trình duyệt' và bấm 'Đồng bộ ngay' trên Zalo điện thoại để tải thêm tin cũ."
        )

    prev_h = page.evaluate(JS_SCROLL_UP_CONTAINER).get("sh", -1)
    if state.get("hasSyncBtn") and not state.get("hasPopup"):
        try:
            page.locator(".tds-bubble-info-ecard__action-wrapper .z--btn--v2").first.click(timeout=5_000)
        except Exception:
            pass

    log(
        "Phát hiện nút 'Đồng bộ ngay' cho tin nhắn cũ hơn: hãy mở Zalo trên điện thoại và bấm 'Đồng bộ ngay' "
        "(đang chờ tối đa 120s)..."
    )
    for _ in range(60):
        page.wait_for_timeout(2000)
        cur = page.evaluate(JS_CHECK_SYNC_NEEDED)
        items = page.evaluate(JS_EXTRACT_SCRIPT)
        cur_h = page.evaluate(JS_SCROLL_UP_CONTAINER).get("sh", -1)
        if not cur.get("hasPopup") and not cur.get("hasSyncBtn") and len(items) > 0:
            log("Đồng bộ tin nhắn thành công! Đang tiếp tục quét báo cáo...")
            return True
        if not cur.get("hasPopup") and cur_h > prev_h and not require_empty:
            log("Đã tải thêm tin nhắn cũ hơn! Đang tiếp tục cuộn...")
            return True

    raise RuntimeError(
        "Hết thời gian chờ đồng bộ tin nhắn cũ từ điện thoại. "
        "Hãy mở 'Kết nối Zalo (QR)', bấm 'Đồng bộ ngay' trên điện thoại rồi thử lại."
    )


def open_qr_login(profile_dir: Path | None = None, log_fn: Callable[[str], None] | None = None) -> None:
    """Open Chromium with persistent profile and keep it open until user finishes QR + mobile sync."""
    from playwright.sync_api import sync_playwright

    prof = Path(profile_dir or DEFAULT_PROFILE_DIR)
    prof.mkdir(parents=True, exist_ok=True)
    log = log_fn or (lambda _msg: None)
    log("Đang mở trình duyệt Zalo Web để quét QR & đồng bộ tin nhắn...")

    with sync_playwright() as p:
        ctx = _launch_persistent_browser(p, prof, headless=False, log=log)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://chat.zalo.me", wait_until="domcontentloaded")
        log("1. Quét mã QR bằng Zalo điện thoại.")
        log("2. Nếu Zalo hỏi đồng bộ tin nhắn, hãy bấm 'Đồng bộ ngay' trên điện thoại và đợi tin nhắn hiện ra.")
        log("3. Chỉ đóng cửa sổ trình duyệt SAU KHI đã thấy tin nhắn trong nhóm hiển thị đầy đủ.")
        try:
            page.wait_for_selector("#conversationListId, .conv-item, [data-id='div_Main_TabMsg']", timeout=180_000)
            log("Đã đăng nhập Zalo! Hãy kiểm tra & đồng bộ tin nhắn trên điện thoại nếu cần, rồi tự đóng trình duyệt khi xong.")
            while len(ctx.pages) > 0:
                try:
                    ctx.pages[0].wait_for_timeout(1000)
                except Exception:
                    break
        except Exception:
            log("Cửa sổ đăng nhập Zalo đã đóng.")
        finally:
            try:
                ctx.close()
            except Exception:
                pass
        log("Đã lưu phiên đăng nhập & dữ liệu đồng bộ Zalo.")


def _download_payment_photos(
    page, photo_items: list[dict[str, Any]], save_dir: Path, log: Callable[[str], None]
) -> list[Path]:
    """Scroll each payer photo into view and extract its decoded image bytes to local PNG files."""
    import base64

    save_dir.mkdir(parents=True, exist_ok=True)
    for old in save_dir.glob("pay_*.png"):
        old.unlink()

    saved: list[Path] = []
    for idx, pitem in enumerate(photo_items, start=1):
        qid = pitem["photoQid"]
        loc = page.locator(f'[data-qid="{qid}"], [id="{qid}"]').first
        if loc.count() == 0:
            continue
        try:
            loc.scroll_into_view_if_needed(timeout=5_000)
            page.wait_for_timeout(800)
            data_url = page.evaluate(
                """async (targetQid) => {
                    const box = document.querySelector(`[data-qid="${targetQid}"]`) || document.getElementById(targetQid);
                    if (!box) return null;
                    const img = box.querySelector('img.zimg-el, img');
                    if (!img || !img.src) return null;
                    const resp = await fetch(img.src);
                    const blob = await resp.blob();
                    return await new Promise((resolve) => {
                        const reader = new FileReader();
                        reader.onloadend = () => resolve(reader.result);
                        reader.readAsDataURL(blob);
                    });
                }""",
                qid,
            )
            if isinstance(data_url, str) and "," in data_url:
                b64_part = data_url.split(",", 1)[1]
                out_file = save_dir / f"pay_{idx}.png"
                out_file.write_bytes(base64.b64decode(b64_part))
                saved.append(out_file)
        except Exception as exc:
            log(f"Không tải được ảnh #{idx}: {exc}")
    return saved


def scrape_zalo_group_with_payments(
    group_name: str,
    worker_name: str,
    start_date: dt.date,
    end_date: dt.date,
    payer_name: str = "",
    payment_images_dir: Path | None = None,
    profile_dir: Path | None = None,
    headless: bool = False,
    log_fn: Callable[[str], None] | None = None,
) -> tuple[list[dict[str, Any]], list[Path]]:
    """Open Zalo Web group, scroll range, and return (filtered_messages, downloaded_payment_photos)."""
    from playwright.sync_api import sync_playwright

    prof = Path(profile_dir or DEFAULT_PROFILE_DIR)
    prof.mkdir(parents=True, exist_ok=True)
    log = log_fn or (lambda _msg: None)

    with sync_playwright() as p:
        ctx = _launch_persistent_browser(p, prof, headless=headless, log=log)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            log("Đang mở Zalo Web...")
            page.goto("https://chat.zalo.me", wait_until="domcontentloaded")
            page.wait_for_selector("#conversationListId, .conv-item, [data-id='div_Main_TabMsg']", timeout=45_000)

            log(f"Đang tìm nhóm '{group_name}'...")
            search_box = page.locator("#contact-search-input, input[placeholder*='Tìm kiếm']").first
            search_box.click()
            search_box.fill(group_name)
            page.wait_for_timeout(1200)

            target_item = page.locator(f"text={group_name}").first
            target_item.click(timeout=10_000)
            page.wait_for_timeout(1500)

            _wait_for_sync_if_needed(page, headless=headless, log=log, require_empty=True)

            log("Đang cuộn chậm lên tới đầu khoảng thời gian đã chọn...")
            prev_height = -1
            stagnant_rounds = 0
            for _ in range(100):
                raw_items = page.evaluate(JS_EXTRACT_SCRIPT)
                dates = [
                    parse_zalo_date_label(x["text"])
                    for x in raw_items
                    if x.get("kind") == "date"
                ]
                valid_dates = [d for d in dates if d is not None]
                if valid_dates and min(valid_dates) < start_date:
                    break

                scroll_info = page.evaluate(JS_SCROLL_UP_CONTAINER)
                if scroll_info.get("x", 0) > 0:
                    page.mouse.move(scroll_info["x"], scroll_info["y"])
                    page.mouse.wheel(0, -1800)
                page.wait_for_timeout(1400)

                cur_height = scroll_info.get("sh", -1)
                if cur_height == prev_height:
                    stagnant_rounds += 1
                    if stagnant_rounds >= 3:
                        if valid_dates and min(valid_dates) >= start_date:
                            state = page.evaluate(JS_CHECK_SYNC_NEEDED)
                            if state.get("hasSyncBtn") or state.get("hasPopup"):
                                log(
                                    f"Zalo Web hiện chỉ có lịch sử từ {min(valid_dates):%d/%m/%Y} trở lại đây "
                                    "(bỏ qua nút 'Đồng bộ ngay' ở trên cùng để không bắt đồng bộ lại)."
                                )
                        break
                else:
                    stagnant_rounds = 0
                    prev_height = cur_height

            log("Đang quét chậm từ trên xuống dưới để không sót tin nhắn...")
            snapshots: list[list[dict[str, Any]]] = []
            for _ in range(80):
                snapshots.append(page.evaluate(JS_EXTRACT_SCRIPT))
                step_info = page.evaluate(JS_STEP_SCROLL_DOWN)
                if step_info.get("atBottom"):
                    break
                page.wait_for_timeout(450)
            snapshots.append(page.evaluate(JS_EXTRACT_SCRIPT))

            raw_items = merge_scan_snapshots(snapshots)
            if not raw_items:
                log_dir = APP_DIR / "logs"
                log_dir.mkdir(exist_ok=True)
                snap = log_dir / "dom_debug.html"
                snap.write_text(page.content(), encoding="utf-8")
                raise RuntimeError(
                    f"Không đọc được tin nhắn nào (có thể Zalo Web đã đổi DOM). Đã lưu snapshot tại: {snap}"
                )

            all_in_range = filter_messages_by_worker_and_date(
                raw_items, worker_name, start_date, end_date, include_context=True
            )
            worker_count = sum(1 for m in all_in_range if m.get("is_worker"))
            log(
                f"Đã lọc được {worker_count} tin nhắn của '{worker_name}' "
                f"(trong tổng {len(all_in_range)} tin ngữ cảnh) từ {start_date:%d/%m/%Y} - {end_date:%d/%m/%Y}."
            )

            downloaded_photos: list[Path] = []
            if payer_name.strip():
                photo_items = filter_payment_photos_by_payer_and_date(raw_items, payer_name, start_date, end_date)
                if photo_items:
                    img_dir = payment_images_dir or (
                        APP_DIR / "logs" / "payment_images" / f"T{end_date.month:02d}_{end_date.year}"
                    )
                    downloaded_photos = _download_payment_photos(page, photo_items, img_dir, log)
                    log(f"Đã tải {len(downloaded_photos)}/{len(photo_items)} ảnh từ '{payer_name}'.")

            return all_in_range, downloaded_photos
        finally:
            ctx.close()


def scrape_zalo_group(
    group_name: str,
    worker_name: str,
    start_date: dt.date,
    end_date: dt.date,
    profile_dir: Path | None = None,
    headless: bool = False,
    log_fn: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    """Open Zalo Web group, scroll back to start_date, and return messages in date range."""
    msgs, _ = scrape_zalo_group_with_payments(
        group_name=group_name,
        worker_name=worker_name,
        start_date=start_date,
        end_date=end_date,
        profile_dir=profile_dir,
        headless=headless,
        log_fn=log_fn,
    )
    return msgs
