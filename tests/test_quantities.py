"""Đọc số liệu (Nga/Việt/LaTeX) và cảnh báo số liệu của thẻ ôn tập. Câu tổng hợp, không lấy từ bài giảng thật."""
import json
import math
import unittest

import _helpers
import exam
import quantities as qt
import study
import transcript
import verification as vf

HZ, PA, M = (("T", -1),), (("L", -1), ("M", 1), ("T", -2)), (("L", 1),)


def one(text):
    q = qt.quantities(text)
    assert len(q) == 1, (text, q)
    return q[0]


class TestReading(unittest.TestCase):
    def test_russian_number_words(self):
        for text, want in (("двадцать пять", 25), ("двадцати пяти", 25), ("двадцатью пятью", 25), ("сорок", 40),
                           ("девяносто шесть", 96), ("триста восемьдесят четыре", 384), ("тысяча двести", 1200),
                           ("сто двадцать пять тысяч", 125000), ("два миллиона", 2e6), ("ноль", 0),
                           ("двенадцать целых пять десятых", 12.5), ("ноль целых две сотых", 0.02),
                           ("две целых и пять тысячных", 2.005), ("два и пять десятых", 2.5), ("пять десятых", 0.5),
                           ("два с половиной", 2.5), ("полтора", 1.5), ("половина", 0.5), ("три четверти", 0.75),
                           ("одна вторая", 0.5), ("две трети", 2 / 3), ("двадцать пятого", 25), ("трёхсот", 300)):
            with self.subTest(text):
                self.assertTrue(math.isclose(one(text).values[0], want, abs_tol=1e-9))

    def test_words_that_are_not_one_number(self):
        self.assertEqual([q.values[0] for q in qt.quantities("один, два, три")], [1, 2, 3])
        self.assertEqual([q.values[0] for q in qt.quantities("пять шесть")], [5, 6])
        self.assertEqual(qt.quantities("стойка столб семья сотрудник пятно"), [])
        self.assertEqual(qt.spell_to_digits("Частота равна двадцати пяти герцам."), "Частота равна 25 герцам.")

    def test_decimal_comma_and_groups(self):
        for text, want in (("0,025", (0.025,)), ("0.025", (0.025,)), ("12,5", (12.5,)), ("1 200", (1200,)),
                           ("1\u00a0200\u00a0000", (1200000,)), ("1.234,5", (1234.5,)), ("1,234.5", (1234.5,)),
                           ("1.000", (1, 1000)), ("$2{,}1$", (2.1,))):
            with self.subTest(text):
                self.assertEqual(one(text).values, want)
        self.assertEqual(qt.quantities("16.01.2026"), [])

    def test_units(self):
        pairs = (("25 Hz", "двадцать пять герц"), ("25 Гц", "25 hertz"), ("25 mm", "0,025 м"), ("25 mm", "2,5 сантиметра"),
                 ("210 GPa", "двести десять гигапаскалей"), ("210 GPa", "2,1·10^11 Па"), ("210 GPa", "2.1 × 10⁵ МПа"),
                 ("10 N/mm²", "десять мегапаскалей"), ("30 kN/m", "тридцать килоньютон на метр"), ("3 kN/m2", "3 кПа"),
                 ("10 kN·m", "10 кН·м"), ("9,81 m/s²", "9,81 м/с^2"), ("5 giây", "пять секунд"), ("5 с.", "5 s"),
                 ("30°", "тридцать градусов"), ("180°", "3,141592653589793 рад"), ("50 %", "пятьдесят процентов"),
                 ("3 lần", "в три раза"), ("2 tấn", "две тонны"), ("60 vòng/phút", "60 оборотов в минуту"),
                 ("210 GPa", "двести десять гпа"))
        for a, b in pairs:
            with self.subTest(a=a, b=b):
                x, y = one(a), one(b)
                self.assertEqual(x.dim, y.dim)
                self.assertTrue(x.same_value(y))
        self.assertNotEqual(one("30 kN").dim, one("30 kN/m").dim)
        self.assertIsNone(one("равна 5 с учётом веса").dim)            # «с» là giới từ
        self.assertIsNone(one("dài 2N").dim)                            # 2N: N là biến
        self.assertIsNone(one("25 độ cứng").dim)

    def test_shared_unit(self):
        for text in ("10–15 Hz", "от десяти до пятнадцати герц", "từ 10 đến 15 Hz", "десять и пятнадцать герц"):
            self.assertEqual([(q.values[0], q.dim) for q in qt.quantities(text)], [(10, HZ), (15, HZ)], text)

    def test_formulas(self):
        self.assertEqual([(q.values[0], q.power) for q in qt.quantities(r"$M=\frac{ql^2}{8}$")], [(2, True), (8, False)])
        q = one(r"$E = 2{,}1\cdot 10^{11}\text{ Pa}$")
        self.assertEqual((q.dim, q.formula), (PA, True))
        self.assertTrue(math.isclose(q.values[0], 2.1e11))
        self.assertEqual(one(r"$x_{12} = 7$").values, (7,))              # chỉ số dưới không phải số liệu
        self.assertEqual(one(r"$\frac{5}{384}$").parts, (5, 384))
        self.assertEqual(one(r"$l = 3m$").dim, None)                     # trong công thức chữ cái là biến
        self.assertEqual(one("два на десять в пятой степени").values, (2e5,))
        self.assertTrue(math.isclose(one("шесть на десять в минус третьей").values[0], 6e-3))

    def test_references_and_numbering_skipped(self):
        for text in ("xem hình 3.7", "công thức (2.5)", "nguồn [3]", "1) khái niệm", "1. Khái niệm\n2. Ví dụ", "bước 4", ""):
            self.assertEqual(qt.quantities(text), [], text)

    def test_odd_input_does_not_crash_or_hang(self):
        for text in ("$", "$$", "$\\frac{", "10^", "10^999999999", "1/0", "9" * 400, "9" * 400 + " пять десятых", "10^" + "9" * 5000, "пять " * 2000, "1 " * 3000, "((((" * 500,
                     "\x01\x02\x03 5", "5 " + "м·" * 500, "5 м^99999"):
            qt.quantities(text)


