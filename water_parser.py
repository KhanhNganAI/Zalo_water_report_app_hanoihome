import json
import re
import unicodedata
from typing import Any


def strip_accents(text: str) -> str:
    """Normalize Vietnamese text by removing diacritics and lowercasing."""
    nfkd = unicodedata.normalize("NFKD", text)
    no_marks = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return no_marks.replace("đ", "d").replace("Đ", "D").lower().strip()


def _match_building(line: str, buildings: list[dict[str, Any]]) -> tuple[str | None, str]:
    """Match building name/aliases in a line and return (canonical_name, remaining_text)."""
    norm_line = strip_accents(line)
    best_match: tuple[int, str, str] | None = None

    for b in buildings:
        canonical = b["name"]
        candidates = [canonical] + list(b.get("aliases", []))
        for alias in candidates:
            norm_alias = strip_accents(alias)
            if not norm_alias:
                continue
            pattern = r"(?<![a-z0-9])" + re.escape(norm_alias) + r"(?![a-z0-9])"
            m = re.search(pattern, norm_line)
            if m:
                score = len(norm_alias)
                if best_match is None or score > best_match[0]:
                    # Remove matched span from normalized line so building numbers (e.g. 680, 157, 14/19)
                    # are not mistaken for bottle quantities.
                    rem = norm_line[: m.start()] + " " + norm_line[m.end() :]
                    best_match = (score, canonical, rem)

    if best_match is not None:
        return best_match[1], best_match[2]
    return None, norm_line


DEFAULT_PRICES = {
    "Bình Lavie": 60000,
    "Bình Viva": 63000,
    "Bình nước rẻ": 20000,
}


def _normalize_water_type(kind_raw: str) -> str:
    norm = strip_accents(kind_raw)
    if "viva" in norm:
        return "Bình Viva"
    if any(k in norm for k in ("re", "thuong", "loc")):
        return "Bình nước rẻ"
    return "Bình Lavie"


def _detect_water_type_and_qty(segment: str, allow_generic: bool = True) -> list[tuple[str, int]]:
    """Extract (water_type, quantity) pairs from a building-stripped text segment."""
    results: list[tuple[str, int]] = []
    # Match quantity + optional unit + water type keywords (e.g. "10 bình lavie", "10 viva", "3 bình rẻ")
    item_pattern = re.compile(
        r"(\d{1,4})\s*(?:binh|b)?\s*(?:nuoc\s*)?(lavie|la\s*vie|lavi|viva|nuoc\s*re|binh\s*re|re|thuong|loc)\b"
    )
    matches = list(item_pattern.finditer(segment))
    if matches:
        for m in matches:
            qty = int(m.group(1))
            if qty <= 0:
                continue
            results.append((_normalize_water_type(m.group(2)), qty))
        return results

    if allow_generic:
        generic_match = re.search(r"(\d{1,4})\s*binh\b", segment)
        if generic_match:
            qty = int(generic_match.group(1))
            if qty > 0:
                results.append(("Bình Lavie", qty))
    return results


def _build_record(
    building: str,
    date_str: str,
    water_type: str,
    qty: int,
    raw_text: str,
    prices: dict[str, int],
) -> dict[str, Any]:
    unit_price = int(prices.get(water_type, DEFAULT_PRICES.get(water_type, 60000)))
    label = "bình nước rẻ" if water_type == "Bình nước rẻ" else water_type
    return {
        "toa_nha": building,
        "ngay": date_str,
        "loai_nuoc": water_type,
        "so_luong": qty,
        "cong_viec": f"{qty} {label}",
        "don_gia": unit_price,
        "thanh_tien": qty * unit_price,
        "tin_nhan_goc": raw_text,
        "selected": True,
    }


