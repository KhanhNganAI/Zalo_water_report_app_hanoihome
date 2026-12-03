import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zalo_scraper import (
    filter_messages_by_worker_and_date,
    filter_payment_photos_by_payer_and_date,
    merge_scan_snapshots,
    parse_zalo_date_label,
)


def test_parse_zalo_date_labels():
    ref = dt.date(2026, 11, 10)
    assert parse_zalo_date_label("Hôm nay", ref) == dt.date(2026, 11, 10)
    assert parse_zalo_date_label("Hôm qua", ref) == dt.date(2026, 11, 9)
    assert parse_zalo_date_label("04/11/2026", ref) == dt.date(2026, 11, 4)
    assert parse_zalo_date_label("25/10", ref) == dt.date(2026, 10, 25)


def test_filter_inherits_sender_and_respects_date_range():
    raw_items = [
        {"kind": "date", "text": "25/10/2026"},
        {"kind": "msg", "sender": "Tùng Lavie", "time": "09:00", "text": "680 10 bình rẻ"},
        {"kind": "date", "text": "04/11/2026"},
        {"kind": "msg", "sender": "Sếp", "time": "08:00", "text": "Gọi nước nhé"},
        {"kind": "msg", "sender": "Tùng Lavie", "time": "09:15", "text": "14/19 10 lavie"},
        {"kind": "msg", "sender": "", "time": "09:16", "text": "2b/25 5 lavie"},
    ]
    filtered = filter_messages_by_worker_and_date(
        raw_items=raw_items,
        worker_name="Tùng Lavie",
        start_date=dt.date(2026, 11, 1),
        end_date=dt.date(2026, 11, 30),
        today=dt.date(2026, 11, 10),
    )
    assert len(filtered) == 2
    assert filtered[0]["date"] == "04/11/2026"
    assert filtered[0]["text"] == "14/19 10 lavie"
    assert filtered[1]["text"] == "2b/25 5 lavie"


def test_filter_matches_tony_pham_partial_or_case_insensitive():
    raw_items = [
        {"kind": "date", "text": "Hôm nay"},
        {"kind": "msg", "sender": "Tony Phạm", "time": "10:00", "text": "680 5 lavie"},
        {"kind": "msg", "sender": "", "time": "10:01", "text": "157 4 bình rẻ"},
        {"kind": "msg", "sender": "Ngọc Khánh", "time": "10:05", "text": "ok em"},
    ]
    today = dt.date(2026, 12, 3)
    filtered = filter_messages_by_worker_and_date(
        raw_items=raw_items,
        worker_name="tony phạm",
        start_date=dt.date(2026, 12, 1),
        end_date=dt.date(2026, 12, 31),
        today=today,
    )
    assert len(filtered) == 2
    assert filtered[0]["sender"] == "Tony Phạm"
    assert filtered[1]["text"] == "157 4 bình rẻ"


def test_filter_handles_nbsp_image_sender_and_me_barrier():
    raw_items = [
        {"kind": "date", "text": "T7 28/11/2026"},
        {"kind": "msg", "sender": "__ME__", "time": "17:44", "text": "em cho a 10 bình nước rẻ tới 80 Từ Hoa nhé."},
        {"kind": "msg", "sender": "", "time": "17:45", "text": "tin nối tiếp của mình"},
        {"kind": "msg", "sender": "Tony\u00a0Phạm", "time": "", "text": ""},
        {"kind": "msg", "sender": "", "time": "15:51", "text": "Anh ơi, em đã giao xong bên 80 từ hoa"},
    ]
    filtered = filter_messages_by_worker_and_date(
        raw_items=raw_items,
        worker_name="Tony Phạm",
        start_date=dt.date(2026, 11, 1),
        end_date=dt.date(2026, 11, 30),
        today=dt.date(2026, 12, 3),
    )
    assert len(filtered) == 1
    assert filtered[0]["sender"] == "Tony Phạm"
    assert filtered[0]["text"] == "Anh ơi, em đã giao xong bên 80 từ hoa"


def test_merge_scan_snapshots_deduplicates_without_losing_order():
    snap1 = [
        {"kind": "date", "text": "T4 05/11/2026"},
        {"kind": "msg", "msgId": "bb_msg_id_1", "sender": "Tony Phạm", "time": "09:00", "text": "14/19 10 lavie"},
        {"kind": "msg", "msgId": "bb_msg_id_2", "sender": "", "time": "09:01", "text": "2b 5 lavie"},
    ]
    snap2 = [
        {"kind": "date", "text": "T4 05/11/2026"},
        {"kind": "msg", "msgId": "bb_msg_id_2", "sender": "", "time": "09:01", "text": "2b 5 lavie"},
        {"kind": "date", "text": "T5 06/11/2026"},
        {"kind": "msg", "msgId": "bb_msg_id_3", "sender": "Tony Phạm", "time": "10:00", "text": "680 10 bình rẻ"},
    ]
    merged = merge_scan_snapshots([snap1, snap2])
    filtered = filter_messages_by_worker_and_date(
        merged,
        worker_name="Tony Phạm",
        start_date=dt.date(2026, 11, 1),
        end_date=dt.date(2026, 11, 30),
        today=dt.date(2026, 12, 3),
    )
    assert len(filtered) == 3
    assert [m["date"] for m in filtered] == ["05/11/2026", "05/11/2026", "06/11/2026"]


def test_filter_payment_photos_by_payer_and_date():
    raw_items = [
        {"kind": "date", "text": "T7 28/11/2026"},
        {"kind": "msg", "photoQid": "q_tony", "sender": "Tony\u00a0Phạm", "time": "15:50", "text": ""},
        {"kind": "msg", "photoQid": "q_nam_1", "sender": "Anh\u00a0Nam", "time": "18:05", "text": ""},
        {"kind": "msg", "photoQid": "q_nam_2", "sender": "", "time": "18:06", "text": ""},
        {"kind": "msg", "photoQid": "", "sender": "__ME__", "time": "18:10", "text": "ok anh"},
    ]
    photos = filter_payment_photos_by_payer_and_date(
        raw_items,
        payer_name="Anh Nam",
        start_date=dt.date(2026, 11, 1),
        end_date=dt.date(2026, 11, 30),
        today=dt.date(2026, 12, 3),
    )
    assert [p["photoQid"] for p in photos] == ["q_nam_1", "q_nam_2"]
