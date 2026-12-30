"""v2.16: một nguồn ngày duy nhất, exclude.txt, chuẩn hoá NFC, --force giữ bản cũ, tiến độ không lộ tên. Dữ liệu giả."""
import argparse
import contextlib
import http.client
import io
import json
import sys
import threading
import types
import unicodedata
import unittest
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import _helpers
import app
import exam
import lecture_dates as ld
import lecture_tool as lt
import progress
import rag
import study
import transcript

DYN, MECH = "динамика/27.11 динамика", "стромех/механика-пр3"
Q = "Собственная частота балки?"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = _helpers.TempDir()
        self.root = tmp.__enter__()
        self.addCleanup(tmp.__exit__, None, None, None)
        self.data, self.idx = _helpers.make_data(self.root)
        _helpers.install_fakes(self.addCleanup)
        ld._BOOKS.clear()

    def meta(self, lesson, **kw):
        subj, doc = lesson.split("/")
        p = self.data / "lecture_out" / subj / doc / f"{doc}.meta.json"
        p.write_text(json.dumps({"audio": doc + ".m4a", "duration": 5400, **kw}), "utf-8")
        return p

    def index(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            _helpers.build_index(self.data, self.idx)
        return out.getvalue()

    def search(self, q=Q, **kw):
        info = {}
        return rag.search(self.idx, q, k=8, info=info, **kw)[0], info

    def tree(self):
        return {p: p.read_bytes() for p in (self.data / "lecture_out").rglob("*") if p.is_file()}


class TestDates(Base):
    def conflict(self):
        self.meta(DYN, recorded_at="2026-11-30T09:00:00")
        self.index()

    def test_conflict_excluded_only_when_filtering(self):
        self.conflict()
        hits, info = self.search()
        mine = [h for h in hits if h["doc"] == "27.11 динамика"]
        self.assertTrue(mine)                                            # không lọc ngày: vẫn hiện đủ
        self.assertTrue(all(h["date"] is None and h["date_status"] == "conflict" for h in mine))
        self.assertIn("ngày chưa xác định", rag.cite_label(mine[0], with_date=True))
        self.assertNotIn("date_filter", info)
        hits, info = self.search(date_from=date(2026, 11, 1), date_to=date(2026, 12, 31))
        self.assertFalse([h for h in hits if h["doc"] == "27.11 динамика"])
        f = info["date_filter"]
        self.assertEqual([(x["doc"], x["filename"][5:], x["recorded"]) for x in f["conflict"]],
                         [("27.11 динамика", "11-27", "2026-11-30")])
        self.assertEqual([x["doc"] for x in f["unknown"]], ["механика-пр3"])

    def test_counts_respect_other_filters(self):
        self.conflict()
        _, info = self.search(date_from=date(2026, 11, 1), subject="стромех")
        self.assertEqual((len(info["date_filter"]["conflict"]), len(info["date_filter"]["unknown"])), (0, 1))

    def test_declared_date_used_everywhere_and_originals_untouched(self):
        self.conflict()
        before = self.tree()
        row = ld.declare(self.data, DYN, "2026-11-30")
        self.assertEqual((row["date"], row["basis"], row["candidates"]["recorded"]), ("2026-11-30", "declared", "2026-11-30"))
        hits, info = self.search(date_from=date(2026, 11, 30), date_to=date(2026, 11, 30))
        self.assertEqual({h["doc"] for h in hits}, {"27.11 динамика"})
        self.assertIn("30.11.2026", rag.cite_label(hits[0], with_date=True))
        self.assertFalse(info["date_filter"]["conflict"])
        self.assertEqual({x["id"]: x["date"] for x in transcript.lessons(self.data)}[DYN + "/27.11 динамика"], "30.11.2026")
        self.assertEqual(self.tree(), before)
        self.assertEqual(ld.declare(self.data, DYN, None)["status"], "conflict")
        self.assertEqual(self.tree(), before)

    def test_declare_rejects_bad_input_and_keeps_broken_file(self):
        for lesson, day in ((DYN, "30.11.2026"), (DYN, "2026-13-01"), (DYN, "1999-01-01"), (DYN, "2099-01-01"), (DYN, 5),
                            ("../x", "2026-11-30"), (None, "2026-11-30"), (DYN, "")):
            with self.assertRaises(ValueError):
                ld.declare(self.data, lesson, day)
        self.assertFalse((self.data / ld.FILE).exists())
        for raw in ("{hỏng", "[]"):
            (self.data / ld.FILE).write_text(raw, "utf-8")
            with self.assertRaises(OSError):
                ld.declare(self.data, DYN, "2026-11-30")
            self.assertEqual((self.data / ld.FILE).read_text("utf-8"), raw)

    def test_declare_keeps_your_other_entries(self):
        (self.data / ld.FILE).write_text('{"bài khác": "2026-01-02"}', "utf-8-sig")
        ld.declare(self.data, DYN, "2026-11-30")
        self.assertEqual(json.loads((self.data / ld.FILE).read_text("utf-8")), {"bài khác": "2026-01-02", "27.11 динамика": "2026-11-30"})

    def test_same_name_in_two_subjects(self):
        d = self.data / "lecture_out" / "стромех" / "27.11 динамика"
        d.mkdir()
        for p in (self.data / "lecture_out" / DYN).iterdir():
            (d / p.name).write_bytes(p.read_bytes())
        ld.declare(self.data, "стромех/27.11 динамика", "2026-11-20")
        b = ld.book(self.data)
        self.assertEqual(b.info("27.11 динамика")["status"], "conflict")      # chỉ biết tên: không chọn hộ
        file = "lecture_out/стромех/27.11 динамика/27.11 динамика.segments.jsonl"
        self.assertEqual(b.date("27.11 динамика", file), date(2026, 11, 20))
        self.assertEqual(b.info("27.11 динамика", file.replace("стромех", "динамика"))["basis"], "filename")

    def test_pdf_name_is_not_a_date(self):
        self.assertIsNone(rag.hit_date({"kind": "pdf", "doc": "Задание 3.7"}))


class TestExclude(Base):
    def write(self, *lines):
        (self.data / "exclude.txt").write_text("\n".join(lines) + "\n", "utf-8")

    def test_applies_at_once_and_after_rebuild(self):
        self.index()
        before = self.tree()
        self.write("# ghi chú", "", "27.11 ДИНАМИКА", "không có bài này")
        self.assertFalse([h for h in self.search()[0] if h["doc"] == "27.11 динамика"])     # chưa dựng lại chỉ mục
        out = self.index()
        self.assertIn("exclude.txt: 1 tệp", out)
        self.assertIn("1 dòng không khớp", out)
        self.assertEqual({c["doc"] for c in rag.load_index_cached(self.idx)[1]}, {"механика-пр3"})
        self.assertEqual(self.tree(), before)                              # không xoá, không sửa tệp nào
        self.write("# bỏ hết")
        self.index()
        self.assertTrue([h for h in self.search()[0] if h["doc"] == "27.11 динамика"])      # đưa lại được

    def test_subject_prefix_and_no_partial_match(self):
        self.index()
        for line, gone in (("динамика/27.11 динамика", True), ("стромех/27.11 динамика", False), ("27.11", False), ("*", False)):
            self.write(line)
            self.assertEqual(not [h for h in self.search()[0] if h["doc"] == "27.11 динамика"], gone, line)

    def test_exam_set_skips_excluded_lesson_before_rebuild(self):
        self.index()
        self.write("27.11 динамика")
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):      # môn chỉ có bài này
            exam.run("динамика", 2, self.data, self.idx)

    def test_unreadable_file_is_an_error_not_ignored(self):
        self.index()
        (self.data / "exclude.txt").write_bytes("27.11 динамика".encode("cp1251"))
        with self.assertRaises(rag.ExcludeError):
            self.search()
        with self.assertRaises(rag.ExcludeError):
            self.index()


