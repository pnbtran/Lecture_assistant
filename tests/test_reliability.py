"""v2.17.1: dấu của số liệu kỹ thuật, bản sửa rỗng, ca đo không hợp lệ, trung vị. v2.17.2: bỏ câu máy bịa.
Câu tổng hợp, model giả, thư mục tạm."""
import argparse
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import _helpers
import asr_eval
import integrity
import lecture_tool as lt
import quantities as qt
import rag
import retranscribe
import review
import transcript
import verification as vf
from test_transcription_integrity import seg, whisper

KEY = "динамика/27.11 динамика/27.11 динамика"


def case(text, cat="clear", **kw):
    return {"start": 0, "end": 60, "cat": cat, "status": "verified", "checked_by": "t", "text": text, **kw}


def measure(text, heard, cat="numbers", **kw):
    return asr_eval.summarize([asr_eval.score(case(text, cat, **kw), [{"start": 0, "end": 5, "text": heard}])])


class SignTokens(unittest.TestCase):
    """P0-01: words("-3,7") từng bằng words("+3,7")."""

    def test_examples_of_the_sprint(self):
        for text, want in (("-3,7", ["-3.7"]), ("+3,7", ["3.7"]), ("−3.7", ["-3.7"]), ("-125 кН", ["-125", "кн"]),
                           ("M = -25 кН·м", ["m", "-25", "кн", "м"]), ("N = +120 кН", ["n", "120", "кн"]), ("0,0035", ["0.0035"]),
                           ("10–15 мм", ["10", "15", "мм"]), ("3,7 × 10⁻³", ["3.7", "10", "-3"])):
            with self.subTest(text):
                self.assertEqual(asr_eval.words(text), want)

    def test_every_dash_glued_or_spaced(self):
        for dash in "-\u2010\u2011\u2012\u2013\u2212\ufe63\uff0d":
            for text in (f"{dash}3,7", f"{dash} 3,7", f"M = {dash}3,7", f"M = {dash} 3,7", f"M={dash}3,7", f"({dash}3,7)", f"момент {dash}3,7"):
                with self.subTest(text, dash=f"U+{ord(dash):04X}"):
                    self.assertEqual(asr_eval.words(text)[-1], "-3.7")
        self.assertEqual(asr_eval.words("момент − 25"), ["момент", "-25"])          # U+2212 không bao giờ là gạch câu
        self.assertEqual(asr_eval.words("(1,-5); 12 -6 -12"), ["1", "-5", "12", "-6", "-12"])

    def test_hyphen_range_and_pause_are_not_minus(self):
        for text, want in (("10-15 мм", ["10", "15", "мм"]), ("10 - 15 мм", ["10", "15", "мм"]), ("10 – 15 мм", ["10", "15", "мм"]),
                           ("10−15 мм", ["10", "15", "мм"]), ("5%-10%", ["5", "10"]), ("20°–25°", ["20", "25"]), ("2026-12-27", ["2026", "12", "27"]),
                           ("СП-20 и А-400", ["сп", "20", "и", "а", "400"]), ("длина – 3,7 м", ["длина", "3.7", "м"]),
                           ("длина — 3,7 м", ["длина", "3.7", "м"]), ("длина - 3,7 м", ["длина", "3.7", "м"]), ("— 25 метров", ["25", "метров"]),
                           ("балка, – 5 метров", ["балка", "5", "метров"]), ("±5 мм", ["5", "мм"])):
            with self.subTest(text):
                self.assertEqual(asr_eval.words(text), want)

    def test_russian_words_keep_their_tokens(self):
        for text, want in (("Какой-то из-за по-русски", ["какой-то", "из-за", "по-русски"]), ("Ещё ёлка — е\u0308ж", ["еще", "елка", "еж"]),
                           ("10-й этаж, 2-х балок", ["10", "й", "этаж", "2", "х", "балок"]), ("Изгибающий момент, поперечная сила.", ["изгибающий", "момент", "поперечная", "сила"]),
                           ("из\u2011за", ["из-за"]), ("минус эм плюс эн", ["минус", "эм", "плюс", "эн"]), ("", []), (" - – — ", [])):
            with self.subTest(text):
                self.assertEqual(asr_eval.words(text), want)

    def test_spoken_minus_is_the_same_number(self):
        """Whisper viết «минус 5», người chép tay có thể gõ «-5»: cùng một số."""
        for a, b in (("равно минус 3,7", "равно -3,7"), ("Минус 125 кН", "−125 кН"), ("10 в минус 3", "10 в -3")):
            self.assertEqual(asr_eval.words(a), asr_eval.words(b), a)
        self.assertEqual(asr_eval.words("5 минус 3"), ["5", "минус", "3"])            # phép trừ: vẫn là từ được nói ra
        self.assertEqual(asr_eval.words("плюс-минус 5"), ["плюс-минус", "5"])
        self.assertEqual(asr_eval.words("плюс минус 5"), ["плюс", "минус", "5"])

    def test_exponent_sign(self):
        self.assertNotEqual(asr_eval.words("10⁻³"), asr_eval.words("10³"))
        for a, b in (("10⁻³", "10^-3"), ("10³", "10^3"), ("10⁻¹²", "10^(−12)"), ("кН/м²", "кН/м2")):
            self.assertEqual(asr_eval.words(a), asr_eval.words(b), a)


