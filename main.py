"""Entry point for the Media Converter desktop app."""

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# HiDPI awareness on Windows (must be set before creating any window)
if os.name == "nt":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

from app.config import ensure_dirs, load  # noqa: E402
ensure_dirs()
cfg = load()

from app.gui import main  # noqa: E402

if __name__ == "__main__":
    main()
