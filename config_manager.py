import json
from copy import deepcopy
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent
CONFIG_FILE = APP_DIR / "config.json"
DEFAULT_REPORTS_DIR = APP_DIR / "reports"

DEFAULT_CONFIG: dict[str, Any] = {
    "group_name": "Tùng lavie - HNH",
    "worker_name": "",
    "payer_name": "Anh Nam",
    "output_dir": "",
    "output_filename": "Bao_Cao_Nuoc_Tung_Lavie.xlsx",
    "gemini_api_key": "",
    "gemini_model": "gemini-flash-lite-latest",
    "prices": {
        "Bình Lavie": 60000,
        "Bình Viva": 63000,
        "Bình nước rẻ": 20000,
    },
    "buildings": [
        {
            "name": "14/19 Tô Ngọc Vân",
            "aliases": ["14/19", "14 ngõ 19", "tô ngọc vân", "to ngoc van", "tnv"],
        },
        {
            "name": "2B/25 Tây Hồ",
            "aliases": ["2b/25", "2b 25", "2 ngõ 25", "tây hồ", "tay ho", "2b"],
        },
        {
            "name": "680 Từ Hoa",
            "aliases": ["680", "80 từ hoa", "80 tu hoa", "từ hoa", "tu hoa"],
        },
        {
            "name": "157 Nhật Chiêu",
            "aliases": ["157", "nhật chiêu", "nhat chieu"],
        },
        {
            "name": "2E 32/12 Tô Ngọc Vân",
            "aliases": ["2e", "32/12", "12/32"],
        },
        {
            "name": "128 Vũ Miên",
            "aliases": ["128", "vũ miên", "vu mien"],
        },
    ],
}


def resolve_output_dir(config: dict[str, Any], base_dir: Path | None = None) -> Path:
    """Resolve report output directory portably across machines and drive letters."""
    fallback = (base_dir or APP_DIR) / "reports"
    raw = (config.get("output_dir") or "").strip()
    if not raw:
        return fallback

    candidate = Path(raw)
    if not candidate.is_absolute():
        return (base_dir or APP_DIR) / candidate

    # If configured drive (e.g. E:\ on another PC) doesn't exist, fall back safely to ./reports
    if candidate.drive and not Path(candidate.drive + "\\").exists():
        return fallback
    return candidate


def load_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load config.json and fill missing keys from DEFAULT_CONFIG."""
    path = config_path or CONFIG_FILE
    config = deepcopy(DEFAULT_CONFIG)
    if not path.exists():
        save_config(config, path)
        return config

    try:
        with path.open("r", encoding="utf-8") as f:
            user_cfg = json.load(f)
        if isinstance(user_cfg, dict):
            for key, value in user_cfg.items():
                if key == "prices" and isinstance(value, dict):
                    config["prices"].update(value)
                elif key == "buildings" and isinstance(value, list) and value:
                    config["buildings"] = value
                else:
                    config[key] = value
    except (json.JSONDecodeError, OSError):
        pass
    return config


def save_config(config: dict[str, Any], config_path: Path | None = None) -> None:
    """Persist configuration dictionary to config.json."""
    path = config_path or CONFIG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
