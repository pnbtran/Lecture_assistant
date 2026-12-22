"""v2.14: thuật toán xếp hạng tách ra retrieval.py phải TƯƠNG ĐƯƠNG v2.12 ở cấu hình baseline; các tuỳ chọn mới
(lọc ngày/loại, mở rộng ngữ cảnh, khử trùng, reranker) chỉ có tác dụng khi bật."""
import argparse
import contextlib
import io
import os
import random
import unittest
from datetime import date
from unittest.mock import patch

import numpy as np

import _helpers
import rag
import rerank
import retrieval


def reference_v212(chunks, dense, bm_lists, phrase, allowed, k, subject_of):
    """Bản sao NGUYÊN VĂN phần xếp hạng của rag.search v2.12 (trước khi tách) — dùng làm chuẩn so sánh."""
    rrf = np.zeros(len(chunks))
    rank_lists = [(dense[:, j], 1.0) for j in range(dense.shape[1])]
    for b in bm_lists:
        rank_lists.append((np.asarray(b), 1.0))
    if phrase is not None:
        rank_lists.append((np.asarray(phrase), 2.0))
    for sc, wt in rank_lists:
        sc = np.where(allowed, sc, -np.inf)
        order = np.argsort(-sc)[:60]
        for r, i in enumerate(order):
            if np.isfinite(sc[i]) and sc[i] > 0:
                rrf[i] += wt / (60 + r)
    rrf[~allowed] = 0
    is_sum = np.array([c["kind"] == "summary" for c in chunks])
    rrf[is_sum] *= 0.6
    best = [i for i in np.argsort(-rrf) if rrf[i] > 0]
    sim = dense.max(axis=1)
    picked, n_sum = [], 0
    for i in best:
        if i in picked:
            continue
        c = chunks[i]
        if c["kind"] == "summary":
            if n_sum >= 2:
                continue
            n_sum += 1
            picked.append(i)
            if c.get("start") is not None and c.get("end") is not None:
                cand = [j for j, x in enumerate(chunks)
                        if x["kind"] == "lecture" and x["doc"] == c["doc"] and allowed[j]
                        and c["start"] - 1 <= x["start"] <= c["end"] + 1 and j not in picked]
                if cand:
                    picked.append(max(cand, key=lambda j: sim[j]))
        else:
            picked.append(i)
        if len(picked) >= k:
            break
    out = []
    for rank, i in enumerate(picked[:k + 1]):
        c = dict(chunks[i])
        c["score"] = float(rrf[i])
        c["sim"] = float(sim[i])
        c["subject"] = subject_of(c.get("file", ""))
        if c["kind"] == "lecture" and rank < 4 and i + 1 < len(chunks):
            nx = chunks[i + 1]
            if nx["kind"] == "lecture" and nx["doc"] == c["doc"] and nx["start"] > c["start"] and (i + 1) not in picked:
                extra = nx["text"]
                tail = c["text"][-200:]
                cut = extra.find(tail[-80:]) if len(tail) >= 80 else -1
                if cut >= 0:
                    extra = extra[cut + 80:]
                c["text"] = c["text"] + " " + extra.strip()
                c["end"] = nx["end"]
        out.append(c)
    return out


def synth(seed, n_docs=4, per_doc=12):
    rnd = random.Random(seed)
    chunks = []
    for d in range(n_docs):
        doc = f"{10 + d}.11 bài{d}"
        file = f"lecture_out/môn{d % 2}/{doc}/{doc}.segments.jsonl"
        for j in range(per_doc):
            chunks.append({"id": f"{d}-{j}", "kind": "lecture", "doc": doc, "file": file, "start": j * 100.0,
                           "end": j * 100.0 + 110, "text": " ".join(rnd.choice("абвгдежзик") * 3 for _ in range(30))})
        for j in range(3):
            chunks.append({"id": f"{d}-s{j}", "kind": "summary", "doc": doc, "file": file.replace("segments.jsonl", "summary.json"),
                           "start": j * 400.0, "end": j * 400.0 + 400, "text": "tóm tắt " + str(j)})
    nr = np.random.default_rng(seed)
    n = len(chunks)
    dense = nr.normal(size=(n, rnd.choice([1, 3]))).astype(np.float32)
    bm = [np.clip(nr.normal(size=n), 0, None) for _ in range(dense.shape[1])]
    phrase = np.clip(nr.normal(size=n) - 1, 0, None) if rnd.random() < 0.7 else None
    allowed = nr.random(n) > 0.15
    return chunks, dense, bm, phrase, allowed