class TestCheck(unittest.TestCase):
    def st(self, *a):
        r = vf.check_quantities(*a)
        return r["status"], [(x["raw"], x["status"]) for x in r["items"]]

    def test_conflict_is_not_unverified(self):
        r = vf.check_quantities("Tần số riêng là 52 Hz.", "собственная частота равна двадцать пять герц")
        self.assertEqual((r["status"], r["items"][0]["found"]), ("conflict", ["25 герц"]))
        self.assertEqual(self.st("Tần số riêng là 52 Hz.", "собственная частота балки", "")[0], "unverified")
        self.assertEqual(self.st("Tần số riêng là 25 Hz.", "собственная частота", "получили двадцать пять герц")[0], "ok")
        self.assertEqual(self.st("Tải trọng 30 kN.", "нагрузка тридцать килоньютон на метр")[0], "conflict")
        self.assertEqual(self.st("Độ võng 12,5 cm.", "прогиб двенадцать с половиной миллиметров")[0], "conflict")
        self.assertEqual(self.st("Độ võng 0,0125 m.", "прогиб двенадцать целых пять десятых миллиметра")[0], "ok")

    def test_unit_missing_or_rounded_is_only_unverified(self):
        r = vf.check_quantities("Tần số 25 Hz", "частота двадцать пять")
        self.assertEqual(r["status"], "unverified")
        self.assertIn("không nói đơn vị", r["items"][0]["reason"])
        self.assertEqual(self.st("dài 2,09 m", "длина 2,094 метра")[0], "unverified")

    def test_formula_numbers_never_conflict_without_unit(self):
        q = "момент равен ку эль квадрат на восемь"
        self.assertEqual(self.st(r"$M=\frac{ql^2}{8}$", q)[0], "ok")
        self.assertEqual(self.st(r"$M=\frac{ql^2}{12}$", q), ("unverified", [("12", "unverified")]))
        self.assertEqual(self.st(r"$f=\frac{5ql^4}{384EI}$", "пять ку эль в четвертой на триста восемьдесят четыре")[0], "ok")
        self.assertEqual(self.st(r"$\omega = 52$ Hz", "двадцать пять герц")[0], "conflict")

    def test_none_and_mixed(self):
        self.assertEqual(self.st("Không có số.", "двадцать пять герц"), ("none", []))
        self.assertEqual(self.st("Gồm 2 bước.", "")[0], "none")
        r = self.st("Từ 25 Hz, sau đó 52 Hz và hệ số 7.", "двадцать пять герц, потом тридцать герц")
        self.assertEqual(r, ("conflict", [("52 Hz", "conflict"), ("7", "unverified")]))
        w = vf.quantity_warning(vf.check_quantities("52 Hz, hệ số 7", "двадцать пять герц"))
        self.assertEqual(len(w), 2)
        self.assertFalse(any("sai" in x for x in w))

    def test_qa_number_rule_unchanged(self):
        """Hỏi đáp vẫn dùng luật cũ: chỉ số faithfulness đo trước đó còn so sánh được."""
        self.assertEqual(vf.numbers_supported("25 Hz", ["двадцать пять герц"]), (False, ["25"]))


A = "динамика/27.11 динамика/27.11 динамика"