class NumberAccuracy(unittest.TestCase):
    """P0-01: đúng trị tuyệt đối mà sai dấu không phải là nhận dạng đúng số liệu."""

    def test_wrong_sign_is_an_error_everywhere(self):
        for ref, heard, item in (("M = -25 кН·м", "M = 25 кН·м", "-25"), ("N = +120 кН", "N = -120 кН", "+120 кН"),
                                 ("равно минус 3,7", "равно 3,7", "-3,7")):
            with self.subTest(ref):
                t = measure(ref, heard, numbers=[item])
                self.assertGreater(t["wer"], 0)
                self.assertGreater(t["cer"], 0)
                self.assertEqual((t["numbers_accuracy"], t["numbers_sign_errors"]), (0, 1))
        t = measure("деформация 3,7 × 10⁻³", "деформация 3,7 × 10³", numbers=["3,7 × 10⁻³"])      # lệch một triệu lần
        self.assertGreater(t["wer"], 0)
        self.assertEqual((t["numbers_accuracy"], t["numbers_sign_errors"]), (0, 0))

    def test_same_quantity_in_another_form_is_right(self):
        for item, heard in (("-125 кН", "сила минус сто двадцать пять килоньютон"), ("−3.7", "равно -3,7"), ("+3,7", "равно 3,7"),
                            ("3,7 × 10⁻³", "три целых семь десятых на десять в минус третьей степени"), ("0,0035", "ноль целых тридцать пять десятитысячных"),
                            ("10–15 мм", "от десяти до пятнадцати миллиметров"), ("10...15 мм", "10–15 мм"), ("25 мм", "2,5 сантиметра"), ("M = -25 кН·м", "минус 25 килоньютон метр"),
                            ("12", "длина 12 метров"), ("3", "смотрите рис. 3"), ("2", "2) второй случай")):
            with self.subTest(item, heard=heard):
                self.assertEqual(asr_eval.number_hits([item], heard), (1, 1, 0))

    def test_different_quantity_is_wrong(self):
        for item, heard, flipped in (("-125 кН", "125 кН", 1), ("0,0035", "0,035", 0), ("25 кН", "25 МПа", 0), ("25 кН", "25", 0),
                                     ("10–15 мм", "10 мм, 15 см", 0), ("10...15 мм", "10 мм", 0), ("10–15 мм", "-10 и 15 мм", 1), ("3,7", "7,3", 0), ("5", "", 0)):
            with self.subTest(item, heard=heard):
                self.assertEqual(asr_eval.number_hits([item], heard), (0, 1, flipped))

    def test_each_place_counts_once(self):
        self.assertEqual(asr_eval.number_hits(["12", "12"], "12 метров"), (1, 2, 0))
        self.assertEqual(asr_eval.number_hits(["-25", "25"], "только 25"), (1, 2, 0))       # 25 đúng, -25 bị sót: không phải sai dấu
        self.assertEqual(asr_eval.number_hits(["10", "10–15 мм"], "10–15 мм, потом 10"), (2, 2, 0))
        self.assertEqual(asr_eval.number_hits(["16.01.2026", "п. 3.7.2", "16.01.2026"], "до 16.01.2026, п. 3.7.2"), (2, 3, 0))
        self.assertEqual(asr_eval.number_hits([], "12"), (0, 0, 0))
        self.assertEqual(asr_eval.number_hits(["", "нет"], "12"), (0, 1, 0))

    def test_no_numbers_listed_is_not_zero(self):
        t = measure("раз", "раз", "clear")
        self.assertEqual((t["numbers_accuracy"], t["numbers_sign_errors"]), (None, None))

    def test_machine_rows_untouched(self):
        rows = [{"start": 0, "end": 5, "text": "  Момент  минус 25 кН·м — ёлка "}]
        before = copy.deepcopy(rows)
        asr_eval.score(case("Момент -25 кН·м", "numbers", numbers=["-25 кН·м"], anchors=[{"t": 1, "text": "Момент"}]), rows)
        self.assertEqual(rows, before)


