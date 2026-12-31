"""Tab Ôn tập: gom từ vựng, sơ đồ tư duy và lưu tiến độ. Dữ liệu giả, thư mục tạm."""
import json
import unittest
from unittest.mock import patch

import _helpers
import exam
import rag
import study
import transcript

A, B = "динамика/27.11 динамика/27.11 динамика", "динамика/04.12 динамика/04.12 динамика"


def sec(start, *terms):
    return {"start": start, "end": start + 9, "title": f"Mục {start}", "points": ["ý $\\omega$"], "admin": "",
            "terms": [{"term": t, "explain": e} for t, e in terms]}


class TestStudy(unittest.TestCase):
    def setUp(self):
        tmp = _helpers.TempDir()
        self.data, _ = _helpers.make_data(tmp.__enter__())
        self.addCleanup(tmp.__exit__, None, None, None)
        lo = self.data / "lecture_out"
        (lo / B).parent.mkdir(parents=True)
        (lo / (B + ".segments.jsonl")).write_bytes((lo / (A + ".segments.jsonl")).read_bytes())
        self.put(A, sec(0, ("жёсткость", "độ cứng (khả năng chống biến dạng)"), ("rho", "khối lượng riêng")),
                 sec(100, ("собственная частота", "tần số riêng của hệ"), ("жесткость", "độ cứng")))
        self.put(B, sec(5, ("собственные частоты", "tần số riêng (tần số tự nhiên)"), ("невязка", "")))

    def put(self, key, *sections):
        (self.data / "lecture_out" / (key + ".summary.json")).write_text(json.dumps(
            {"overview": "o", "takeaways": [], "review_questions": [], "sections": sections}, ensure_ascii=False), "utf-8")

    def test_cards_merge_forms_and_lessons(self):
        d = study.build(self.data, "динамика")
        by = {c["ru"]: c for c in d["cards"]}
        self.assertEqual(len(d["cards"]), 2)                       # bỏ chữ Latin và từ không có nghĩa
        rigid = next(c for r, c in by.items() if r.startswith("ж"))
        self.assertEqual((rigid["vi"], rigid["more"]), ("độ cứng", "độ cứng (khả năng chống biến dạng)"))
        freq = next(c for r, c in by.items() if r.startswith("соб"))
        self.assertEqual(sorted((r["id"], r["start"]) for r in freq["refs"]), sorted([(A, 100), (B, 5)]))
        self.assertEqual(d["cards"][0], freq)                      # gặp ở nhiều bài hơn đứng trước
        ids = {c["id"] for c in d["cards"]}
        self.assertTrue(all(study.ID_RE.fullmatch(i) for i in ids))
        self.assertIn(freq["id"], d["lessons"][0]["sections"][0]["terms"] + d["lessons"][1]["sections"][1]["terms"])
        self.assertEqual(d["lessons"][0]["sections"][0]["points"], ["ý $\\omega$"])

    def test_no_summary_no_lesson(self):
        self.assertEqual(study.build(self.data, "стромех"), {"subject": "стромех", "lessons": [], "cards": [], "concepts": []})
        self.assertEqual(study.subjects(self.data), ["динамика", "стромех"])

    def test_short(self):
        for src, want in (("tần số riêng (natural)", "tần số riêng"), ("Bậc tự do là số biến độc lập", "bậc tự do"),
                          ("x" * 80, ""), ("SCAD (phần mềm)", "SCAD"), (r"hàm $\\sin(x)$ tuần hoàn", ""), ("", "")):
            self.assertEqual(study._short(src), want)

    def test_mark(self):
        cid = study.build(self.data, "динамика")["cards"][0]["id"]
        self.assertEqual(study.mark(self.data, cid, "known")["known"], [cid])
        study.mark(self.data, cid, "hide")
        study.mark(self.data, cid, "fix", "  nghĩa   đúng ")
        self.assertEqual(study.progress(self.data), {"known": [cid], "hidden": [cid], "approved": [], "fixes": {cid: "nghĩa đúng"}})
        for a in ("unknown", "show", "fix"):
            study.mark(self.data, cid, a)
        self.assertEqual(study.progress(self.data), {"known": [], "hidden": [], "approved": [], "fixes": {}})
        for bad in (("../x", "known", ""), (cid, "xoá", ""), (None, "known", ""), (cid, "fix", "x" * 2001), (cid, "fix", 5)):
            with self.assertRaises(TypeError):
                study.mark(self.data, *bad)

    def test_old_progress_file_still_read(self):
        p = self.data / "study" / "progress.json"
        p.parent.mkdir()
        p.write_text('{"known": [], "hidden": [], "fixes": {}}', "utf-8")
        self.assertEqual(study.mark(self.data, "0" * 16, "approve")["approved"], ["0" * 16])
        self.assertEqual(study.mark(self.data, "0" * 16, "unapprove")["approved"], [])

    def long_lecture(self):
        seg = self.data / "lecture_out" / (A + ".segments.jsonl")
        text = "Собственная частота балки определяется из условия синус равен нулю, отсюда находим число полуволн. "
        seg.write_text("".join(json.dumps({"start": i * 400.0, "end": i * 400.0 + 60, "text": f"Часть {i}. " + text * 8},
                                          ensure_ascii=False) + "\n" for i in range(3)), "utf-8")
        _helpers.install_fakes(self.addCleanup)
        transcript._CACHE.clear()
        return seg, "Собственная частота балки определяется из условия синус равен нулю"

    def test_concepts_need_real_quote(self):
        seg, quote = self.long_lecture()
        before, n = seg.read_bytes(), iter(range(99))

        def fake(prompt, **kw):
            i = next(n)
            tail = ["балка", "резонанс", "жёсткость"][i % 3] * 6
            return json.dumps({"cards": [
                {"q_ru": f"Вопрос {tail}?", "q_vi": "hỏi", "a_vi": f"Đáp {i} $\\omega$", "quote": quote},
                {"q_ru": f"Выдумка {i}", "a_vi": "bịa", "quote": "этих слов в лекции никогда не было совсем"}]}, ensure_ascii=False)
        with patch.object(rag, "ollama_generate", side_effect=fake) as g:
            r = study.generate(self.data, A)
            self.assertEqual((r["cards"], r["failed"], g.call_count), (r["parts"], 0, r["parts"]))
            study.generate(self.data, A)
            self.assertEqual(g.call_count, r["parts"])                 # làm rồi thì không gọi model nữa
        d = study.build(self.data, "динамика")
        self.assertEqual(len(d["concepts"]), r["parts"])
        self.assertTrue(all(c["quote"] == quote and "$\\omega$" in c["vi"] for c in d["concepts"]))
        self.assertEqual(sorted(str(x["concepts"]) for x in d["lessons"]), sorted([str(r["parts"]), "None"]))
        self.assertEqual(seg.read_bytes(), before)

    def test_concepts_model_failure_not_recorded_as_done(self):
        self.long_lecture()
        with patch.object(rag, "ollama_generate", side_effect=RuntimeError("lỗi")):
            r = study.generate(self.data, A)
        self.assertEqual((r["cards"], r["failed"]), (0, r["parts"]))
        self.assertIsNone(study.concepts(self.data, A, "x"))

    def model(self, quote, *words):
        """Model giả: mỗi lần gọi viết một thẻ khác, như model thật. words = chữ để dựng câu hỏi, mỗi lần một chữ."""
        n = iter(enumerate(words or ("балка", "резонанс", "жёсткость", "демпфер", "узел", "период", "масса", "форма")))

        def write(*a, **k):
            i, w = next(n)
            return json.dumps({"cards": [{"q_ru": f"Вопрос {w * 6}?", "q_vi": "hỏi", "a_vi": f"Đáp {i}", "quote": quote}]},
                              ensure_ascii=False)
        return write

    def mkdir(self, p):
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def deck(self):
        return [c["id"] for c in study.concepts(self.data, A, "x") or []]

    def part_ids(self):
        p = transcript._files(self.data)[A]
        return [exam.window_id(w, 2) for w in exam.windows(rag.chunks_from_lecture(p, data=self.data, subject="динамика"))]

    def test_writing_more_keeps_every_reviewed_card(self):
        """Câu lệnh, glossary hay chữ bài giảng đổi thì thẻ đã có vẫn phải còn, cùng lượt duyệt."""
        seg, quote = self.long_lecture()
        (self.data / "glossary").mkdir(exist_ok=True)
        changes = {
            "câu lệnh": lambda: self.enterContext(patch.object(exam, "PROMPT_VERSION", exam.PROMPT_VERSION + 1)),
            "glossary": lambda: (self.data / "glossary" / "динамика.txt").write_text("полуволн => полуволны\n", "utf-8"),
            "phiên âm": lambda: seg.write_text(seg.read_text("utf-8").replace("отсюда", "откуда"), "utf-8")}
        with patch.object(rag, "ollama_generate", side_effect=self.model(quote)) as g:
            study.generate(self.data, A)
            old, calls = self.deck(), g.call_count
            self.assertEqual(len(old), 2)
            for i in old:
                study.mark(self.data, i, "approve")
            for name, change in changes.items():
                before = self.part_ids()
                change()
                with self.subTest(đổi=name):
                    self.assertFalse(set(before) & set(self.part_ids()))      # ca này có nghĩa: mọi phần đều đổi khoá
                    study.generate(self.data, A)
                    self.assertEqual(self.deck(), old)
                    self.assertEqual(g.call_count, calls)
                    self.assertLessEqual(set(self.deck()), set(study.progress(self.data)["approved"]))

    def test_only_the_part_without_cards_is_written(self):
        _, quote = self.long_lecture()
        write = self.model(quote)
        with patch.object(rag, "ollama_generate", side_effect=[RuntimeError("lỗi"), write()]):       # phần đầu bị lỗi
            self.assertEqual(study.generate(self.data, A)["failed"], 1)
        old = self.deck()
        with patch.object(exam, "PROMPT_VERSION", exam.PROMPT_VERSION + 1), \
                patch.object(rag, "ollama_generate", side_effect=write) as g:
            r = study.generate(self.data, A)
        self.assertEqual((g.call_count, r["failed"], len(old)), (1, 0, 1))
        self.assertEqual((len(self.deck()), self.deck()[1:]), (2, old))       # thẻ mới của phần đầu đứng trước, thẻ cũ còn
        self.assertEqual((r["cards"], r["added"]), (2, 1))

    def test_old_cards_keep_their_order(self):
        """Hai thẻ của cùng một phần có thể không theo thứ tự giờ; số thứ tự thẻ người học thấy không được nhảy."""
        _, quote = self.long_lecture()
        exam._save(self.mkdir(study._concept_path(self.data, A)), {"id": A, "cards": [
            {"q_ru": q, "q_vi": "", "a_vi": "đáp", "quote": quote, "doc": "x", "t": t} for q, t in (("Почему?", 400.0), ("Сколько?", 0.0))]})
        old = self.deck()
        with patch.object(rag, "ollama_generate", side_effect=self.model(quote)) as g:
            study.generate(self.data, A)
        self.assertEqual((g.call_count, self.deck()[:2], len(self.deck())), (1, old, 3))

    def test_new_card_never_pushes_out_an_old_one_with_the_same_question(self):
        _, quote = self.long_lecture()
        write = self.model(quote, "балка", "балка")
        with patch.object(rag, "ollama_generate", side_effect=[RuntimeError("lỗi"), write()]):       # phần đầu bị lỗi
            study.generate(self.data, A)
        old = self.deck()
        with patch.object(rag, "ollama_generate", side_effect=write) as g:                           # nay viết trùng câu hỏi
            self.assertEqual(study.generate(self.data, A)["failed"], 0)
        self.assertEqual((g.call_count, self.deck()), (1, old))

    def test_card_of_a_part_that_became_too_short_is_kept(self):
        seg, quote = self.long_lecture()
        with patch.object(rag, "ollama_generate", side_effect=self.model(quote)):
            study.generate(self.data, A)
            old = self.deck()
            rows = [json.loads(x) for x in seg.read_text("utf-8").splitlines()]
            rows[-1]["text"] = "Спасибо."
            seg.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
            self.assertEqual(study.generate(self.data, A)["parts"], len(old) - 1)
        self.assertEqual(self.deck(), old)

    def test_nothing_missing_needs_no_ollama(self):
        _, quote = self.long_lecture()
        with patch.object(rag, "ollama_generate", side_effect=self.model(quote)):
            study.generate(self.data, A)
        with patch.object(rag, "check_ollama", side_effect=SystemExit("Ollama chưa chạy")) as up:
            with patch.object(exam, "PROMPT_VERSION", exam.PROMPT_VERSION + 1):
                self.assertEqual(study.generate(self.data, A)["added"], 0)
            up.assert_not_called()
            study._concept_path(self.data, A).unlink()
            with patch.object(exam, "PROMPT_VERSION", exam.PROMPT_VERSION + 2), self.assertRaises(SystemExit):
                study.generate(self.data, A)                                  # còn phần thiếu: kiểm Ollama trước
        self.assertIsNone(study.GEN["added"])                                 # dừng giữa chừng thì không báo "đã xử lý đủ"

    def test_concepts_short_or_unknown_lesson(self):
        self.assertEqual(study.generate(self.data, A)["parts"], 0)
        with self.assertRaises(ValueError):
            study.generate(self.data, "../x")

    def test_corrupt_files_do_not_break_tab(self):
        summ = self.data / "lecture_out" / (A + ".summary.json")
        for raw in ("", "null", "[]", '{"sections": 5}', '{"sections": [1, {"start": "a"}, {"start": NaN}]}',
                    '{"sections": [{"start": 1, "terms": 5, "points": {"a": 1}}]}',
                    '{"sections": [{"start": 1, "terms": [{"term": 5, "explain": [1]}, null]}], "takeaways": "x"}'):
            summ.write_text(raw, "utf-8")
            json.dumps(study.build(self.data, "динамика"), allow_nan=False)
        p = study._concept_path(self.data, B)
        p.parent.mkdir(parents=True)
        for cards in ("5", "[1]", "[{}]", '[{"q_ru": 1, "a_vi": 2, "t": "x"}]', '[{"q_ru": "a", "a_vi": "b", "t": NaN}]'):
            p.write_text('{"id": "%s", "cards": %s}' % (B, cards), "utf-8")
            self.assertEqual(study.build(self.data, "динамика")["concepts"], [])

    def test_corrupt_progress_kept(self):
        p = self.data / "study" / "progress.json"
        p.parent.mkdir()
        for raw in ("{hỏng", "[]", '{"known": 1}'):
            p.write_text(raw, "utf-8")
            with self.assertRaises(ValueError):
                study.mark(self.data, "0" * 16, "known")
            self.assertEqual(p.read_text("utf-8"), raw)


if __name__ == "__main__":
    unittest.main()
