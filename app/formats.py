"""Catalog of supported formats, codecs and quality options.

Availability of video/audio codecs is filtered at runtime against the encoders
reported by the installed FFmpeg build.
"""

# ---------- Images (Pillow) ----------
IMAGE_FORMATS = [
    {"key": "png",  "ext": ".png",  "name": "PNG",  "lossy": False},
    {"key": "jpg",  "ext": ".jpg",  "name": "JPEG", "lossy": True},
    {"key": "webp", "ext": ".webp", "name": "WebP", "lossy": True},
    {"key": "bmp",  "ext": ".bmp",  "name": "BMP",  "lossy": False},
    {"key": "tiff", "ext": ".tiff", "name": "TIFF", "lossy": False},
    {"key": "gif",  "ext": ".gif",  "name": "GIF",  "lossy": False},
]

IMAGE_FORMAT_KEYS = [f["key"] for f in IMAGE_FORMATS]

# ---------- Video containers ----------
# each: codecs (video), audio codecs, notes
VIDEO_CONTAINERS = {
    "mp4": {
        "ext": ".mp4",
        "name": "MP4",
        "video_codecs": ["libx264", "libx265", "libaom-av1", "mpeg4"],
        "audio_codecs": ["aac", "libmp3lame"],
        "supports_faststart": True,
    },
    "mkv": {
        "ext": ".mkv",
        "name": "MKV (Matroska)",
        "video_codecs": ["libx264", "libx265", "libvpx-vp9", "libaom-av1", "mpeg4"],
        "audio_codecs": ["aac", "libopus", "libvorbis", "flac", "libmp3lame"],
        "supports_faststart": False,
    },
    "webm": {
        "ext": ".webm",
        "name": "WebM",
        "video_codecs": ["libvpx", "libvpx-vp9", "libaom-av1"],
        "audio_codecs": ["libopus", "libvorbis"],
        "supports_faststart": False,
    },
    "mov": {
        "ext": ".mov",
        "name": "MOV (QuickTime)",
        "video_codecs": ["libx264", "libx265", "prores_ks"],
        "audio_codecs": ["aac", "pcm_s16le"],
        "supports_faststart": True,
    },
    "avi": {
        "ext": ".avi",
        "name": "AVI",
        "video_codecs": ["mpeg4", "libx264"],
        "audio_codecs": ["libmp3lame", "pcm_s16le"],
        "supports_faststart": False,
    },
    "gif": {
        "ext": ".gif",
        "name": "GIF (animado)",
        "video_codecs": ["gif"],
        "audio_codecs": [],
        "supports_faststart": False,
    },
}

VIDEO_CONTAINER_KEYS = list(VIDEO_CONTAINERS.keys())

# GPU / hardware encoder alternatives keyed by the CPU codec they replace
GPU_ALTERNATIVES = {
    "libx264": ["h264_nvenc", "h264_amf", "h264_qsv", "h264_vaapi", "h264_vulkan"],
    "libx265": ["hevc_nvenc", "hevc_amf", "hevc_qsv", "hevc_vaapi", "hevc_vulkan"],
    "libaom-av1": ["av1_nvenc", "av1_amf", "av1_qsv", "av1_vaapi", "av1_vulkan"],
    "libvpx-vp9": ["vp9_qsv", "vp9_vaapi"],
}

# Encoders that only work when the matching GPU/driver is actually present.
# The GUI probes these at startup (and caches the result) so it never offers
# e.g. AMF/QSV on an NVIDIA-only machine.
GPU_ENCODERS = {enc for alts in GPU_ALTERNATIVES.values() for enc in alts}


def is_gpu_codec(name):
    return any(k in str(name) for k in ("nvenc", "amf", "qsv", "vaapi", "vulkan"))

# ---------- Audio formats ----------
AUDIO_FORMATS = {
    "mp3":  {"ext": ".mp3",  "name": "MP3",  "codecs": ["libmp3lame"]},
    "aac":  {"ext": ".m4a",  "name": "AAC (M4A)", "codecs": ["aac", "libfdk_aac"]},
    "opus": {"ext": ".opus", "name": "Opus", "codecs": ["libopus"]},
    "ogg":  {"ext": ".ogg",  "name": "Ogg Vorbis", "codecs": ["libvorbis"]},
    "flac": {"ext": ".flac", "name": "FLAC", "codecs": ["flac"]},
    "wav":  {"ext": ".wav",  "name": "WAV (PCM)", "codecs": ["pcm_s16le"]},
    "alac": {"ext": ".m4a",  "name": "ALAC", "codecs": ["alac"]},
}