class SignInQuantities(unittest.TestCase):
    def test_negative_flag(self):
        for text, want in (("-3,7", [True]), ("+3,7", [False]), ("минус двадцать пять герц", [True]), ("$M = -25$ кН·м", [True]), ("$-25$", [True]),
                           (r"$-\frac{1}{2}$", [True]), ("-1/2", [True]), ("10–15 мм", [False, False]), ("от -10 до 15 мм", [True, False]), ("пять минус три", [False, False]),
                           ("-10 и -15 мм", [True, True]), ("3,7 × 10⁻³", [False]), ("$x^{-2}$", [True]), ("плюс-минус 5", [False]), ("СП-20", [False])):
            with self.subTest(text):
                self.assertEqual([q.negative for q in qt.quantities(text)], want)

    def test_card_check_still_compares_magnitude_only(self):
        """Cảnh báo thẻ ôn tập giữ luật v2.16 (không so dấu). Đổi luật này là một quyết định riêng."""
        for answer in ("M = -25 kN·m", "M = 25 kN·m"):
            self.assertEqual(vf.check_quantities(answer, "момент равен 25 кН·м")["status"], "ok")
        self.assertEqual(vf.check_quantities("-52 Hz", "минус двадцать пять герц")["items"][0]["found"], ["25 герц"])


class Edits(unittest.TestCase):
    def setUp(self):
        _helpers.install_fakes(self.addCleanup)
        tmp = _helpers.TempDir()
        self.data, self.idx = _helpers.make_data(tmp.__enter__())
        self.addCleanup(tmp.__exit__, None, None, None)
        transcript._CACHE.clear()
        self.seg = self.data / "lecture_out" / (KEY + ".segments.jsonl")
        self.path = review.patch_path(self.seg)
        self.before = self.seg.read_bytes()
        self.addCleanup(lambda: self.assertEqual(self.seg.read_bytes(), self.before))

    def save(self, start, end, rows, source="manual"):
        return transcript.save_review(self.data, KEY, {"start": start, "end": end, "rows": rows, "source": source})

    def texts(self):
        return [s["text"] for s in lt.load_segments(self.seg, self.data, "динамика")]

    def index(self):
        rag.cmd_index(argparse.Namespace(data=str(self.data), index=str(self.idx), rebuild=False))
        return (self.idx / "chunks.jsonl").read_text("utf-8")


