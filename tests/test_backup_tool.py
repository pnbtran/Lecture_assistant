"""Công cụ sao lưu riêng trên máy (_archive/sao_luu.py, không nằm trong Git) phải hợp với khóa của ứng dụng."""
import contextlib
import importlib.util
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import watch

TOOL = ROOT / "_archive/sao_luu.py"


@unittest.skipUnless(TOOL.is_file(), "Không có công cụ sao lưu riêng trên máy này")
class TestBackupTool(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root, self.out = Path(t.name) / "du_an", Path(t.name) / "sao_luu"
        for name in ("_archive", "data/lecture_out", "index"):
            (self.root / name).mkdir(parents=True)
        (self.root / "data/bai.json").write_text('{"text": "лекция"}', "utf-8")
        (self.root / "index/manifest.json").write_text("{}", "utf-8")
        shutil.copyfile(TOOL, self.root / "_archive/sao_luu.py")
        spec = importlib.util.spec_from_file_location("sao_luu_thu", self.root / "_archive/sao_luu.py")
        self.tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.tool)
        self.data = self.root / "data"
        self.addCleanup(watch.release_lock, self.data)

    def backup(self):
        net = MagicMock()                      # ứng dụng thật có thể đang mở ở cổng 8765
        net.socket.return_value.__enter__.return_value.connect_ex.return_value = 1
        with patch.object(self.tool, "socket", net), patch.object(sys, "argv", ["sao_luu.py", str(self.out)]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.tool.main()
        return [p.parent for p in self.out.glob("*/DA_KIEM_TRA.txt")]

    def test_lock_file_left_after_processing_does_not_block(self):
        self.assertTrue(watch.take_lock(self.data))
        watch.release_lock(self.data)
        self.assertTrue(watch.lock_path(self.data).exists())
        done = self.backup()
        self.assertEqual(len(done), 1)
        self.assertEqual((done[0] / "data/bai.json").read_bytes(), (self.data / "bai.json").read_bytes())
        self.assertFalse(watch.lock_path(done[0] / "data").exists())
        self.assertTrue(watch.take_lock(self.data), "sao lưu xong phải trả khóa")

    def test_running_job_blocks_backup(self):
        self.assertTrue(watch.take_lock(self.data))
        with self.assertRaises(SystemExit) as stop:
            self.backup()
        self.assertIn("Đang có tác vụ", str(stop.exception))
        self.assertFalse(self.out.exists())

    def test_backup_holds_the_lock_while_copying(self):
        watch.take_lock(self.data)
        watch.release_lock(self.data)
        copy, seen = self.tool.chep, []

        def spy(a, b):
            seen.append(watch.take_lock(self.data))
            return copy(a, b)
        with patch.object(self.tool, "chep", spy):
            self.backup()
        self.assertTrue(seen)
        self.assertFalse(any(seen))

    def test_never_processed_creates_nothing_in_data(self):
        self.assertEqual(len(self.backup()), 1)
        self.assertFalse(watch.lock_path(self.data).exists())


if __name__ == "__main__":
    unittest.main()
