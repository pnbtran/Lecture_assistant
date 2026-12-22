"""Tab Ôn tập: gom từ vựng, sơ đồ tư duy và lưu tiến độ. Dữ liệu giả, thư mục tạm."""
import json
import unittest

import _helpers
import study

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
        self.assertEqual(d["lessons"][0]["sections"][0]["points"], ["ý ω"])

    def test_no_summary_no_lesson(self):
        self.assertEqual(study.build(self.data, "стромех"), {"subject": "стромех", "lessons": [], "cards": []})
        self.assertEqual(study.subjects(self.data), ["динамика", "стромех"])

    def test_short(self):
        for src, want in (("tần số riêng (natural)", "tần số riêng"), ("Bậc tự do là số biến độc lập", "bậc tự do"),
                          ("x" * 80, ""), ("SCAD (phần mềm)", "SCAD"), ("", "")):
            self.assertEqual(study._short(src), want)

    def test_mark(self):
        cid = study.build(self.data, "динамика")["cards"][0]["id"]
        self.assertEqual(study.mark(self.data, cid, "known")["known"], [cid])
        study.mark(self.data, cid, "hide")
        study.mark(self.data, cid, "fix", "  nghĩa   đúng ")
        self.assertEqual(study.progress(self.data), {"known": [cid], "hidden": [cid], "fixes": {cid: "nghĩa đúng"}})
        for a in ("unknown", "show", "fix"):
            study.mark(self.data, cid, a)
        self.assertEqual(study.progress(self.data), {"known": [], "hidden": [], "fixes": {}})
        for bad in (("../x", "known", ""), (cid, "xoá", ""), (None, "known", ""), (cid, "fix", "x" * 301), (cid, "fix", 5)):
            with self.assertRaises(TypeError):
                study.mark(self.data, *bad)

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
