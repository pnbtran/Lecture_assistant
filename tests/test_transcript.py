"""Đọc lại lời giảng Nga–Việt: dữ liệu giả, model giả, thư mục tạm."""
import json
import unittest
from unittest.mock import patch

import _helpers
import rag
import transcript

KEY = "динамика/27.11 динамика/27.11 динамика"


def fake_vi(prompt, **kw):
    text = prompt.split("<doan>\n", 1)[1].split("\n</doan>", 1)[0]
    return "Bản dịch thử của đoạn dài tương ứng với câu gốc, giữ đủ ý và số: " + " ".join(c for c in text.split() if c[0].isdigit())


class TestTranscript(unittest.TestCase):
    def setUp(self):
        _helpers.install_fakes(self.addCleanup)
        self.tmp = _helpers.TempDir()
        self.data, _ = _helpers.make_data(self.tmp.__enter__())
        self.addCleanup(self.tmp.__exit__, None, None, None)
        transcript._CACHE.clear()
        transcript.STOP.clear()
        self.seg = self.data / "lecture_out" / (KEY + ".segments.jsonl")
        self.tr = self.data / "lecture_out" / (KEY + ".translation_vi.json")

    def gen(self, fn=fake_vi):
        p = patch.object(rag, "ollama_generate", side_effect=fn)
        self.addCleanup(p.stop)
        return p.start()

    def test_lessons_and_rows(self):
        self.assertEqual({x["id"] for x in transcript.lessons(self.data)}, {KEY, "стромех/механика-пр3/механика-пр3"})
        d = transcript.load(self.data, KEY)
        self.assertEqual([r["start"] for r in d["rows"]], [0, 150, 1900, 2400])
        self.assertIn("Собственная частота", d["rows"][2]["text"])
        self.assertEqual([r["gap"] for r in d["rows"]], [0, 110, 1700, 440])
        self.assertEqual(d["done"], 0)

    def test_unknown_or_unsafe_id(self):
        for key in ("", "../" + KEY, "..\\..\\x", "C:/x", KEY + ".segments.jsonl", "динамика"):
            self.assertIsNone(transcript.load(self.data, key), key)
            with self.assertRaises(ValueError):
                transcript.translate(self.data, key)

    def test_translate_keeps_original_and_resumes(self):
        before = self.seg.read_bytes()
        g = self.gen()
        self.assertEqual(transcript.translate(self.data, KEY)["done"], 4)
        self.assertEqual(g.call_count, 4)
        self.assertEqual(self.seg.read_bytes(), before)
        self.assertEqual(transcript.load(self.data, KEY)["done"], 4)
        transcript.translate(self.data, KEY)
        self.assertEqual(g.call_count, 4)                    # đã dịch rồi thì không gọi model nữa
        transcript.translate(self.data, KEY, only=1)
        self.assertEqual(g.call_count, 5)
        self.assertEqual({k for _, k in rag.discover(self.data)}, {"lecture"})   # bản dịch không lọt vào chỉ mục

    def test_stop_keeps_finished_rows(self):
        def one(prompt, **kw):
            transcript.STOP.set()
            return fake_vi(prompt)
        self.gen(one)
        transcript.translate(self.data, KEY)
        self.assertEqual(transcript.load(self.data, KEY)["done"], 1)

    def test_changed_source_is_untranslated(self):
        self.gen()
        transcript.translate(self.data, KEY)
        s = self.seg.read_text("utf-8").replace("синус равен нулю", "косинус равен нулю")
        self.seg.write_text(s, "utf-8")
        d = transcript.load(self.data, KEY)
        self.assertEqual([bool(r["vi"]) for r in d["rows"]], [True, True, False, True])

    def test_bad_output_not_saved(self):
        for bad in ("", "<doan></doan>", "Собственная частота балки определяется из условия", "tích phân " * 30, "Ngắn."):
            with self.subTest(bad=bad[:20]):
                self.gen(lambda prompt, **kw: bad)
                self.assertEqual(transcript.translate(self.data, KEY, only=2)["failed"], 1)
                self.assertFalse(self.tr.exists())

    def test_corrupt_translation_not_overwritten(self):
        self.tr.write_text("{hỏng", "utf-8")
        g = self.gen()
        with self.assertRaises(ValueError):
            transcript.translate(self.data, KEY)
        self.assertEqual((g.call_count, self.tr.read_text("utf-8")), (0, "{hỏng"))
        d = transcript.load(self.data, KEY)
        self.assertTrue(d["error"] and len(d["rows"]) == 4)

    def test_missing_numbers(self):
        self.assertEqual(transcript.missing_numbers("задание 3,7 и 15 января", "bài 3.7 ngày 15 tháng 1"), [])
        self.assertEqual(transcript.missing_numbers("длина 12 м, сила 5", "chiều dài 21 m, lực 5"), ["12"])


if __name__ == "__main__":
    unittest.main()
