"""Toàn vẹn bản phiên âm, bản sửa, phiên âm lại, bộ đo: Whisper giả, âm thanh tổng hợp, thư mục tạm. Không cần GPU."""
import argparse
import json
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np

import _helpers
import asr_eval
import integrity
import lecture_tool as lt
import rag
import retranscribe
import review
import transcript
from test_app_api import TestAppApi as ApiBase

KEY = "динамика/27.11 динамика/27.11 динамика"
SR = 16000


def seg(a, b, text, **kw):
    return NS(start=a, end=b, text=text, **kw)


def whisper(batched, sequential=None):
    """Mô-đun faster_whisper giả. batched/sequential: hàm (số giây âm thanh, tham số) -> các đoạn."""
    calls = []

    class Pipe:
        def __init__(self, model):
            pass

        def transcribe(self, wav, **kw):
            calls.append(("lô", len(wav) / SR, kw))
            return iter(batched(len(wav) / SR, kw)), NS(duration_after_vad=len(wav) / SR / 2)

    def seq(wav, **kw):
        calls.append(("tuần tự", len(wav) / SR, kw))
        return iter((sequential or batched)(len(wav) / SR, kw)), None
    mod = types.ModuleType("faster_whisper")
    mod.BatchedInferencePipeline = Pipe
    mod.decode_audio = lambda p, sampling_rate: np.zeros(SR * 120, dtype="float32")
    return mod, NS(transcribe=seq), calls


class Resume(unittest.TestCase):
    def setUp(self):
        self.tmp = _helpers.TempDir()
        self.dir = self.tmp.__enter__()
        self.addCleanup(self.tmp.__exit__, None, None, None)
        self.seg = self.dir / "b.segments.jsonl"

    def go(self, **kw):
        def talk(sec, _):
            off = 120 - sec
            return [seg(a - off, a + 30 - off, f"câu {a}", avg_logprob=-0.31234, no_speech_prob=0.1,
                        compression_ratio=1.2) for a in (0, 30, 60, 90) if a >= off - 1e-6]
        mod, model, self.calls = whisper(talk)
        a = argparse.Namespace(force=False, beam_size=None, batch_size=8, prompt=None, terms=None, model="large-v3", **kw)
        with patch.dict(sys.modules, faster_whisper=mod), patch.object(lt, "get_model", lambda _: (model, "cuda")):
            return lt.transcribe(Path("b.m4a"), self.dir, a)

    def test_cut_line_loses_nothing(self):
        """Tắt máy giữa lúc ghi rồi chạy tiếp: trước v2.17 mọi đoạn sau dòng dở bị mất mà bài vẫn được đánh dấu xong."""
        for tail in ('{"start": 30, "en', '{"start": 30, "end": 60, "text": "câu 30"}', ""):
            with self.subTest(tail=tail):
                (self.dir / "b.meta.json").unlink(missing_ok=True)
                self.seg.write_text('{"start": 0, "end": 30, "text": "câu 0"}\n' + tail, "utf-8")
                segs, _ = self.go()
                self.assertEqual([s["text"] for s in segs], ["câu 0", "câu 30", "câu 60", "câu 90"])

    def test_confidence_and_settings_saved(self):
        segs, meta = self.go()
        raw = lt.read_jsonl(self.seg)
        self.assertEqual((raw[0]["avg_logprob"], raw[0]["no_speech_prob"], raw[0]["compression_ratio"]), (-0.312, 0.1, 1.2))
        self.assertEqual(set(segs[0]), {"start", "end", "text"})            # đầu ra cho các bước sau giữ nguyên dạng cũ
        self.assertEqual(meta["heard"], {"from": 0.0, "seconds": 60.0})
        self.assertEqual(meta["settings"]["vad"], {"threshold": 0.25, "min_silence_duration_ms": 1500, "speech_pad_ms": 600})
        self.assertEqual(len(integrity.load_levels(self.seg)), 120)
        self.assertFalse(list(self.dir.glob("*.tmp")))

    def test_default_whisper_arguments_unchanged(self):
        self.go()
        self.assertEqual(self.calls[0][2], {
            "language": "ru", "beam_size": 5, "initial_prompt": None, "vad_filter": True, "batch_size": 8,
            "vad_parameters": {"threshold": 0.25, "min_silence_duration_ms": 1500, "speech_pad_ms": 600},
            "no_speech_threshold": None, "log_prob_threshold": None})

    def test_level_failure_keeps_transcript(self):
        with patch.object(integrity, "activity", side_effect=MemoryError):
            segs, _ = self.go()
        self.assertEqual(len(segs), 4)