class EmptyEdit(Edits):
    """P0-02: rows=[] từng làm một đoạn có lời biến mất khỏi trang đọc, chỗ cần kiểm tra và chỉ mục."""
    EMPTY = ([], [""], [" \n\t\u00a0"], ["\u200b\ufeff"], ["\x00\x07"], ["…", " - "], ["", "."])

    def test_speech_is_never_replaced_by_nothing(self):
        old = self.texts()
        for texts in self.EMPTY:
            for source in review.SOURCES:
                with self.subTest(texts=texts, source=source), self.assertRaises(ValueError):
                    self.save(150, 200, [{"start": 150, "end": 200, "text": t} for t in texts], source)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.texts(), old)
        self.assertEqual([r["text"] for r in transcript.load(self.data, KEY)["rows"]], old)
        self.assertIn("Континуальная", self.index())

    def test_refused_edit_keeps_the_previous_one(self):
        self.save(150, 200, [{"start": 150, "end": 200, "text": "Раз."}])
        self.save(150, 200, [{"start": 150, "end": 200, "text": "Два."}])
        kept = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.save(150, 200, [])
        self.assertEqual((self.path.read_bytes(), self.texts()[1]), (kept, "Два."))
        self.assertEqual(len(json.loads(kept)["history"]), 1)
        self.save(150, 200, None)
        self.assertIn("Континуальная", self.texts()[1])                          # hoàn tác vẫn chạy
        self.assertEqual(len(json.loads(self.path.read_text("utf-8"))["history"]), 2)

    def test_silence_can_still_be_confirmed(self):
        with open(self.seg, "a", encoding="utf-8") as f:
            f.write('{"start": 3000, "end": 3030, "text": "Продолжение следует..."}\n{"start": 3040, "end": 3060, "text": "..."}\n')
        self.before = self.seg.read_bytes()
        for start, end, kind in ((200, 1900, "gap"), (3000, 3030, "hidden")):
            with self.subTest(kind):
                self.assertIn((start, kind), [(h["start"], h["kind"]) for h in transcript.load(self.data, KEY)["holes"]])
                for source in ("manual", "retry"):                               # chưa bấm xác nhận thì ô trống không có nghĩa gì
                    with self.assertRaises(ValueError):
                        self.save(start, end, [], source)
                d = self.save(start, end, [], "checked")
                self.assertNotIn(start, [h["start"] for h in d["holes"]])
                self.assertIn(start, [h["start"] for h in self.save(start, end, None)["holes"]])
        d = self.save(3040, 3060, [{"start": 3040, "end": 3060, "text": "..."}], "checked")     # đoạn máy chỉ ghi dấu câu
        self.assertEqual([(r["text"], r["source"]) for r in d["rows"] if r["start"] == 3040], [("...", "checked")])

    def test_empty_edit_saved_by_v2_17_no_longer_hides_speech(self):
        old = self.texts()
        for rows in ([], [{"start": 150, "end": 200, "text": "\u200b"}]):
            with self.subTest(rows=rows):
                raw = lt.read_jsonl(self.seg)[1]
                integrity.write_json(self.path, {"version": 1, "history": [{"start": 0, "end": 40, "orig": "x", "rows": [], "source": "manual", "at": "t"}],
                                                 "patches": [{"start": 150, "end": 200, "orig": review.digest(raw["text"]), "rows": rows, "source": "manual", "at": "t"}]})
                kept = self.path.read_bytes()
                self.assertEqual(self.texts(), old)
                d = transcript.load(self.data, KEY)
                self.assertEqual([(r["text"], r["source"], r["raw"]) for r in d["rows"]][1], (old[1], "", ""))
                self.assertIn("Континуальная", self.index())
                self.assertEqual(self.path.read_bytes(), kept)                   # không xoá, không dời bản sửa cũ
        self.save(150, 200, [{"start": 150, "end": 200, "text": "Правка."}])
        d = json.loads(self.path.read_text("utf-8"))
        self.assertEqual((self.texts()[1], len(d["patches"]), len(d["history"])), ("Правка.", 1, 2))

    def test_missing_rows_is_not_undo(self):
        self.save(150, 200, [{"start": 150, "end": 200, "text": "Правка."}])
        kept = self.path.read_bytes()
        with self.assertRaises(ValueError):
            transcript.save_review(self.data, KEY, {"start": 150, "end": 200, "source": "manual"})
        self.assertEqual((self.path.read_bytes(), self.texts()[1]), (kept, "Правка."))

    def test_unicode_edit_round_trip(self):
        for text in ("Жёсткость EI = −3,7·10⁻³ кН·м²", "Mômen uốn M = −25 kN·m, độ võng 12,5 mm", "е\u0308лка", "5", "[неразборчиво]"):
            with self.subTest(text):
                self.save(150, 200, [{"start": 150, "end": 200, "text": text}])
                self.assertEqual(self.texts()[1], text)


