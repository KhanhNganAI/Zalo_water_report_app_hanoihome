import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config_manager import DEFAULT_CONFIG, resolve_output_dir


def test_resolve_output_dir_falls_back_when_empty(tmp_path):
    cfg = dict(DEFAULT_CONFIG, output_dir="")
    assert resolve_output_dir(cfg, base_dir=tmp_path) == tmp_path / "reports"


def test_resolve_output_dir_falls_back_when_drive_missing(tmp_path):
    cfg = dict(DEFAULT_CONFIG, output_dir=r"Z:\NonExistentDrive\Reports")
    assert resolve_output_dir(cfg, base_dir=tmp_path) == tmp_path / "reports"


def test_resolve_output_dir_keeps_existing_drive(tmp_path):
    target = tmp_path / "custom_out"
    cfg = dict(DEFAULT_CONFIG, output_dir=str(target))
    assert resolve_output_dir(cfg, base_dir=tmp_path) == target
