"""Hồi quy trên dữ liệu giả, không cần mạng, model hoặc thư mục người dùng."""
import json
import os
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import numpy as np

import _helpers
import app
import assignments
import lecture_tool as lt
import rag
import review
import security_check
import study
import transcript
import verification


class Isolated(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        _helpers.install_fakes(self.addCleanup)


class Cache(Isolated):
    def test_glossary_same_size_and_timestamp(self):
        folder = self.root / "glossary"
        folder.mkdir()
        p = folder / "_chung.txt"
        p.write_text("ошибка => балка", "utf8")
        first = lt.load_glossary(self.root, "")
        st = p.stat()
        p.write_text("ошибка => рамка", "utf8")
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertNotEqual(first.sig, lt.load_glossary(self.root, "").sig)

    def test_bm25_text_after_first_200_chars_ram_and_disk(self):
        for restart in (False, True):
            with self.subTest(restart=restart):
                chunk = {"doc": "one", "id": "legacy", "text": "beam " * 50 + "alpha"}
                rag.get_bm25(self.root, [chunk])
                if restart:
                    rag._BM25_CACHE.clear()
                chunk["text"] = "beam " * 50 + "omega"
                self.assertIn("omega", rag.get_bm25(self.root, [chunk]).tf[0])

    def test_corrupt_token_rows(self):
        chunks = [{"doc": "one", "id": "a", "text": "beam"}]
        rag.get_bm25(self.root, chunks)
        cache = self.root / "bm25_tokens.json"
        d = json.loads(cache.read_text("utf8"))
        cache.write_text(json.dumps(dict(d, toks=[])), "utf8")
        rag._BM25_CACHE.clear()
        self.assertEqual(len(rag.get_bm25(self.root, chunks).tf), 1)

    def test_review_changes_card_evidence(self):
        data, _ = _helpers.make_data(self.root)
        key, p = next(iter(transcript._files(data).items()))
        subject = transcript._subject(key)
        card = dict(id="card", vi="25 Hz", quote="q", refs=[dict(start=0)])
        self.enterContext(patch.object(study, "_CHECKS", {}))
        self.enterContext(patch.object(study, "concepts", return_value=[card]))
        fn = self.enterContext(patch.object(study, "check_card", return_value={}))
        study.checks(data, subject)
        review.patch_path(p).write_text('{"patches":[]}', "utf8")
        study.checks(data, subject)
        self.assertEqual(fn.call_count, 2)

    def test_whisper_cache_respects_directory(self):
        factory = Mock(side_effect=[object(), object()])
        self.enterContext(patch.dict(sys.modules, faster_whisper=NS(WhisperModel=factory)))
        self.enterContext(patch.object(lt, "setup_cuda_dlls"))
        self.enterContext(patch.object(lt, "_MODEL_CACHE", {}))
        args = NS(model="tiny", device="cpu", compute_type="auto", threads=1, model_dir="one")
        a = lt.get_model(args)[0]
        args.model_dir = "two"
        self.assertIsNot(a, lt.get_model(args)[0])


class Recovery(Isolated):
    def test_locked_commit_never_serves_mixed_or_stale_index(self):
        data, idx = _helpers.make_data(self.root)
        _helpers.build_index(data, idx)
        rag.load_index_cached(idx)
        tmp = idx / "chunks.jsonl.tmp"
        tmp.write_bytes((idx / "chunks.jsonl").read_bytes())
        marker = idx / "index.commit"
        marker.write_text("1", "utf8")
        with patch.object(os, "replace", side_effect=PermissionError):
            for load in (rag.load_index, rag.load_index_cached):
                with self.subTest(load=load.__name__), self.assertRaises(OSError):
                    load(idx)
        self.assertTrue(marker.exists())
        self.assertIsNotNone(rag.load_index_cached(idx))
        self.assertFalse(marker.exists())

    def test_newer_db_refused_before_any_schema_change(self):
        p = assignments.db_path(self.root)
        p.parent.mkdir()
        with closing(sqlite3.connect(p)) as db:
            db.executescript("CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);"
                             "INSERT INTO meta VALUES('schema_version','999');")
        before = p.read_bytes()
        with self.assertRaises(RuntimeError):
            assignments.connect(self.root)
        self.assertEqual(before, p.read_bytes())

    def test_missing_segments_not_marked_done(self):
        (self.root / "a.meta.json").write_text('{"duration":10800}', "utf8")
        with self.assertRaises((ValueError, OSError)):
            lt.transcribe(self.root / "a.wav", self.root, NS(force=False, prompt=None, terms=None))

    def test_glossary_or_model_change_rebuilds_summary(self):
        args = NS(lang="vi", subject="A", force=False, chunk_min=5, chunk_chars=1200)
        paras = [dict(start=0, end=1, text="балка")]
        llm = Mock(kind="ollama", model="qwen3.5:9b", return_value='{"overview":"X","points":[]}')
        p = self.root / "a.summary.json"
        def run():
            lt.summarize(paras, llm, args, p)
        run()
        run()
        self.assertEqual(llm.call_count, 2)
        paras[0]["text"] = "рамка"
        run()
        self.assertEqual(llm.call_count, 4)
        llm.model = "gemma3:4b"
        run()
        self.assertEqual(llm.call_count, 6)

    def test_failed_refresh_preserves_previous_and_resumes(self):
        args = NS(lang="vi", subject="", force=False, chunk_min=1, chunk_chars=1500)
        paras = [dict(start=i, end=i + 10, text="балка") for i in (0, 90)]
        llm = Mock(kind="ollama", model="qwen3.5:9b")
        p = self.root / "a.summary.json"
        old = b'{"lang":"ru","overview":"old"}'
        p.write_bytes(old)
        llm.side_effect = ['{"points":[]}', RuntimeError()]
        with self.assertRaises(RuntimeError):
            lt.summarize(paras, llm, args, p)
        self.assertEqual(p.read_bytes(), old)
        llm.side_effect = ['{"points":[]}', '{"overview":"ok"}']
        self.assertEqual(lt.summarize(paras, llm, args, p)["overview"], "ok")
        self.assertEqual(llm.call_count, 4)

    def test_legacy_summary_is_retained_on_refresh(self):
        p = self.root / "a.summary.json"
        old = b'{"lang":"vi","overview":"legacy"}'
        p.write_bytes(old)
        args = NS(lang="vi", subject="A", force=False, chunk_min=5, chunk_chars=1200)
        llm = Mock(kind="ollama", model="qwen3.5:9b", return_value='{"overview":"ok"}')
        lt.summarize([dict(start=0, end=1, text="рама")], llm, args, p)
        self.assertEqual(json.loads(p.read_bytes())["overview"], "ok")
        self.assertTrue(any(x.read_bytes() == old for x in self.root.glob("*.bak*")))


class Evidence(Isolated):
    def test_translation(self):
        for src, vi in [("−25 кН", "25 kN"), ("25 кН", "25 N"), ("25 кН", "25"),
                        ("10⁻³", "10³"), ("L²", "L³"), ("$M=qL^2/8$", "$M=qL^2/4$"),
                        ("$a=b+c$", "$a=b-c$"), ("Сила 10 Н", "Lực 10 N và 20 N")]:
            with self.subTest(src=src, vi=vi):
                self.assertTrue(transcript.missing_numbers(src, vi))

    def test_equivalent_values(self):
        for src, vi in [("−25 кН", "-25 kN"), ("25 мм", "2,5 cm"), ("25 кН", "25000 N"),
                        ("10–15 мм", "10–15 mm"), ("$M=qL^2/8$", "$M = qL^{2}/8$")]:
            with self.subTest(src=src):
                self.assertEqual(transcript.missing_numbers(src, vi), [])

    def test_old_translation_warning_is_recomputed_read_only(self):
        data, _ = _helpers.make_data(self.root)
        key, p = next(iter(transcript._files(data).items()))
        p.write_text(json.dumps(dict(start=0, end=9, text="Сила -25 кН")), "utf8")
        transcript._save_tr(p, {transcript._digest("Сила -25 кН"): {"vi": "Lực 25 kN", "numbers": []}})
        before = transcript._tr_path(p).read_bytes()
        self.assertTrue(transcript.load(data, key)["rows"][0]["numbers"])
        self.assertEqual(before, transcript._tr_path(p).read_bytes())

    def test_signed_quote_and_unit(self):
        self.assertFalse(rag.quote_found("значение момента равно 25 кН", ["значение момента равно -25 кН"]))
        self.assertFalse(rag.quote_found("значение силы равно 25 Н", ["значение силы равно 25 кН"]))

    def test_qa_cannot_borrow_numbers_from_unrelated_source(self):
        quote = "нагрузка составляет -25 кН"
        hits = [dict(kind="lecture", text=quote), dict(kind="lecture", text="Другая нагрузка 25 Н")]
        for wrong in ("25 N", "25 kN", "-25 N"):
            claim = dict(text="Lực " + wrong + " [1,2]", cites=[1, 2], verdict="supported", quote=quote)
            with self.subTest(wrong=wrong):
                self.assertNotEqual(verification.classify(claim, hits)[0], "SUPPORTED")

    def test_summary_lookup_scoped_to_same_subject(self):
        text = "момент для этой балки"
        row = dict(kind="lecture", doc="01", start=0, end=40, file="lecture_out/A/01/01.segments.jsonl", text=text)
        lookup = verification.make_lecture_lookup([row], rag.quote_found)
        self.assertFalse(lookup(dict(row, kind="summary", file="lecture_out/B/01/01.summary.json"), text))
        self.assertTrue(lookup(dict(row, kind="summary", file="lecture_out/A/01/01.summary.json"), text))

    def test_ui_version_and_allowlist(self):
        self.assertIn("2.17.2-dev", app.PAGE)
        self.assertTrue(security_check.allowed_staged(".github/workflows/tests.yml"))
        self.assertFalse(security_check.allowed_staged(".github/workflows/other.yml"))
        self.assertFalse(security_check.allowed_staged("app/ui/private.js"))
        self.assertTrue(security_check.allowed_staged("do_phien_am.bat"))



class LongAudio(Isolated):
    def setUp(self):
        super().setUp()
        self.audio = self.root / "шум.wav"
        self.audio.write_bytes(b"synthetic")
        self.meta = self.root / "шум.meta.json"
        self.seg = self.root / "шум.segments.jsonl"
        self.args = NS(force=False, model="tiny", prompt=None, terms=None, beam_size=2,
                       batch_size=0, no_preemph=True, no_vad=True)
        self.model = Mock()
        # 3 giờ theo trục thời gian nhưng không cấp phát cả mảng 691 MB.
        class Audio:
            def __init__(self, n=10800 * 16000):
                self.n = n

            def __len__(self):
                return self.n

            def __getitem__(self, key):
                if key.step:
                    return [0.0]
                return Audio(self.n - key.start)

        self.enterContext(patch.dict(sys.modules, faster_whisper=NS(decode_audio=lambda *a, **k: Audio())))
        self.enterContext(patch.object(lt, "get_model", return_value=(self.model, "cpu")))
        self.enterContext(patch("integrity.activity", return_value=""))
        self.enterContext(patch.object(lt, "log"))

    def run_audio(self):
        return lt.transcribe(self.audio, self.root, self.args)

    def test_three_hours_interrupt_resume_and_truncation(self):
        def first():
            for i in range(178):
                yield NS(start=i * 60, end=(i + 1) * 60, text=f"строка {i}")
            raise KeyboardInterrupt()

        self.model.transcribe.return_value = first(), None
        with self.assertRaises(KeyboardInterrupt):
            self.run_audio()
        self.assertFalse(self.meta.exists())
        before = self.seg.read_bytes()
        self.audio.write_bytes(b"other-audio")
        with self.assertRaises(ValueError):
            self.run_audio()
        self.assertEqual(before, self.seg.read_bytes())
        self.audio.write_bytes(b"synthetic")
        with self.seg.open("ab") as stream:
            stream.write(b'{"text":"\xd0')
        self.model.transcribe.return_value = [NS(start=0, end=60, text="строка 178"),
                                               NS(start=60, end=120, text="строка 179")], None
        rows, meta = self.run_audio()
        self.assertEqual([s["text"] for s in rows], [f"строка {i}" for i in range(180)])
        self.assertEqual((rows[-1]["end"], meta["duration"]), (10800, 10800))
        self.assertTrue(self.seg.read_bytes().startswith(before))
        self.assertEqual(self.run_audio()[0], rows)
        self.audio.write_bytes(b"other-audio")
        with self.assertRaises(ValueError):
            self.run_audio()
        self.audio.write_bytes(b"synthetic")
        self.seg.write_bytes(before)
        with self.assertRaises(ValueError):
            self.run_audio()

    def test_locked_report_preserves_good_copy(self):
        import safe_files
        p = self.root / "văn bản.txt"
        p.write_text("старая", "utf8")
        with patch.object(os, "replace", side_effect=PermissionError), self.assertRaises(PermissionError):
            safe_files.write_text(p, "new")
        self.assertEqual(p.read_text("utf8"), "старая")
        self.assertFalse(list(self.root.glob("*.tmp")))

    def test_embedding_model_change_requires_reindex(self):
        data, idx = _helpers.make_data(self.root)
        _helpers.build_index(data, idx)
        loaded = rag.load_index(idx)
        with patch.object(rag, "EMBED_MODEL", "other"), self.assertRaises(ValueError):
            rag.search_prepared(idx, loaded, "test", ["test"], np.zeros((1, _helpers.DIM)))

    def test_auto_only_processes_settled_files(self):
        data = self.root / "data"
        lec = data / "lectures"
        lec.mkdir(parents=True)
        for name in ("new.wav", "finished.wav", "copying.wav"):
            (lec / name).write_bytes(b"synthetic")
        with patch.object(app, "DATA", data), patch.object(lt, "process") as process, \
                patch.object(app, "settings", return_value={"assignments_auto": False}), patch.object(app, "job_index"):
            app.job_lectures("A", "vi", pending=[lec / "new.wav"])
        self.assertEqual([c.args[0].name for c in process.call_args_list], ["new.wav"])

    def test_no_stale_summary_after_review(self):
        data, idx = _helpers.make_data(self.root)
        p = next((data / "lecture_out").rglob("*.segments.jsonl"))
        key = p.relative_to(data / "lecture_out").as_posix().removesuffix(".segments.jsonl")
        summary = p.with_name(p.name.replace(".segments.jsonl", ".summary.json"))
        summary.write_text('{"overview":"old","sections":[{"start":0,"end":10,"title":"old"}]}', "utf8")
        original = summary.read_bytes()
        review.patch_path(p).write_text('{"patches":[{"source":"removed"}]}', "utf8")
        self.assertNotIn((summary, "summary"), rag.discover(data))
        self.assertFalse(transcript.summary(data, key)["exists"])
        self.assertEqual(summary.read_bytes(), original)
        deck = study._concept_path(data, key)
        deck.parent.mkdir(parents=True)
        deck.write_text(json.dumps(dict(id=key, cards=[dict(q_ru="Вопрос", a_vi="Câu trả lời", t=0)])), "utf8")
        built = study.build(data, transcript._subject(key))
        self.assertEqual([c["vi"] for c in built["concepts"]], ["Câu trả lời"])
        self.assertFalse(built["lessons"][0]["sections"])

    def test_wrong_sign_and_mixed_citations_warn_in_answer(self):
        quote = "Продольная сила равна -25 кН"
        hits = [dict(kind="lecture", doc="1", start=0, end=5, text=quote),
                dict(kind="lecture", doc="2", start=0, end=5, text="Другая сила равна 25 кН")]
        result = dict(answer="Lực dọc bằng 25 kN [1,2].", hits=hits)
        response = {"results": [dict(id=1, verdict="supported", quote=quote)]}
        with patch.object(rag, "ollama_generate", return_value=json.dumps(response)):
            checked = rag.verify_answer(result, "Lực?")
        self.assertEqual(checked["claims"][0]["matched_cites"], [1])
        self.assertEqual(checked["claims"][0]["verdict"], "partial")
        self.assertEqual(checked["claims"][0]["status"], "PARTIALLY_SUPPORTED")
        self.assertIn("(?)", checked["answer"])

    def test_legacy_warnings_follow_both_texts(self):
        data, _ = _helpers.make_data(self.root)
        key, p = next(iter(transcript._files(data).items()))
        p.write_text(json.dumps(dict(start=0, end=9, text="−25 кН")), "utf8")
        for vi, expected in [("-25 kN", False), ("25 kN", True), ("Âm 25 kN", False)]:
            transcript._save_tr(p, {transcript._digest("−25 кН"): {"vi": vi, "numbers": []}})
            self.assertEqual(bool(transcript.load(data, key)["rows"][0]["numbers"]), expected)



class Operational(Isolated):
    def test_quiet_average_does_not_hide_audible_tail(self):
        import integrity
        raw = [dict(start=0.0, end=60.0, text="слова")]
        act = "0" * 80 + "9" * 10 + "0" * 20
        self.assertLess(integrity.ratio(act, 60, 110), integrity.ACTIVE)
        self.assertEqual([h["kind"] for h in integrity.holes(raw, raw, 110, act)], ["tail"])
        self.assertEqual(integrity.holes(raw, raw, 110, "0" * 110), [])

    def test_watcher_releases_after_process_crash(self):
        import subprocess
        import watch
        code = ("import os,sys; from pathlib import Path; import watch; "
                "os._exit(0 if watch.take_lock(Path(sys.argv[1])) else 1)")
        cmd = [sys.executable, "-B", "-c", code, str(self.root)]
        self.assertEqual(subprocess.run(cmd, cwd=_helpers.APP, timeout=15).returncode, 0)
        self.addCleanup(watch.release_lock, self.root)
        self.assertTrue(watch.take_lock(self.root))
        self.assertFalse(watch.take_lock(self.root))
        self.assertEqual(subprocess.run(cmd, cwd=_helpers.APP, timeout=15).returncode, 1)
        watch.release_lock(self.root)
        self.assertTrue(watch.take_lock(self.root))

    def test_failed_job_preserves_report_and_surfaces_error(self):
        audio = self.root / "b.wav"
        folder = self.root / "b"
        folder.mkdir()
        report = folder / "b.report.md"
        report.write_text("previous report", "utf8")
        (folder / "b.segments.jsonl").write_text('{"text":"слово","start":0,"end":10}\n', "utf8")
        self.enterContext(patch.object(lt, "transcribe", return_value=(
            [dict(start=0, end=10, text="слово")], {"recorded_at": None})))
        self.enterContext(patch.object(lt, "extract_keywords", return_value=[]))
        self.enterContext(patch.object(lt, "summarize", side_effect=RuntimeError("offline")))
        args = NS(out=self.root, llm="ollama", llm_model=None, lang="vi", keywords=10, terms=None)
        with self.assertRaises(RuntimeError):
            lt.process(audio, args)
        self.assertEqual(report.read_text("utf8"), "previous report")

        args.llm = "auto"
        with patch.object(lt, "ollama_running", return_value=False):
            lt.process(audio, args)
        self.assertEqual(report.read_text("utf8"), "previous report")

    def test_cli_failure_status_after_processing_other_files(self):
        audio = [self.root / n for n in ("A.wav", "B.wav")]
        for p in audio:
            p.write_bytes(b"synthetic")
        with patch.object(sys, "argv", ["lecture_tool.py", *map(str, audio)]), \
                patch.object(lt, "process", side_effect=[ValueError(), None]) as work:
            with self.assertRaises(SystemExit) as exc:
                lt.main()
            self.assertNotEqual(exc.exception.code, 0)
            self.assertEqual(work.call_count, 2)
        with patch.object(sys, "argv", ["lecture_tool.py", str(self.root / "missing.wav")]):
            with self.assertRaises(SystemExit) as exc:
                lt.main()
            self.assertNotEqual(exc.exception.code, 0)

    def test_quote_must_not_cut_a_decimal_or_a_spoken_minus(self):
        for quote, text in (("25 кН на опору", "0,25 кН на опору"),
                            ("Давление равно 1", "Давление равно 1.25"),
                            ("25 кН на опору", "Минус 25 кН на опору")):
            with self.subTest(text=text):
                self.assertFalse(rag.quote_found(quote, [text]))
        self.assertTrue(rag.quote_found("25 кН на опору", ["Итого 25 кН на опору."]))

    def test_job_does_not_say_success_after_one_failed_recording(self):
        data = self.root / "data"
        lec = data / "lectures"
        lec.mkdir(parents=True)
        for f in ("A.wav", "B.wav"):
            (lec / f).write_bytes(b"synthetic")
        with patch.object(app, "DATA", data), patch.object(lt, "process", side_effect=[ValueError(), None]) as work, \
                patch.object(app, "settings", return_value={"assignments_auto": False}), patch.object(app, "job_index") as idx:
            with self.assertRaises(RuntimeError):
                app.job_lectures("A", "vi")
        self.assertEqual(work.call_count, 2)
        idx.assert_called_once()

    def test_formula_operator_and_units_in_math(self):
        import evidence
        self.assertTrue(evidence.unsupported("$M=qL^2/8$", "$M=-qL^2/8$"))
        self.assertTrue(evidence.unsupported("$M=qL^2/8$", "$M=qL^2/4$"))
        self.assertFalse(evidence.unsupported("$M=qL^2/8$", "$M = qL^{2}/8$"))
        self.assertFalse(evidence.unsupported("Lực bằng −25000 N", "Усилие равно -25 кН"))
        self.assertTrue(evidence.unsupported("Lực bằng −25 N", "Усилие равно -25 кН"))


