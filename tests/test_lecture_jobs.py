"""Watcher và web dùng chung quy trình. Chỉ dùng tệp giả trong thư mục tạm."""
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import _helpers
import assignments
import boards
import lecture_tool as lt
import rag
import watch


class WatcherJobs(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name).resolve() / "dữ liệu"
        folder = self.data / "lectures" / "Механика"
        folder.mkdir(parents=True)
        self.audio = folder / "пример.wav"
        self.audio.touch()
        (folder / "other.wav").touch()
        self.output = io.StringIO()
        self.events = []

    def run_once(self, process):
        with (patch.dict(sys.modules, {"app": None}),
              patch.object(sys, "argv", ["watch.py", "--once"]),
              patch.object(rag, "default_data_dir", return_value=self.data),
              patch.object(watch, "pending", return_value=[self.audio]),
              patch.object(lt, "process", side_effect=process) as transcribe,
              patch.object(assignments, "scan", side_effect=lambda p: self.events.append("scan")),
              patch.object(boards, "run", side_effect=lambda p: self.events.append("boards")),
              patch.object(rag, "cmd_index", side_effect=lambda a: self.events.append(a.index)),
              redirect_stdout(self.output)):
            watch.main()
        return transcribe

    def test_once_without_web(self):
        call = self.run_once(lambda p, a: self.events.append((p, a.lang, a.model)))
        call.assert_called_once()
        self.assertEqual(self.events, [(self.audio, "vi", "large-v3"), "scan", "boards",
                                      str(rag.default_index_dir(self.data))])

    def test_disable_assignments(self):
        (self.data / "settings.json").write_text('{"assignments_auto": false}', encoding="utf-8")
        self.run_once(lambda p, a: None)
        self.assertEqual(self.events, ["boards", str(rag.default_index_dir(self.data))])

    def test_failure_unlocks_and_hides_message(self):
        self.run_once(ValueError("secret-lesson"))
        self.assertIn("RuntimeError", self.output.getvalue())
        self.assertNotIn("secret-lesson", self.output.getvalue())
        self.assertIn("boards", self.events)
        self.addCleanup(watch.release_lock, self.data)
        self.assertTrue(watch.take_lock(self.data))

    def test_busy_lock_is_preserved(self):
        self.addCleanup(watch.release_lock, self.data)
        self.assertTrue(watch.take_lock(self.data))
        self.run_once(lambda p, a: None).assert_not_called()
        self.assertFalse(watch.take_lock(self.data))
        self.assertEqual(self.events, [])
