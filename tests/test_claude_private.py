"""CLI integration using a synthetic local transcription and a fake HTTPS boundary."""
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

network = []
def offline(event, args):
    if event.startswith("socket."):
        network.append(event)
        raise AssertionError("Network disabled")


if __name__ == "__main__":
    sys.addaudithook(offline)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import claude_optin as c
import lecture_tool as lt
original_answer = c.timed_answer
original_transcribe = lt.transcribe


class Private(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve(strict=True) / "project"
        self.audio = root / "data/lectures/DO-NOT-SEND-SUBJECT/SECRET-FILE.wav"
        self.audio.parent.mkdir(parents=True)
        self.audio.write_bytes(b"RAW-AUDIO")
        self.log = root / "index/claude-decisions.jsonl"
        self.output = root / "index/claude-private"
        self.enterContext(patch.multiple(c, ROOT=root, LOG=self.log))
        self.enterContext(patch.dict(os.environ, ANTHROPIC_API_KEY="dummy-only-key"))
        self.enterContext(patch.object(sys.stdin, "isatty", return_value=True))
        self.out = self.enterContext(patch("sys.stdout",new=io.StringIO()))
        self.out.isatty = lambda: True
        self.enterContext(patch("sys.stderr",new=io.StringIO()))
        self.segs = [dict(start=0,end=1,text="Beam DEMO-NAME"),
                     dict(start=700,end=701,text="Column \x1b[2J")]
        self.transcribe = self.enterContext(patch.object(lt,"transcribe",return_value=(self.segs,{"audio":"PRIVATE-META"})))
        self.enterContext(patch.object(lt,"load_glossary",side_effect=AssertionError))
        self.enterContext(patch.object(c.ssl,"SSLContext"))
        self.https = self.enterContext(patch.object(c.http.client,"HTTPSConnection"))
        self.conn = self.https.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.response.read.side_effect = [json.dumps({"content":[{"type":"text","text":note}]}).encode()
                                          for note in ("Note-A","Note-B","Overview")]
        self.prompts = []
        self.review = self.enterContext(patch.object(c,"timed_answer",side_effect=self.confirm))
        self.argv = ["lecture_tool.py", str(self.audio), "--llm","claude","--claude-data","private",
                     "--llm-model","claude-test"]

    def confirm(self, message, deadline):
        self.assertEqual(len(self.prompts), self.https.call_count)
        self.prompts.append(self.out.getvalue().splitlines()[-1])
        return re.search(r"GUI [0-9a-f]+",message)[0]

    def run_cli(self, *extra):
        with patch.object(sys,"argv",self.argv+list(extra)):
            lt.main()

    def tearDown(self):
        self.assertEqual(network, [])
        self.assertEqual(self.audio.read_bytes(), b"RAW-AUDIO")

    def test_full_cli(self):
        self.run_cli()
        self.assertEqual(self.review.call_count,3)
        self.assertEqual(self.conn.request.call_count,3)
        self.assertEqual(self.conn.close.call_count,3)
        for preview, call in zip(self.prompts,self.conn.request.call_args_list):
            self.assertEqual(call.args, ("POST","/v1/messages"))
            self.assertEqual(call.kwargs["body"],preview.encode("utf8"))
            self.assertEqual(call.kwargs["headers"]["x-api-key"],"dummy-only-key")
            for name in ("SECRET-FILE","RAW-AUDIO","DO-NOT-SEND-SUBJECT","PRIVATE-META",
                         "dummy-only-key",str(self.audio.parent),"\x1b"):
                self.assertNotIn(name,preview)
        self.assertIn("Beam",self.prompts[0])
        self.assertNotIn("Column",self.prompts[0])
        self.assertIn("Note-A",self.prompts[2])
        self.assertIn("Note-B",self.prompts[2])
        self.assertNotIn("Beam",self.prompts[2])
        self.assertEqual(next(self.output.glob("*/summary.txt")).read_text(),"Overview")
        log = self.log.read_text()
        for value in ("Note-A","Beam","DEMO-NAME","Overview","SECRET-FILE","dummy-only-key"):
            self.assertNotIn(value,log)
        self.assertEqual([json.loads(x)["status"] for x in log.splitlines()],["approved","completed"]*3)

    def test_one_segment(self):
        self.segs.pop()
        self.run_cli()
        self.assertEqual(self.conn.request.call_count,1)
        self.assertEqual(next(self.output.glob("*/summary.txt")).read_text(),"Note-A")

    def test_redact(self):
        self.segs.pop()
        def edit(message, deadline):
            if self.review.call_count == 1:
                self.assertIn("DEMO-NAME",self.out.getvalue())
                return "CHE"
            return self.confirm(message,deadline)
        self.review.side_effect = edit
        with patch("builtins.input", return_value="DEMO-NAME"):
            self.run_cli()
        self.assertEqual(self.review.call_count,2)
        self.assertIn("[đã ẩn]",self.prompts[0])
        self.assertNotIn(b"DEMO-NAME",self.conn.request.call_args.kwargs["body"])

    def test_cancel_second(self):
        self.review.side_effect = lambda m,d: self.confirm(m,d) if self.review.call_count == 1 else ""
        with self.assertRaises(SystemExit):
            self.run_cli()
        self.assertEqual(self.conn.request.call_count,1)
        self.assertFalse(list(self.output.glob("*/summary.txt")))

    def test_reuse_code(self):
        codes = []
        def reply(m,d):
            codes.append(self.confirm(m,d))
            return codes[0]
        self.review.side_effect = reply
        with self.assertRaises(SystemExit):
            self.run_cli()
        self.assertEqual(self.conn.request.call_count,1)
        self.assertNotEqual(*codes)

    def test_cancel_reduce(self):
        self.review.side_effect = lambda m,d: self.confirm(m,d) if self.review.call_count < 3 else ""
        with self.assertRaises(SystemExit):
            self.run_cli()
        self.assertEqual(self.conn.request.call_count,2)

    def test_timeout(self):
        now = [0]
        def late(m,d):
            now[0] = 120
            return self.confirm(m,d)
        self.review.side_effect = late
        with patch.object(c.time,"monotonic",side_effect=lambda: now[0]), self.assertRaises(SystemExit):
            self.run_cli()
        self.https.assert_not_called()

    def test_expiry_during_tls(self):
        now = [0]
        self.conn.connect.side_effect = lambda: now.__setitem__(0,121)
        with patch.object(c.time,"monotonic",side_effect=lambda: now[0]), self.assertRaises(SystemExit):
            self.run_cli()
        self.conn.request.assert_not_called()

    def test_audit_failure(self):
        with patch.object(c,"record",side_effect=OSError), self.assertRaises(SystemExit):
            self.run_cli()
        self.https.assert_not_called()

    def test_wrong_destination(self):
        def swap(m,d):
            c.HOST = "invalid.invalid"
            return self.confirm(m,d)
        self.review.side_effect = swap
        with patch.object(c,"HOST",c.HOST), self.assertRaises(SystemExit):
            self.run_cli()
        self.https.assert_not_called()

    def test_model_change(self):
        client = c.Claude("claude-test","private",lecture=self.audio)
        def swap(m,d):
            client.model = "claude-different"
            return self.confirm(m,d)
        self.review.side_effect = swap
        with self.assertRaises(PermissionError):
            c._private_request(client,"sample","test","vi")
        self.https.assert_not_called()

    def test_reject_external(self):
        self.argv[1] = str(c.ROOT.parent / "thesis_assistant" / "sample.wav")
        with self.assertRaises(SystemExit):
            self.run_cli()
        self.transcribe.assert_not_called()
        self.https.assert_not_called()

    def test_reject_batch_and_extra_inputs(self):
        for extra in [(str(self.audio),),("--subject","private"),("--terms","x"),("--prompt","x"),("--force",)]:
            with self.assertRaises(SystemExit):
                self.run_cli(*extra)
        self.transcribe.assert_not_called()
        self.https.assert_not_called()

    def test_no_interactive_console(self):
        self.out.isatty = lambda: False
        with self.assertRaises(SystemExit):
            self.run_cli()
        self.transcribe.assert_not_called()
        self.https.assert_not_called()

    def test_no_retry_redirect(self):
        self.response.status = 307
        with self.assertRaises(SystemExit):
            self.run_cli()
        self.conn.request.assert_called_once()
        self.conn.close.assert_called_once()

    def test_partial_preview(self):
        original = self.out.write
        def partial(text):
            if text.startswith('{"model"'):
                return 0
            return original(text)
        with patch.object(self.out, "write", side_effect=partial), self.assertRaises(SystemExit):
            self.run_cli()
        self.review.assert_not_called()
        self.https.assert_not_called()

    def test_old_code_after_redaction(self):
        old = []
        def edit(message,deadline):
            if not old:
                old.append(re.search(r"GUI [0-9a-f]+",message)[0])
                return "CHE"
            return old[0]
        self.review.side_effect = edit
        with patch("builtins.input",return_value="DEMO-NAME"), self.assertRaises(SystemExit):
            self.run_cli()
        self.assertEqual(self.review.call_count,2)
        self.https.assert_not_called()

    def test_filename_in_text(self):
        self.segs[0]["text"] = "Lecture " + str(self.audio)
        self.segs.pop()
        self.run_cli()
        self.assertNotIn("SECRET-FILE",self.prompts[0])
        self.assertNotIn("DO-NOT-SEND-SUBJECT",self.prompts[0])

    def test_hidden_key_in_text(self):
        self.segs[0]["text"] = "unsafe dummy-only-key"
        with self.assertRaises(SystemExit):
            self.run_cli()
        self.assertNotIn("dummy-only-key",self.out.getvalue())
        self.https.assert_not_called()

    def test_no_key(self):
        with patch.dict(os.environ, ANTHROPIC_API_KEY=""), self.assertRaises(SystemExit):
            self.run_cli()
        self.transcribe.assert_not_called()
        self.https.assert_not_called()

    def test_model_path(self):
        with self.assertRaises(SystemExit):
            self.run_cli("--model-dir", "//invalid.invalid/models")
        self.transcribe.assert_not_called()
        self.https.assert_not_called()

    def test_no_response_windows(self):
        if os.name != "nt":
            self.skipTest("Windows console only")
        import msvcrt
        with patch.object(c, "timed_answer", original_answer), patch.object(msvcrt, "kbhit",return_value=False), patch.object(c.time, "monotonic", side_effect=[0,1,121,121]), patch.object(c.time, "sleep"), self.assertRaises(SystemExit):
            self.run_cli()
        self.https.assert_not_called()

    def test_local_transcription_pipeline(self):
        from types import SimpleNamespace
        import numpy as np
        stub = Mock()
        stub.decode_audio.return_value = np.zeros(16000, dtype=np.float32)
        stub.WhisperModel.return_value.transcribe.return_value = (
            [SimpleNamespace(start=0., end=1., text="Test lecture content")], None)
        with patch.dict(sys.modules, faster_whisper=stub), patch.object(lt, "transcribe", original_transcribe), \
             patch.object(lt, "_MODEL_CACHE", {}), patch.object(lt,"setup_cuda_dlls"):
            self.run_cli("--device","cpu","--batch-size","0")
        self.assertTrue(stub.WhisperModel.call_args.kwargs["local_files_only"])
        self.assertIn("Test lecture content", self.prompts[0])
        self.assertNotIn("PRIVATE-META",self.prompts[0])
        self.assertEqual(len(list(self.output.glob("*/*.segments.jsonl"))),1)
        self.assertEqual(len(list(self.output.glob("*/summary.txt"))),1)

    def test_windows_console_code(self):
        if os.name != "nt":
            self.skipTest("Windows console only")
        import msvcrt
        self.segs.pop()
        chars = iter("GUI abcd12345678\r")
        with patch.object(c, "timed_answer", original_answer), patch.object(msvcrt,"kbhit",return_value=True), \
             patch.object(msvcrt,"getwch",side_effect=chars), patch.object(c.secrets,"token_hex",return_value="abcd12345678"):
            self.run_cli()
        self.conn.request.assert_called_once()

    def test_no_cloud_after_completion(self):
        self.segs.pop()
        self.run_cli()
        with patch.object(lt,"ollama_running",return_value=False):
            self.assertIsNone(lt.choose_llm(Mock(llm="auto")))
        self.conn.request.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
