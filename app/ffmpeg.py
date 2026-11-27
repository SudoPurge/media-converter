"""FFmpeg/ffprobe wrapper: detection, probe, command building, progress."""

import json
import os
import platform
import subprocess
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def _run(cmd, timeout=None):
    try:
        kwargs = {}
        if _NO_WINDOW:
            kwargs["creationflags"] = _NO_WINDOW
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, **kwargs)
        return r.returncode, r.stdout, r.stderr
    except Exception as e:
        return -1, "", str(e)


def version(ffmpeg_path):
    if not ffmpeg_path:
        return ""
    rc, out, err = _run([ffmpeg_path, "-version"], timeout=15)
    text = (out or err or "").splitlines()
    return text[0] if text else ""


def list_encoders(ffmpeg_path):
    """Return set of available encoder names (e.g. libx264)."""
    if not ffmpeg_path:
        return set()
    rc, out, err = _run([ffmpeg_path, "-hide_banner", "-encoders"], timeout=20)
    names = set()
    for line in (out or "").splitlines():
        line = line.strip()
        # lines like: " V..... libx264 ... H.264 / AVC"
        parts = line.split()
        if len(parts) >= 2 and parts[0] and parts[1] and parts[0][0] in "VA D":
            # encoder name is second token
            names.add(parts[1])
    return names


def list_formats(ffmpeg_path):
    if not ffmpeg_path:
        return set()
    rc, out, err = _run([ffmpeg_path, "-hide_banner", "-formats"], timeout=20)
    names = set()
    for line in (out or "").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[0] and parts[0][0] in "D E":
            names.add(parts[1])
    return names


def _find_vaapi_device():
    if os.name == "nt":
        return ""
    for path in ("/dev/dri/renderD128", "/dev/dri/renderD129"):
        if os.path.exists(path):
            return path
    try:
        for name in sorted(os.listdir("/dev/dri")):
            if name.startswith("renderD"):
                return os.path.join("/dev/dri", name)
    except Exception:
        pass
    return ""


def _test_encoder(ffmpeg_path, encoder):
    """Actually encode 3 tiny frames so we know the hardware/driver works."""
    cmd = [
        ffmpeg_path, "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "color=c=black:s=320x240:r=30:d=0.2",
    ]
    if "vaapi" in encoder:
        dev = _find_vaapi_device()
        if not dev:
            return False
        cmd += ["-vaapi_device", dev, "-vf", "format=nv12,hwupload"]
    cmd += ["-pix_fmt", "yuv420p", "-c:v", encoder, "-f", "null", "-"]
    rc, out, err = _run(cmd, timeout=12)
    return rc == 0


def detect_hw_encoders(ffmpeg_path, candidates, cache_path=None, max_age=7 * 24 * 3600):
    """Return the subset of GPU encoders that can actually run on this machine.

    FFmpeg builds advertise NVENC/AMF/QSV/VAAPI/Vulkan regardless of whether
    the matching GPU/driver is installed. A tiny test encode is the only
    reliable check. Results are cached for a week to keep startup fast.
    """
    candidates = set(candidates or [])
    if not ffmpeg_path or not candidates:
        return set()

    key = {
        "ffmpeg": version(ffmpeg_path),
        "platform": platform.platform(),
        "machine": platform.machine(),
    }
    if cache_path and os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if (data.get("key") == key
                    and time.time() - float(data.get("ts", 0)) < max_age):
                return set(data.get("encoders", [])) & candidates
        except Exception:
            pass

    found = set()
    try:
        with ThreadPoolExecutor(max_workers=min(8, len(candidates))) as ex:
            futures = {ex.submit(_test_encoder, ffmpeg_path, enc): enc
                       for enc in sorted(candidates)}
            for fut in as_completed(futures, timeout=25):
                enc = futures[fut]
                try:
                    if fut.result():
                        found.add(enc)
                except Exception:
                    pass
    except Exception:
        pass

    if cache_path:
        try:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump({"key": key, "ts": time.time(),
                           "encoders": sorted(found)}, f, indent=2)
        except Exception:
            pass
    return found


