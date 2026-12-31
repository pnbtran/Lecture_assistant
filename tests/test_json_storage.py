"""Ghi JSON bằng dữ liệu tổng hợp, có thử khóa tệp thật trên Windows."""
import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import _helpers
import app
import integrity
import review


class Storage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "Dữ liệu thử"
        self.root.mkdir()
        self.path = self.root / "урок.json"
        self.path.write_bytes(b'{"old":1}')
        setting = patch.object(app, "SETTINGS_P", self.root / "settings.json")
        setting.start()
        self.addCleanup(setting.stop)

    def test_fixed_temp_is_untouched(self):
        other = self.path.with_name(self.path.name + ".tmp")
        other.write_bytes(b"keep")
        integrity.write_json(self.path, {"a": "bài"})
        self.assertEqual(other.read_bytes(), b"keep")
        self.assertEqual(json.loads(self.path.read_text("utf-8")), {"a": "bài"})

    def test_flush_failure(self):
        with patch("os.fsync", side_effect=OSError):
            with self.assertRaises(OSError):
                integrity.write_json(self.path, {"new": 1})
        self.assertEqual(self.path.read_bytes(), b'{"old":1}')
        self.assertEqual(list(self.root.iterdir()), [self.path])

    @unittest.skipUnless(os.name == "nt", "Khóa chia sẻ Windows")
    def test_windows_locked_target(self):
        with self.path.open("rb") as held:
            with self.assertRaises(PermissionError):
                integrity.write_json(self.path, {"new": 1})
            self.assertEqual(held.read(), b'{"old":1}')
        self.assertEqual(list(self.root.iterdir()), [self.path])
        integrity.write_json(self.path, {"new": 2})

    def test_two_reviews(self):
        seg = self.root / "test.segments.jsonl"
        barrier = threading.Barrier(2, timeout=5)

        def save(i):
            barrier.wait()
            review.add_try(seg, {"id": i})

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(save, [1, 2]))
        self.assertEqual(sorted(x["id"] for x in review.tries(seg)), [1, 2])

    def test_settings_invalid_kept(self):
        for raw in (b"{", b"[]", b"\xff"):
            app.SETTINGS_P.write_bytes(raw)
            self.assertTrue(app.settings()["auto_process"])
            with self.assertRaises(ValueError):
                app.save_settings(auto_process=False)
            self.assertEqual(app.SETTINGS_P.read_bytes(), raw)

    def test_settings_replace_failure(self):
        app.SETTINGS_P.write_bytes(b'{"keep": 1}')
        with patch("os.replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                app.save_settings(auto_process=False)
        self.assertEqual(app.SETTINGS_P.read_bytes(), b'{"keep": 1}')
        self.assertFalse(list(self.root.glob("*.tmp")))

    def test_two_settings(self):
        app.SETTINGS_P.write_text('{"other": 7}', encoding="utf-8")
        barrier = threading.Barrier(2, timeout=5)

        def save(key):
            barrier.wait()
            app.save_settings(**{key: False})

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(save, ["auto_process", "assignments_auto"]))
        self.assertEqual(app.settings(), {"auto_process": False, "assignments_auto": False, "other": 7})
