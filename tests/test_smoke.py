"""Smoke tests for media-converter (stdlib unittest)."""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import config, formats
from app.converter import _normalize_bitrate, _unique_path, _valid_format


class TestNormalizeBitrate(unittest.TestCase):
    def test_bare_number_gets_k(self):
        self.assertEqual(_normalize_bitrate("24000"), "24000k")

    def test_with_unit_unchanged(self):
        self.assertEqual(_normalize_bitrate("128k"), "128k")
        self.assertEqual(_normalize_bitrate("2M"), "2M")

    def test_none_and_empty(self):
        self.assertIsNone(_normalize_bitrate(None))
        self.assertIsNone(_normalize_bitrate(""))


class TestUniquePath(unittest.TestCase):
    def test_returns_original_when_free(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "out.mp4")
            self.assertEqual(_unique_path(p), p)

    def test_appends_counter_when_exists(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "out.mp4")
            open(p, "w").close()
            self.assertEqual(_unique_path(p), os.path.join(d, "out_1.mp4"))


class TestValidFormat(unittest.TestCase):
    def test_image_fallback(self):
        self.assertEqual(_valid_format("image", "nope"), "jpg")

    def test_video_fallback(self):
        self.assertEqual(_valid_format("video", "nope"), "mp4")

    def test_audio_fallback(self):
        self.assertEqual(_valid_format("audio", "nope"), "mp3")


class TestFormats(unittest.TestCase):
    def test_gpu_encoders_subset(self):
        self.assertTrue(formats.GPU_ENCODERS.issubset(set(formats.CODEC_DISPLAY)))

    def test_container_ext_fallback(self):
        self.assertEqual(formats.container_ext("mp4"), ".mp4")
        self.assertEqual(formats.container_ext("does_not_exist"), ".mp4")

    def test_audio_ext_fallback(self):
        self.assertEqual(formats.audio_ext("mp3"), ".mp3")
        self.assertEqual(formats.audio_ext("does_not_exist"), ".mp3")


class TestI18n(unittest.TestCase):
    def test_all_languages_have_core_keys(self):
        from app.i18n import TRANSLATIONS
        core = ["app_title", "convert", "cancel", "status_done", "done_with_errors"]
        for lang, d in TRANSLATIONS.items():
            for k in core:
                self.assertIn(k, d, f"{lang} missing {k}")


if __name__ == "__main__":
    unittest.main()