class RemoveInvented(Edits):
    """v2.17.2: bỏ một câu máy bịa. Khác với lưu ô trống: nút riêng, kèm mã của chữ đang hiện, và dòng đó không biến mất."""

    def load(self):
        return transcript.load(self.data, KEY)

    def seen(self, start):
        return next(r["seen"] for r in self.load()["rows"] if r["key"][0] == start)

    def remove(self, start, end, seen):
        return transcript.save_review(self.data, KEY, {"start": start, "end": end, "rows": [], "source": "removed", "seen": seen})

    def test_remove_and_undo(self):
        old = self.texts()
        self.assertIn("Континуальная", self.index())
        d = self.remove(150, 200, self.seen(150))
        self.assertEqual(self.texts(), old[:1] + old[2:])
        self.assertEqual(d["removed"], [{"start": 150, "end": 200, "text": old[1]}])        # vẫn thấy câu đã bỏ
        self.assertNotIn(150, [h["start"] for h in d["holes"]])                               # đã xử lý, không còn là chỗ cần kiểm tra
        self.assertEqual([r["n"] for r in d["rows"]], [0, 1, 2])
        self.assertNotIn("Континуальная", self.index())
        d = self.save(150, 200, None)
        self.assertEqual((self.texts(), d["removed"]), (old, []))
        self.assertIn("Континуальная", self.index())
        self.assertEqual([h["source"] for h in json.loads(self.path.read_text("utf-8"))["history"]], ["removed"])

    def test_needs_the_text_on_the_screen(self):
        old, seen = self.texts(), self.seen(150)
        for bad in (None, "", "x", 5, [], self.seen(1900), seen[:-1]):
            with self.subTest(bad), self.assertRaises(ValueError):
                self.remove(150, 200, bad)
        self.assertFalse(self.path.exists())
        self.save(150, 200, [{"start": 150, "end": 170, "text": "Раз."}, {"start": 170, "end": 200, "text": "Два."}])
        with self.assertRaises(ValueError):                                                   # trang mở từ trước khi sửa
            self.remove(150, 200, seen)
        self.assertEqual(self.texts()[1:3], ["Раз.", "Два."])
        self.assertEqual(len({r["seen"] for r in self.load()["rows"] if r["key"][0] == 150}), 1)
        self.remove(150, 200, self.seen(150))
        self.assertEqual(len(self.texts()), 3)
        self.save(150, 200, None)
        self.assertEqual(self.texts(), old)
        self.assertEqual([h["source"] for h in json.loads(self.path.read_text("utf-8"))["history"]], ["manual", "removed"])

    def test_only_where_the_machine_shows_speech(self):
        with open(self.seg, "a", encoding="utf-8") as f:
            f.write('{"start": 3000, "end": 3030, "text": "Продолжение следует..."}\n')
        self.before = self.seg.read_bytes()
        raw = lt.read_jsonl(self.seg)
        for start, end in ((200, 1900), (3000, 3030)):                                        # khoảng trống, câu rác đã ẩn
            with self.assertRaises(ValueError):
                review.save(self.seg, raw, 5400, start, end, [], "removed")
            self.save(start, end, [{"start": start, "end": start + 9, "text": "Я дописал сам."}])
            self.assertEqual(self.seen(start), "")                                            # không có chữ của máy để bỏ
            with self.assertRaises(ValueError):
                self.remove(start, end, "")
        with self.assertRaises(ValueError):
            review.save(self.seg, raw, 5400, 150, 200, [{"start": 150, "end": 200, "text": "Есть речь."}], "removed")

    def test_empty_save_is_still_refused_and_names_the_button(self):
        with self.assertRaises(ValueError) as e:
            self.save(150, 200, [])
        self.assertIn("Đoạn này không có lời", str(e.exception))

    def test_new_transcript_brings_the_text_back(self):
        self.remove(150, 200, self.seen(150))
        kept, old = self.path.read_bytes(), self.seg.read_text("utf-8")
        self.seg.write_text(old.replace("бесконечное", "большое"), "utf-8")
        self.assertIn("большое", self.texts()[1])
        self.assertEqual(self.load()["removed"], [])
        self.seg.write_text(old, "utf-8")
        self.before = self.seg.read_bytes()
        self.assertEqual((len(self.load()["removed"]), self.path.read_bytes()), (1, kept))

    def test_real_words_can_replace_it_later(self):
        self.remove(150, 200, self.seen(150))
        d = self.save(150, 200, [{"start": 150, "end": 200, "text": "Настоящие слова."}])
        self.assertEqual((self.texts()[1], d["removed"]), ("Настоящие слова.", []))

    def test_row_numbers_still_match_translation(self):
        self.remove(150, 200, self.seen(150))
        with patch.object(rag, "ollama_generate", return_value="Bản dịch thử, đủ dài để không bị coi là cụt so với câu gốc.") as g:
            transcript.translate(self.data, KEY, only=1)
        self.assertIn(self.load()["rows"][1]["text"], g.call_args.args[0])
        self.assertEqual([bool(r["vi"]) for r in self.load()["rows"]], [False, True, False])


