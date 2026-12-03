import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config_manager import DEFAULT_CONFIG
from water_parser import parse_messages, parse_messages_regex, parse_pasted_chat_text


def test_parse_single_lavie_message():
    msgs = [
        {"date": "04/11/2026", "time": "09:15", "sender": "Tùng Lavie", "text": "14/19 10 bình lavie"},
    ]
    records = parse_messages_regex(msgs, DEFAULT_CONFIG)
    assert len(records) == 1
    r = records[0]
    assert r["toa_nha"] == "14/19 Tô Ngọc Vân"
    assert r["ngay"] == "04/11/2026"
    assert r["loai_nuoc"] == "Bình Lavie"
    assert r["so_luong"] == 10
    assert r["don_gia"] == 60000
    assert r["thanh_tien"] == 600000
    assert r["cong_viec"] == "10 Bình Lavie"


def test_parse_multiple_buildings_and_cheap_water():
    msgs = [
        {
            "date": "05/11/2026",
            "time": "14:20",
            "sender": "Tùng Lavie",
            "text": "2b/25 tây hồ 10 lavie\n680 từ hoa 10 bình rẻ",
        }
    ]
    records = parse_messages_regex(msgs, DEFAULT_CONFIG)
    assert len(records) == 2

    assert records[0]["toa_nha"] == "2B/25 Tây Hồ"
    assert records[0]["loai_nuoc"] == "Bình Lavie"
    assert records[0]["so_luong"] == 10
    assert records[0]["thanh_tien"] == 600000

    assert records[1]["toa_nha"] == "680 Từ Hoa"
    assert records[1]["loai_nuoc"] == "Bình nước rẻ"
    assert records[1]["so_luong"] == 10
    assert records[1]["don_gia"] == 20000
    assert records[1]["thanh_tien"] == 200000


def test_parse_ignores_non_delivery_chatter():
    msgs = [
        {"date": "06/11/2026", "time": "08:00", "sender": "Tùng Lavie", "text": "Ok sếp em đang đi giao ạ"},
        {"date": "06/11/2026", "time": "08:05", "sender": "Tùng Lavie", "text": "Tí nữa em qua 157 nhé"},
    ]
    records = parse_messages_regex(msgs, DEFAULT_CONFIG)
    assert records == []


def test_parse_inherits_building_across_lines():
    msgs = [
        {
            "date": "07/11/2026",
            "time": "10:00",
            "sender": "Tùng Lavie",
            "text": "TNV:\n5 lavie\n3 bình rẻ",
        }
    ]
    records = parse_messages_regex(msgs, DEFAULT_CONFIG)
    assert len(records) == 2
    assert records[0]["toa_nha"] == "14/19 Tô Ngọc Vân"
    assert records[0]["so_luong"] == 5
    assert records[1]["toa_nha"] == "14/19 Tô Ngọc Vân"
    assert records[1]["loai_nuoc"] == "Bình nước rẻ"
    assert records[1]["so_luong"] == 3


def test_parse_messages_falls_back_when_no_api_key():
    msgs = [
        {"date": "08/11/2026", "time": "11:00", "sender": "Tùng Lavie", "text": "157 nhật chiêu 4 lavie"},
    ]
    cfg = dict(DEFAULT_CONFIG)
    cfg["gemini_api_key"] = ""
    records, mode = parse_messages(msgs, cfg)
    assert mode == "regex"
    assert len(records) == 1
    assert records[0]["toa_nha"] == "157 Nhật Chiêu"
    assert records[0]["thanh_tien"] == 240000


def test_parse_ignores_cumulative_summary_sentence():
    msgs = [
        {
            "date": "27/11/2026",
            "time": "16:20",
            "sender": "Tony Phạm",
            "is_worker": True,
            "text": (
                "Anh ơi, em đã giao xong 10 bình tại 157 Nhật Chiêu. "
                "Đến hôm nay tổng số bình em đã giao là. 20 bình viva nhân 63n , "
                "20 bình nước rẻ nhân 20n , thành tiền là 1 tr 660 ngàn ạ."
            ),
        }
    ]
    records = parse_messages_regex(msgs, DEFAULT_CONFIG)
    assert len(records) == 1
    assert records[0]["toa_nha"] == "157 Nhật Chiêu"
    assert records[0]["so_luong"] == 10


