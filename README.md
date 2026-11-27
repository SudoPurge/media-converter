# Media Converter

Free, **100% offline** desktop tool to convert **images, videos and audio**
between many formats/codecs, with quality presets and an advanced mode.

- Python 3.10+ + Tkinter (`clam` theme), i18n (pt/en/es)
- Engine: FFmpeg/ffprobe (external binary) + Pillow (images)
- Batch conversion with per-file progress, cancellation and a finish sound
- GPU acceleration (NVENC/AMF/QSV/VAAPI/Vulkan) when available

## Screenshots

![Media Converter](assets/screenshot-main.png)

## Features

- Easy mode: format, quality preset (Minimo / Recomendado / Superior / Original),
  codec, resolution/FPS (video), output folder, GPU toggle, finish sound.
- Advanced mode: codec, container, custom resolution/FPS, CRF/CBR, bitrate, speed
  preset, pixel format, H.264 profile, audio (codec/bitrate/sample rate/channels),
  image (quality/resize/metadata).
- Adaptive UI: only relevant sections are shown per file type (image/audio/video).
- Warning when converting to a resolution/FPS higher than the source (upscale
  without real quality gain).
- Real GPU encoder detection (avoids offering AMF/QSV on NVIDIA-only machines).
- Automatic bitrate normalization (bare numbers become `k`).
- FFmpeg command logging (`CMD:`) for debugging.

## Requirements

- Python 3.10+
- FFmpeg installed and on PATH (https://ffmpeg.org/download.html)
  - Windows: `winget install Gyan.FFmpeg`
  - macOS: `brew install ffmpeg`
  - Linux: `sudo apt install ffmpeg` (or equivalent)

Without FFmpeg, only image conversion works.

## Installation (development)

```bash
cd media-converter
python -m pip install -r requirements.txt
python main.py
```

## Packaging (PyInstaller)

```bash
pip install pyinstaller
pyinstaller --noconfirm --windowed --name "MediaConverter" --add-data "app;app" main.py   # Windows
pyinstaller --noconfirm --windowed --name "MediaConverter" --add-data "app:app" main.py    # macOS/Linux
```

Output in `dist/MediaConverter/`. Automated builds (Windows/macOS/Linux) are
provided by `.github/workflows/build.yml` (triggered by `v*` tags or manually).

## Project layout

See `PLAN.md`.

## License

MIT — see `LICENSE`.