class CutInsideLetter(unittest.TestCase):
    """Rà soát v2.17.1: mất điện cắt giữa một chữ Nga (2 byte) làm bài không mở và không chạy tiếp được, chặn cả việc cập nhật
    chỉ mục của mọi bài. Bản sửa v2.17 chỉ xử lý chỗ cắt giữa hai ký tự."""
    CUT = '{"start": 30, "end": 60, "text": "отрезок 30"}'.encode("utf-8")
    HALF = CUT[:CUT.index("тр".encode("utf-8")) + 1]                             # dừng sau nửa chữ «т»

    def test_every_cut_point_drops_only_that_line(self):
        first = '{"start": 0, "end": 30, "text": "отрезок 0"}\n'.encode("utf-8")
        with _helpers.TempDir() as tmp:
            p = tmp / "b.segments.jsonl"
            for i in range(len(self.CUT)):
                p.write_bytes(first + self.CUT[:i] + b"\n" + first)
                self.assertEqual([s["text"] for s in lt.read_jsonl(p)], ["отрезок 0"] * 2, i)

    def test_resume_finishes_the_lecture(self):
        def talk(sec, _):
            off = 120 - sec
            return [seg(a - off, a + 30 - off, f"отрезок {a}") for a in (0, 30, 60, 90) if a >= off - 1e-6]
        mod, model, _ = whisper(talk)
        a = argparse.Namespace(force=False, beam_size=None, batch_size=8, prompt=None, terms=None, model="large-v3")
        with _helpers.TempDir() as tmp:
            (tmp / "b.segments.jsonl").write_bytes('{"start": 0, "end": 30, "text": "отрезок 0"}\n'.encode("utf-8") + self.HALF)
            with patch.dict(sys.modules, faster_whisper=mod), patch.object(lt, "get_model", lambda _: (model, "cuda")):
                segs, _ = lt.transcribe(Path("b.m4a"), tmp, a)
            self.assertEqual([s["text"] for s in segs], [f"отрезок {x}" for x in (0, 30, 60, 90)])
            self.assertTrue((tmp / "b.meta.json").exists())

    def test_other_lectures_and_index_are_not_blocked(self):
        _helpers.install_fakes(self.addCleanup)
        with _helpers.TempDir() as tmp:
            data, idx = _helpers.make_data(tmp)
            p = data / "lecture_out" / (KEY + ".segments.jsonl")
            p.write_bytes(p.read_bytes() + self.HALF)
            transcript._CACHE.clear()
            self.assertEqual(len(transcript.load(data, KEY)["rows"]), 4)
            _helpers.build_index(data, idx)
            self.assertIn("тупого угла", (idx / "chunks.jsonl").read_text("utf-8"))


