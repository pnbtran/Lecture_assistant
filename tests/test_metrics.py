import unittest

import _helpers  # noqa: F401
import metrics as M


class TestRetrievalMetrics(unittest.TestCase):
    def test_recall_and_mrr(self):
        match = [[False], [True], [False]]
        self.assertEqual(M.first_relevant_rank(match), 2)
        self.assertEqual(M.recall_at_k(match, 1, 1), 0.0)
        self.assertEqual(M.recall_at_k(match, 1, 3), 1.0)
        self.assertAlmostEqual(M.reciprocal_rank(match), 0.5)

    def test_recall_multiple_gold(self):
        match = [[True, False], [True, False], [False, True]]
        self.assertEqual(M.recall_at_k(match, 2, 2), 0.5)
        self.assertEqual(M.recall_at_k(match, 2, 3), 1.0)

    def test_no_hits(self):
        self.assertEqual(M.recall_at_k([], 1, 5), 0.0)
        self.assertEqual(M.reciprocal_rank([]), 0.0)
        self.assertIsNone(M.recall_at_k([], 0, 5))

    def test_citation(self):
        match = [[False], [True], [False]]
        p, r = M.citation_scores(match, 1, [1, 2])
        self.assertEqual((p, r), (0.5, 1.0))
        p, r = M.citation_scores(match, 1, [])
        self.assertIsNone(p)
        self.assertEqual(r, 0.0)
        p, r = M.citation_scores(match, 1, [9])          # số trích dẫn ngoài phạm vi bị bỏ
        self.assertIsNone(p)


class TestAnswerMetrics(unittest.TestCase):
    def test_must(self):
        norm = str.lower
        v, miss = M.must_coverage("tù vì quy tắc", [["tù", "тупой"], ["sai"]], norm)
        self.assertEqual(v, 0.5)
        self.assertEqual(miss, ["sai"])
        self.assertEqual(M.must_coverage("x", [["???"]], norm), (None, []))

    def test_claim_stats(self):
        claims = [{"verdict": "supported"}, {"verdict": "unsupported"}, {"verdict": "not_found"},
                  {"verdict": "unverified"}, {"status": "CONTRADICTED", "verdict": "supported"}]
        s = M.claim_stats(claims)
        self.assertEqual(s["claims"], 4)
        self.assertAlmostEqual(s["faithfulness"], 0.25)
        self.assertAlmostEqual(s["hallucination_rate"], 0.5)        # unsupported + CONTRADICTED
        self.assertTrue(s["answer_has_hallucination"])
        self.assertEqual(M.claim_stats([{"verdict": "conclusion"}]), {})


class TestAggregate(unittest.TestCase):
    def test_percentile_nearest_rank(self):
        v = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
        self.assertEqual(M.percentile(v, 50), 5.0)
        self.assertEqual(M.percentile(v, 95), 10.0)
        self.assertIsNone(M.percentile([], 50))

    def test_aggregate_abstention(self):
        rows = [
            {"seconds": 2, "should_abstain": True, "abstained": True, "abstain_correct": True},
            {"seconds": 4, "should_abstain": False, "abstained": True, "abstain_correct": False,
             "recall@5": 1.0, "mrr": 1.0},
            {"seconds": 6, "should_abstain": False, "abstained": False, "abstain_correct": True,
             "recall@5": 0.0, "mrr": 0.0},
            {"error": "x"},
        ]
        a = M.aggregate(rows)
        self.assertEqual(a["n"], 3)
        self.assertEqual(a["errors"], 1)
        self.assertAlmostEqual(a["abstention_accuracy"], 2 / 3, places=3)
        self.assertEqual(a["abstain_on_trap"], 1.0)
        self.assertEqual(a["false_abstention"], 0.5)
        self.assertEqual(a["recall@5"], 0.5)
        self.assertEqual(a["latency_p50"], 4.0)

    def test_legacy_keys(self):
        leg = M.legacy_summary(M.aggregate([{"seconds": 1, "recall@k": 1.0, "mrr": 1.0}]), 8)
        for key in ("found@k", "mrr", "cited_right", "must", "notfound_ok", "supported", "flagged", "seconds"):
            self.assertIn(key, leg)


class TestBootstrap(unittest.TestCase):
    def test_clear_improvement(self):
        a = [0.0] * 20
        b = [1.0] * 20
        r = M.paired_bootstrap(a, b)
        self.assertTrue(r["significant"])
        self.assertAlmostEqual(r["delta"], 1.0)

    def test_noise_not_significant(self):
        a = [0, 1] * 10
        b = [1, 0] * 10
        r = M.paired_bootstrap(a, b)
        self.assertFalse(r["significant"])

    def test_too_few(self):
        self.assertIsNone(M.paired_bootstrap([1], [0]))


if __name__ == "__main__":
    unittest.main()
