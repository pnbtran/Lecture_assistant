"""Kiểm thử API web (máy chủ thật trên cổng tạm, dữ liệu tạm). Kiểm cả việc các chốt bảo mật cũ vẫn còn."""
import http.client
import json
import threading
import unittest
import urllib.parse
from http.server import ThreadingHTTPServer

import _helpers
import app


class TestAppApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _helpers.install_fakes(cls.addClassCleanup)
        for name in ("DATA","INDEX","SETTINGS_P","BOOT","EXPIRES","BOOT_DEADLINE"):
            cls.addClassCleanup(setattr, app, name, getattr(app,name))
        import time, secrets
        app.BOOT = secrets.token_urlsafe(32)
        app.BOOT_DEADLINE = time.monotonic()+60
        cls.tmp = _helpers.TempDir()
        root = cls.tmp.__enter__()
        cls.data, cls.idx = _helpers.make_data(root)
        _helpers.build_index(cls.data, cls.idx)
        app.DATA, app.INDEX = cls.data, cls.idx
        app.SETTINGS_P = cls.data / "settings.json"
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.H)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        c = http.client.HTTPConnection("127.0.0.1", cls.port, timeout=5)
        c.request("POST","/session",app.BOOT,{"Host":f"127.0.0.1:{app.PORT}",
                  "Origin":f"http://127.0.0.1:{app.PORT}","Content-Type":"application/json"})
        reply=c.getresponse()
        cls.cookie=reply.getheader("Set-Cookie").split(";")[0]
        c.close()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.__exit__(None, None, None)

    def req(self, method, path, body=None, origin=f"http://127.0.0.1:{app.PORT}", ctype="application/json"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        headers = {"Cookie": self.cookie, "Host": f"127.0.0.1:{app.PORT}"}
        if origin:
            headers["Origin"] = origin
        if body is not None:
            headers["Content-Type"] = ctype
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        r = c.getresponse()
        data = r.read()
        try:
            return r.status, json.loads(data)
        except Exception:
            return r.status, data

    def test_settings_errors(self):
        from unittest.mock import patch
        for exc, code in ((ValueError, 409), (PermissionError, 500)):
            with patch.object(app, "save_settings", side_effect=exc("private-detail")):
                st, out = self.req("POST", "/api/settings", {"auto_process": False})
            self.assertEqual(st, code)
            self.assertNotIn("private-detail", out["error"])

    def test_no_implicit_save(self):
        path = self.idx / "lecture_history.jsonl"
        before = path.read_bytes() if path.exists() else None
        st, out = self.req("POST", "/api/ask", {"question":"Собственная частота балки?", "no_check":True})
        self.assertEqual(st, 200)
        self.assertEqual(before, path.read_bytes() if path.exists() else None)
        self.assertEqual(self.req("POST","/api/feedback",{"answer_id":out["answer_id"],"labels":["correct"]})[0],404)

    def test_transcript_read_and_translate(self):
        import time
        from unittest.mock import patch
        q = "/api/transcript?id=" + urllib.parse.quote("стромех/механика-пр3/механика-пр3")
        st, all_ = self.req("GET", "/api/transcripts")
        self.assertEqual((st, len(all_)), (200, 2))
        st, d = self.req("GET", q)
        self.assertEqual((st, d["done"], len(d["rows"])), (200, 0, 2))
        self.assertNotIn(str(self.data), json.dumps(d, ensure_ascii=False))        # không lộ đường dẫn máy
        self.assertEqual(self.req("GET", "/api/transcript?id=../../x")[0], 404)
        url = "/api/transcript/translate"
        for body, want in (({}, 400), ({"id": 5}, 400), ({"id": d["id"], "n": True}, 400), ({"id": d["id"], "n": "1"}, 400),
                           ({"id": d["id"], "n": 99}, 404), ({"id": d["id"], "n": -1}, 404), ({"id": "../x"}, 404)):
            self.assertEqual(self.req("POST", url, body)[0], want, body)
        self.assertEqual(self.req("POST", url, {"id": d["id"]}, origin="http://evil.test")[0], 403)
        with patch.object(app.rag, "ollama_generate", return_value="Bản dịch thử đủ dài cho một đoạn lời giảng về biểu đồ lực cắt."):
            self.assertEqual(self.req("POST", url, {"id": d["id"]})[0], 200)
            end = time.monotonic() + 10
            while app.JOB["running"] and time.monotonic() < end:
                time.sleep(0.02)
        st, d = self.req("GET", q)
        self.assertEqual((d["done"], d["job"]["ok"], d["job"]["failed"]), (2, True, 0))

    def test_study(self):
        st, d = self.req("GET", "/api/study?subject=" + urllib.parse.quote("không có"))
        self.assertEqual((st, d["subject"], d["error"]), (200, "динамика", ""))
        self.assertNotIn(str(self.data), json.dumps(d, ensure_ascii=False))
        self.assertEqual(self.req("POST", "/api/study/generate", {"id": "../x"})[0], 404)
        self.assertEqual(self.req("POST", "/api/study/generate", {})[0], 404)
        cid = "0123456789abcdef"
        self.assertEqual(self.req("POST", "/api/study/mark", {"id": cid, "action": "known"})[1]["known"], [cid])
        for body in ({}, {"id": "../x", "action": "known"}, {"id": cid, "action": "rm"}, {"id": cid, "action": "fix", "vi": 1}):
            self.assertEqual(self.req("POST", "/api/study/mark", body)[0], 400, body)
        p = self.data / "study" / "progress.json"
        p.write_text("{hỏng", "utf-8")
        self.assertEqual(self.req("POST", "/api/study/mark", {"id": cid, "action": "known"})[0], 409)
        self.assertTrue(self.req("GET", "/api/study")[1]["error"])
        self.assertEqual(p.read_text("utf-8"), "{hỏng")
        p.unlink()

    def test_claude_api_removed(self):
        for action in ("files", "prepare", "confirm", "cancel"):
            self.assertEqual(self.req("POST", "/api/claude/" + action, {})[0], 404)

    def test_ask_then_feedback(self):
        st, out = self.req("POST", "/api/ask", {"question": "Собственная частота балки?", "subject": "динамика",
                                               "save": True, "no_check": True})
        self.assertEqual(st, 200, out)
        aid = out["answer_id"]
        self.assertTrue(aid)
        hist = app.read_tail_jsonl(self.idx / "lecture_history.jsonl", 5)
        self.assertEqual(hist[-1]["id"], aid)
        st, fb = self.req("POST", "/api/feedback", {"answer_id": aid, "labels": ["wrong_formula"],
                                                    "correct_answer": "sin(kl)=0", "use_as_test": True})
        self.assertEqual(st, 200, fb)
        self.assertTrue(fb["found_in_history"])
        saved = [json.loads(x) for x in (self.data / "feedback" / "feedback.jsonl").read_text("utf-8").splitlines()]
        self.assertEqual(saved[-1]["question"], "Собственная частота балки?")
        self.assertEqual(saved[-1]["labels"], ["wrong_formula"])

    def test_ask_with_check_flow(self):
        st, out = self.req("POST", "/api/ask", {"question": "Собственная частота балки?", "subject": "динамика"})
        self.assertEqual(st, 200)
        self.assertIn("check_id", out)
        st, out2 = self.req("POST", "/api/check", {"id": out["check_id"]})
        self.assertEqual(st, 200, out2)
        self.assertEqual(out2["answer_id"], out["answer_id"])
        self.assertTrue(out2["claims"])

    def test_feedback_rejects_bad_input(self):
        st, _ = self.req("POST", "/api/feedback", {"answer_id": "x1", "labels": ["evil"]})
        self.assertEqual(st, 400)

    def test_security_unchanged(self):
        st, _ = self.req("POST", "/api/feedback", {"answer_id": "x1", "labels": ["correct"]}, origin="http://evil.example")
        self.assertEqual(st, 403)
        st, _ = self.req("POST", "/api/feedback", {"answer_id": "x1", "labels": ["correct"]}, ctype="text/plain")
        self.assertEqual(st, 403)
        st, _ = self.req("GET", "/media/data/../../etc/passwd")
        self.assertEqual(st, 404)

    # ---- v2.14: lọc theo ngày/loại nguồn + trạng thái kiểm chứng 5 mức ----
    def test_v214_date_and_kind_filters(self):
        q = {"question": "Собственная частота балки?", "no_check": True}
        st, out = self.req("POST", "/api/ask", {**q, "date_from": "2026-11-27", "date_to": "2026-11-27"})
        self.assertEqual(st, 200, out)
        self.assertTrue(out["sources"] and all("27.11" in s["label"] for s in out["sources"]))
        st, out = self.req("POST", "/api/ask", {**q, "date_from": "2030-01-01"})
        self.assertEqual(st, 200)
        self.assertEqual(out["sources"], [])
        self.assertEqual(self.req("POST", "/api/ask", {**q, "date_from": "27/11/2026"})[0], 400)
        self.assertEqual(self.req("POST", "/api/ask", {**q, "date_from": "2026-12-02", "date_to": "2026-12-01"})[0], 400)
        self.assertEqual(self.req("POST", "/api/ask", {**q, "only": ["../etc"]})[0], 400)
        st, out = self.req("POST", "/api/ask", {**q, "only": ["pdf"]})
        self.assertEqual((st, out["sources"]), (200, []))

    def test_v214_check_returns_status(self):
        st, out = self.req("POST", "/api/ask", {"question": "Собственная частота балки?", "subject": "динамика"})
        self.assertEqual(st, 200, out)
        st, out2 = self.req("POST", "/api/check", {"id": out["check_id"]})
        self.assertEqual(st, 200, out2)
        self.assertTrue(all("status" in c for c in out2["claims"]))
        self.assertIn("SUPPORTED", out2["status_counts"])
    # ---- v2.15: Nhiệm vụ học tập ----
    def test_v215_assignments_flow(self):
        import time as _t
        st, out = self.req("POST", "/api/assignments/scan", {})
        self.assertEqual(st, 200, out)
        for _ in range(100):
            if not app.JOB["running"]:
                break
            _t.sleep(0.05)
        st, out = self.req("GET", "/api/assignments")
        self.assertEqual(st, 200, out)
        tasks = out["tasks"]
        self.assertTrue(tasks)
        self.assertTrue(all(t["user_status"] == "pending" and t["completion"] == "open" for t in tasks))
        self.assertNotIn("context_ru", tasks[0])
        tid = tasks[0]["id"]
        self.assertEqual(self.req("POST", "/api/assignments/update", {"id": tid, "action": "confirm"})[0], 200)
        self.assertEqual(self.req("POST", "/api/assignments/update", {"id": "../x", "action": "confirm"})[0], 400)
        self.assertEqual(self.req("POST", "/api/assignments/update", {"id": tid, "action": "rm"})[0], 400)
        self.assertEqual(self.req("POST", "/api/assignments/update",
                                  {"id": tid, "action": "edit", "fields": {"deadline_date": "x"}})[0], 400)
        st, h = self.req("GET", "/api/assignments/history?id=" + tid)
        self.assertEqual(st, 200)
        self.assertIn("user_confirm", [x["kind"] for x in h])
        self.assertEqual(self.req("GET", "/api/assignments/history?id=zz")[0], 400)
        self.assertEqual(self.req("POST", "/api/assignments/reviewed", {"lecture_id": tasks[0]["lecture_id"]})[0], 200)
        st, out = self.req("POST", "/api/assignments/add", {"title": "Mục bị sót", "lecture_id": "27.11 динамика",
                                                           "deadline_date": "2026-12-30"})
        self.assertEqual(st, 200, out)
        self.assertEqual(self.req("POST", "/api/assignments/add", {"title": ""})[0], 400)
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/api/assignments/export.ics", headers={"Cookie": self.cookie, "Host": f"127.0.0.1:{app.PORT}"})
        r = c.getresponse()
        body = r.read().decode("utf-8")
        self.assertEqual(r.status, 200)
        self.assertIn("attachment", r.getheader("Content-Disposition"))
        self.assertTrue(body.startswith("BEGIN:VCALENDAR"))
        c.close()

    def test_v215_assignments_require_session(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/api/assignments", headers={"Host": f"127.0.0.1:{app.PORT}"})
        self.assertEqual(c.getresponse().status, 403)
        c.close()
        st, _ = self.req("POST", "/api/assignments/update", {"id": "a" * 12, "action": "confirm"},
                         origin="http://evil.example")
        self.assertEqual(st, 403)

    def test_v215_invalid_input_never_500(self):
        """v2.15.3: dữ liệu sai kiểu/giá trị lạ -> 4xx, không 500 và không rơi kết nối (dữ liệu tạm riêng)."""
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d, patch.object(app, "DATA", Path(d)):
            for lid in ("\x00", "a" * 5000, "../../x", "[*?]"):          # lecture_id lạ được lưu, danh sách vẫn đọc được
                st, out = self.req("POST", "/api/assignments/add", {"title": "t", "lecture_id": lid})
                self.assertEqual(st, 200, out)
            tid = out["id"]
            st, out = self.req("GET", "/api/assignments")
            self.assertEqual(st, 200, out)
            self.assertEqual(len(out["tasks"]), 4)
            for bad in ([], [1], {}, {"a": 1}, 5, True):
                for f in ("deadline_date", "obligation", "category"):
                    st, _ = self.req("POST", "/api/assignments/update", {"id": tid, "action": "edit", "fields": {f: bad}})
                    self.assertEqual(st, 400, (f, bad))
                st, _ = self.req("POST", "/api/assignments/add", {"title": "t", "deadline_date": bad})
                self.assertEqual(st, 400, bad)
        for bad in (-1, True, [1], {"a": 1}, "x" * 501):
            self.assertEqual(self.req("POST", "/api/ask", {"question": "Собственная частота", "doc": bad,
                                                           "no_check": True})[0], 400, bad)
        for k in (1e309, -1e309, "inf", "nan", "x", [1]):                # json.dumps(1e309) = Infinity
            self.assertEqual(self.req("POST", "/api/ask", {"question": "Собственная частота", "k": k,
                                                           "no_check": True})[0], 200, k)

    def test_audio_for_matches_exact_name(self):
        """doc không được dùng như mẫu glob: "*" không khớp bài khác; NUL/tên quá dài -> None, không ngoại lệ."""
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d, patch.object(app, "DATA", Path(d)):
            (Path(d) / "lecture_out").mkdir()
            (Path(d) / "lectures").mkdir()
            (Path(d) / "lecture_out" / "Лекция 1.meta.json").write_text(json.dumps({"audio": "rec 1.m4a"}), "utf-8")
            (Path(d) / "lectures" / "rec 1.m4a").write_bytes(b"x")
            self.assertEqual(app.audio_for("Лекция 1").name, "rec 1.m4a")
            for doc in ("*", "Лекция ?", "[Л]екция 1", "\x00", "a" * 5000, "../lecture_out/Лекция 1"):
                self.assertIsNone(app.audio_for(doc), doc)

if __name__ == "__main__":
    unittest.main()
