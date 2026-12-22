"""v2.14: hiểu câu hỏi (luật), 5 trạng thái kiểm chứng, sửa lỗi audit (doc_date YYMMDD, câu trích tiếng Việt)."""
import unittest
from datetime import date

import _helpers  # noqa: F401
import query_understanding as qu
import rag
import verification as V

SUBJ = ["динамика", "стромех", "Мат", "физика"]
REF = date(2026, 12, 21)


class TestQueryUnderstanding(unittest.TestCase):
    def test_intents(self):
        cases = {
            "Khi nào phải nộp bài tập 3.7?": {"deadline", "exercise"},
            "Thầy yêu cầu gì cho buổi sau?": {"requirement", "temporal"},
            "Công thức tần số riêng của dầm là gì?": {"formula", "term_lookup"},
            "So sánh phương pháp lực và phương pháp chuyển vị": {"comparison"},
            "Что такое матрица масс?": {"term_lookup", "formula"},
            "Когда сдавать РГР?": {"deadline", "exercise"},
            "Dầm liên tục chịu tải như thế nào": {"theory"},
        }
        for q, want in cases.items():
            self.assertTrue(want <= set(qu.detect_intents(q)), (q, qu.detect_intents(q)))

    def test_subject_detection_conservative(self):
        self.assertEqual(qu.detect_subject("bài động lực học hôm trước", SUBJ), "динамика")
        self.assertEqual(qu.detect_subject("в строительной механике", SUBJ), None)   # 'строительн' khác dạng
        self.assertEqual(qu.detect_subject("строительная механика: эпюры", SUBJ), "стромех")
        self.assertIsNone(qu.detect_subject("động lực học và cơ học kết cấu", SUBJ))  # 2 môn -> không đoán
        self.assertIsNone(qu.detect_subject("toán", ["динамика"]))                   # môn không có thư mục

    def test_dates_not_confused_with_exercise(self):
        self.assertEqual(qu.detect_dates("bài 27.11 nói gì", REF), [date(2026, 11, 27)])
        self.assertEqual(qu.detect_dates("ngày 4/12 thầy dặn gì", REF), [date(2026, 12, 4)])
        self.assertEqual(qu.detect_dates("лекция 4 декабря", REF), [date(2026, 12, 4)])
        self.assertEqual(qu.detect_dates("bài tập 3.7 làm thế nào", REF), [])
        self.assertEqual(qu.detect_dates("ngày 31.12", REF), [date(2025, 12, 31)])     # tương lai -> năm trước
        self.assertEqual(qu.detect_dates("tuần trước thầy nói gì", REF), [])           # không suy diễn

    def test_understand_entities(self):
        u = qu.understand("Задание 3.5: как найти EI и ω на лекции 7 (27.11)?", SUBJ, terms=["матрица масс"], ref=REF)
        self.assertIn("3.5", u["exercise_numbers"])
        self.assertEqual(u["lecture_numbers"], [7])
        self.assertIn("EI", u["math_symbols"])
        self.assertEqual(u["dates"], ["2026-11-27"])
        self.assertEqual(u["suggested_filters"]["date_from"], "2026-11-27")


def claim(verdict, text="Câu khẳng định [1].", cites=(1,), quote="x", note=""):
    return {"verdict": verdict, "text": text, "cites": list(cites), "quote": quote, "note": note}


LEC = {"kind": "lecture", "doc": "27.11 динамика", "text": "Консультация 15 января, экзамен 16 января.", "start": 0, "end": 60}
SUM = {"kind": "summary", "doc": "27.11 динамика", "text": "Thông báo: thi ngày 16/1.", "start": 0, "end": 600}