class Junk(unittest.TestCase):
    def test_real_speech_next_to_junk_is_kept(self):
        """Trước đây một câu rác ở cuối làm mất cả đoạn 30 giây lời thật."""
        real = "Те, кто получил зачёт, могут идти. Остальные ждут до пяти часов."
        for text in (real + " Субтитры делал DimaTorzok", "Субтитры сделал DimaTorzok. " + real, real + " Продолжение следует..."):
            with self.subTest(text=text):
                self.assertEqual(lt.clean_segments([{"start": 0, "end": 25, "text": text}])[0]["text"], real)
        self.assertEqual(lt.cut_junk(real[:-1] + " субтитры делал DimaTorzok"), real[:-1])

    def test_pure_junk_still_dropped(self):
        for text in ("Субтитры сделал DimaTorzok", "Продолжение следует...", "Редактор субтитров А. Семкин Корректор А. Егорова",
                     "Спасибо. Субтитры делал DimaTorzok"):
            self.assertEqual(lt.clean_segments([{"start": 0, "end": 25, "text": text}]), [], text)
        self.assertEqual(lt.cut_junk("Обычная фраза."), "Обычная фраза.")


class Flags(unittest.TestCase):
    def test_segment_flags(self):
        f = lambda a, b, t, **kw: integrity.segment_flags({"start": a, "end": b, "text": t, **kw})
        normal = "Собственная частота балки определяется из граничных условий, а форма колебаний это половина волны."
        self.assertEqual(f(0, 10, normal), [])
        self.assertEqual(f(0, 9, "Да."), [])                                  # đoạn ngắn không bị coi là thưa
        self.assertEqual(f(0, 3390, normal), ["sparse", "wide"])
        self.assertEqual(f(0, 20, "и так далее " * 30), ["loop"])
        self.assertEqual(f(0, 10, normal, avg_logprob=-1.4), ["low_conf"])
        self.assertEqual(f(0, 10, normal + " 25 кН", no_speech_prob=0.9), ["low_conf", "numbers"])
        self.assertEqual(f(0, 10, normal, avg_logprob=None, no_speech_prob="x"), [])

    def test_activity(self):
        rng = np.random.default_rng(1)
        wav = rng.normal(0, 1e-3, SR * 100).astype("float32")
        t = np.arange(SR * 20) / SR
        wav[SR * 40:SR * 60] += (0.1 * np.sin(2 * np.pi * 440 * t)).astype("float32")
        wav[SR * 70:SR * 90] += (0.1 * np.sin(2 * np.pi * 50 * t)).astype("float32")       # tiếng ù điện: ngoài dải tiếng nói
        act = integrity.activity(wav)
        self.assertEqual(len(act), 100)
        self.assertEqual((integrity.ratio(act, 0, 40), integrity.ratio(act, 41, 59), integrity.ratio(act, 71, 89)), (0, 1, 0))
        self.assertEqual(integrity.activity(np.zeros(100, dtype="float32")), "")
        self.assertIsNone(integrity.ratio("", 0, 5))

    def test_holes(self):
        raw = [{"start": 12, "end": 40, "text": "Первая часть лекции."}, {"start": 40, "end": 70, "text": "Продолжение следует..."},
               {"start": 100, "end": 130, "text": "Вторая часть."}]
        shown = lt.clean_segments(raw)
        kinds = lambda act: [(h["kind"], h["start"], h["end"]) for h in integrity.holes(raw, shown, 200, act)]
        every = [("head", 0, 12), ("hidden", 40, 70), ("gap", 70, 100), ("tail", 130, 200)]
        self.assertEqual(kinds(""), every)                                    # chưa đo: báo hết, không đoán là im lặng
        self.assertEqual(kinds("a" * 200), every)
        self.assertEqual(kinds("0" * 200), [every[1]])                       # đo thấy yên: chỉ còn chỗ máy đã ẩn
        self.assertEqual(kinds("0" * 130 + "a" * 70), [every[1], every[3]])
        self.assertEqual([h["kind"] for h in integrity.holes([], [], 50)], ["gap"])

    def test_report_has_no_content(self):
        raw = [{"start": 0, "end": 60, "text": "Секретное слово"}]
        self.assertNotIn("Секрет", json.dumps(integrity.report(raw, raw, 60), ensure_ascii=False))