def parse_messages_regex(messages: list[dict[str, Any]], config: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract water delivery records from worker messages, using prior order messages as context."""
    buildings = config.get("buildings", [])
    prices = config.get("prices", {})
    records: list[dict[str, Any]] = []
    pending_orders: dict[str, list[tuple[str, int]]] = {}

    for msg in messages:
        raw_text = (msg.get("text") or "").strip()
        date_str = (msg.get("date") or "").strip()
        if not raw_text:
            continue

        is_worker = msg.get("is_worker", True)
        # Strip cumulative summary clauses like "Đến hôm nay tổng số bình em đã giao là ..."
        clean_text = re.split(r"đến hôm nay tổng|tổng số bình|tổng tiền đến", raw_text, flags=re.I)[0]

        if not is_worker:
            for part in re.split(r"[\n;]+", clean_text):
                b, rem = _match_building(part.strip(), buildings)
                items = _detect_water_type_and_qty(rem)
                if b and items:
                    pending_orders[b] = items
            continue

        current_building: str | None = None
        for part in re.split(r"[\n;]+", clean_text):
            part = part.strip()
            if not part:
                continue
            matched_building, rem = _match_building(part, buildings)
            if matched_building:
                current_building = matched_building

            items = _detect_water_type_and_qty(rem, allow_generic=False)
            if not items and current_building and current_building in pending_orders:
                # If worker only said "10 bình tại 157" or "đã giao xong bên 80 từ hoa", inherit type/qty from prior order.
                generic = _detect_water_type_and_qty(rem, allow_generic=True)
                if generic:
                    prior_type = pending_orders[current_building][0][0]
                    items = [(prior_type, generic[0][1])]
                    pending_orders.pop(current_building, None)
                elif "giao xong" in strip_accents(part):
                    items = pending_orders.pop(current_building, [])
            elif not items:
                items = _detect_water_type_and_qty(rem, allow_generic=True)

            if not items or not current_building:
                continue

            pending_orders.pop(current_building, None)
            for water_type, qty in items:
                records.append(
                    _build_record(current_building, date_str, water_type, qty, raw_text, prices)
                )

    return records


def _build_gemini_prompt(messages: list[dict[str, Any]], config: dict[str, Any]) -> str:
    buildings_desc = "\n".join(
        f"- {b['name']} (viết tắt: {', '.join(b.get('aliases', []))})"
        for b in config.get("buildings", [])
    )
    prices = config.get("prices", {})
    payload = [
        {
            "index": idx,
            "date": m.get("date", ""),
            "sender": m.get("sender", ""),
            "is_worker": m.get("is_worker", True),
            "text": m.get("text", ""),
        }
        for idx, m in enumerate(messages)
        if (m.get("text") or "").strip()
    ]
    return (
        "Bạn là trợ lý kế toán bóc tách các đơn GIAO BÌNH NƯỚC THỰC TẾ của thợ giao nước (`is_worker: true`) từ lịch sử chat Zalo.\n"
        "Danh sách tòa nhà chuẩn:\n"
        f"{buildings_desc}\n"
        f"Đơn giá mặc định: Bình Lavie (Lavie úp/vòi) = {prices.get('Bình Lavie', 60000)}, "
        f"Bình Viva (nước Viva) = {prices.get('Bình Viva', 63000)}, "
        f"Bình nước rẻ (nước lọc/thường) = {prices.get('Bình nước rẻ', 20000)}.\n\n"
        "Quy tắc BẮT BUỘC:\n"
        "1. Chỉ tính các đơn đã giao do thợ (`is_worker: true`) xác nhận giao xong. KHÔNG tính riêng các tin đặt hàng (`is_worker: false`), chỉ dùng tin đặt hàng làm ngữ cảnh để biết đúng loại nước/số lượng khi thợ báo '10 bình tại 157 Nhật Chiêu' (nếu đơn đặt ngay trước đó ghi '10 bình nước Viva' thì phải ghi loai_nuoc='Bình Viva') hoặc 'đã giao xong bên 80 từ hoa'.\n"
        "2. TUYỆT ĐỐI KHÔNG cộng dồn các câu tổng kết lũy kế kiểu 'Đến hôm nay tổng số bình em đã giao là 20 bình viva, 20 bình nước rẻ...'. Chỉ bóc tách số bình thực tế giao của đơn hôm đó (vd: 'đã giao xong 10 bình tại 157 Nhật Chiêu').\n"
        "3. Nếu thợ báo giao cho ngày hôm qua (vd tin nhắn ngày 02/12 nói 'hôm qua em đã giao...'), ghi ngay là ngày 01/12/2026 nếu hợp lý, hoặc giữ ngày của tin nhắn.\n"
        "4. Bỏ qua các tin trò chuyện thông thường không báo giao đơn nào ('ok anh', 'nhờ bác chuyển khoản', 'dạ vâng mai em giao').\n"
        "5. Nếu tin nhắn nhắc tòa nhà mới ngoài danh sách trên, giữ nguyên tên tòa nhà đó.\n"
        "6. Trả về JSON array, mỗi phần tử có đúng các khóa: "
        "toa_nha, ngay (DD/MM/YYYY), loai_nuoc (một trong 3 giá trị: 'Bình Lavie', 'Bình Viva', 'Bình nước rẻ'), "
        "so_luong (số nguyên > 0), tin_nhan_goc.\n\n"
        f"Lịch sử hội thoại theo thời gian:\n{json.dumps(payload, ensure_ascii=False)}"
    )


def parse_messages_gemini(messages: list[dict[str, Any]], config: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract water delivery records using Google Gemini API."""
    from google import genai
    from google.genai import types

    api_key = (config.get("gemini_api_key") or "").strip()
    if not api_key:
        raise ValueError("Missing Gemini API key")

    non_empty = [m for m in messages if (m.get("text") or "").strip()]
    if not non_empty:
        return []

    client = genai.Client(api_key=api_key)
    preferred = (config.get("gemini_model") or "gemini-flash-lite-latest").strip()
    candidates = list(
        dict.fromkeys(
            [
                preferred,
                "gemini-flash-lite-latest",
                "gemini-3.1-flash-lite-preview",
                "gemini-flash-latest",
                "gemini-3-flash-preview",
            ]
        )
    )
    prompt = _build_gemini_prompt(non_empty, config)

    response = None
    last_err: Exception | None = None
    for model_name in candidates:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1,
                ),
            )
            break
        except Exception as exc:
            last_err = exc
            err_s = str(exc)
            if any(k in err_s for k in ("404", "NOT_FOUND", "503", "UNAVAILABLE", "429")):
                continue
            raise
    if response is None:
        raise last_err or RuntimeError("Gemini API call failed")
    raw_json = (response.text or "").strip()
    parsed = json.loads(raw_json)
    if not isinstance(parsed, list):
        raise ValueError("Gemini output is not a JSON list")

    prices = config.get("prices", {})
    buildings = config.get("buildings", [])
    records: list[dict[str, Any]] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        qty = int(item.get("so_luong") or 0)
        if qty <= 0:
            continue
        raw_building = str(item.get("toa_nha") or "").strip()
        canonical, _ = _match_building(raw_building, buildings)
        building = canonical or raw_building
        if not building:
            continue
        raw_type = str(item.get("loai_nuoc") or "Bình Lavie")
        water_type = _normalize_water_type(raw_type)
        date_str = str(item.get("ngay") or "").strip()
        raw_text = str(item.get("tin_nhan_goc") or "").strip()
        records.append(_build_record(building, date_str, water_type, qty, raw_text, prices))

    return records