class TestNFC(Base):
    def test_same_tokens_and_quotes(self):
        for s in ("жёсткий стержень, краевой ёмкостной", "độ võng lớn nhất của dầm", "двойной изгибающий момент"):
            nfd = unicodedata.normalize("NFD", s)
            self.assertNotEqual(s, nfd)
            self.assertEqual(rag.tokenize(s), rag.tokenize(nfd))
            self.assertTrue(rag.quote_found(nfd, [s]) and rag.quote_found(s, [nfd]))

    def test_exclude_name_in_nfd(self):
        d = self.data / "lecture_out" / "динамика" / "третий"
        d.mkdir()
        (d / "третий.segments.jsonl").write_text(json.dumps({"start": 0, "end": 9, "text": "Проверка метода сил."}) + "\n", "utf-8")
        (self.data / "exclude.txt").write_text(unicodedata.normalize("NFD", "третий"), "utf-8")
        self.assertFalse([p for p, _ in rag.discover(self.data) if p.parent.name == "третий"])


class Seg:
    def __init__(self, start, end, text):
        self.start, self.end, self.text = start, end, text


class TestForce(Base):
    def run_transcribe(self, segments, decode=None):
        import numpy as np
        fw = types.ModuleType("faster_whisper")
        fw.decode_audio = decode or (lambda *a, **k: np.zeros(16000 * 100, dtype="float32"))
        model = types.SimpleNamespace(transcribe=lambda *a, **k: (segments(), None))
        self.dir = self.data / "lecture_out" / DYN
        args = argparse.Namespace(force=True, no_preemph=True, beam_size=1, batch_size=0, model="large-v3", prompt=None,
                                  subject="", terms=None, no_vad=True)
        with patch.dict(sys.modules, {"faster_whisper": fw}), patch.object(lt, "get_model", return_value=(model, "cpu")), \
                patch.object(lt, "build_prompt", return_value=None), contextlib.redirect_stdout(io.StringIO()):
            return lt.transcribe(Path("27.11 динамика.m4a"), self.dir, args)

    def files(self):
        return {p.name: p.read_bytes() for p in (self.data / "lecture_out" / DYN).iterdir()}

    def test_old_transcript_kept(self):
        old = self.files()
        self.run_transcribe(lambda: iter([Seg(0, 50, "Новый текст.")]))
        new = self.files()
        for name, raw in old.items():
            stem, ext = name.rsplit(".", 1)
            self.assertEqual([v for k, v in new.items() if k.startswith(stem + ".bak-") and k.endswith(ext)], [raw])
        self.assertIn("Новый текст", new["27.11 динамика.segments.jsonl"].decode())
        self.assertEqual(len([p for p, _ in rag.discover(self.data) if p.parent.name == "27.11 динамика"]), 1)   # bản .bak không vào chỉ mục
        self.assertEqual(len(ld.table(self.data)), 2)

    def test_failure_midway_keeps_original(self):
        old = self.files()

        def broken():
            yield Seg(0, 10, "Начало")
            raise RuntimeError("hết VRAM")
        with self.assertRaises(RuntimeError):
            self.run_transcribe(broken)
        kept = list(self.files().values())
        self.assertTrue(all(raw in kept for raw in old.values()))

    def test_unreadable_audio_changes_nothing(self):
        old = self.files()

        def bad(*a, **k):
            raise OSError("tệp hỏng")
        with self.assertRaises(OSError):
            self.run_transcribe(lambda: iter([]), decode=bad)
        self.assertEqual(self.files(), old)


