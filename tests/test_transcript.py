"""Đọc lại lời giảng Nga–Việt: dữ liệu giả, model giả, thư mục tạm."""
import json
import unittest
from unittest.mock import patch

import _helpers
import lecture_tool as lt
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

    def test_summary_read_only(self):
        self.assertEqual(transcript.summary(self.data, KEY), {"exists": False})
        self.assertIsNone(transcript.summary(self.data, "../x"))
        f = self.seg.with_name("27.11 динамика.summary.json")
        rep = self.seg.with_name("27.11 динамика.report.md")
        sec = {"start": 0.0, "end": 9, "title": "Mở đầu", "points": [r"$u = \frac{F}{k}$", ""], "admin": "Thi 16/1",
               "terms": [{"term": "резонанс (x)", "explain": "cộng hưởng"}, {"term": "резонанс", "explain": "lặp"}, "rác"]}
        f.write_text(json.dumps({"overview": "Tổng", "takeaways": ["a"], "review_questions": ["q?"],
                                 "sections": [sec, "rác", {"title": "thiếu giờ"}]}, ensure_ascii=False), "utf-8")
        rep.write_text("| Từ khóa | Số lần | Lần đầu |\n|---|---|---|\n| колебание | 39 | 00:01:34 |\n", "utf-8")
        before = f.read_bytes(), rep.read_bytes()
        d = transcript.summary(self.data, KEY)
        self.assertEqual((d["overview"], d["takeaways"], d["questions"]), ("Tổng", ["a"], ["q?"]))
        self.assertEqual([(s["title"], s["points"], s["admin"]) for s in d["sections"]], [("Mở đầu", ["u = F/k"], "Thi 16/1")])
        self.assertEqual([t["term"] for t in d["terms"]], ["резонанс"])
        self.assertEqual(d["keywords"], [{"term": "колебание", "count": 39, "first": 94}])
        self.assertEqual((f.read_bytes(), rep.read_bytes()), before)
        f.write_text("{hỏng", "utf-8")
        self.assertTrue(transcript.summary(self.data, KEY)["error"])

    def test_plain_math(self):
        for src, want in ((r"dạng $u = \frac{F}{k}(1 - \cos(\omega t))$.", "dạng u = F/k(1 - cos(ω t))."),
                          (r"$u_{max} = \sqrt{u^2(\tau) + v^2(\tau)/\omega^2}$", "u_max = √(u²(τ) + v²(τ)/ω²)"),
                          (r"$2 \frac{\sin(\omega T/2)}{\omega T/2}$", "2 (sin(ω T/2))/(ω T/2)"),
                          (r"$B_{max} \approx 2,41$", "B_max ≈ 2,41"), ("giá 5$ và 7", "giá 5$ và 7"), ("không có", "không có")):
            self.assertEqual(transcript.plain_math(src), want)

    def test_odd_translation_items_ignored(self):
        cid = transcript._digest(transcript.load(self.data, KEY)["rows"][0]["text"])
        for item in ('"x"', "5", '{"vi": "a", "numbers": "ab"}'):
            self.tr.write_text('{"items": {"%s": %s}}' % (cid, item), "utf-8")
            self.assertEqual(transcript.load(self.data, KEY)["rows"][0]["numbers"], [])

    def test_latex_inside_json_survives(self):
        """Model viết "\\beta" với một dấu \\ trong JSON: từng bị đọc thành <backspace>eta."""
        good = r"Hệ số $\beta = \frac{\theta}{\omega}$, $\nu_n$, $\tau \to 0$, $\text{omega}=0$"
        want = "Hệ số β = θ/ω, ν_n, τ → 0, ω=0"
        for raw in ('{"a": "%s"}' % good, json.dumps({"a": good}, ensure_ascii=False)):
            self.assertEqual(transcript.plain_math(lt.parse_json(raw)["a"]), want)
        broken = json.loads('{"a": "%s"}' % good.replace("\\omega", "\\\\omega"))["a"]       # dữ liệu cũ đã lưu
        self.assertIn("\b", broken)
        self.assertEqual(transcript.plain_math(broken), want)
        plain = '{"a": "dòng 1\\nu(t) là chuyển vị\\n\\tthụt \\"x\\" C:\\\\new \\u0430"}'
        self.assertEqual(lt.parse_json(plain), json.loads(plain))
        self.assertEqual(lt.mend_tex(json.loads(plain)["a"]), json.loads(plain)["a"])

    def test_missing_numbers(self):
        self.assertEqual(transcript.missing_numbers("задание 3,7 и 15 января", "bài 3.7 ngày 15 tháng 1"), [])
        self.assertEqual(transcript.missing_numbers("длина 12 м, сила 5", "chiều dài 21 m, lực 5"), ["12"])


if __name__ == "__main__":
    unittest.main()
