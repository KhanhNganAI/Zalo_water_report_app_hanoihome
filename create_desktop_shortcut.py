import base64
import ctypes
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

APP_DIR = Path(__file__).resolve().parent
ASSETS_DIR = APP_DIR / "assets"
ICON_PATH = ASSETS_DIR / "app_icon.ico"


def _to_safe_path(path: Path) -> str:
    """Use 8.3 short path when available so WScript.Shell never alters non-ASCII characters."""
    s = str(path)
    if s.isascii():
        return s
    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(s, buf, 1024)
    return buf.value if n > 0 else s


def ensure_icon() -> Path:
    """Generate a clean water-drop themed .ico file if one does not exist."""
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    if ICON_PATH.exists():
        return ICON_PATH

    size = 128
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([8, 8, size - 8, size - 8], radius=24, fill=(31, 78, 120, 255))
    draw.polygon([(64, 24), (94, 72), (64, 102), (34, 72)], fill=(79, 195, 247, 255))
    draw.ellipse([34, 58, 94, 106], fill=(79, 195, 247, 255))
    img.save(ICON_PATH, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128)])
    return ICON_PATH


def create_shortcut() -> Path:
    """Create a Desktop shortcut launching pythonw.exe directly (no CMD window)."""
    icon = ensure_icon()
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    py_exec = pythonw if pythonw.exists() else Path(sys.executable)

    safe_dir = _to_safe_path(APP_DIR)
    safe_main = _to_safe_path(APP_DIR / "main.py")
    safe_icon = _to_safe_path(icon)

    ps_script = (
        "$ErrorActionPreference = 'Stop';\n"
        "$desktop = [Environment]::GetFolderPath('Desktop');\n"
        "$tmpLnk = Join-Path $desktop 'HanoiHome_ZaloWaterReport_tmp.lnk';\n"
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($tmpLnk);\n"
        f"$s.TargetPath = '{py_exec}';\n"
        f"$s.Arguments = '\"{safe_main}\"';\n"
        f"$s.WorkingDirectory = '{safe_dir}';\n"
        f"$s.IconLocation = '{safe_icon}';\n"
        "$s.Save();\n"
        "Write-Output $tmpLnk"
    )
    encoded = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
    res = subprocess.run(
        ["powershell", "-NoProfile", "-EncodedCommand", encoded],
        check=True,
        capture_output=True,
        text=True,
    )
    tmp_path = Path(res.stdout.strip())
    final_path = tmp_path.with_name("Báo Cáo Nước - Tùng Lavie.lnk")
    if final_path.exists():
        final_path.unlink()
    tmp_path.rename(final_path)
    if not final_path.exists():
        raise RuntimeError(f"Không thể tạo shortcut tại {final_path}")
    return final_path


if __name__ == "__main__":
    path = create_shortcut()
    print(f"Đã tạo shortcut Desktop: {path}")