class TestProgress(unittest.TestCase):
    def test_only_fixed_steps_and_numbers(self):
        got = []
        with patch.object(progress, "SINK", lambda *a: got.append(a)):
            progress.report("transcribe", 43.9, 100)
            progress.report("lesson", 2, 5)
            for bad in ((1, 0), (float("nan"), 5), (1, float("inf"))):
                progress.report("lesson", *bad)
            for step in ("27.11 динамика", "data\\x"):
                with self.assertRaises(ValueError):
                    progress.report(step, 1, 2)
            with self.assertRaises(ValueError):
                progress.report("lesson", "секрет", 2)
        self.assertEqual([x[1] for x in got], ["Phiên âm 43%", "Bài 2/5"])

    def test_job_log_has_numbers_not_names(self):
        import time
        seen = []

        def fn():
            print("27.11 динамика C:\\Users\\ten")
            seen.append(list(app.JOB["log"]))
            for step, i in (("lesson", 1), ("transcribe", 1), ("summary", 1)):
                progress.report(step, i, 2)
                seen.append(list(app.JOB["log"]))
            raise RuntimeError("C:\\Users\\ten\\27.11 динамика.m4a")
        self.assertTrue(app.run_job("Thử", fn))
        end = time.monotonic() + 5
        while app.JOB["running"] and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(seen, [["Đang xử lý cục bộ…"], ["Bài 1/2"], ["Bài 1/2", "Phiên âm 50%"], ["Bài 1/2", "Tóm tắt 1/2"]])
        self.assertEqual(app.JOB["log"], ["Bài 1/2", "Tóm tắt 1/2", "Lỗi: RuntimeError"])