class TestStudyChecks(unittest.TestCase):
    def setUp(self):
        tmp = _helpers.TempDir()
        self.data, _ = _helpers.make_data(tmp.__enter__())
        self.addCleanup(tmp.__exit__, None, None, None)
        self.seg = self.data / "lecture_out" / (A + ".segments.jsonl")
        rows = [(0, 10, "Начнём с повторения прошлой темы."),
                (100, 110, "Собственная частота первой формы колебаний"), (110, 120, "этой балки равна двадцать пять герц."),
                (150, 160, "Длина пролёта двенадцать метров."), (900, 910, "Другая задача, частота сорок герц.")]
        self.seg.write_text("".join(json.dumps({"start": a, "end": b, "text": t}, ensure_ascii=False) + "\n" for a, b, t in rows), "utf-8")
        quote = "частота первой формы колебаний этой балки равна двадцать пять герц"
        self.path = study._concept_path(self.data, A)
        self.path.parent.mkdir(parents=True)
        cards = [{"q_ru": f"Вопрос {i}?", "q_vi": "", "a_vi": a, "quote": quote, "t": 0.0, "doc": "x"}
                 for i, a in enumerate(("Tần số là 52 Hz.", "Tần số là 25 Hz, nhịp 12 m.", "Hệ số bằng 7.", "Không có số.", "Tần số là 40 Hz."))]
        self.path.write_text(json.dumps({"id": A, "cards": cards}, ensure_ascii=False), "utf-8")
        transcript._CACHE.clear()
        study._CHECKS.clear()
        self.ids = [c["id"] for c in study.concepts(self.data, A, "x")]

    def get(self, i):
        return study.checks(self.data, "динамика")[self.ids[i]]

    def test_status_source_and_time(self):
        before = self.seg.read_bytes(), self.path.read_bytes()
        self.assertEqual([self.get(i)["status"] for i in range(5)], ["conflict", "ok", "unverified", "none", "conflict"])
        s = self.get(0)["source"]
        self.assertEqual((s["start"], s["end"]), (100, 120))
        self.assertIn("двадцать пять герц", s["text"])
        self.assertEqual((self.seg.read_bytes(), self.path.read_bytes()), before)      # chỉ đọc
        self.assertFalse((self.data / "study" / "progress.json").exists())
        self.assertEqual(study.checks(self.data, "стромех"), {})

    def test_confirm_then_edit(self):
        cid = self.ids[0]
        study.mark(self.data, cid, "numok", self.get(0)["key"])
        self.assertTrue(self.get(0)["confirmed"])
        self.assertEqual(self.get(0)["status"], "conflict")                              # vẫn cho xem lại lý do
        study.mark(self.data, cid, "fix", "Tần số là 53 Hz.")
        self.assertFalse(self.get(0)["confirmed"])                                       # đáp án khác -> phải đối chiếu lại
        study.mark(self.data, cid, "fix", "Tần số là 25 Hz.")
        self.assertEqual(self.get(0)["status"], "ok")
        study.mark(self.data, cid, "fix", "")
        self.assertTrue(self.get(0)["confirmed"])
        study.mark(self.data, cid, "numundo")
        self.assertFalse(self.get(0)["confirmed"])
        for bad in ("", "x", "../x"):
            with self.assertRaises(TypeError):
                study.mark(self.data, cid, "numok", bad)

    def test_warning_never_blocks_or_changes_cards(self):
        study.mark(self.data, self.ids[0], "approve")
        self.assertEqual(study.progress(self.data)["approved"], [self.ids[0]])
        self.assertEqual(len(study.concepts(self.data, A, "x")), 5)

    def test_transcript_change_is_rechecked(self):
        self.assertEqual(self.get(0)["status"], "conflict")
        self.seg.write_text(self.seg.read_text("utf-8").replace("двадцать пять", "пятьдесят два") + "\n", "utf-8")
        r = self.get(0)
        self.assertNotIn("двадцать пять", (r["source"] or {"text": ""})["text"])         # không dùng lại kết quả cũ

    def test_quote_not_locatable(self):
        r = study.check_card([], {"quote": "частота двадцать пять герц", "refs": [{"start": 0}]}, "52 Hz")
        self.assertEqual((r["status"], r["source"]), ("conflict", None))

    def test_export_warns_without_touching_cache(self):
        chunks = [{"doc": "x", "start": 0, "end": 120, "text": "частота равна двадцать пять герц"}]
        cards = [{"q_ru": "Вопрос?", "a_vi": "Tần số <b>52 Hz</b>", "quote": "частота равна двадцать пять герц", "doc": "x", "t": 0.0}]
        warned = exam.with_warnings(cards, chunks)
        self.assertNotIn("warn", cards[0])
        ed = self.data / "exam"
        ed.mkdir()
        exam.write_outputs(ed, "динамика", warned)
        for ext in ("md", "tsv", "html"):
            self.assertIn("có thể mâu thuẫn", (ed / f"динамика_on_thi.{ext}").read_text("utf-8"), ext)


if __name__ == "__main__":
    unittest.main()
