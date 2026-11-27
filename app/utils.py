"""Small helpers."""

import os


def human_size(n):
    if n is None:
        return ""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def human_duration(sec):
    try:
        sec = int(sec or 0)
    except (TypeError, ValueError):
        return "0:00"
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def safe_filename(name):
    bad = '<>:"/\\|?*'
    for ch in bad:
        name = name.replace(ch, "_")
    return name


def play_done_sound():
    """Play a subtle notification sound (best-effort, cross-platform)."""
    try:
        import sys
        if sys.platform == "win32":
            import winsound
            # short, soft double-beep
            winsound.Beep(880, 120)
            winsound.Beep(1175, 160)
        elif sys.platform == "darwin":
            import os
            os.system("afplay /System/Library/Sounds/Glass.aiff >/dev/null 2>&1 &")
        else:
            # Linux: try paplay, then console bell
            import os
            if os.system("paplay /usr/share/sounds/freedesktop/stereo/complete.oga >/dev/null 2>&1") != 0:
                print("\a", end="", flush=True)
    except Exception:
        try:
            print("\a", end="", flush=True)
        except Exception:
            pass