def parse_pasted_chat_text(
    raw_text: str,
    default_date_str: str,
    default_year: int | None = None,
    worker_name: str = "Tony Phạm",
) -> list[dict[str, Any]]:
    """Convert manually pasted chat lines (with optional per-line dates) into structured message dicts."""
    if default_year is None:
        m_y = re.search(r"(\d{4})", default_date_str)
        default_year = int(m_y.group(1)) if m_y else 2026

    current_date = default_date_str.strip()
    date_line_re = re.compile(
        r"^(?:ngày\s*)?(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?(?:\s*[:\-–,]\s*(.*))?$",
        re.I,
    )
    time_only_re = re.compile(r"^\d{1,2}:\d{2}(?:\s+\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)?$")
    messages: list[dict[str, Any]] = []

    for raw_line in (raw_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if worker_name and line.lower() == worker_name.strip().lower():
            continue
        if time_only_re.match(line):
            continue

        m = date_line_re.match(line)
        if m:
            day, month = int(m.group(1)), int(m.group(2))
            year_raw = m.group(3)
            year = int(year_raw) if year_raw else default_year
            if year < 100:
                year += 2000
            if 1 <= month <= 12 and 1 <= day <= 31:
                current_date = f"{day:02d}/{month:02d}/{year:04d}"
                rest = (m.group(4) or "").strip()
                if not rest:
                    continue
                line = rest

        messages.append(
            {
                "date": current_date,
                "time": "",
                "sender": worker_name,
                "is_worker": True,
                "text": line,
            }
        )
    return messages


def extract_transfer_amounts_from_images(
    image_paths: list[Any], config: dict[str, Any]
) -> tuple[list[Any], list[int]]:
    """Filter bank-transfer receipt images via Gemini Vision and extract VND amounts when API key is set."""
    if not image_paths:
        return [], []

    api_key = (config.get("gemini_api_key") or "").strip()
    if not api_key:
        return list(image_paths), []

    try:
        from pathlib import Path
        from PIL import Image
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        preferred = (config.get("gemini_model") or "gemini-flash-lite-latest").strip()
        candidates = list(dict.fromkeys([preferred, "gemini-flash-lite-latest", "gemini-3.1-flash-lite-preview"]))

        kept_paths: list[Any] = []
        amounts: list[int] = []
        prompt = (
            "Kiểm tra ảnh này có phải biên lai / màn hình chuyển khoản thanh toán ngân hàng không. "
            "Trả về JSON object có đúng 2 khóa: is_transfer (true/false), amount_vnd (số nguyên tiền VNĐ, 0 nếu không đọc được)."
        )

        for img_path in image_paths:
            pil_img = Image.open(Path(img_path))
            resp = None
            for model_name in candidates:
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=[prompt, pil_img],
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            temperature=0.0,
                        ),
                    )
                    break
                except Exception as exc:
                    if any(k in str(exc) for k in ("404", "NOT_FOUND", "503", "UNAVAILABLE", "429")):
                        continue
                    raise
            if resp is None:
                kept_paths.append(img_path)
                continue
            data = json.loads((resp.text or "{}").strip())
            if data.get("is_transfer", True):
                kept_paths.append(img_path)
                amt = int(data.get("amount_vnd") or 0)
                if amt > 0:
                    amounts.append(amt)

        return kept_paths, amounts
    except Exception:
        return list(image_paths), []


def parse_messages(messages: list[dict[str, Any]], config: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    """Parse messages via Gemini API if configured, falling back to regex on missing key or error."""
    api_key = (config.get("gemini_api_key") or "").strip()
    if api_key:
        try:
            records = parse_messages_gemini(messages, config)
            return records, "gemini"
        except Exception:
            pass
    return parse_messages_regex(messages, config), "regex"