def subj(f):
    return f.split("/")[1] if f.count("/") >= 2 else ""


class TestBaselineEquivalence(unittest.TestCase):
    def test_same_hits_as_v212(self):
        for seed in range(60):
            chunks, dense, bm, phrase, allowed = synth(seed)
            for k in (1, 3, 8, 12):
                ref = reference_v212(chunks, dense, bm, phrase, allowed, k, subj)
                new = retrieval.rank(chunks, dense, bm, phrase, allowed, k, retrieval.BASELINE, subj)
                self.assertEqual([(h["id"], h["text"], h["end"], round(h["score"], 12)) for h in ref],
                                 [(h["id"], h["text"], h["end"], round(h["score"], 12)) for h in new],
                                 f"seed={seed} k={k}")

    def test_default_preset_is_baseline(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RAG_RETRIEVAL_PRESET", None)
            self.assertEqual(retrieval.active_config(), retrieval.BASELINE)
        with patch.dict(os.environ, RAG_RETRIEVAL_PRESET="khong-co"):
            with self.assertRaises(ValueError):
                retrieval.active_config()


class TestOptions(unittest.TestCase):
    def test_dense_only_ignores_bm25(self):
        chunks, dense, bm, phrase, allowed = synth(3)
        a = retrieval.rank(chunks, dense, bm, phrase, allowed, 5, retrieval.PRESETS["dense_only"], subj)
        z = [np.zeros_like(b) for b in bm]
        b = retrieval.rank(chunks, dense, z, None, allowed, 5, retrieval.PRESETS["dense_only"], subj)
        self.assertEqual([h["id"] for h in a], [h["id"] for h in b])

    def test_dedup_drops_duplicate_lecture(self):
        text = "собственная частота балки определяется из условия синус равен нулю " * 3
        chunks = [{"id": "a", "kind": "lecture", "doc": "09.10 лк", "file": "x/a", "start": 0, "end": 60, "text": text},
                  {"id": "b", "kind": "lecture", "doc": "09.10 лк (1)", "file": "x/b", "start": 0, "end": 60, "text": text},
                  {"id": "c", "kind": "lecture", "doc": "khác", "file": "x/c", "start": 0, "end": 60,
                   "text": "совсем другая тема про изгиб"}]
        dense = np.array([[0.9], [0.89], [0.5]], dtype=np.float32)
        allowed = np.ones(3, dtype=bool)
        base = retrieval.rank(chunks, dense, [], None, allowed, 3, retrieval.BASELINE, subj)
        dd = retrieval.rank(chunks, dense, [], None, allowed, 3, retrieval.PRESETS["dedup"], subj)
        self.assertEqual([h["id"] for h in base], ["a", "b", "c"])
        self.assertEqual([h["id"] for h in dd], ["a", "c"])

    def test_parent_window_same_file_only(self):
        chunks = [{"id": str(i), "kind": "lecture", "doc": "A", "file": "f/A", "start": i * 60.0, "end": i * 60.0 + 60,
                   "text": f"đoạn{i}"} for i in range(6)]
        chunks.append({"id": "B0", "kind": "lecture", "doc": "B", "file": "f/B", "start": 360, "end": 420, "text": "khác"})
        dense = np.zeros((7, 1), dtype=np.float32)
        dense[3, 0] = 1.0
        allowed = np.ones(7, dtype=bool)
        hits = retrieval.rank(chunks, dense, [], None, allowed, 1, retrieval.PRESETS["parent90"], subj)
        self.assertEqual(hits[0]["id"], "3")
        self.assertEqual(hits[0]["parent"], [2, 4])               # ±90 s: đoạn 2..4, không sang bài B
        self.assertIn("đoạn2", hits[0]["text"])
        self.assertIn("đoạn4", hits[0]["text"])
        self.assertNotIn("khác", hits[0]["text"])

    def test_norm_by_queries_changes_weights_only_when_enabled(self):
        chunks, dense, bm, phrase, allowed = synth(5)
        a = retrieval.fuse(dense, bm, phrase, allowed, retrieval.BASELINE)
        b = retrieval.fuse(dense, bm, phrase, allowed, retrieval.PRESETS["rrf_norm"])
        if dense.shape[1] > 1:
            self.assertFalse(np.allclose(a, b))

    def test_reranker_reorders_head(self):
        chunks, dense, bm, phrase, allowed = synth(7)

        class Fake:
            def score(self, q, passages):
                return [len(p) % 7 for p in passages]
        cfg = retrieval.PRESETS["rerank"]
        hits = retrieval.rank(chunks, dense, bm, phrase, allowed, 5, cfg, subj, reranker=Fake(), query="q")
        self.assertEqual(len(hits), len({h["id"] for h in hits}))
        no = retrieval.rank(chunks, dense, bm, phrase, allowed, 5, cfg, subj, reranker=None)
        base = retrieval.rank(chunks, dense, bm, phrase, allowed, 5, retrieval.BASELINE, subj)
        self.assertEqual([h["id"] for h in no], [h["id"] for h in base])   # không có model -> như baseline


class TestWordPattern(unittest.TestCase):
    def test_letters_only_latin_vietnamese_russian(self):
        # CodeQL: dải À-ỹ (U+00C0–U+1EF9) từng trùm cả Hy Lạp, Ả Rập, Hebrew… — nay chỉ Latin có dấu + Nga
        self.assertEqual(retrieval._wordset("Đường lực cắt — эпюра Ёлки αβγδ שלום مرحبا 123"),
                         {"đường", "lực", "cắt", "эпюра", "ёлки", "123"})


class TestMetadataFilter(unittest.TestCase):
    def test_date_kind_subject(self):
        chunks = [{"kind": "lecture", "doc": "27.11 динамика", "file": "lecture_out/динамика/x"},
                  {"kind": "lecture", "doc": "261204_динамика", "file": "lecture_out/динамика/y"},
                  {"kind": "lecture", "doc": "дианчесое", "file": "lecture_out/динамика/z"},
                  {"kind": "pdf", "doc": "Задание_3.7.pdf", "file": "papers/динамика/p"},
                  {"kind": "lecture", "doc": "11.11 мех", "file": "lecture_out/стромех/m"}]
        dd = {"27.11 динамика": date(2026, 11, 27), "261204_динамика": date(2026, 12, 4), "11.11 мех": date(2026, 11, 11)}
        f = retrieval.Filters(date_from=date(2026, 12, 1))
        self.assertEqual(list(retrieval.metadata_mask(chunks, f, subj, dd.get)), [False, True, False, False, False])
        f = retrieval.Filters(kinds={"pdf"})
        self.assertEqual(list(retrieval.metadata_mask(chunks, f, subj, dd.get)), [False, False, False, True, False])
        f = retrieval.Filters(subject="стромех")
        self.assertEqual(list(retrieval.metadata_mask(chunks, f, subj, dd.get)), [False, False, False, False, True])
        self.assertTrue(all(retrieval.metadata_mask(chunks, retrieval.Filters(), subj, dd.get)))


class TestRerankLoader(unittest.TestCase):
    def test_off_and_missing_model(self):
        self.assertEqual(rerank.load(""), (None, "tắt"))
        with patch.dict(os.environ, RAG_RERANK_DIR=""):
            r, why = rerank.load("onnx")
            self.assertIsNone(r)
            self.assertIn("không tự tải", why)
        with _helpers.TempDir() as tmp, patch.dict(os.environ, RAG_RERANK_DIR=str(tmp)):
            r, why = rerank.load("onnx")
            self.assertIsNone(r)
            self.assertIn("thiếu model.onnx", why)
        self.assertIsNone(rerank.load("http")[0])


class TestSearchIntegration(unittest.TestCase):
    def setUp(self):
        _helpers.install_fakes(self.addCleanup)

    def test_search_date_filter_and_info(self):
        with _helpers.TempDir() as tmp:
            data, idx = _helpers.make_data(tmp)
            _helpers.build_index(data, idx)
            info = {}
            hits, _ = rag.search(idx, "Собственная частота балки", k=3, info=info)
            self.assertTrue(hits)
            self.assertEqual(info["retrieval"], "baseline")
            self.assertIn("intents", info["understanding"])
            hits, _ = rag.search(idx, "Собственная частота балки", k=3, date_from=date(2026, 11, 27),
                                 date_to=date(2026, 11, 27))
            self.assertTrue(hits and all(h["doc"] == "27.11 динамика" for h in hits))
            hits, q = rag.search(idx, "Собственная частота балки", k=3, date_from=date(2030, 1, 1))
            self.assertEqual(hits, [])

    def test_ablation_runs_on_same_queries(self):
        import ablation
        import eval as ev
        import evalset
        from test_eval_integration import QSET
        with _helpers.TempDir() as tmp:
            data, idx = _helpers.make_data(tmp)
            _helpers.build_index(data, idx)
            items = [x for x in evalset.select(evalset.parse(QSET)) if x["sources"]]
            calls = []

            def prep(q):
                calls.append(q)
                return rag.prepare_query(q)
            out = ablation.run_ablation(items, idx, [retrieval.BASELINE, retrieval.PRESETS["rrf_k20"],
                                                     retrieval.PRESETS["dense_only"]], 8, prepare=prep, log=lambda *_: None)
            self.assertEqual(len(calls), len(items))                     # dịch + nhúng MỘT lần mỗi câu
            self.assertEqual(set(out), {"baseline", "rrf_k20", "dense_only"})
            self.assertEqual(out["baseline"]["metrics"]["n"], len(items))
            self.assertIn("vs_baseline", out["rrf_k20"])
            qf = tmp / "q.txt"
            qf.write_text(QSET, "utf-8")
            ablation.cmd_ablate(argparse.Namespace(data=str(data), index=str(idx), set=str(qf), split="all",
                                                   category=None, configs="rrf_k20,no_summary", k=8, tag="t"))
            res = list((data / "eval" / "results").glob("*-ablate-t.json"))
            self.assertEqual(len(res), 1)


class TestIndexLogPrivacy(unittest.TestCase):
    """Quy tắc 17: thông báo hoàn tất không in đường dẫn chỉ mục (kể cả đường dẫn có dấu và khoảng trắng)."""

    def test_done_message_hides_index_path(self):
        _helpers.install_fakes(self.addCleanup)
        with _helpers.TempDir() as tmp:
            root = tmp / "Riêng tư Лекции mật"
            root.mkdir()
            data, _ = _helpers.make_data(root)
            idx = root / "chỉ mục thử"
            idx.mkdir()
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                _helpers.build_index(data, idx)
            text = out.getvalue() + err.getvalue()
            self.assertTrue((idx / "manifest.json").exists())
            self.assertRegex(text, r"Xong: \d+ đoạn \(lecture: \d+\)")
            for private in (str(idx), str(root), root.name, idx.name):
                self.assertNotIn(private, text)


if __name__ == "__main__":
    unittest.main()
