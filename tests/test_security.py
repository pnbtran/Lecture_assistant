"""Run with python -I -B -X utf8 tests/test_security.py. Synthetic inputs only."""
import ast
import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
attempts = []


def guard(event, args):
    # urllib3 probes IPv6 availability on import. Block even this loopback bind.
    if event == "socket.bind" and args[1] == ("::1", 0):
        raise OSError("IPv6 probe disabled")
    if event in {"socket.connect", "socket.getaddrinfo", "socket.bind", "socket.sendto"}:
        attempts.append(event)
        raise AssertionError("Network disabled")


if __name__ == "__main__":
    sys.addaudithook(guard)
import app, bench, boards, exam, lecture_tool as lt, offline, rag, security_check, watch
import eval as evaluation
import requests


class Cases(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, OLLAMA_HOST="127.0.0.1:11434"))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "data"
        self.idx = rag.default_index_dir(self.data)
        self.idx.mkdir(parents=True)
        self.data.mkdir()
        self.enterContext(patch.multiple(app, DATA=self.data, INDEX=self.idx,
                                       EXPIRES=float("inf"), BOOT_DEADLINE=float("inf"), BOOT="synthetic", SESSION="session"))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.client = self.enterContext(patch.object(requests, "Session")).return_value.__enter__.return_value
        self.client.request.side_effect = self.respond

    def tearDown(self):
        self.assertEqual(attempts, [])

    def respond(self, method, url, **kw):
        self.assertFalse(self.client.trust_env)
        self.assertFalse(kw["allow_redirects"])
        self.assertTrue(url.startswith(offline.BASE + "/api/"))
        response = Mock(status_code=200)
        response.json.return_value = {"model_info": {"architecture": "test"},
                                      "response": "OK", "embeddings": [[1., 0.]]}
        return response

    def test_auto_no_cloud(self):
        with patch.dict(os.environ, ANTHROPIC_API_KEY="dummy", GOOGLE_API_KEY="dummy"):
            args = NS(llm="auto", llm_model=None)
            self.assertEqual(lt.choose_llm(args).kind, "ollama")
            self.client.request.side_effect = OSError
            self.assertIsNone(lt.choose_llm(args))
            for kind in ("gemini", "claude"):
                with self.assertRaises(ValueError):
                    lt.LLM(kind, None)

    def test_local_transports(self):
        with patch.dict(os.environ, HTTP_PROXY="http://invalid.invalid"):
            self.assertEqual(rag.ollama_embed(["text"]), [[1., 0.]])
            self.assertEqual(rag.ollama_generate("question"), "OK")
            self.assertEqual(lt.LLM("ollama", None)._call("text", 20), "OK")
            with patch.object(boards, "_image_b64", return_value="AA=="):
                self.assertEqual(boards.ocr_photo(None), "OK")
        self.assertEqual(self.client.request.call_count, 8)

    def test_block_external(self):
        for value in ("0.0.0.0", "http://localhost:8080", "https://invalid.invalid"):
            with patch.dict(os.environ, OLLAMA_HOST=value), self.assertRaises(ValueError):
                rag.ollama_generate("private")
        with self.assertRaises(ValueError):
            rag.ollama_generate("private", "model:cloud")
        self.client.request.assert_not_called()

    def test_reject_redirect_and_remote(self):
        for status, meta in [(302, {}), (200, {}), (200, {"model_info": {"x":1}, "remote_host":"remote"})]:
            r = Mock(status_code=status)
            r.json.return_value = meta
            self.client.request.side_effect = [r]
            with self.assertRaises(RuntimeError):
                rag.ollama_generate("private")
            self.assertNotIn("prompt", self.client.request.call_args.kwargs["json"])

    def test_whisper_empty_cache(self):
        model = Mock(side_effect=FileNotFoundError)
        a = NS(device="cpu", model="large-v3", compute_type="auto", threads=1, model_dir=str(self.root))
        with patch.dict(sys.modules, faster_whisper=NS(WhisperModel=model)), patch.object(lt, "setup_cuda_dlls"):
            for fn in (lambda: lt.get_model(a), lambda: bench.load("tiny","cpu",str(self.root))):
                with self.assertRaises(FileNotFoundError):
                    fn()
        self.assertTrue(all(c.kwargs["local_files_only"] for c in model.call_args_list))
        self.assertEqual(os.environ["HF_HUB_OFFLINE"], "1")

    def test_workspace_controls(self):
        markup = app.PAGE.split("<script>", 1)[0]
        ids = re.findall(r' id="([^"]+)"', markup)
        self.assertEqual(len(ids), len(set(ids)))
        for key in ("q", "ask", "subj", "lang", "refine", "doc", "dfrom", "dto", "kind",
                    "save", "check", "strict", "second", "tabAsk", "tabTasks", "btnIndex",
                    "firstIndex", "btnProc", "btnExam"):
            self.assertIn(key, ids)
        self.assertIn('id="welcome" hidden', markup)
        self.assertIn('id="save">', markup)
        self.assertIn('id="check" checked', markup)

    def test_no_cloud_in_web(self):
        """Claude đã gỡ khỏi giao diện web: không nút, không API, không địa chỉ ngoài."""
        self.assertNotIn("claude", app.PAGE.lower())
        self.assertNotIn("anthropic", app.PAGE.lower())
        self.assertNotIn("https://", app.PAGE)
        self.assertFalse(hasattr(app, "claude_web"))
        self.assertFalse((ROOT/"app"/"claude_web.py").exists())

    def test_study_tab(self):
        self.assertIn('id="paneStudy" hidden', app.PAGE)
        for x in ("esc(c.ru)", "esc(vi(c))", "esc(c.more)", "esc(s.title)", "esc(x.overview",
                  "esc(c.quote)", "esc(q.c.quote)", "esc(ask)", "esc(q.c.more)"):
            self.assertIn(x, app.PAGE)
        markup = app.PAGE.split("<script>", 1)[0]
        ids = re.findall(r' id="([^"]+)"', markup)
        self.assertEqual(len(ids), len(set(ids)))

    def test_math_is_local_and_safe(self):
        """Công thức vẽ bằng MathML của trình duyệt: không thư viện, không mạng, không chèn HTML."""
        js = app.PAGE.split("// ---- Công thức LaTeX -> MathML", 1)[1].split("// ---- Ôn tập", 1)[0]
        for bad in ("innerHTML", "insertAdjacentHTML", "outerHTML", "fetch(", "eval(", "import("):
            self.assertNotIn(bad, js)
        self.assertEqual(js.count("http"), 1)                       # chỉ có tên không gian MathML
        self.assertIn('const MNS="http://www.w3.org/1998/Math/MathML"', js)
        self.assertIn("textContent", js)
        self.assertIn("script,style,textarea,input", js)            # không đụng ô nhập

    def test_lecture_log(self):
        markup = app.PAGE.split("<script>", 1)[0]
        for key in ("tabLog", "logPick", "logMode", "logClock", "logFollow", "logFind", "logGo", "logRows"):
            self.assertIn('id="' + key + '"', markup)
        self.assertIn('id="paneLog" hidden', markup)
        self.assertIn('id="logStop" hidden', markup)
        self.assertIn("[hidden]{display:none!important}", markup)   # nút .primary từng vẫn hiện dù đã ẩn
        self.assertIn('<p lang="ru">${esc(x.text)}</p>', app.PAGE)
        self.assertIn('<p lang="vi">${esc(x.vi)}</p>', app.PAGE)

    def test_lecture_summary_is_labelled(self):
        self.assertIn('id="logSum" hidden', app.PAGE)
        self.assertIn("Tóm tắt do máy viết, có thể sai", app.PAGE)
        for x in ("esc(d.overview)", "esc(x.admin)", "esc(x.title)", "esc(x.explain)", "esc(x.term)"):
            self.assertIn(x, app.PAGE)

    def test_citation_reader(self):
        markup = app.PAGE.split("<script>", 1)[0]
        for key in ("sourceTabs", "evidence", "toAnswer", "rewind", "replay", "forward",
                    "rate", "closeAudio", "newQuestion"):
            self.assertIn('id="' + key + '"', markup)
        self.assertIn('id="reader" hidden', markup)
        self.assertIn('id="audio" controls preload="none"', markup)
        self.assertNotIn("autoplay", markup.lower())
        self.assertIn("esc(x.text)", app.PAGE)
        self.assertIn("esc(answerQuestion)", app.PAGE)
        # lỗi kiểm tra chéo phải hiện trong câu trả lời (ô hỏi đang ẩn); vẽ lại không được ẩn ô hỏi đang gõ
        self.assertIn("else checkFailed(", app.PAGE)
        self.assertIn('if(!document.body.classList.contains("reading"))$("questionBox").hidden=true', app.PAGE)

    def test_launchers(self):
        for f in ROOT.glob("*.bat"):
            s = f.read_text(encoding="utf-8")
            if " serve" in s:
                self.assertLess(s.index("OLLAMA_NO_CLOUD=1"), s.index(" serve"))
                self.assertIn("OLLAMA_HOST=127.0.0.1:11434", s)
        for p in (ROOT/"app").glob("*.py"):
            tree = ast.parse(p.read_text(encoding="utf-8"))
            for call in ast.walk(tree):
                if isinstance(call, ast.Call) and getattr(call.func,"id","") == "WhisperModel":
                    self.assertIn("local_files_only=True", ast.unparse(call))

    def test_security_check(self):
        with patch.object(security_check, "check_staged"), patch.object(security_check, "run", return_value=""), patch.object(Path, "write_text", side_effect=AssertionError), self.assertRaises(SystemExit):
            security_check.main()
        self.client.request.assert_not_called()

    def test_exam(self):
        page = exam.write_outputs(self.root, "demo", [dict(q_ru="=1", a_vi="</script><b>x", doc="d", t=2)])
        html = page.read_text(encoding="utf-8")
        self.assertNotIn("https://", html)
        self.assertNotIn("</script><b>", html)
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("localStorage", html)
        self.assertTrue(page.with_suffix(".tsv").read_text(encoding="utf-8").startswith("'="))

    def handler(self, path, raw=None, cookie="lecture_session=session"):
        h = object.__new__(app.H)
        h.path = path
        h.command = "GET" if raw is None else "POST"
        h.headers = {"Host": "127.0.0.1:8765", "Cookie":cookie, "Origin":"http://127.0.0.1:8765",
                     "Content-Type":"application/json", "Content-Length":str(len(raw or b""))}
        h.rfile = io.BytesIO(raw or b"")
        h._send = Mock()
        return h

    def test_one_server_per_port(self):
        """Bản thứ hai trên cùng cổng phải bị từ chối (Windows từng cho hai bản cùng nghe)."""
        first = app.Server(("127.0.0.1", 0), app.H)
        try:
            with self.assertRaises(OSError):
                app.Server(first.server_address, app.H)
        finally:
            first.server_close()

    def test_session_once(self):
        h = self.handler("/session", b"synthetic", "")
        h.do_POST()
        self.assertEqual(h._send.call_args.args[0], 204)
        self.assertIn("HttpOnly", h._send.call_args.args[3]["Set-Cookie"])
        repeat = self.handler("/session", b"synthetic", "")
        repeat.do_POST()
        self.assertEqual(repeat._send.call_args.args[0], 403)

    def test_expired_boot(self):
        app.BOOT_DEADLINE = 0
        h = self.handler("/session", b"synthetic", "")
        h.do_POST()
        self.assertEqual(h._send.call_args.args[0], 403)

    def test_routes(self):
        for path in ("/", "/api/history", "/api/status", "/media/data/a.pdf"):
            h = self.handler(path, cookie="")
            h.do_GET()
            self.assertEqual(h._send.call_args.args[0],403)
        h = self.handler("/media/thesis/a.pdf")
        h.do_GET()
        self.assertEqual(h._send.call_args.args[0],404)
        app.EXPIRES = 0
        h = self.handler("/api/history")
        h.do_GET()
        self.assertEqual(h._send.call_args.args[0],403)

    def test_post_denials(self):
        for key, value, code in [("Origin","","403"),("Cookie","","403"),("Host","invalid","403"),
                                 ("Content-Length","1000001","413")]:
            h = self.handler("/api/ask", b"{}")
            h.headers[key] = value
            h.do_POST()
            self.assertEqual(str(h._send.call_args.args[0]),code)

    def test_history_opt_in(self):
        with patch.object(rag, "load_index_cached", return_value=True), patch.object(rag, "answer",return_value={"answer":"ok"}):
            for save in (None, "true", True):
                h = self.handler("/api/ask", json.dumps({"question":"test", "save":save}).encode())
                h.do_POST()
                self.assertEqual(h._send.call_args.args[0],200)
                self.assertEqual((self.idx/"lecture_history.jsonl").exists(), save is True)

    def test_isolation(self):
        with self.assertRaises(PermissionError):
            rag.search(self.idx,"test",thesis=True)
        h = self.handler("/api/ask", b'{"thesis":true}')
        h.do_POST()
        self.assertEqual(h._send.call_args.args[0],403)
        with patch.object(lt,"read_jsonl",side_effect=AssertionError):
            evaluation.cmd_init(NS(data=self.data,index=self.idx,force=False))
        self.assertNotIn("thesis_assistant", (ROOT/"app/terms.py").read_text(encoding="utf-8"))

    def test_document_limits(self):
        for name in ("a.docx", "a.xlsm", "bad.pdf"):
            p = self.data/name
            p.write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                rag.read_doc_text(p)
        with self.assertRaises(ValueError):
            boards._image_b64(p)
        p = self.data/"a.xlsx"
        with ZipFile(p,"w") as z:
            z.writestr("xl/workbook.xml","x")
            z.writestr("xl/vbaProject.bin","x")
        with self.assertRaises(ValueError):
            rag.validate_document(p)
        with self.assertRaises(ValueError):
            rag.checked_source(self.data, "../thesis/file")
        self.assertIsNone(app.safe_under(self.data,"../file"))

    def test_csv(self):
        p = self.data/"a.csv"
        p.write_text("x,y\n1,2\n",encoding="utf-8")
        self.assertIn("x: 1",rag.read_doc_text(p))
        with patch.object(rag,"MAX_CELLS",2), self.assertRaises(ValueError):
            rag.read_doc_text(p)

    def test_index_restore(self):
        notes = self.data/"notes"
        notes.mkdir()
        p = notes/"a.txt"
        p.write_text("Lecture. "*20, encoding="utf-8")
        sig = rag.file_sig(p)
        args = NS(data=self.data,index=self.idx,rebuild=False)
        rag.cmd_index(args)
        snapshot = shutil.copytree(self.idx,self.root/"snapshot")
        with patch.object(rag,"ollama_embed",side_effect=AssertionError):
            rag.cmd_index(args)
        restored = shutil.copytree(snapshot,self.root/"restored")
        self.assertEqual(rag.load_index(restored)[1],rag.load_index(self.idx)[1])
        self.assertEqual(sig,rag.file_sig(p))
        args.rebuild = True
        with patch.object(rag,"ollama_embed",return_value=[]), self.assertRaises(ValueError):
            rag.cmd_index(args)
        self.assertEqual(rag.load_index(restored)[1],rag.load_index(self.idx)[1])
        self.assertEqual(rag.check_citations("text [1] [9]",1)[1:],([1],[9]))

    def test_index_scope(self):
        p = self.idx/"manifest.json"
        p.write_text(json.dumps({"version":rag.INDEX_VERSION,"project":"thesis"}), encoding="utf-8")
        (self.idx/"chunks.jsonl").write_text("invalid", encoding="utf-8")
        (self.idx/"emb.npy").write_bytes(b"invalid")
        self.assertIsNone(rag.load_index(self.idx))

    def test_web_watcher(self):
        folder = self.data / "lectures" / "demo"
        folder.mkdir(parents=True)
        (folder / "sample.wav").write_bytes(b"synthetic")
        with patch.object(lt, "process") as process, patch.object(app, "job_index") as index:
            app.job_lectures("demo", "vi")
            self.assertEqual(process.call_args.args[1].llm, "ollama")
            index.assert_called_once()
        self.assertEqual((folder/"sample.wav").read_bytes(), b"synthetic")

    def test_page_and_media(self):
        h = self.handler("/")
        h.do_GET()
        self.assertEqual(h._send.call_args.args[0], 200)
        self.assertNotIn('id="thesis"', app.PAGE)
        p = self.data/"sample.wav"
        p.write_bytes(b"012345")
        h = self.handler("/media/data/sample.wav")
        h.headers["Range"] = "bytes=2-4"
        h.send_response, h.send_header, h.end_headers = Mock(), Mock(), Mock()
        h.wfile = io.BytesIO()
        h.do_GET()
        h.send_response.assert_called_once_with(206)
        self.assertEqual(h.wfile.getvalue(), b"234")
        h.send_header.assert_any_call("Cache-Control", "no-store")

    def test_worker(self):
        import subprocess
        p = self.data / "safe.csv"
        p.write_text("col,value\nx,1\n", encoding="utf-8")
        self.assertIn("col: x", rag.parse_isolated(p, "text"))
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("worker",120)), self.assertRaises(ValueError):
            rag.parse_isolated(p, "table")
        p = p.with_suffix(".pdf")
        p.write_bytes(b"invalid")
        with self.assertRaises(ValueError):
            rag.parse_isolated(p, "pdf")

    def test_office_and_pdf(self):
        import openpyxl
        from pypdf import PdfWriter
        p = self.data / "sample.xlsx"
        book = openpyxl.Workbook()
        book.active.append(["x","y"])
        book.active.append([1,2])
        book.save(p)
        book.close()
        self.assertIn("x: 1", rag.parse_isolated(p, "table")[0]["text"])
        p = p.with_suffix(".pdf")
        pdf = PdfWriter()
        pdf.add_blank_page(width=100, height=100)
        pdf.write(str(p))
        self.assertEqual(rag.parse_isolated(p, "pdf"), [[],1])

    def test_staging(self):
        for name in ("data/a.txt", "index/emb.npy", "backup.sqlite", "docs/security/private.csv", "app/.env"):
            self.assertFalse(security_check.allowed_staged(name))
        self.assertTrue(security_check.allowed_staged("app/offline.py"))
        self.assertTrue(security_check.allowed_staged("tests/test_security.py"))

    def test_outgoing(self):
        self.assertTrue(security_check.allowed_staged(".github/pull_request_template.md"))
        self.assertFalse(security_check.allowed_staged(".github/private.md"))
        self.assertEqual(security_check.scan_outgoing("--bad"), 2)
        with patch.object(security_check.subprocess, "run") as run:
            run.return_value = NS(stdout=b"+normal edit")
            self.assertEqual(security_check.scan_outgoing("a" * 40), 0)
            for data in (b"+sk-" + b"x" * 20, b"+API_KEY=" + b"x" * 16, b"Binary files differ"):
                run.return_value = NS(stdout=data)
                self.assertEqual(security_check.scan_outgoing("a" * 40), 1)
            run.side_effect = OSError()
            self.assertEqual(security_check.scan_outgoing("a" * 40), 2)

    def test_staging_records(self):
        with patch.object(security_check.subprocess, "run", return_value=NS(stdout=b"app/app.py\0tests/test_security.py\0data/a.txt\0")), patch.object(security_check, "add") as record:
            security_check.check_staged()
            self.assertEqual(record.call_args.args[0], "NGUY HIEM")
            self.assertTrue(record.call_args.args[2].startswith("1 "))

    def test_old_index(self):
        p = self.idx/"manifest.json"
        p.write_text("{}",encoding="utf-8")
        with self.assertRaises(PermissionError):
            rag.cmd_index(NS(data=self.data,index=self.idx,rebuild=True))
        self.assertEqual(p.read_bytes(),b"{}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