def test_parse_uses_prior_order_context_when_worker_confirms_without_qty():
    msgs = [
        {
            "date": "27/11/2026",
            "time": "17:44",
            "sender": "Tôi",
            "is_worker": False,
            "text": "@Tony Phạm em cho a 10 bình nước rẻ tới 80 Từ Hoa nhé.",
        },
        {
            "date": "28/11/2026",
            "time": "15:51",
            "sender": "Tony Phạm",
            "is_worker": True,
            "text": "Anh ơi, em đã giao xong bên 80 từ hoa tổng tiền đến hiện tại là 1 triệu 860 ngàn ạ.",
        },
    ]
    cfg = dict(DEFAULT_CONFIG)
    cfg["buildings"] = [
        {"name": "680 Từ Hoa", "aliases": ["680", "80 từ hoa", "từ hoa"]},
    ]
    records = parse_messages_regex(msgs, cfg)
    assert len(records) == 1
    assert records[0]["toa_nha"] == "680 Từ Hoa"
    assert records[0]["loai_nuoc"] == "Bình nước rẻ"
    assert records[0]["so_luong"] == 10
    assert records[0]["thanh_tien"] == 200000


def test_parse_viva_direct_and_from_order_context():
    msgs = [
        {
            "date": "27/11/2026",
            "time": "16:56",
            "sender": "Tôi",
            "is_worker": False,
            "text": "@Tony Phạm Em chở cho a 10 bình nước Viva tới 157 Nhật Chiêu nhé.",
        },
        {
            "date": "27/11/2026",
            "time": "16:20",
            "sender": "Tony Phạm",
            "is_worker": True,
            "text": "Anh ơi, em đã giao xong 10 bình tại 157 Nhật Chiêu.",
        },
        {
            "date": "29/11/2026",
            "time": "10:00",
            "sender": "Tony Phạm",
            "is_worker": True,
            "text": "14/19 5 bình viva",
        },
    ]
    records = parse_messages_regex(msgs, DEFAULT_CONFIG)
    assert len(records) == 2
    assert records[0]["toa_nha"] == "157 Nhật Chiêu"
    assert records[0]["loai_nuoc"] == "Bình Viva"
    assert records[0]["don_gia"] == 63000
    assert records[0]["thanh_tien"] == 630000

    assert records[1]["toa_nha"] == "14/19 Tô Ngọc Vân"
    assert records[1]["loai_nuoc"] == "Bình Viva"
    assert records[1]["cong_viec"] == "5 Bình Viva"
    assert records[1]["thanh_tien"] == 315000


def test_parse_pasted_chat_text_single_and_multi_date():
    raw = (
        "Em giao 10 bình lavie ở 14/19 nhé\n"
        "05/11/2026: Em giao 5 bình viva qua 157 Nhật Chiêu\n"
        "6/11\n"
        "680 Từ Hoa 8 bình rẻ\n"
    )
    msgs = parse_pasted_chat_text(raw, default_date_str="04/11/2026", default_year=2026, worker_name="Tony Phạm")
    assert len(msgs) == 3
    assert msgs[0]["date"] == "04/11/2026"
    assert msgs[1]["date"] == "05/11/2026"
    assert msgs[2]["date"] == "06/11/2026"

    recs = parse_messages_regex(msgs, DEFAULT_CONFIG)
    assert len(recs) == 3
    assert recs[0]["toa_nha"] == "14/19 Tô Ngọc Vân"
    assert recs[0]["thanh_tien"] == 600000
    assert recs[1]["toa_nha"] == "157 Nhật Chiêu"
    assert recs[1]["loai_nuoc"] == "Bình Viva"
    assert recs[1]["thanh_tien"] == 315000
    assert recs[2]["toa_nha"] == "680 Từ Hoa"
    assert recs[2]["loai_nuoc"] == "Bình nước rẻ"
    assert recs[2]["thanh_tien"] == 160000
