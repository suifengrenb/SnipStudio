# -*- coding: utf-8 -*-
"""SnipStudio 桌面版配置与路径"""
import json
import os
import sys
from pathlib import Path


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


APP_DIR = app_dir()
ICON_FILE = APP_DIR / "snipstudio.ico"

# 若程序所在目录不可写，回退到用户本地应用数据目录
try:
    (APP_DIR / ".write_test").write_text("ok", encoding="utf-8")
    (APP_DIR / ".write_test").unlink()
    DATA_DIR = APP_DIR
except Exception:
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "SnipStudio"
    DATA_DIR.mkdir(parents=True, exist_ok=True)

SHOT_DIR = DATA_DIR / "输出" / "截图"
VIDEO_DIR = DATA_DIR / "输出" / "录屏"
CONFIG_FILE = DATA_DIR / "config.json"

for d in (SHOT_DIR, VIDEO_DIR):
    d.mkdir(parents=True, exist_ok=True)

DEFAULTS = {
    "format": "png",          # png / jpeg
    "jpeg_quality": 92,
    "record_fps": 30,
    "countdown": 3,
    "hotkeys": {"capture": "F1", "record": "F2", "pin": "F3"},
    "auto_save_history": True,
    "auto_copy": True,      # 截屏后自动把原图放进剪贴板
    "smart_name": True,     # 按源窗口标题智能命名
}


def load_settings() -> dict:
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        merged = dict(DEFAULTS)
        merged.update(data)
        merged["hotkeys"] = dict(DEFAULTS["hotkeys"], **data.get("hotkeys", {}))
        return merged
    except Exception:
        return dict(DEFAULTS)


def save_settings(settings: dict) -> None:
    try:
        CONFIG_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def ffmpeg_path():
    local = APP_DIR / "bin" / "ffmpeg.exe"
    if local.exists():
        return str(local)
    if getattr(sys, "frozen", False):
        packed = Path(getattr(sys, "_MEIPASS", "")) / "bin" / "ffmpeg.exe"
        if packed.exists():
            return str(packed)
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def font_path(size: int):
    for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "simsun.ttc"):
        p = Path("C:/Windows/Fonts") / name
        if p.exists():
            try:
                from PIL import ImageFont
                return ImageFont.truetype(str(p), size)
            except Exception:
                pass
    from PIL import ImageFont
    return ImageFont.load_default()