class Review(unittest.TestCase):
    def setUp(self):
        _helpers.install_fakes(self.addCleanup)
        self.tmp = _helpers.TempDir()
        self.data, self.idx = _helpers.make_data(self.tmp.__enter__())
        self.addCleanup(self.tmp.__exit__, None, None, None)
        transcript._CACHE.clear()
        self.seg = self.data / "lecture_out" / (KEY + ".segments.jsonl")
        self.before = self.seg.read_bytes()
        self.addCleanup(lambda: self.assertEqual(self.seg.read_bytes(), self.before))      # bản gốc không bao giờ đổi

    def save(self, start, end, rows, source="manual"):
        return transcript.save_review(self.data, KEY, {"start": start, "end": end, "rows": rows, "source": source})

    def texts(self):
        return [s["text"] for s in lt.load_segments(self.seg, self.data, "динамика")]

    def test_edit_undo_history(self):
        old = self.texts()
        d = self.save(150, 200, [{"start": 150, "end": 200, "text": "  Исправленный\nтекст. "}])
        self.assertEqual((d["rows"][1]["text"], d["rows"][1]["source"], d["rows"][1]["raw"]), ("Исправленный текст.", "manual", old[1]))
        self.assertEqual(self.texts()[1], "Исправленный текст.")
        self.save(150, 200, [{"start": 150, "end": 170, "text": "Раз."}, {"start": 170, "end": 200, "text": "Два."}], "retry")
        self.assertEqual(len(self.texts()), 5)
        self.save(150, 200, None)
        self.assertEqual(self.texts(), old)
        d = json.loads(review.patch_path(self.seg).read_text("utf-8"))
        self.assertEqual((d["patches"], len(d["history"])), ([], 2))

    def test_human_text_not_changed_by_glossary(self):
        g = self.data / "glossary"
        g.mkdir()
        (g / "динамика.txt").write_text("частота => частотка\n", "utf-8")
        self.assertIn("частотка", self.texts()[2])
        self.save(1900, 1960, [{"start": 1900, "end": 1960, "text": "Моя частота."}])
        self.assertEqual(self.texts()[2], "Моя частота.")

    def test_fill_gap_and_mark_silent(self):
        d = transcript.load(self.data, KEY)
        gap = next(h for h in d["holes"] if h["start"] == 200)
        self.assertEqual((gap["kind"], gap["end"], gap["active"]), ("gap", 1900, None))
        d = self.save(200, 1900, [{"start": 300, "end": 302, "text": "Короткая реплика."}])
        self.assertIn("Короткая реплика.", [r["text"] for r in d["rows"]])
        self.assertNotIn(200, [h["start"] for h in d["holes"]])
        d = self.save(200, 1900, [], "checked")
        self.assertEqual((len(d["rows"]), 200 in [h["start"] for h in d["holes"]]), (4, False))

    def test_stale_patch_ignored_not_lost(self):
        self.save(150, 200, [{"start": 150, "end": 200, "text": "Правка."}])
        self.save(200, 1900, [{"start": 300, "end": 330, "text": "В пропуске."}])
        redo = [{"start": 150, "end": 200, "text": "Новая расшифровка."}, {"start": 290, "end": 340, "text": "Теперь здесь есть речь."}]
        self.assertEqual([s["text"] for s in review.apply(redo, redo, review.patches(self.seg))], [s["text"] for s in redo])
        self.assertEqual(len(review.patches(self.seg)), 2)

    def test_bad_input(self):
        row = {"start": 150, "end": 200, "text": "x"}
        for start, end, rows, source in ((150, 199, [row], "manual"), ("150", 200, [row], "manual"), (float("nan"), 200, [row], "manual"),
                                         (True, 200, [row], "manual"), (150, 200, "x", "manual"), (150, 200, [{"start": 0, "end": 9, "text": "x"}], "manual"),
                                         (150, 200, [{**row, "text": 5}], "manual"), (150, 200, [row], "admin"), (150, 200, [row] * 1001, "manual")):
            with self.subTest(start=start, end=end, source=source), self.assertRaises(ValueError):
                self.save(start, end, rows, source)
        self.assertFalse(review.patch_path(self.seg).exists())
        with self.assertRaises(LookupError):
            transcript.save_review(self.data, "../x", {})

    def test_corrupt_file_kept(self):
        review.patch_path(self.seg).write_text("{hỏng", "utf-8")
        self.assertEqual(len(self.texts()), 4)                                # hỏi đáp vẫn dùng được bản máy
        self.assertTrue(transcript.load(self.data, KEY)["edit_error"])
        with self.assertRaises(ValueError):
            self.save(150, 200, [{"start": 150, "end": 200, "text": "x"}])
        self.assertEqual(review.patch_path(self.seg).read_text("utf-8"), "{hỏng")

    def test_index_follows_edit(self):
        _helpers.build_index(self.data, self.idx)
        self.save(150, 200, [{"start": 150, "end": 200, "text": "Уникальнаяправка расчётной схемы."}])
        rag.cmd_index(argparse.Namespace(data=str(self.data), index=str(self.idx), rebuild=False))
        self.assertIn("Уникальнаяправка", (self.idx / "chunks.jsonl").read_text("utf-8"))
        self.assertEqual({k for _, k in rag.discover(self.data)}, {"lecture"})      # tệp phụ không lọt vào chỉ mục


