"""No real credentials, audio, user profiles or transport."""
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

if __name__ == "__main__":
    def no_network(event, args):
        if event.startswith("socket."):
            raise AssertionError("Unexpected network")
    sys.addaudithook(no_network)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import claude_optin as c
import lecture_tool as lt


class Transport(unittest.TestCase):
    def test_redirect(self):
        with patch.object(c.http.client, "HTTPSConnection") as connect, patch.object(c.ssl, "SSLContext"):
            obj = connect.return_value
            obj.getresponse.return_value.status = 302
            with self.assertRaises(RuntimeError):
                c.send(b"{}", "dummy")
            self.assertEqual(connect.call_args.args[0], "api.anthropic.com")
            self.assertEqual(obj.request.call_args.args, ("POST", "/v1/messages"))
            obj.request.assert_called_once()
            obj.close.assert_called_once()

    def test_response(self):
        with patch.object(c.http.client, "HTTPSConnection") as connect, patch.object(c.ssl, "SSLContext"):
            response = connect.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps({"content":[{"type":"text","text":"OK"}]}).encode()
            self.assertEqual(c.send(b"{}", "dummy"), "OK")


class TestClaude(unittest.TestCase):
    def setUp(self):
        self.env = self.enterContext(patch.dict(os.environ, ANTHROPIC_API_KEY="test-only-token"))
        self.enterContext(patch.object(sys.stdin, "isatty", return_value=True))
        self.out = self.enterContext(patch("sys.stdout", new=io.StringIO()))
        self.out.isatty = lambda: True
        self.send = self.enterContext(patch.object(c, "send", return_value="OK"))
        self.approve = self.enterContext(patch("builtins.input", side_effect=lambda msg: re.search(r"GUI [a-f0-9]+",msg)[0]))
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(c, "LOG", self.tmp / "audit.jsonl"))
        self.args = SimpleNamespace(llm="claude", llm_model="claude-test", claude_data="synthetic")

    def test_each_request(self):
        client = lt.choose_llm(self.args)
        self.assertEqual(client("sample"), "OK")
        self.assertIn("sample",self.out.getvalue())
        self.assertNotIn("test-only-token",self.out.getvalue())
        self.assertEqual(json.loads(self.send.call_args.args[0])["messages"][0]["content"], "sample")
        self.approve.side_effect = lambda msg: ""
        with self.assertRaises(PermissionError):
            client("synthetic-rejected-body")
        self.send.assert_called_once()
        log = c.LOG.read_text()
        for value in ["test-only-token","sample","synthetic-rejected-body"]:
            self.assertNotIn(value,log)

    def test_scope(self):
        for category in ("private", None, "confidential"):
            self.args.claude_data = category
            with self.assertRaises(ValueError):
                lt.choose_llm(self.args)
        self.send.assert_not_called()

    def test_expired(self):
        with patch.object(c.time, "monotonic", side_effect=[0,121]), self.assertRaises(PermissionError):
            lt.choose_llm(self.args)("sample")
        self.send.assert_not_called()

    def test_no_retry(self):
        self.send.side_effect = RuntimeError("test-only-token")
        with self.assertRaises(RuntimeError) as error:
            lt.choose_llm(self.args)("sample")
        self.assertNotIn("test-only-token",str(error.exception))
        self.send.assert_called_once()

    def test_auto(self):
        self.args.llm = "auto"
        with patch.object(lt, "ollama_running", return_value=False):
            self.assertIsNone(lt.choose_llm(self.args))
        self.send.assert_not_called()

    def test_no_tty(self):
        self.out.isatty = lambda: False
        with self.assertRaises(PermissionError):
            lt.choose_llm(self.args)
        self.send.assert_not_called()

    def test_reject_project(self):
        with self.assertRaises(ValueError):
            c.source_file(Path(__file__).resolve())
        self.send.assert_not_called()

    def test_cli(self):
        path = self.tmp / "public.wav"
        path.write_bytes(b"TEST")
        argv = ["lecture_tool.py", str(path), "--llm", "claude", "--llm-model", "claude-test",
                "--claude-data", "synthetic"]
        with patch.object(sys,"argv",argv), patch.object(lt,"process") as process:
            lt.main()
            self.assertEqual(process.call_args.args[1].llm, "claude")
            self.assertIn("claude-public", process.call_args.args[1].out)
        self.send.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
