"""Persistent settings and paths for the Media Converter app."""

import json
import os
import shutil

import sys as _sys
if getattr(_sys, "frozen", False):
    PROJECT_ROOT = os.path.dirname(os.path.abspath(_sys.executable))
else:
    PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
LOG_FILE = os.path.join(DATA_DIR, "converter.log")

os.makedirs(DATA_DIR, exist_ok=True)

CONFIG_FILE = os.path.join(DATA_DIR, "config.json")

DEFAULTS = {
    "app_language": "",
    "output_dir": "",
    "overwrite": False,
    "suffix": "_converted",
    "threads": 2,
    "keep_structure": False,
    "advanced_mode": False,
    "last_format": {"image": "jpg", "video": "mp4", "audio": "mp3"},
    "last_quality": "Recomendado",
    "advanced": {},
    "ffmpeg_path": "",
    "first_run_done": False,
    "sound_on_finish": True,
    "use_gpu": True,
    "image_format": "jpg",
    "video_container": "mp4",
    "audio_format": "mp3",
    "basic_scale": None,
    "basic_fps": None,
    "image_quality_basic": 85,
    "image_resize_basic": 1.0,
    "remove_metadata_basic": False,
    "optimize_basic": True,
    "progressive_basic": False,
}

# Quality presets (basic mode). Advanced mode overrides individual fields.
QUALITY_PRESETS = {
    "Minimo": {
        "video": {"crf": 28, "preset": "fast", "scale": "720", "fps": 30, "vbitrate": None, "abitrate": "96k"},
        "audio": {"bitrate": "96k", "sample_rate": None, "channels": None},
        "image": {"quality": 60, "resize": 0.75},
    },
    "Recomendado": {
        "video": {"crf": 23, "preset": "medium", "scale": "1080", "fps": 30, "vbitrate": None, "abitrate": "128k"},
        "audio": {"bitrate": "128k", "sample_rate": None, "channels": None},
        "image": {"quality": 80, "resize": 1.0},
    },
    "Superior": {
        "video": {"crf": 18, "preset": "slow", "scale": "1080", "fps": 60, "vbitrate": None, "abitrate": "192k"},
        "audio": {"bitrate": "192k", "sample_rate": None, "channels": None},
        "image": {"quality": 92, "resize": 1.0},
    },
    "Original": {
        "video": {"crf": 15, "preset": "veryslow", "scale": "original", "fps": "original", "vbitrate": None, "abitrate": "256k"},
        "audio": {"bitrate": "256k", "sample_rate": None, "channels": None},
        "image": {"quality": 98, "resize": 1.0},
    },
}
QUALITY_ORDER = ["Minimo", "Recomendado", "Superior", "Original"]


def ensure_dirs():
    os.makedirs(DATA_DIR, exist_ok=True)


ensure_dirs()


def load() -> dict:
    try:
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            merged = dict(DEFAULTS)
            merged.update(data or {})
            # merge nested dicts shallowly
            for k in ("last_format", "advanced"):
                if isinstance(data.get(k), dict):
                    merged[k] = {**DEFAULTS.get(k, {}), **data[k]}
            return merged
    except Exception:
        pass
    return dict(DEFAULTS)


def save(cfg: dict) -> None:
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def find_ffmpeg(cfg=None) -> str:
    """Return path to ffmpeg binary or '' if not found."""
    if cfg and cfg.get("ffmpeg_path") and os.path.exists(cfg["ffmpeg_path"]):
        return cfg["ffmpeg_path"]
    # env override
    env = os.environ.get("FFMPEG_PATH")
    if env and os.path.exists(env):
        return env
    # standard PATH
    found = shutil.which("ffmpeg")
    if found:
        return found
    # common install locations
    candidates = []
    if os.name == "nt":
        import glob as _glob
        for pattern in (
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages",
                         "Gyan.FFmpeg_*", "ffmpeg-*", "bin", "ffmpeg.exe"),
            r"C:\ffmpeg\bin\ffmpeg.exe",
            os.path.join(os.environ.get("ProgramFiles", ""), "ffmpeg", "bin", "ffmpeg.exe"),
        ):
            candidates += _glob.glob(pattern)
    else:
        candidates += ["/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg",
                       "/usr/bin/ffmpeg"]
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return ""


def find_ffprobe(cfg=None) -> str:
    if cfg and cfg.get("ffmpeg_path"):
        d = os.path.dirname(cfg["ffmpeg_path"])
        cand = os.path.join(d, "ffprobe.exe" if os.name == "nt" else "ffprobe")
        if os.path.exists(cand):
            return cand
    # try next to a discovered ffmpeg
    ff = find_ffmpeg(cfg)
    if ff:
        d = os.path.dirname(ff)
        cand = os.path.join(d, "ffprobe.exe" if os.name == "nt" else "ffprobe")
        if os.path.exists(cand):
            return cand
    env = os.environ.get("FFPROBE_PATH")
    if env and os.path.exists(env):
        return env
    return shutil.which("ffprobe") or ""
