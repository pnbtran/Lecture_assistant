"""Synthetic web handler, local ASR stub and fake TLS. No real credentials or audio."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, Mock

blocked = []
def guard(event, args):
    if event.startswith("socket."):
        blocked.append(event)
        raise AssertionError("Network forbidden")


if __name__ == "__main__":
    sys.addaudithook(guard)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import app
import claude_web as web
import claude_optin as api


class Web(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "project"
        self.data = self.root / "data"
        self.audio = self.data / "lectures/TEST-SUBJECT/TEST-FILE.wav"
        self.audio.parent.mkdir(parents=True)
        self.audio.write_bytes(b"RAW-SYNTHETIC")
        self.log = self.root / "index/decisions.jsonl"
        self.review = web.WebReview()
        self.addCleanup(self.review.clear)
        self.enterContext(patch.multiple(api, ROOT=self.root, LOG=self.log))
        self.enterContext(patch.multiple(app, DATA=self.data, INDEX=self.root/"index/lecture-v2",
                                       SESSION="test-session", EXPIRES=time.monotonic()+900,
                                       CLAUDE_WEB=self.review, LLM_LOCK=threading.Lock()))
        self.enterContext(patch.dict(os.environ, ANTHROPIC_API_KEY="key-only-in-header",
                                     LECTURE_TOOL_MODEL_DIR=""))
        self.parts = [dict(start=0,end=1,text="Beam TEST-NAME"),
                      dict(start=700,end=705,text="Column <b>unsafe</b>")]
        self.asr = self.enterContext(patch.object(web.lt,"transcribe",return_value=(self.parts,{"audio":"PRIVATE-META"})))
        self.enterContext(patch.object(api.ssl,"SSLContext"))
        self.https = self.enterContext(patch.object(api.http.client,"HTTPSConnection"))
        self.conn = self.https.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.response.read.side_effect = [json.dumps({"content":[{"type":"text","text":s}]}).encode()
                                          for s in ("NOTE-A","NOTE-B","<script>result</script>")]
        self.files = self.post("files",{})[1]["files"]
        self.start = dict(file=self.files[0]["id"],model="claude-test",lang="vi")

    def tearDown(self):
        self.assertEqual(blocked,[])
        self.assertEqual(self.audio.read_bytes(), b"RAW-SYNTHETIC")

    def post(self,action,data,**headers):
        raw = json.dumps(data).encode()
        h = object.__new__(app.H)
        h.path = "/api/claude/"+action
        h.command = "POST"
        host = f"127.0.0.1:{app.PORT}"
        h.headers = {"Host":host,"Origin":"http://"+host,"Cookie":"lecture_session=test-session",
                     "Content-Length":str(len(raw)),"Content-Type":"application/json",**headers}
        h.rfile = io.BytesIO(raw)
        h.wfile = io.BytesIO()
        h.send_response = Mock()
        h.send_header = Mock()
        h.end_headers = Mock()
        h.do_POST()
        h.send_header.assert_any_call("Cache-Control","no-store")
        status = h.send_response.call_args.args[0]
        content = h.wfile.getvalue()
        self.assertNotIn(b"key-only-in-header",content)
        return status, json.loads(content) if content.startswith(b"{") else {}

    def prepare(self):
        status, review = self.post("prepare",self.start)
        self.assertEqual(status,200,review)
        self.https.assert_not_called()
        return review

    def approval(self,r):
        return dict(ticket=r["ticket"], code=r["code"], consent=True,
                    digest=hashlib.sha256(r["preview"].encode()).hexdigest())

    def test_full(self):
        r = self.prepare()
        for pos in range(3):
            self.assertEqual(r["state"],"review")
            self.assertEqual(self.https.call_count,pos)
            self.assertTrue(0 < r["ttl"] <= 120)
            preview=r["preview"]
            for marker in ("RAW-SYNTHETIC","TEST-FILE","TEST-SUBJECT","PRIVATE-META"):
                self.assertNotIn(marker,preview)
            if pos==2:
                self.assertIn("NOTE-A",preview)
                self.assertIn("NOTE-B",preview)
                self.assertNotIn("Beam",preview)
            before=self.approval(r)
            status,r=self.post("confirm",before)
            self.assertEqual(status,200,r)
            self.assertEqual(self.conn.request.call_args.kwargs["body"],preview.encode())
            self.assertEqual(self.conn.request.call_args.args,("POST","/v1/messages"))
            self.assertEqual(self.https.call_args.args[0],"api.anthropic.com")
            self.assertEqual(self.post("confirm",before)[0],409)
        self.assertEqual(self.https.call_count,3)
        self.assertEqual(r["state"],"done")
        self.assertEqual((self.root/"index/claude-private"/r["run"]/"summary.txt").read_text(),r["summary"])
        self.assertIsNone(self.review.current)
        log=self.log.read_text()
        for token in ("Beam","NOTE-A","TEST-NAME","TEST-FILE","key-only-in-header",before["ticket"]):
            self.assertNotIn(token,log)
        self.assertEqual([json.loads(line)["status"] for line in log.splitlines()],["approved","completed"]*3)

    def test_single(self):
        self.parts.pop()
        r=self.prepare()
        status,end=self.post("confirm",self.approval(r))
        self.assertEqual((status,end["summary"]),(200,"NOTE-A"))
        self.conn.request.assert_called_once()

    def test_session_origin(self):
        r=self.prepare()
        for hdr in ({"Cookie":""},{"Origin":"https://invalid.invalid"},{"Host":"invalid"},
                    {"Content-Type":"text/plain"},{"Sec-Fetch-Site":"cross-site"}):
            self.assertEqual(self.post("confirm",self.approval(r),**hdr)[0],403)
        app.EXPIRES=0
        self.assertEqual(self.post("confirm",self.approval(r))[0],403)
        self.https.assert_not_called()

    def test_changed_session(self):
        r=self.prepare()
        app.SESSION="other"
        self.assertEqual(self.post("confirm",self.approval(r),Cookie="lecture_session=other")[0],409)
        self.https.assert_not_called()

    def test_cancel(self):
        r=self.prepare()
        self.assertEqual(self.post("cancel",dict(ticket=r["ticket"]))[0],200)
        self.assertEqual(self.post("confirm",self.approval(r))[0],409)
        self.https.assert_not_called()

    def test_redact(self):
        r=self.prepare()
        status,new=self.post("redact",dict(ticket=r["ticket"],phrase="TEST-NAME"))
        self.assertEqual(status,200)
        self.assertNotIn("TEST-NAME",new["preview"])
        self.assertIn("[đã ẩn]",new["preview"])
        self.assertNotEqual(new["ticket"],r["ticket"])
        self.assertEqual(self.post("confirm",self.approval(r))[0],409)
        self.https.assert_not_called()
        self.post("confirm",self.approval(new))
        self.assertNotIn(b"TEST-NAME",self.conn.request.call_args.kwargs["body"])

    def test_expired(self):
        r=self.prepare()
        self.review.current.deadline=time.monotonic()-1
        self.assertEqual(self.post("confirm",self.approval(r))[0],409)
        self.https.assert_not_called()

    def test_invalid_approval(self):
        for update in (dict(code="bad"),dict(consent=1),dict(consent=False),dict(digest="changed"),
                       dict(model="claude-other"),dict(prompt="other"),dict(endpoint="other")):
            r=self.prepare()
            self.assertEqual(self.post("confirm",self.approval(r)|update)[0],403)
            self.assertIsNone(self.review.current)
        self.https.assert_not_called()

    def test_wrong_model_on_server(self):
        r=self.prepare()
        self.review.current.model="claude-other"
        self.assertEqual(self.post("confirm",self.approval(r))[0],403)
        self.https.assert_not_called()

    def test_server_error(self):
        r=self.prepare()
        self.response.status=307
        self.assertEqual(self.post("confirm",self.approval(r))[0],502)
        self.assertEqual(self.post("confirm",self.approval(r))[0],409)
        self.conn.request.assert_called_once()

    def test_no_audit_no_send(self):
        r=self.prepare()
        with patch.object(api,"record",side_effect=OSError):
            self.assertEqual(self.post("confirm",self.approval(r))[0],400)
        self.https.assert_not_called()

    def test_file_scope(self):
        for update in (dict(file="../thesis_assistant/study.wav"),dict(file=["a","b"]),
                       dict(model="invalid"),dict(secret="extra"),dict(lang="other")):
            self.assertEqual(self.post("prepare",self.start|update)[0],400)
        self.asr.assert_not_called()
        self.https.assert_not_called()

    def test_no_key(self):
        with patch.dict(os.environ, ANTHROPIC_API_KEY=""):
            self.assertFalse(self.post("files",{})[1]["configured"])
            self.assertEqual(self.post("prepare",self.start)[0],400)
        self.asr.assert_not_called()
        self.https.assert_not_called()

    def test_duplicate_while_sending(self):
        self.parts.pop()
        r=self.prepare()
        duplicate=[]
        def click(*args,**kwargs):
            duplicate.append(self.post("confirm",self.approval(r))[0])
        self.conn.request.side_effect=click
        self.assertEqual(self.post("confirm",self.approval(r))[0],200)
        self.assertEqual(duplicate,[409])
        self.conn.request.assert_called_once()

    def test_decline_reduce(self):
        r=self.prepare()
        for _ in range(2):
            _,r=self.post("confirm",self.approval(r))
        self.assertEqual(r["stage"],"Tổng hợp toàn bài")
        self.post("cancel",dict(ticket=r["ticket"]))
        self.assertEqual(self.conn.request.call_count,2)
        self.assertFalse(list(self.root.glob("index/claude-private/*/summary.txt")))

    def test_expired_while_transcribing(self):
        now = time.monotonic()
        with patch.object(web.time,"monotonic",return_value=now) as clock:
            def transcribed(*args):
                clock.return_value = now + 1800
                return self.parts, {}
            self.asr.side_effect = transcribed
            status, response = self.post("prepare",self.start)
        self.assertNotEqual(status,200)
        self.assertNotIn("preview",response)
        self.assertIsNone(self.review.current)
        self.https.assert_not_called()

    def test_session_ends_during_response(self):
        r = self.prepare()
        now = time.monotonic()
        with patch.object(web.time,"monotonic",return_value=now) as clock:
            def response(*args):
                clock.return_value = now + 1800
                return b'{"content":[{"type":"text","text":"partial"}]}'
            self.response.read.side_effect = response
            status, result = self.post("confirm",self.approval(r))
        self.assertEqual(status,403)
        self.assertNotIn("preview",result)
        self.assertIsNone(self.review.current)
        self.conn.request.assert_called_once()

    def test_key_changed(self):
        r=self.prepare()
        with patch.dict(os.environ,ANTHROPIC_API_KEY="different-key"):
            self.assertEqual(self.post("confirm",self.approval(r))[0],403)
        self.https.assert_not_called()

    def test_local_busy(self):
        with app.LLM_LOCK:
            self.assertEqual(self.post("prepare",self.start)[0],409)
        self.asr.assert_not_called()
        self.https.assert_not_called()

    def test_empty_transcription(self):
        self.parts.clear()
        self.assertEqual(self.post("prepare",self.start)[0],422)
        self.https.assert_not_called()

    def test_only_one_pending(self):
        r=self.prepare()
        self.assertEqual(self.post("prepare",self.start)[0],409)
        self.assertEqual(self.post("cancel",dict(ticket=r["ticket"]))[0],200)
        self.asr.assert_called_once()
        self.https.assert_not_called()

    def test_ui(self):
        script=app.PAGE.split("// Private summaries.",1)[1]
        self.assertNotIn("innerHTML",script)
        self.assertNotIn("localStorage",script)
        self.assertNotIn("sessionStorage",script)
        self.assertEqual(script.count('issue("confirm"'),1)
        self.assertIn('id="clSend" class="primary" hidden disabled',app.PAGE)
        self.assertNotIn('fetch("https:',script)


if __name__ == "__main__":
    unittest.main(verbosity=2)