AUDIO_FORMAT_KEYS = list(AUDIO_FORMATS.keys())

# ---------- Codec display names ----------
CODEC_DISPLAY = {
    "libx264": "H.264 (libx264)",
    "libx265": "H.265 / HEVC (libx265)",
    "libvpx": "VP8 (libvpx)",
    "libvpx-vp9": "VP9 (libvpx-vp9)",
    "libaom-av1": "AV1 (libaom)",
    "mpeg4": "MPEG-4 (Part 2)",
    "prores_ks": "ProRes",
    "gif": "GIF",
    "aac": "AAC",
    "libfdk_aac": "AAC (FDK)",
    "libmp3lame": "MP3 (LAME)",
    "libopus": "Opus",
    "libvorbis": "Vorbis",
    "flac": "FLAC",
    "pcm_s16le": "PCM 16-bit",
    "alac": "ALAC",
    "h264_nvenc": "H.264 (NVIDIA NVENC)",
    "hevc_nvenc": "H.265 (NVIDIA NVENC)",
    "av1_nvenc": "AV1 (NVIDIA NVENC)",
    "h264_amf": "H.264 (AMD AMF)",
    "hevc_amf": "H.265 (AMD AMF)",
    "av1_amf": "AV1 (AMD AMF)",
    "h264_qsv": "H.264 (Intel QSV)",
    "hevc_qsv": "H.265 (Intel QSV)",
    "av1_qsv": "AV1 (Intel QSV)",
    "vp9_qsv": "VP9 (Intel QSV)",
    "h264_vaapi": "H.264 (VAAPI)",
    "hevc_vaapi": "H.265 (VAAPI)",
    "av1_vaapi": "AV1 (VAAPI)",
    "vp9_vaapi": "VP9 (VAAPI)",
    "h264_vulkan": "H.264 (Vulkan)",
    "hevc_vulkan": "H.265 (Vulkan)",
    "av1_vulkan": "AV1 (Vulkan)",
}

# ---------- Presets ----------
SCALE_OPTIONS = ["original", "2160", "1080", "720", "480", "custom"]
FPS_OPTIONS = ["original", "24", "25", "30", "50", "60", "custom"]
AUDIO_BITRATE_OPTIONS = ["64k", "96k", "128k", "160k", "192k", "256k", "320k"]
VIDEO_BITRATE_OPTIONS = ["1M", "2M", "4M", "6M", "8M", "12M", "20M"]
SAMPLE_RATE_OPTIONS = ["original", "22050", "44100", "48000", "96000"]
CHANNEL_OPTIONS = ["original", "mono", "stereo"]
VIDEO_PRESET_OPTIONS = ["ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"]
X264_PROFILES = ["baseline", "main", "high"]
PIXEL_FORMATS = ["yuv420p", "yuv422p", "yuv444p"]
IMAGE_QUALITY_MINMAX = (1, 100)


def filter_available(candidates, available_set):
    return [c for c in candidates if c in available_set]


def container_video_codecs(container, available_encoders):
    info = VIDEO_CONTAINERS.get(container, {})
    cands = list(info.get("video_codecs", []))
    # add GPU alternatives for each CPU codec
    for c in list(cands):
        for g in GPU_ALTERNATIVES.get(c, []):
            if g not in cands:
                cands.append(g)
    return filter_available(cands, available_encoders)


def container_audio_codecs(container, available_encoders):
    info = VIDEO_CONTAINERS.get(container, {})
    cands = info.get("audio_codecs", [])
    return filter_available(cands, available_encoders)


def audio_format_codecs(fmt, available_encoders):
    info = AUDIO_FORMATS.get(fmt, {})
    cands = info.get("codecs", [])
    return filter_available(cands, available_encoders)


def image_ext_for_key(key):
    for f in IMAGE_FORMATS:
        if f["key"] == key:
            return f["ext"]
    return ".png"


def container_ext(container):
    info = VIDEO_CONTAINERS.get(container) or VIDEO_CONTAINERS["mp4"]
    return info["ext"]


def audio_ext(fmt):
    info = AUDIO_FORMATS.get(fmt) or AUDIO_FORMATS["mp3"]
    return info["ext"]