class Retry(unittest.TestCase):
    def setUp(self):
        self.tmp = _helpers.TempDir()
        self.seg = self.tmp.__enter__() / "b.segments.jsonl"
        self.addCleanup(self.tmp.__exit__, None, None, None)
        self.seg.write_text('{"start": 40, "end": 60, "text": "Старое."}\n', "utf-8")

    def go(self, start, end, batched, sequential=None):
        mod, model, calls = whisper(batched, sequential)
        with patch.dict(sys.modules, faster_whisper=mod), patch.object(lt, "get_model", lambda _: (model, "cuda")), \
             patch.object(retranscribe, "free_gpu") as free:
            item = retranscribe.run(self.seg, Path("b.m4a"), start, end, 120)
        free.assert_called_once()
        return {c["variant"]: c for c in item["candidates"]}, calls

    def test_context_words_outside_are_dropped(self):
        w = lambda a, b, t, p: NS(start=a, end=b, word=t, probability=p)

        def seq(sec, kw):
            base = 10 if sec > 25 else 0                                      # có 10 giây ngữ cảnh ở đầu
            ws = ([w(2, 3, " раньше", .9)] if base else []) + [w(base + 1, base + 2, " Нужное", .9), w(base + 2, base + 3, " слово", .2)]
            return [seg(ws[0].start, ws[-1].end, "".join(x.word for x in ws), words=ws)]
        got, calls = self.go(40, 60, lambda s, k: [seg(0, 20, "Кусок.")], seq)
        self.assertEqual(set(got), set(retranscribe.VARIANTS))
        r = got["ngu_canh"]["rows"][0]
        self.assertEqual((r["text"], r["start"], r["end"], r["weak"]), ("Нужное слово", 41, 43, ["слово"]))
        self.assertEqual(got["khong_vad"]["rows"][0]["start"], 41)
        self.assertEqual({round(s) for kind, s, _ in calls}, {20, 40})
        self.assertTrue(all(k["initial_prompt"] is None for *_, k in calls))   # không mớm câu tham chiếu
        self.assertEqual(self.seg.read_text("utf-8"), '{"start": 40, "end": 60, "text": "Старое."}\n')
        self.assertEqual(len(review.tries(self.seg)), 1)

    def test_one_failure_keeps_others(self):
        def batched(sec, kw):
            if kw["beam_size"] == 10:
                raise RuntimeError("CUDA out of memory: секрет")
            return [seg(0, 20, "Продолжение следует...")]
        got, _ = self.go(40, 60, batched)
        self.assertEqual(got["beam_10"]["error"], "RuntimeError")
        self.assertEqual(got["hien_tai"]["rows"][0]["flags"], ["hidden", "sparse"])
        self.assertNotIn("секрет", (self.seg.parent / "b.retry.json").read_text("utf-8"))

    def test_junk_cut_from_candidate(self):
        got, _ = self.go(40, 60, lambda s, k: [seg(0, 20, "Все получившие зачёт на выход, с наступающим. Субтитры делал DimaTorzok")])
        r = got["hien_tai"]["rows"][0]
        self.assertEqual((r["text"], r["flags"][0]), ("Все получившие зачёт на выход, с наступающим.", "trimmed"))
        self.assertIn("DimaTorzok", r["raw"])

    def test_long_span_skips_short_only_variants(self):
        with patch.object(retranscribe, "SHORT", 120.0):
            got, _ = self.go(0, 121, lambda s, k: [])
        self.assertTrue(got["khong_vad"]["skipped"] and got["ngu_canh"]["skipped"] and not got["hien_tai"].get("skipped"))

    def test_windows_cover_everything(self):
        for sec in (0.5, 14, 28, 28.5, 100, 2308.1):
            for shift in (0.0, 14.0):
                w = retranscribe.windows(sec, shift)
                self.assertEqual((w[0]["start"], w[-1]["end"]), (0, sec))
                self.assertTrue(all(a["end"] == b["start"] for a, b in zip(w, w[1:])))
                self.assertTrue(all(0 < x["end"] - x["start"] <= 28 for x in w), (sec, shift))
        got, calls = self.go(40, 100, lambda s, k: [seg(0, 20, "Кусок.")])
        clips = [k["clip_timestamps"] for *_, k in calls if "clip_timestamps" in k]
        self.assertEqual([[c["end"] for c in x] for x in clips], [[28, 56, 60], [14, 42, 60]])
        self.assertTrue(all("windows" not in k for *_, k in calls))
        self.assertEqual(got["cua_so"]["rows"][0]["start"], 40)

    def test_span_checks(self):
        for a, b in ((5, 5), (-1, 5), (0, 200), ("0", 5), (float("nan"), 5), (True, 5)):
            with self.subTest(a=a, b=b), self.assertRaises(ValueError):
                retranscribe.check_span(a, b, 120)
        with self.assertRaises(ValueError):
            retranscribe.check_span(0, 3601, 9000)


