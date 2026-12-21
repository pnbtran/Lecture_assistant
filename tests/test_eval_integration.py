"""Kiểm thử tích hợp: dựng chỉ mục từ dữ liệu tổng hợp với Ollama GIẢ LẬP, chạy eval.py run (fast + full), compare."""
import argparse
import json
import unittest

import _helpers
import eval as ev

QSET = """Q: Собственная частота балки определяется из условия?
ID: t-freq
SPLIT: dev
MON: динамика
SOURCE: 27.11 динамика 00:31:40
MUST: sin

Q: Правило построения продольной силы по эпюре поперечных сил?
ID: t-ugol
SPLIT: test
MON: стромех
SOURCE: механика-пр3 00:33:41
MUST: тупо

Q: Говорил ли лектор про вязкое демпфирование?
ID: t-trap
SPLIT: dev
MON: динамика
NOTFOUND: yes

Q: Câu chờ duyệt?
ID: t-pend
STATUS: pending_review
"""


def run_args(data, idx, qf, **kw):
    a = dict(data=str(data), index=str(idx), set=str(qf), split="all", include_pending=False, category=None,
             only=None, fast=False, no_check=False, judge=False, verify_model=None, tag="", k=8)
    a.update(kw)
    return argparse.Namespace(**a)


class TestEvalIntegration(unittest.TestCase):
    def setUp(self):
        _helpers.install_fakes(self.addCleanup)

    def test_run_fast_full_compare(self):
        with _helpers.TempDir() as tmp:
            data, idx = _helpers.make_data(tmp)
            _helpers.build_index(data, idx)
            qf = data / "eval" / "q.txt"
            qf.parent.mkdir(parents=True)
            qf.write_text(QSET, "utf-8")
            ev.cmd_run(run_args(data, idx, qf, fast=True, tag="a"))
            ev.cmd_run(run_args(data, idx, qf, tag="b"))
            res = ev.load_results(data / "eval")
            self.assertEqual(len(res), 2)
            fast, full = res[0][1], res[1][1]
            self.assertEqual(fast["schema"], 2)
            self.assertEqual(fast["metrics"]["n"], 3)               # câu pending bị bỏ
            for key in ("models", "prompts", "retrieval", "index", "dataset", "python"):
                self.assertIn(key, fast["run_config"])
            self.assertEqual(fast["run_config"]["models"]["chat"], "qwen3.5:9b")
            self.assertIn("ANSWER_PROMPT", fast["run_config"]["prompts"])
            self.assertIsNotNone(fast["metrics"]["recall@5"])
            self.assertEqual(fast["metric_kinds"]["faithfulness"], "llm")
            rows = {r["id"]: r for r in full["rows"]}
            self.assertEqual(rows["t-freq"]["rank"], 1)
            self.assertEqual(rows["t-freq"]["must"], 1.0)
            self.assertTrue(rows["t-trap"]["abstained"])
            self.assertTrue(rows["t-trap"]["answer_correct"])
            self.assertIsNotNone(full["metrics"]["faithfulness"])
            self.assertIsNotNone(full["metrics"]["latency_p95"])
            self.assertIn("lang_ru", full["by_category"])
            # các khoá cũ vẫn còn để bảng `compare` cũ chạy được
            for key in ("found@k", "mrr", "must", "notfound_ok"):
                self.assertIn(key, full["summary"])
            c = ev.compare_runs(fast, full)
            self.assertEqual(c["common"], 3)
            ev.cmd_compare(argparse.Namespace(data=str(data), a="prev", b="last", last=10))
            ev.cmd_compare(argparse.Namespace(data=str(data), a=None, b=None, last=10))

    def test_candidate_consent_and_multiline(self):
        import feedback
        with _helpers.TempDir() as tmp:
            data, idx = _helpers.make_data(tmp)
            for consent in (True,False):
                fb, err = feedback.validate(dict(answer_id=str(consent),labels=["correct"],use_as_test=consent))
                self.assertIsNone(err)
                feedback.record(data,fb,{"question":"Question "+str(consent)+"\nQ: injected\nSTATUS: verified"})
            ev.cmd_candidates(argparse.Namespace(data=str(data),index=str(idx),sources="feedback"))
            out, = (data/"eval").glob("candidates-*.txt")
            items = ev.evalset.parse(out.read_text("utf8"))
            self.assertEqual(len(items),1)
            self.assertIn("True",items[0]["q"])
            self.assertEqual(items[0]["status"],"pending_review")
            self.assertEqual(ev.evalset.select(items),[])

    def test_split_filter(self):
        with _helpers.TempDir() as tmp:
            data, idx = _helpers.make_data(tmp)
            _helpers.build_index(data, idx)
            qf = tmp / "q.txt"
            qf.write_text(QSET, "utf-8")
            ev.cmd_run(run_args(data, idx, qf, fast=True, split="test"))
            r = ev.load_results(data / "eval")[-1][1]
            self.assertEqual([x["id"] for x in r["rows"]], ["t-ugol"])

    def test_migrate_keeps_old_file(self):
        with _helpers.TempDir() as tmp:
            d = tmp / "data" / "eval"
            d.mkdir(parents=True)
            old = "Q: a?\nSOURCE: bai 00:01:00\nMUST: ???\n\nQ: b?\nMUST: x\n"
            (d / "questions.txt").write_text(old, "utf-8")
            ev.cmd_migrate(argparse.Namespace(data=str(tmp / "data")))
            self.assertEqual((d / "questions.txt").read_text("utf-8"), old)
            items = ev.evalset.parse((d / "questions_v2.txt").read_text("utf-8"))
            self.assertEqual([x["status"] for x in items], ["pending_review", "verified"])
            with self.assertRaises(SystemExit):                      # không ghi đè
                ev.cmd_migrate(argparse.Namespace(data=str(tmp / "data")))

    def test_candidates_from_lectures_requires_real_quote(self):
        with _helpers.TempDir() as tmp:
            data, idx = _helpers.make_data(tmp)
            _helpers.build_index(data, idx)

            def gen(prompt):
                frag = prompt.split("FRAGMENT:\n", 1)[1]
                real = " ".join(frag.split()[:9])
                return json.dumps({"items": [{"q": "Вопрос с цитатой?", "quote": real, "must": ["x"], "cat": "theory"},
                                             {"q": "Выдуманная цитата?", "quote": "этого текста нет в лекции вообще "
                                              "совсем никак нигде", "must": []}]}, ensure_ascii=False)
            # đoạn tổng hợp ngắn: hạ ngưỡng độ dài để kiểm luồng
            import exam
            orig = exam.windows
            exam.windows = lambda ch, max_sec=420, max_chars=3500: [dict(w, text=w["text"] * 30)
                                                                   for w in orig(ch, max_sec, max_chars)]
            try:
                items = ev.candidates_from_lectures(idx, "динамика", 3, set(), generate=gen)
            finally:
                exam.windows = orig
            self.assertEqual([x["q"] for x in items], ["Вопрос с цитатой?"])
            self.assertEqual(items[0]["status"], "pending_review")
            self.assertEqual(items[0]["origin"], "ai")


if __name__ == "__main__":
    unittest.main()
