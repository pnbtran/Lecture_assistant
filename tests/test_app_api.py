"""Kiểm thử API web (máy chủ thật trên cổng tạm, dữ liệu tạm). Kiểm cả việc các chốt bảo mật cũ vẫn còn."""
import http.client
import json
import threading
import unittest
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

    def test_no_implicit_save(self):
        path = self.idx / "lecture_history.jsonl"
        before = path.read_bytes() if path.exists() else None
        st, out = self.req("POST", "/api/ask", {"question":"Собственная частота балки?", "no_check":True})
        self.assertEqual(st, 200)
        self.assertEqual(before, path.read_bytes() if path.exists() else None)
        self.assertEqual(self.req("POST","/api/feedback",{"answer_id":out["answer_id"],"labels":["correct"]})[0],404)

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

if __name__ == "__main__":
    unittest.main()