class Metrics(unittest.TestCase):
    def case(self, text, **kw):
        return {"start": 0, "end": 60, "cat": "clear", "status": "verified", "checked_by": "t", "text": text, **kw}

    def test_align(self):
        a = asr_eval.align("a b c d".split(), "a x c d e".split())
        self.assertEqual(a, {"S": 1, "D": 0, "I": 1, "N": 4})
        self.assertEqual(asr_eval.align(list("abc"), []), {"S": 0, "D": 3, "I": 0, "N": 3})
        self.assertEqual(asr_eval.align([], list("ab")), {"S": 0, "D": 0, "I": 2, "N": 0})
        rng = np.random.default_rng(3)
        for _ in range(30):                                                    # đối chiếu với quy hoạch động viết thẳng
            r, h = [list(rng.integers(0, 4, rng.integers(0, 12))) for _ in range(2)]
            d = [[i + j if not i * j else 0 for j in range(len(h) + 1)] for i in range(len(r) + 1)]
            for i in range(1, len(r) + 1):
                for j in range(1, len(h) + 1):
                    d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (r[i - 1] != h[j - 1]))
            x = asr_eval.align(r, h)
            self.assertEqual((x["S"] + x["D"] + x["I"], len(r) - x["D"] + x["I"]), (d[-1][-1], len(h)))

    def test_words_unicode_and_decimals(self):
        self.assertEqual(asr_eval.words("Ещё 3,7 кН — е\u0308лка!"), ["еще", "3.7", "кн", "елка"])

    def test_score(self):
        rows = [{"start": 1.0, "end": 9.0, "text": "Иванов здесь, длина 12 метров"}]
        s = asr_eval.score(self.case("Иванов здесь. Петров тоже. Длина 12 метров.", names=["Иванов", "Петров"], numbers=["12"],
                                     anchors=[{"t": 0.5, "text": "Иванов здесь"}, {"t": 5, "text": "Петров"}]), rows)
        t = asr_eval.summarize([s])
        self.assertEqual((t["omission"], t["insertion"], t["names_accuracy"], t["numbers_accuracy"], t["terms_accuracy"],
                          t["timestamp_error_median_s"]), (round(2 / 7, 4), 0, .5, 1, None, .5))

    def test_draft_never_scored(self):
        rows = [{"start": 0, "end": 5, "text": "слово"}]
        for c in (self.case("слово", status="draft"), self.case("слово", checked_by=" ")):
            self.assertIsNone(asr_eval.summarize([asr_eval.score(c, rows)])["wer"])

    def test_ram_is_measured(self):
        import runinfo
        cur, peak = runinfo.process_rss_mb()                                   # Windows từng luôn trả về None
        self.assertTrue(cur and peak and 1 < cur < 1e6 and 1 < peak < 1e6)

    def test_heard_phrases_need_right_place(self):
        rows = [{"start": 100, "end": 130, "text": "Иванов, без минусов."}, {"start": 500, "end": 510, "text": "Петров"}]
        c = self.case("", status="draft", heard=[{"t": 120, "text": "без минусов"}, {"t": 120, "text": "Петров"}])
        t = asr_eval.summarize([asr_eval.score(c, rows)])
        self.assertEqual((t["heard_accuracy"], t["wer"]), (.5, None))
        self.assertIsNone(asr_eval.summarize([asr_eval.score(self.case("", status="draft"), rows)])["heard_accuracy"])

    def test_silence(self):
        s = asr_eval.score(self.case("", cat="silence"), [{"start": 0, "end": 5, "text": "раз два три"}])
        t = asr_eval.summarize([s])
        self.assertEqual((t["silent_words_per_min"], t["wer"]), (3, None))

    def test_run_with_fake_model(self):
        with _helpers.TempDir() as tmp:
            (tmp / "lectures" / "m").mkdir(parents=True)
            (tmp / "lectures" / "m" / "a.m4a").write_bytes(b"x")
            p = asr_eval.new_case(tmp, "m/a.m4a", 0, 20, "short")
            self.assertEqual(json.loads(p.read_text("utf-8"))["status"], "draft")
            for bad in ("../a.m4a", "m/none.m4a"):
                with self.assertRaises(ValueError):
                    asr_eval.new_case(tmp, bad, 0, 20, "short")
            integrity.write_json(p, self.case("раз два", audio="m/a.m4a") | {"end": 20, "cat": "short"})
            mod, model, _ = whisper(lambda s, k: [seg(0, 5, "раз два")])
            with patch.dict(sys.modules, faster_whisper=mod), patch.object(lt, "get_model", lambda _: (model, "cuda")), \
                 patch.object(retranscribe, "free_gpu"):
                r = asr_eval.run(tmp, ["hien_tai", "beam_10"], log=lambda *_: None)
            self.assertEqual((r["summary"]["hien_tai"]["wer"], r["verified_cases"]), (0, 1))
            self.assertIn("beam_10", asr_eval.table(r))
            self.assertEqual(len(list((tmp / "eval" / "results").glob("asr-*.json"))), 1)