class BadCases(unittest.TestCase):
    """P1-01: ca «terms», bản chép tay trống, verified từng bị tính là ca im lặng."""
    ROWS = [{"start": 0, "end": 5, "text": "раз два три"}]

    def one(self, c):
        return asr_eval.summarize([asr_eval.score(c, self.ROWS)])

    def test_empty_reference_is_not_silence(self):
        for cat in asr_eval.CATS:
            for text in ("", " \n", "...", "\u200b"):
                with self.subTest(cat=cat, text=text):
                    t = self.one(case(text, cat))
                    self.assertEqual((t["silent_words_per_min"], t["wer"], t["cer"]), (3 if cat == "silence" else None, None, None))

    def test_silence_needs_type_and_confirmation(self):
        for bad in (case("", "silence", status="draft"), case("", "silence", checked_by=" "), case("есть речь", "silence")):
            t = self.one(bad)
            self.assertEqual((t["silent_words_per_min"], t["wer"]), (None, None))

    def test_reasons(self):
        self.assertEqual(asr_eval.problem(case("раз")), "")
        self.assertEqual(asr_eval.problem(case("", status="draft", checked_by="")), "")
        self.assertEqual(asr_eval.problem(case("", "silence")), "")
        for change, word in (({"status": "Verified"}, "status"), ({"status": None}, "status"), ({"checked_by": ""}, "checked_by"), ({"checked_by": 5}, "checked_by"),
                             ({"text": ""}, "text"), ({"text": None}, "text"), ({"cat": "silence"}, "silence"), ({"cat": "лекция"}, "cat"), ({"cat": []}, "cat"),
                             ({"start": 60}, "start"), ({"start": -1}, "start"), ({"start": "0"}, "start"), ({"end": True}, "start"),
                             ({"end": float("nan")}, "start"), ({"end": float("inf")}, "start"), ({"end": None}, "start"),
                             ({"names": "Иванов"}, "names"), ({"numbers": [12]}, "numbers"), ({"anchors": [{"text": "раз"}]}, "anchors"),
                             ({"heard": [{"t": "1", "text": "раз"}]}, "heard"), ({"heard": {}}, "heard")):
            with self.subTest(change):
                c = {**case("раз"), **change}
                self.assertIn(word, asr_eval.problem(c))
                self.assertFalse(asr_eval.verified(c))
        for junk in ([], "x", None, 5):
            self.assertTrue(asr_eval.problem(junk))

    def folder(self, tmp, **files):
        (tmp / "lectures" / "m").mkdir(parents=True)
        (tmp / "lectures" / "m" / "a.m4a").write_bytes(b"x")
        d = asr_eval.folder(tmp)
        d.mkdir(parents=True)
        for name, c in files.items():
            (d / f"{name}.json").write_bytes(c if isinstance(c, bytes) else json.dumps(c, ensure_ascii=False).encode("utf-8"))
        return {p.name: p.read_bytes() for p in d.iterdir()}

    def test_run_excludes_and_explains_without_touching_files(self):
        a = {"audio": "m/a.m4a", "end": 20}
        with _helpers.TempDir() as tmp:
            before = self.folder(
                tmp, clear=b"\xef\xbb\xbf" + json.dumps(case("раз два", **a), ensure_ascii=False).encode("utf-8"),       # Notepad lưu kèm BOM
                draft=case("", "far", **a | {"status": "draft"}), silent=case("", "silence", **a), empty=case("", "terms", **a), broken=b"{",
                nobody=case("раз", **a | {"checked_by": ""}), late=case("раз", **a | {"start": 200, "end": 220}), lost=case("раз", **a | {"audio": "m/none.m4a"}),
                noaudio=case("раз"))
            mod, model, _ = whisper(lambda s, k: [seg(0, 5, "раз два")])
            with patch.dict(sys.modules, faster_whisper=mod), patch.object(lt, "get_model", lambda _: (model, "cuda")), patch.object(retranscribe, "free_gpu"):
                r = asr_eval.run(tmp, ["hien_tai", "beam_10"], log=lambda *_: None)
            self.assertEqual({p.name: p.read_bytes() for p in asr_eval.folder(tmp).iterdir()}, before)
            saved = json.loads(next((tmp / "eval" / "results").glob("asr-*.json")).read_text("utf-8"))
        why = {x["case"]: x["reason"] for x in r["excluded"]}
        self.assertEqual(set(why), {"empty", "broken", "nobody", "late", "lost", "noaudio"})
        for name, word in (("empty", "text"), ("broken", "JSON"), ("nobody", "checked_by"), ("late", "end"), ("lost", "lectures"), ("noaudio", "audio")):
            self.assertIn(word, why[name], name)
        for s in r["summary"].values():
            self.assertEqual((s["wer"], s["verified_words"], s["silent_words_per_min"], s["cases"]), (0, 2, 6, 3))
        self.assertEqual((r["cases"], r["verified_cases"], r["normalization"], saved["excluded"]), (3, 2, asr_eval.NORM, r["excluded"]))
        table = asr_eval.table(r)
        for x in (*why, *why.values(), f"v{asr_eval.NORM}"):
            self.assertIn(x, table)

    def test_nothing_usable_stops_before_the_gpu(self):
        with _helpers.TempDir() as tmp:
            self.folder(tmp, empty=case("", "terms", audio="m/a.m4a"))
            with patch.object(retranscribe, "free_gpu") as gpu, self.assertRaises(SystemExit) as e:
                asr_eval.run(tmp, ["hien_tai"], log=lambda *_: None)
            gpu.assert_not_called()
            self.assertIn("text", str(e.exception))


class Median(unittest.TestCase):
    """P1-02: phần tử thứ len//2 không phải trung vị khi số phần tử chẵn."""

    def test_timestamp_error(self):
        for errors, want in (([1, 9], 5), ([9, 1], 5), ([1, 3, 9], 3), ([1, 2, 3, 4], 2.5), ([0.125, 0.375], .25), ([7], 7), ([], None)):
            with self.subTest(errors):
                rows = [{"anchors": [e], "hidden": 0, "loops": 0, "words": 0, "minutes": 1} for e in errors] or [{"hidden": 0, "loops": 0, "words": 0, "minutes": 1}]
                self.assertEqual(asr_eval.summarize(rows)["timestamp_error_median_s"], want)


if __name__ == "__main__":
    unittest.main()