class TestApi(Base):
    def setUp(self):
        super().setUp()
        self.meta(DYN, recorded_at="2026-11-30T09:00:00")
        self.index()
        for k, v in (("DATA", self.data), ("INDEX", self.idx), ("SETTINGS_P", self.data / "settings.json"), ("EXPIRES", 1e18)):
            m = patch.object(app, k, v)
            m.start()
            self.addCleanup(m.stop)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def req(self, method, path, body=None, cookie=True, origin=True):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=20)
        h = {"Host": f"127.0.0.1:{app.PORT}", "Content-Type": "application/json"}
        h |= {"Cookie": f"lecture_session={app.SESSION}"} if cookie else {}
        h |= {"Origin": f"http://127.0.0.1:{app.PORT}"} if origin else {}
        c.request(method, path, body=None if body is None else json.dumps(body), headers=h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw

    def test_ask_reports_excluded_lessons(self):
        q = {"question": Q, "date_from": "2026-11-01", "date_to": "2026-12-31"}
        st, out = self.req("POST", "/api/ask", q | {"no_check": True})
        self.assertEqual((st, out["sources"], len(out["date_filter"]["conflict"]), len(out["date_filter"]["unknown"])), (200, [], 1, 1))
        st, out = self.req("POST", "/api/ask", {"question": Q, "no_check": True})
        self.assertIsNone(out["date_filter"])
        self.assertTrue(any(s["date_status"] == "conflict" and not s["date"] for s in out["sources"]))
        self.assertEqual(self.req("POST", "/api/dates", {"id": DYN, "date": "2026-11-30"})[0], 200)
        st, out = self.req("POST", "/api/ask", q)
        self.assertEqual(({s["doc"] for s in out["sources"]}, out["sources"][0]["date"]), ({"27.11 динамика"}, "30.11.2026"))
        st, out = self.req("POST", "/api/check", {"id": out["check_id"]})
        self.assertEqual(len(out["date_filter"]["unknown"]), 1)             # vẫn còn sau kiểm tra chéo

    def test_dates_api(self):
        st, rows = self.req("GET", "/api/dates")
        self.assertEqual((st, {r["id"]: r["status"] for r in rows}), (200, {DYN: "conflict", MECH: "unknown"}))
        self.assertNotIn(str(self.data), json.dumps(rows, ensure_ascii=False))
        for body in ({}, {"id": DYN, "date": "x"}, {"id": "../x", "date": "2026-11-30"}, {"id": [1], "date": None}):
            self.assertEqual(self.req("POST", "/api/dates", body)[0], 400, body)
        self.assertEqual(self.req("POST", "/api/dates", {"id": DYN, "date": "2026-11-30"}, cookie=False)[0], 403)
        self.assertEqual(self.req("POST", "/api/dates", {"id": DYN, "date": "2026-11-30"}, origin=False)[0], 403)
        self.assertEqual(self.req("GET", "/api/dates", cookie=False)[0], 403)
        (self.data / ld.FILE).write_text("{hỏng", "utf-8")
        self.assertEqual(self.req("POST", "/api/dates", {"id": DYN, "date": "2026-11-30"})[0], 409)

    def test_status_dates_and_exclusions(self):
        by = {d["doc"]: d for d in self.req("GET", "/api/status")[1]["docs"]}
        self.assertEqual((by["27.11 динамика"]["date"], by["27.11 динамика"]["date_status"]), ("", "conflict"))
        (self.data / "exclude.txt").write_text("27.11 динамика", "utf-8")
        st, j = self.req("GET", "/api/status")
        self.assertEqual(([d["doc"] for d in j["docs"]], j["excluded"]), (["механика-пр3"], 1))
        (self.data / "exclude.txt").write_bytes(b"\xff\xfe\xff")
        st, j = self.req("GET", "/api/status")
        self.assertEqual((st, bool(j["exclude_error"])), (200, True))
        st, out = self.req("POST", "/api/ask", {"question": Q})
        self.assertEqual((st, "exclude.txt" in out["error"]), (409, True))

    def test_study_check_api(self):
        self.assertEqual(self.req("GET", "/api/study/check?subject=x"), (200, {}))
        self.assertEqual(self.req("GET", "/api/study/check", cookie=False)[0], 403)
        self.assertEqual(self.req("POST", "/api/study/mark", {"id": "0" * 16, "action": "numok", "vi": "x"})[0], 400)
        self.assertEqual(self.req("POST", "/api/study/mark", {"id": "0" * 16, "action": "numok", "vi": "1" * 16})[1]["checked"], {"0" * 16: "1" * 16})
        self.assertEqual(study.progress(self.data)["checked"], {"0" * 16: "1" * 16})


class TestPage(unittest.TestCase):
    def test_new_parts_escape_content(self):
        for x in ("esc(x.doc)", "esc(x.raw)", "esc(s.text)", "esc(x.reason)", 'id="dateBox"', "data-dates", 'id="fcNum"',
                  "không phải kết luận đáp án sai", "tên tệp và bản ghi gốc không đổi"):
            self.assertIn(x, app.PAGE)


if __name__ == "__main__":
    unittest.main()