class TestVerificationStatus(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(V.classify(claim("supported", "Thi ngày 16 tháng 1 [1]."), [LEC])[0], "SUPPORTED")
        self.assertEqual(V.classify(claim("partial"), [LEC])[0], "PARTIALLY_SUPPORTED")
        self.assertEqual(V.classify(claim("unverified"), [LEC])[0], "INFERRED")
        self.assertEqual(V.classify(claim("unsupported"), [LEC])[0], "NOT_FOUND")
        self.assertEqual(V.classify(claim("no_citation", cites=()), [LEC])[0], "NOT_FOUND")
        self.assertEqual(V.classify(claim("off_topic"), [LEC])[0], "NOT_FOUND")
        self.assertEqual(V.classify(claim("unsupported", note="nguồn nói ngược lại: tù chứ không nhọn"), [LEC])[0],
                         "CONTRADICTED")
        for v in ("not_found", "conclusion", "task"):
            self.assertIsNone(V.classify(claim(v), [LEC])[0])

    def test_quote_alone_is_not_enough_numbers(self):
        st, why = V.classify(claim("supported", "Thi ngày 18 tháng 1 [1]."), [LEC])
        self.assertEqual(st, "PARTIALLY_SUPPORTED")
        self.assertIn("18", why)

    def test_summary_only_is_inferred_unless_found_in_lecture(self):
        self.assertEqual(V.classify(claim("supported", "Thi ngày 16 [1]."), [SUM])[0], "INFERRED")
        look = V.make_lecture_lookup([LEC], lambda q, texts: any(q in t for t in texts))
        c = claim("supported", "Thi ngày 16 [1].", quote="экзамен 16 января")
        self.assertEqual(V.classify(c, [SUM], look)[0], "SUPPORTED")

    def test_never_upgrades(self):
        self.assertNotEqual(V.classify(claim("partial", "Thi ngày 16 [1]."), [LEC])[0], "SUPPORTED")

    def test_annotate_counts(self):
        cl = [claim("supported", "Thi ngày 16 [1]."), claim("unsupported"), claim("not_found", cites=())]
        counts = V.annotate(cl, [LEC])
        self.assertEqual(counts["SUPPORTED"], 1)
        self.assertEqual(counts["NOT_FOUND"], 1)
        self.assertIsNone(cl[2]["status"])


class TestAuditRegressions(unittest.TestCase):
    def test_doc_date_yymmdd(self):
        for name, want in {"261204_динамика": date(2026, 12, 4), "261211_мех1": date(2026, 12, 11),
                           "261214_физика": date(2026, 12, 14)}.items():
            got = rag.doc_date(name)
            if got is not None:              # chỉ None nếu chạy kiểm thử TRƯỚC ngày đó (ngày ở tương lai bị bỏ)
                self.assertEqual(got, want, name)
        self.assertIsNone(rag.doc_date("391231_x"))          # ngày tương lai xa -> không nhận
        self.assertIsNone(rag.doc_date("дианчесое"))
        self.assertIsNone(rag.doc_date("Задание_3.7.pdf"))

    def test_doc_date_old_formats_unchanged(self):
        self.assertEqual(rag.doc_date("2026-10-16_x"), date(2026, 10, 16))
        self.assertEqual(rag.doc_date("16.10-лек7-стомех").timetuple()[1:3], (10, 16))
        self.assertEqual(rag.doc_date("1610 динамика").timetuple()[1:3], (10, 16))
        self.assertEqual(rag.doc_date("11. 11 динамика").timetuple()[1:3], (11, 11))
        self.assertEqual(rag.doc_date("30-11 мат лек").timetuple()[1:3], (11, 30))

    def test_vietnamese_quote_changed_meaning_rejected(self):
        # Audit H3: trước v2.14 trả True
        self.assertFalse(rag.quote_found("mô men tại gối bằng không",
                                         ["mô men tại gối đạt cực đại, lực cắt bằng không"]))
        self.assertTrue(rag.quote_found("mô men tại gối bằng không", ["ta thấy mô men tại gối bằng không vì khớp"]))
        # tiếng Nga không đổi
        self.assertTrue(rag.quote_found("поперечная сила равна нулю в шарнире",
                                        ["значит поперечная сила равна нулю в шарнире всегда"]))


if __name__ == "__main__":
    unittest.main()
