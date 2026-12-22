import unittest

import _helpers  # noqa: F401
import evalset

LEGACY = """# Bộ câu hỏi (định dạng cũ, v2.4–v2.12)

Q: Câu hỏi một?
MON: динамика
SOURCE: 27.11 динамика 00:31:48-00:36:22
MUST: sin | синус
MUST: πn | pi n

Q: Câu hỏi #2 có dấu thăng?
SOURCE: механика-пр3 00:33:41    # <- KIỂM TRA
MUST: ???    # <- ghi ý bắt buộc

Q: Câu bẫy?
NOTFOUND: yes
"""


class TestParse(unittest.TestCase):
    def test_legacy_compatible(self):
        items = evalset.parse(LEGACY)
        self.assertEqual(len(items), 3)
        a, b, c = items
        self.assertEqual(a["mon"], "динамика")
        self.assertEqual(a["sources"][0]["doc"], "27.11 динамика")
        self.assertEqual(a["sources"][0]["lo"], 31 * 60 + 48 - 30)
        self.assertEqual(a["must"], [["sin", "синус"], ["πn", "pi n"]])
        self.assertEqual(b["q"], "Câu hỏi #2 có dấu thăng?")            # dấu # trong câu hỏi giữ nguyên
        self.assertEqual(b["sources"][0]["doc"], "механика-пр3")         # chú thích sau # bị bỏ
        self.assertTrue(c["notfound"])
        for it in items:                                                 # mặc định cho file cũ
            self.assertEqual(it["status"], "verified")
            self.assertIn(it["split"], ("dev", "test"))
            self.assertTrue(it["id"].startswith("q-"))
        self.assertIn("no_answer", c["cats"])
        self.assertIn("lang_vi", a["cats"])

    def test_new_keys_and_roundtrip(self):
        text = ("Q: Что такое собственная частота?\nID: x-1\nCAT: theory, formula\nSPLIT: test\n"
                "STATUS: pending_review\nORIGIN: ai\nREF: Частота # с решёткой\nNOTE: заметка\nMUST: частот\n")
        it = evalset.parse(text)[0]
        self.assertEqual(it["id"], "x-1")
        self.assertEqual(it["cats"][:2], ["theory", "formula"])
        self.assertIn("lang_ru", it["cats"])
        self.assertEqual(it["split"], "test")
        self.assertEqual(it["status"], "pending_review")
        self.assertEqual(it["ref"], "Частота # с решёткой")
        again = evalset.parse(evalset.dump_item(it))[0]
        for k in ("id", "cats", "split", "status", "origin", "ref", "must"):
            self.assertEqual(again[k], it[k], k)

    def test_unknown_status_becomes_pending(self):
        it = evalset.parse("Q: a?\nSTATUS: maybe\n")[0]
        self.assertEqual(it["status"], "pending_review")


class TestSplitSelect(unittest.TestCase):
    def test_split_stable_and_balanced(self):
        ids = [f"q-{i}" for i in range(1000)]
        s1 = [evalset.auto_split(i) for i in ids]
        self.assertEqual(s1, [evalset.auto_split(i) for i in ids])
        share = s1.count("test") / len(s1)
        self.assertTrue(0.25 < share < 0.35, share)

    def test_select(self):
        items = evalset.parse("Q: a?\nSPLIT: dev\n\nQ: b?\nSPLIT: test\n\nQ: c?\nSTATUS: pending_review\nSPLIT: dev\n"
                              "\nQ: d?\nSTATUS: rejected\nSPLIT: dev\n")
        self.assertEqual([x["q"] for x in evalset.select(items)], ["a?", "b?"])
        self.assertEqual([x["q"] for x in evalset.select(items, "dev")], ["a?"])
        self.assertEqual([x["q"] for x in evalset.select(items, "dev", include_pending=True)], ["a?", "c?"])
        self.assertEqual(evalset.select(items, category="lang_ru"), [])


class TestCandidates(unittest.TestCase):
    def test_history_candidates_pending_and_dedup(self):
        hist = [{"question": "Câu A?", "sources": ["27.11 динамика · 00:01:00"]},
                {"question": "câu  a?", "sources": []},
                {"question": "Câu B?", "sources": []}]
        items = evalset.candidates_from_history(hist, existing={evalset.norm("Câu B?")})
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual(it["status"], "pending_review")
        self.assertEqual(it["origin"], "history")
        self.assertEqual(it["must"], [["???"]])
        parsed = evalset.parse(evalset.dump_item(it))[0]
        self.assertEqual(parsed["sources"][0]["doc"], "27.11 динамика")
        self.assertEqual(parsed["status"], "pending_review")

    def test_feedback_candidates_only_marked(self):
        fb = [{"question": "Q1?", "use_as_test": False, "labels": ["wrong_content"]},
              {"question": "Q2?", "use_as_test": True, "labels": ["correct"], "sources": ["bai · 00:10:00"],
               "correct_answer": ""},
              {"question": "Q3?", "use_as_test": True, "labels": ["wrong_content"], "correct_answer": "Đáp án đúng",
               "sources": ["sai · 00:01:00"]}]
        items = evalset.candidates_from_feedback(fb, set())
        self.assertEqual([x["q"] for x in items], ["Q2?", "Q3?"])
        self.assertEqual(items[0]["sources"][0]["raw"], "bai 00:10:00")   # 'Chính xác' -> nguồn đã dùng
        self.assertEqual(items[1]["sources"], [])                         # nguồn sai không thành SOURCE
        self.assertEqual(items[1]["ref"], "Đáp án đúng")
        self.assertTrue(all(x["status"] == "pending_review" for x in items))

    def test_write_candidates_new_file(self):
        with _helpers.TempDir() as tmp:
            p1 = evalset.write_candidates(tmp, [evalset.parse("Q: a?\n")[0]], "t")
            self.assertTrue(p1.exists())
            self.assertIsNone(evalset.write_candidates(tmp, [], "t"))


if __name__ == "__main__":
    unittest.main()