class Api(ApiBase):
    """Dùng lại máy chủ thử của test_app_api, chỉ chạy các ca dưới đây."""

    def test_review_and_retry_routes(self):
        import app
        p = self.data / "lecture_out" / (KEY + ".segments.jsonl")
        before = p.read_bytes()
        row = {"start": 150, "end": 200, "text": "<b>Правка</b>"}
        self.assertEqual(self.req("POST", "/api/transcript/review", {"id": KEY, "start": 150, "end": 200, "rows": [row]}, origin="http://evil")[0], 403)
        st, d = self.req("POST", "/api/transcript/review", {"id": KEY, "start": 150, "end": 200, "rows": [row]})
        self.assertEqual((st, d["rows"][1]["text"], d["labels"]["gap"]), (200, "<b>Правка</b>", integrity.LABEL["gap"]))
        self.assertEqual(self.req("POST", "/api/transcript/review", {"id": KEY, "start": 1, "end": 2, "rows": [row]})[0], 400)
        self.assertEqual(self.req("POST", "/api/transcript/review", {"id": "../x", "start": 1, "end": 2, "rows": []})[0], 404)
        self.assertEqual(self.req("POST", "/api/transcript/retry", {"id": KEY, "start": 150, "end": 200})[0], 404)     # không có ghi âm
        a = self.data / "lectures" / "динамика" / "27.11 динамика.m4a"
        other = self.data / "lectures" / "а" / a.name                          # môn khác có bài trùng tên, đứng trước theo ABC
        for f in (a, other):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"x")
        self.assertEqual(app.lesson_audio(KEY).parent.name, "динамика")
        for bad in ({"start": 200, "end": 150}, {"start": "a", "end": 2}, {}):
            self.assertEqual(self.req("POST", "/api/transcript/retry", {"id": KEY, **bad})[0], 400)
        done = __import__("threading").Event()
        with patch.object(retranscribe, "run", side_effect=lambda *a: done.set()) as run:
            self.assertEqual(self.req("POST", "/api/transcript/retry", {"id": KEY, "start": 150, "end": 200})[0], 200)
            self.assertTrue(done.wait(5))
        self.assertEqual(run.call_args.args[2:4], (150.0, 200.0))
        self.assertEqual(p.read_bytes(), before)

    def test_empty_edit_refused_with_a_reason(self):
        """v2.17.1: rows=[] cho đoạn có lời từng được nhận và đoạn đó biến mất khỏi trang đọc, API và chỉ mục."""
        texts = lambda d: [r["text"] for r in d["rows"]]
        old = texts(self.req("GET", "/api/transcript?id=" + __import__("urllib.parse").parse.quote(KEY))[1])
        for body in ({"rows": []}, {"rows": [], "source": "checked"}, {"rows": [{"start": 150, "end": 200, "text": " \u200b "}]}, {}):
            st, d = self.req("POST", "/api/transcript/review", {"id": KEY, "start": 150, "end": 200, **body})
            self.assertEqual((st, bool(d.get("error"))), (400, True), body)
        self.assertEqual(texts(self.req("GET", "/api/transcript?id=" + __import__("urllib.parse").parse.quote(KEY))[1]), old)
        st, d = self.req("POST", "/api/transcript/review", {"id": KEY, "start": 200, "end": 1900, "rows": [], "source": "checked"})
        self.assertEqual((st, 200 in [h["start"] for h in d["holes"]]), (200, False))      # khoảng trống vẫn xác nhận được

    def test_remove_needs_the_seen_text(self):
        url, at = "/api/transcript?id=" + __import__("urllib.parse").parse.quote(KEY), {"id": KEY, "start": 2400, "end": 2460}
        row = next(r for r in self.req("GET", url)[1]["rows"] if r["start"] == 2400)
        for seen in ({}, {"seen": "0" * 24}, {"seen": None}):
            self.assertEqual(self.req("POST", "/api/transcript/review", {**at, "rows": [], "source": "removed", **seen})[0], 400)
        st, d = self.req("POST", "/api/transcript/review", {**at, "rows": [], "source": "removed", "seen": row["seen"]})
        self.assertEqual((st, d["removed"]), (200, [{"start": 2400, "end": 2460, "text": row["text"]}]))
        self.assertNotIn(row["text"], [r["text"] for r in d["rows"]])
        st, d = self.req("POST", "/api/transcript/review", {**at, "rows": None})
        self.assertEqual((st, d["removed"], d["rows"][-1]["text"]), (200, [], row["text"]))


for _n in [n for n in dir(ApiBase) if n.startswith("test_")]:      # không chạy lại các ca của lớp cha
    setattr(Api, _n, None)
del ApiBase


if __name__ == "__main__":
    unittest.main()
