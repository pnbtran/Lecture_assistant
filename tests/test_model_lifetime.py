"""Test vòng đời Whisper bằng model giả, không dùng mạng hay GPU."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import _helpers
import asr_eval
import lecture_jobs
import lecture_tool as lt
import retranscribe as rt


class ModelLifetime(unittest.TestCase):
    def setUp(self):
        self.cache = self.enterContext(patch.object(lt, "_MODEL_CACHE", {}))
        self.factory = Mock(side_effect=lambda *a, **kw: object())
        self.enterContext(patch.dict(sys.modules, faster_whisper=SimpleNamespace(WhisperModel=self.factory)))
        self.enterContext(patch.object(lt, "setup_cuda_dlls"))
        self.enterContext(patch.object(lt, "log"))
        self.enterContext(patch.object(rt, "free_gpu"))
        self.data = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.args = rt.default_args(device="cpu", model_dir="test")

    def test_reuse_and_switch(self):
        first = lt.get_model(self.args)[0]
        self.assertIs(first, lt.get_model(self.args)[0])
        self.args.model = "tiny"
        self.assertIsNot(first, lt.get_model(self.args)[0])
        self.assertEqual(self.factory.call_count, 2)
        self.assertTrue(all(c.kwargs["local_files_only"] for c in self.factory.call_args_list))
        self.assertEqual(len(self.cache), 1)

    def test_load_failure(self):
        lt.get_model(self.args)
        self.factory.side_effect = RuntimeError
        self.args.threads = 2
        with self.assertRaises(RuntimeError):
            lt.get_model(self.args)
        self.assertFalse(self.cache)

    def test_batch_interrupt(self):
        audio = self.data / "lectures" / "урок.wav"
        audio.parent.mkdir()
        audio.touch()

        def abort(*args):
            lt.get_model(self.args)
            raise KeyboardInterrupt

        with patch.object(lt, "process", abort), self.assertRaises(KeyboardInterrupt):
            lecture_jobs.run(self.data, "test", "vi")
        self.assertFalse(self.cache)

    def test_eval_decode_error(self):
        case = {"problem": "", "id": "a", "audio": "test.wav"}
        with (patch.object(asr_eval, "load_cases", return_value=[case]),
              patch.object(asr_eval, "source", return_value=self.data / "test.wav"),
              patch.object(rt, "default_args", return_value=self.args),
              patch.object(rt, "load_audio", side_effect=OSError),
              patch("runinfo.ResourceMonitor"), self.assertRaises(OSError)):
            asr_eval.run(self.data, ["hien_tai"])
        self.factory.assert_called_once()
        self.assertFalse(self.cache)

    def test_retry_decode_error(self):
        with patch.object(rt, "load_audio", side_effect=OSError), self.assertRaises(OSError):
            rt.run(self.data / "a.segments.jsonl", self.data / "a.wav", 0, 2, args=self.args)
        self.assertFalse(self.cache)

    def test_cli_exit(self):
        audio = self.data / "test.wav"
        audio.touch()
        with (patch.object(sys, "argv", ["lecture_tool.py", str(audio), "--llm", "none"]),
              patch.object(lt, "process", side_effect=lambda *a: lt.get_model(self.args))):
            lt.main()
        self.factory.assert_called_once()
        self.assertFalse(self.cache)

    def test_session_serializes_users(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        started = Event()

        def worker():
            started.set()
            with lt.model_session():
                return bool(self.cache)

        with ThreadPoolExecutor(1) as pool:
            with lt.model_session():
                lt.get_model(self.args)
                result = pool.submit(worker)
                self.assertTrue(started.wait(3))
                self.assertFalse(result.done())
            self.assertFalse(result.result(timeout=3))

    def test_eval_monitor_starts_after_ollama_release(self):
        events = []
        case = {"problem": "", "id": "a", "audio": "a.wav"}
        with (patch.object(asr_eval, "load_cases", return_value=[case]),
              patch.object(rt, "free_gpu", side_effect=lambda: events.append("free")),
              patch("runinfo.ResourceMonitor") as monitor,
              patch.object(lt, "get_model", side_effect=RuntimeError),
              self.assertRaises(RuntimeError)):
            monitor.return_value.__enter__.side_effect = lambda: events.append("monitor")
            asr_eval.run(self.data, ["hien_tai"])
        self.assertEqual(events, ["free", "monitor"])
