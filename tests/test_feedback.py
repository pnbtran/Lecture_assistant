import unittest

import _helpers
import feedback


class TestFeedback(unittest.TestCase):
    def test_validate(self):
        ok, err = feedback.validate({"answer_id": "abc123", "labels": ["wrong_source", "missing_info"]})
        self.assertIsNone(err)
        self.assertEqual(ok["labels"], ["wrong_source", "missing_info"])
        self.assertIsNotNone(feedback.validate({"answer_id": "../x", "labels": ["correct"]})[1])
        self.assertIsNotNone(feedback.validate({"answer_id": "a1", "labels": ["hack"]})[1])
        self.assertIsNotNone(feedback.validate({"answer_id": "a1", "labels": ["correct", "wrong_source"]})[1])
        self.assertIsNotNone(feedback.validate({"answer_id": "a1", "labels": []})[1])
        ok, err = feedback.validate({"answer_id": "a1", "labels": [], "correct_answer": "x" * 9000})
        self.assertIsNone(err)
        self.assertEqual(len(ok["correct_answer"]), 5000)

    def test_record_load_stats(self):
        with _helpers.TempDir() as tmp:
            data = tmp / "data"
            hist = [{"id": "a1", "question": "Q?", "answer": "A [1].", "sources": ["bai · 00:01:00"]}]
            h = feedback.find_history(hist, "a1")
            fb, _ = feedback.validate({"answer_id": "a1", "labels": ["wrong_content"], "use_as_test": True})
            feedback.record(data, fb, h)
            fb2, _ = feedback.validate({"answer_id": "a1", "labels": ["correct"]})
            feedback.record(data, fb2, h)                       # phản hồi lại: lấy lần cuối
            fb3, _ = feedback.validate({"answer_id": "b2", "labels": ["missing_info"]})
            r3 = feedback.record(data, fb3, None)
            self.assertFalse(r3["found_in_history"])
            items = feedback.load(data)
            self.assertEqual(len(items), 3)
            self.assertEqual(items[0]["question"], "Q?")
            st = feedback.stats(items)
            self.assertEqual(st["answers_rated"], 2)
            self.assertEqual(st["human_correct_rate"], 0.5)
            self.assertIsNone(feedback.find_history(hist, "zz"))


if __name__ == "__main__":
    unittest.main()