def probe(ffprobe_path, path):
    """Return dict with media info or None on failure."""
    if not ffprobe_path or not os.path.exists(path):
        return None
    cmd = [
        ffprobe_path, "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", path,
    ]
    rc, out, err = _run(cmd, timeout=20)
    if rc != 0 or not out:
        return None
    try:
        data = json.loads(out)
    except Exception:
        return None
    info = {
        "path": path,
        "format": None,
        "duration": 0.0,
        "size": 0,
        "bit_rate": 0,
        "streams": data.get("streams", []),
        "video": None,
        "audio": None,
    }
    fmt = data.get("format", {}) or {}
    info["format"] = fmt.get("format_name")
    try:
        info["duration"] = float(fmt.get("duration", 0) or 0)
    except (ValueError, TypeError):
        info["duration"] = 0.0
    try:
        info["size"] = int(fmt.get("size", 0) or 0)
    except (ValueError, TypeError):
        info["size"] = 0
    try:
        info["bit_rate"] = int(fmt.get("bit_rate", 0) or 0)
    except (ValueError, TypeError):
        info["bit_rate"] = 0

    for s in info["streams"]:
        if s.get("codec_type") == "video" and info["video"] is None:
            info["video"] = s
        elif s.get("codec_type") == "audio" and info["audio"] is None:
            info["audio"] = s
    return info


def media_type(info):
    if info is None:
        return None
    if info.get("video") is not None:
        # could still be image sequence; treat single-frame as image by extension later
        return "video"
    if info.get("audio") is not None:
        return "audio"
    return None


def detect_type_by_ext(path):
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    image_exts = {"png", "jpg", "jpeg", "webp", "bmp", "tiff", "tif", "gif", "ico"}
    video_exts = {"mp4", "mkv", "webm", "mov", "avi", "flv", "wmv", "m4v", "mpg", "mpeg", "ts", "mts", "m2ts", "gif"}
    audio_exts = {"mp3", "aac", "m4a", "opus", "ogg", "oga", "flac", "wav", "wma", "alac", "aiff", "aif"}
    if ext in image_exts:
        return "image"
    if ext in video_exts:
        return "video"
    if ext in audio_exts:
        return "audio"
    return None


def human_size(n):
    if n is None:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def human_duration(sec):
    if not sec:
        return "0:00"
    sec = int(sec)
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def run_ffmpeg(ffmpeg_path, args, duration=0.0, progress_cb=None, cancel_check=None):
    """Run ffmpeg with given args (list). Returns (success: bool, stderr: str).

    ``args`` must contain the input, filters, codecs and the output path (in
    that order). Progress flags are inserted right before the output path.
    """
    if not ffmpeg_path:
        return False, "ffmpeg not found"
    args = list(args or [])
    if not args:
        return False, "empty ffmpeg command"
    cmd = ([ffmpeg_path, "-hide_banner", "-y"] + args[:-1]
           + ["-progress", "pipe:1", "-nostats", args[-1]])
    proc = None
    stderr_lines = deque(maxlen=300)
    try:
        kwargs = {}
        if _NO_WINDOW:
            kwargs["creationflags"] = _NO_WINDOW
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            **kwargs,
        )
    except Exception as e:
        return False, str(e)

    def read_stderr():
        try:
            for line in proc.stderr:
                stderr_lines.append(line)
        except Exception:
            pass

    t = threading.Thread(target=read_stderr, daemon=True)
    t.start()

    last_percent = -1
    try:
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            if line.startswith("out_time_us="):
                try:
                    us = int(line.split("=", 1)[1])
                    if duration and duration > 0:
                        pct = min(99, int((us / 1e6) / duration * 100))
                    else:
                        pct = -1
                    if pct != last_percent and progress_cb:
                        last_percent = pct
                        progress_cb(pct, None)
                except ValueError:
                    pass
            elif line.startswith("progress="):
                if line.split("=", 1)[1].strip() == "end" and progress_cb:
                    progress_cb(100, None)
            if cancel_check and cancel_check():
                try:
                    proc.terminate()
                except Exception:
                    pass
                break
    except Exception:
        pass

    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()

    t.join(timeout=5)
    stderr_text = "".join(stderr_lines)
    success = (proc.returncode == 0)
    if cancel_check and cancel_check():
        return False, "cancelled"
    return success, stderr_text
