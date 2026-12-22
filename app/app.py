"""
app.py — giao diện web cho trợ lý bài giảng (Lecture Assistant) (chạy trên máy bạn, chỉ mở ở 127.0.0.1).

  & $env:RA_PYTHON app.py          -> mở trình duyệt ở http://127.0.0.1:8765  (hoặc bấm start_assistant.bat)

Không cần cài thêm thư viện: dùng http.server có sẵn của Python.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import secrets
import socket
from http.cookies import SimpleCookie, CookieError
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import date
from pathlib import Path

for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boards  # noqa: E402
import lecture_tool as lt  # noqa: E402
import feedback
import assignments  # v2.15: nhiệm vụ học tập
import transcript
import study
import rag  # noqa: E402

HOST, PORT = "127.0.0.1", int(os.environ.get("RA_PORT", "8765"))
# Chỉ nhận yêu cầu gửi tới đúng địa chỉ của app (chặn "DNS rebinding": trang web lạ trỏ tên miền về 127.0.0.1
# để đọc lịch sử, bản chép, audio) và chỉ nhận POST từ chính trang của app (chặn trang lạ bấm hộ nút).
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ALLOWED_ORIGINS = {f"http://{h}" for h in ALLOWED_HOSTS}
MAX_BODY = 1_000_000
SEC_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self'; media-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
                               "base-uri 'none'; form-action 'none'",
}
DATA = rag.default_data_dir()
INDEX = rag.default_index_dir(DATA)
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac", ".wma", ".mp4", ".webm"}

LLM_LOCK = threading.Lock()          # Ollama + 8 GB VRAM: mỗi lúc chỉ chạy 1 việc
JOB = {"running": False, "name": "", "log": [], "started": 0.0, "ok": None}
TASK: dict = {}                      # kết quả "Phân tích đề" gần nhất (đã đổi sang dạng gửi cho web)
PENDING: dict[str, dict] = {}        # câu trả lời đang chờ kiểm tra chéo (web hiện trước, tô màu sau)


# --------------------------------------------------------------------------- #
# Tìm file gốc cho trích dẫn
# --------------------------------------------------------------------------- #

def audio_for(doc: str) -> Path | None:
    """doc = tên bài (stem) -> file audio trong data\\lectures (đọc meta.json nếu có)."""
    lo = DATA / "lecture_out"
    want = os.path.normcase(f"{doc}.meta.json")    # so khớp tên chính xác, không dùng doc làm mẫu glob (ký tự lạ/NUL)
    meta = next((p for p in lo.rglob("*.meta.json") if os.path.normcase(p.name) == want), None) if lo.is_dir() else None
    name = None
    if meta:
        try:
            name = json.loads(meta.read_text("utf-8")).get("audio")
        except Exception:
            name = None
    lec = DATA / "lectures"
    if not lec.is_dir():
        return None
    for p in lec.rglob("*"):
        if p.is_file() and p.suffix.lower() in AUDIO_EXT and (p.name == name or p.stem == doc):
            return p
    return None


_BOARDS: dict[str, tuple] = {}


def boards_for(doc: str) -> list[dict]:
    """Ảnh chụp bảng của một bài (từ <bài>.boards.json), đọc lại khi file thay đổi."""
    lo = DATA / "lecture_out"
    p = next(iter(lo.rglob(f"{doc}.boards.json")), None) if lo.is_dir() else None
    if not p:
        return []
    sig = rag.file_sig(p)
    hit = _BOARDS.get(doc)
    if hit and hit[0] == sig:
        return hit[1]
    try:
        photos = json.loads(p.read_text("utf-8")).get("photos", [])
    except Exception:
        photos = []
    _BOARDS[doc] = (sig, photos)
    return photos


def media_url(rel: str) -> str:
    return "/media/data/" + urllib.parse.quote(rel.replace("\\", "/"))


SAFE_PART = re.compile(r"^[^<>:\"|?*\x00-\x1f\\/]+$")


MEDIA_TYPES = {".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg",
               ".opus": "audio/ogg", ".flac": "audio/flac", ".aac": "audio/aac", ".mp4": "video/mp4",
               ".webm": "video/webm", ".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".png": "image/png", ".webp": "image/webp", ".txt": "text/plain; charset=utf-8",
               ".md": "text/plain; charset=utf-8", ".csv": "text/plain; charset=utf-8",
               ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def read_tail_jsonl(path: Path, n: int) -> list[dict]:
    """n dòng cuối của file jsonl, chỉ đọc ~256 KB cuối file (lịch sử hỏi dài ra theo thời gian)."""
    if not path.exists():
        return []
    with open(path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - 262144))
        lines = f.read().decode("utf-8", errors="replace").splitlines()
    if size > 262144:
        lines = lines[1:]                     # dòng đầu có thể bị cắt dở
    out = []
    for line in lines[-n:]:
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def safe_under(base: Path, rel: str) -> Path | None:
    """Đường dẫn trong URL -> file nằm TRONG base, hoặc None.
    Kiểm tra từng phần bằng chữ TRƯỚC khi chạm vào ổ đĩa: chặn '..', đường dẫn tuyệt đối (C:\\…),
    và đường dẫn mạng \\\\máy\\thư-mục (Windows sẽ tự kết nối tới máy đó và gửi mã băm mật khẩu)."""
    parts = [x for x in rel.replace("\\", "/").split("/") if x not in ("", ".")]
    if not parts or len(rel) > 1000 or any(x == ".." or not SAFE_PART.match(x) for x in parts):
        return None
    try:
        root = base.resolve()
        root.relative_to(DATA.resolve())
        p = root.joinpath(*parts)
        if os.path.commonpath([str(root), str(p)]) != str(root):
            return None
        p = p.resolve()
        p.relative_to(root)                       # chặn cả liên kết tắt (symlink) trỏ ra ngoài
        return p if p.is_file() else None
    except Exception:
        return None


def audio_url(a: Path) -> str:
    return "/media/lectures/" + urllib.parse.quote(str(a.relative_to(DATA / "lectures")).replace("\\", "/"))


def source_payload(c: dict, n: int) -> dict:
    d = {"n": n, "kind": c["kind"], "doc": c["doc"], "label": rag.cite_label(c), "subject": c.get("subject", ""),
         "text": re.sub(r"\s+", " ", c["text"]).strip()[:1200]}
    dt = rag.doc_date(c["doc"])
    d["date"] = rag.fmt_date(dt) if dt else ""
    if c["kind"] in ("lecture", "summary", "board") and c.get("start") is not None:
        d["start"] = float(c["start"])
        a = audio_for(c["doc"])
        if a:
            d["audio"] = audio_url(a)
        if c["kind"] == "board" and c.get("image"):
            d["images"] = [{"url": media_url(c["image"]), "t": float(c["start"])}]
        elif c["kind"] == "lecture":                   # ảnh bảng chụp trong lúc thầy nói đoạn này (+ 5 phút sau)
            st, en = float(c["start"]), float(c.get("end") or c["start"])
            d["images"] = [{"url": media_url(ph["file"]), "t": ph["t"]} for ph in boards_for(c["doc"])
                           if ph.get("t") is not None and st - 60 <= ph["t"] <= en + 300][:4]
    if c["kind"] in ("pdf", "table", "note"):
        rel = c.get("file", "")
        if rel:
            url = "/media/data/" + urllib.parse.quote(rel.replace("\\", "/"))
            if c["kind"] == "pdf":
                url += f"#page={c.get('page', 1)}"
            d["open"] = url
    return d


# --------------------------------------------------------------------------- #
# Việc chạy nền: cập nhật chỉ mục / xử lý bài giảng mới
# --------------------------------------------------------------------------- #

class _Tee:
    def __init__(self, orig):
        self.orig = orig

    def write(self, s):
        for part in s.replace("\r", "\n").split("\n"):
            if part.strip():
                JOB["log"][:] = ["Đang xử lý cục bộ…"]
                del JOB["log"][:-200]
        return len(s)

    def flush(self):
        try:
            self.orig.flush()
        except Exception:
            pass


_JOB_LOCK = threading.Lock()


def run_job(name: str, fn) -> bool:
    with _JOB_LOCK:                  # bấm 2 lần liền: chỉ 1 việc được chạy (trước đây có thể chạy chồng)
        if JOB["running"]:
            return False
        JOB.update(running=True, name=name, log=[], started=time.time(), ok=None)

    def work():
        old_out = sys.stdout
        sys.stdout = _Tee(old_out)
        try:
            with LLM_LOCK:
                fn()
            JOB["ok"] = True
        except SystemExit as e:
            JOB["log"].append("Đã dừng tác vụ")
            JOB["ok"] = False
        except Exception as e:
            JOB["log"].append(f"Lỗi: {type(e).__name__}")
            JOB["ok"] = False
        finally:
            sys.stdout = old_out
            JOB["running"] = False
            rag._BM25_CACHE.clear()

    threading.Thread(target=work, daemon=True).start()
    return True


def job_index():
    import argparse
    boards.run(DATA)                 # ghép ảnh chụp bảng mới (nếu có) trước khi làm chỉ mục
    rag.cmd_index(argparse.Namespace(data=str(DATA), index=str(INDEX), rebuild=False))


def job_lectures(subject: str, lang: str):
    import argparse
    lec = DATA / "lectures"
    exts = {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac", ".wma", ".mp4", ".mkv", ".webm", ".mov"}
    files = sorted(p for p in lec.rglob("*") if p.is_file() and p.suffix.lower() in exts)
    a = argparse.Namespace(
        out=str(DATA / "lecture_out"), subject=subject, lang=lang, model="large-v3", device="auto",
        compute_type="auto", beam_size=None, threads=0, model_dir=os.environ.get("LECTURE_TOOL_MODEL_DIR"),
        prompt=None, terms=None, keywords=30, llm="ollama", llm_model=None, chunk_min=10, chunk_chars=12000,
        force=False, batch_size=8, normalize=False, no_vad=False, vad_threshold=0.25, no_preemph=False,
        strict_conf=False)
    print(f"Tìm thấy {len(files)} file audio — bài đã xong sẽ được bỏ qua.")
    for i, p in enumerate(files, 1):
        print(f"##### Bài {i}/{len(files)}: {p.name}")
        try:
            rag.checked_source(DATA, p.relative_to(DATA))
            lt.process(p, a)
        except Exception as e:
            print(f"[!] Lỗi với {p.name}: {type(e).__name__}: {e}")
    lt._MODEL_CACHE.clear()          # trả VRAM cho Ollama
    if settings().get("assignments_auto", True):         # v2.15: quét yêu cầu của giảng viên (luật, vài giây)
        try:
            assignments.scan(DATA)
        except Exception as e:
            print(f"[!] Quét nhiệm vụ lỗi: {type(e).__name__}")
    job_index()


SETTINGS_P = DATA / "settings.json"


def settings() -> dict:
    try:
        return {"auto_process": True, **json.loads(SETTINGS_P.read_text("utf-8"))}
    except Exception:
        return {"auto_process": True}


def save_settings(**kw) -> None:
    s = {**settings(), **kw}
    tmp = SETTINGS_P.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, SETTINGS_P)


AUTO = {"last": "", "pending": 0}
TRANSLATE_JOB = "Dịch bản ghi sang tiếng Việt"
CARDS_JOB = "Tạo thẻ khái niệm"


def auto_loop():
    """Ghi âm mới thả vào data\\lectures -> tự phiên âm + tóm tắt + chỉ mục khi app rảnh (xem watch.py)."""
    import watch
    while True:
        time.sleep(60)
        try:
            if not settings().get("auto_process") or JOB["running"]:
                continue
            new = watch.pending(DATA)
            AUTO["pending"] = len(new)
            if not new or not watch.take_lock(DATA):
                continue

            def work(new=new):
                try:
                    job_lectures("Строительная механика", "vi")
                finally:
                    watch.release_lock(DATA)
            if run_job(f"Tự xử lý ghi âm mới: {', '.join(p.name for p in new)[:120]}", work):
                AUTO["last"] = time.strftime("%H:%M")
            else:
                watch.release_lock(DATA)
        except Exception as e:
            print(f"(tự xử lý: {type(e).__name__}: {e})")


def job_exam(subject: str):
    import exam
    exam.run(subject, 2, DATA, INDEX)


def job_task(name: str, subject: str | None, check: bool):
    res = rag.analyze_task(INDEX, DATA, name, subject=subject, check=check, progress=print)
    TASK.clear()
    TASK.update({"doc": res["doc"], "subject": res["subject"], "seconds": res["seconds"], "time": res["time"],
                 "sections": [{"id": x["id"], "title": x["title"], "text": x["text"][:1200], "answer": x["answer"],
                               "used": x.get("used", []),
                               "claims": [{"text": c["text"], "verdict": c["verdict"], "note": c.get("note", ""),
                                           "quote": c.get("quote", "")} for c in x.get("claims", [])],
                               "sources": [source_payload(c, i) for i, c in enumerate(x["hits"], 1)]}
                              for x in res["sections"]]})
    print(f"Xong: {len(res['sections'])} bước, {res['seconds']} s. Bản đọc lại: index\\tasks\\")


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #

SESSION_SECONDS = 1800
SESSION = secrets.token_urlsafe(32)
BOOT = secrets.token_urlsafe(32)
BOOT_LOCK = threading.Lock()
BOOT_DEADLINE = time.monotonic() + 120
EXPIRES = 0.0


class H(BaseHTTPRequestHandler):
    def _authorized(self):
        try:
            jar = SimpleCookie(self.headers.get("Cookie", ""))
            token = jar["lecture_session"].value
            return time.monotonic() < EXPIRES and secrets.compare_digest(token, SESSION)
        except (KeyError, CookieError, TypeError):
            return False

    def _bootstrap(self, body):
        global BOOT, EXPIRES
        with BOOT_LOCK:
            if not BOOT or time.monotonic() >= BOOT_DEADLINE or not secrets.compare_digest(body, BOOT.encode("ascii")):
                return self._send(403, b"forbidden", "text/plain")
            BOOT = None
            EXPIRES = time.monotonic() + SESSION_SECONDS
        self._send(204, b"", "text/plain", {
            "Set-Cookie": f"lecture_session={SESSION}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_SECONDS}"
        })


    server_version = "LectureAssistant/1"

    def log_message(self, fmt, *args):
        pass

    def _host_ok(self) -> bool:
        return (self.headers.get("Host") or "").lower() in ALLOWED_HOSTS

    def _site_ok(self) -> bool:
        """Trình duyệt ghi Sec-Fetch-Site: chặn trang lạ nhúng <img>/<audio>/<script> trỏ vào app."""
        return (self.headers.get("Sec-Fetch-Site") or "same-origin").lower() in ("same-origin", "none")

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        for k, v in SEC_HEADERS.items():
            self.send_header(k, v)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _file(self, p: Path):
        """Gửi file, hỗ trợ Range để trình duyệt tua audio tới đúng phút."""
        if p.suffix.lower() not in MEDIA_TYPES:
            return self._send(404, b"not found", "text/plain")
        size = p.stat().st_size
        ctype = MEDIA_TYPES.get(p.suffix.lower(), "application/octet-stream")   # danh sách cố định
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        code = 200
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else size - 1
                elif m.group(2):
                    start = max(0, size - int(m.group(2)))
                end = min(end, size - 1)
                code = 206
        length = max(0, end - start + 1)
        if (start >= size and size > 0) or (code == 206 and end < start):
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(code)
        for k, v in SEC_HEADERS.items():
            self.send_header(k, v)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(p, "rb") as f:
            f.seek(start)
            left = length
            while left > 0:
                buf = f.read(min(1 << 16, left))
                if not buf:
                    break
                try:
                    self.wfile.write(buf)
                except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                    return
                left -= len(buf)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self._host_ok() or not self._site_ok():
            return self._send(403, b"forbidden", "text/plain")
        u = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(u.path)
        if path == "/open":
            return self._send(200, b"""<!doctype html><meta charset=utf-8><body>
<script>const code=location.hash.slice(1);history.replaceState(null,"","/open");
fetch("/session",{method:"POST",headers:{"Content-Type":"application/json"},body:code})
.then(r=>{if(r.ok)location.replace("/");else document.body.textContent="Khong mo duoc phien. Dong moi cua so tro ly dang chay, roi mo lai ung dung. Khong tai lai trang nay."})</script>""", "text/html; charset=utf-8")
        if not self._authorized():
            return self._send(403, b"forbidden", "text/plain")
        if path in ("/", "/index.html"):
            return self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        if path == "/api/status":
            loaded = rag.load_index_cached(INDEX)
            docs = {}
            if loaded:
                for c in loaded[1]:
                    key = (rag.subject_of(c.get("file", "")), c["kind"], c["doc"])
                    docs[key] = docs.get(key, 0) + 1
            return self._json({
                "index": bool(loaded), "built_at": loaded[0].get("built_at") if loaded else None,
                "chunks": len(loaded[1]) if loaded else 0,
                "docs": [{"subject": sj, "kind": k, "doc": d, "n": n,
                          "date": rag.fmt_date(rag.doc_date(d)) if rag.doc_date(d) else ""}
                         for (sj, k, d), n in sorted(docs.items())],
                "job": {k: JOB[k] for k in ("running", "name", "ok")} | {"log": JOB["log"][-25:]},
                "data": str(DATA), "models": {"chat": rag.CHAT_MODEL, "verify": rag.VERIFY_MODEL},
                "task_time": TASK.get("time"),
                "auto": {"on": bool(settings().get("auto_process")), **AUTO},
            })
        if path.startswith("/media/lectures/"):
            p = safe_under(DATA / "lectures", path[len("/media/lectures/"):])
            return self._file(p) if p else self._send(404, b"not found", "text/plain")
        if path.startswith("/media/data/"):
            p = safe_under(DATA, path[len("/media/data/"):])
            return self._file(p) if p else self._send(404, b"not found", "text/plain")
        if path == "/api/task":
            return self._json(TASK or {})
        if path.startswith("/api/assignments"):
            return self._assign_get(path, urllib.parse.parse_qs(u.query))
        if path == "/api/study":
            subj = str((urllib.parse.parse_qs(u.query).get("subject") or [""])[0])
            subs = study.subjects(DATA)
            if subj not in subs:
                subj = subs[0] if subs else ""
            try:
                prog, error = study.progress(DATA), ""
            except (OSError, ValueError):
                prog, error = {"known": [], "hidden": [], "approved": [], "fixes": {}}, "Không đọc được tệp tiến độ ôn tập. Tệp được giữ nguyên, tạm thời không lưu được."
            return self._json(study.build(DATA, subj) | {"subjects": subs, "progress": prog, "error": error, "gen": dict(study.GEN)})
        if path == "/api/transcripts":
            return self._json(transcript.lessons(DATA))
        if path == "/api/transcript":
            return self._transcript(str((urllib.parse.parse_qs(u.query).get("id") or [""])[0]))
        if path == "/api/transcript/summary":
            d = transcript.summary(DATA, str((urllib.parse.parse_qs(u.query).get("id") or [""])[0]))
            return self._json(d) if d else self._json({"error": "Không có bài này."}, 404)
        if path == "/api/history":
            return self._json(list(reversed(read_tail_jsonl(INDEX / "lecture_history.jsonl", 50))))
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        origin = self.headers.get("Origin")
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if not self._host_ok() or not self._site_ok() or origin != "http://" + self.headers.get("Host", "") \
                or ctype != "application/json":
            self.close_connection = True
            self._send(403, b"forbidden", "text/plain")
            # Windows may reset a socket closed with unread POST bytes.
            # Discard only a bounded body after refusing, never parse it.
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if 0 < n <= MAX_BODY and getattr(self, "connection", None) is not None:
                    self.connection.settimeout(0.25)
                    self.rfile.read1(n)
            except (ValueError, OSError):
                pass
            return
        u = urllib.parse.urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n < 0 or n > MAX_BODY:
            return self._send(413, b"too large", "text/plain")
        try:
            raw = self.rfile.read(n)
            if u.path == "/session":
                return self._bootstrap(raw)
            if not self._authorized():
                return self._send(403, b"forbidden", "text/plain")
            body = json.loads(raw)
        except ValueError:
            return self._json({"error": "JSON không hợp lệ"}, 400)
        if not isinstance(body, dict) or body.get("thesis"):
            return self._json({"error": "Yêu cầu bị từ chối"}, 403)
        if u.path.startswith("/api/assignments/"):
            return self._assign_post(u.path[len("/api/assignments/"):], body)
        if u.path == "/api/study/generate":
            key = body.get("id")
            if not isinstance(key, str) or not any(x["id"] == key for x in transcript.lessons(DATA)):
                return self._json({"error": "Không có bài này."}, 404)
            ok = run_job(CARDS_JOB, lambda: study.generate(DATA, key))
            return self._json({"started": True} if ok else {"error": f"Đang bận: {JOB['name']}."}, 200 if ok else 409)
        if u.path == "/api/study/mark":
            try:
                return self._json(study.mark(DATA, body.get("id"), body.get("action"), body.get("vi", "")))
            except TypeError as e:
                return self._json({"error": str(e)}, 400)
            except (OSError, ValueError):
                return self._json({"error": "Không lưu được tiến độ. Tệp cũ được giữ nguyên."}, 409)
        if u.path == "/api/transcript/translate":
            key, only = body.get("id"), body.get("n")
            if not isinstance(key, str) or len(key) > 1000 or (only is not None and type(only) is not int):
                return self._json({"error": "Yêu cầu không hợp lệ"}, 400)
            d = transcript.load(DATA, key)
            if not d or (only is not None and not 0 <= only < len(d["rows"])):
                return self._json({"error": "Không có bài hoặc đoạn này."}, 404)
            if d["error"]:
                return self._json({"error": d["error"]}, 409)

            def work():
                transcript.STOP.clear()
                transcript.translate(DATA, key, only)
            ok = run_job(TRANSLATE_JOB, work)
            return self._json({"started": ok, "busy": not ok} | ({} if ok else {"error": f"Đang bận: {JOB['name']}."}),
                              200 if ok else 409)
        if u.path == "/api/transcript/stop":
            transcript.STOP.set()
            return self._json({"ok": True})
        if u.path == "/api/feedback":
            fb, error = feedback.validate(body)
            if error:
                return self._json({"error":error},400)
            try:
                ctx = feedback.find_history(read_tail_jsonl(INDEX / "lecture_history.jsonl", 500), fb["answer_id"])
                if not ctx:
                    return self._json({"error":"Chỉ nhận phản hồi cho câu đã lưu."},404)
                feedback.record(DATA, fb, ctx)
            except OSError:
                return self._json({"error":"Không lưu được phản hồi."},500)
            return self._json({"found_in_history": True})
        if u.path == "/api/ask":
            return self._ask(body)
        if u.path == "/api/check":
            return self._check(body)
        if u.path == "/api/index":
            ok = run_job("Cập nhật chỉ mục", job_index)
            return self._json({"started": ok, "busy": not ok})
        if u.path == "/api/task":
            name = str(body.get("doc") or "").strip()
            if not name:
                return self._json({"error": "Chọn file đề ở ô “Chỉ tìm trong” trước."}, 400)
            subj = body.get("subject")
            subj = None if subj in (None, "", "__all__", "(chung)") else str(subj)
            ok = run_job(f"Phân tích đề: {name}", lambda: job_task(name, subj, bool(body.get("check"))))
            return self._json({"started": ok, "busy": not ok})
        if u.path == "/api/exam":
            subj = str(body.get("subject") or "")
            known = {rag.subject_of(c.get("file", "")) for c in (rag.load_index_cached(INDEX) or (None, []))[1]
                     if c.get("kind") == "lecture"} - {""}
            if subj not in known:                         # chỉ nhận tên môn có thật trong chỉ mục
                return self._json({"error": "Chọn một môn (ô “Môn”) có bài giảng đã xử lý trước."}, 400)
            ok = run_job(f"Tạo bộ ôn thi: {subj} (~15 s / 10 phút bài giảng, làm tiếp được)", lambda: job_exam(subj))
            return self._json({"started": ok, "busy": not ok})
        if u.path == "/api/settings":
            if "auto_process" in body:
                save_settings(auto_process=bool(body.get("auto_process")))
            return self._json(settings())
        if u.path == "/api/process":
            subject = str(body.get("subject") or "Строительная механика")
            lang = "ru" if body.get("lang") == "ru" else "vi"
            ok = run_job("Phiên âm + tóm tắt bài mới", lambda: job_lectures(subject, lang))
            return self._json({"started": ok, "busy": not ok})
        self._send(404, b"not found", "text/plain")

    def _transcript(self, key: str):
        d = transcript.load(DATA, key)
        if not d:
            return self._json({"error": "Không có bài này."}, 404)
        a = audio_for(d["doc"])
        mine = JOB["name"] == TRANSLATE_JOB and transcript.STATE["id"] == key
        return self._json(d | {"audio": audio_url(a) if a else "", "busy": JOB["running"],
                               "job": dict(transcript.STATE) | {"running": JOB["running"], "ok": JOB["ok"]} if mine else None})

    def _ask(self, body: dict):
        q = str(body.get("question") or "").strip()
        if not q:
            return self._json({"error": "Nhập câu hỏi trước đã."}, 400)
        if len(q) > 3000:
            return self._json({"error": "Câu hỏi quá dài (tối đa 3000 ký tự)."}, 400)
        if JOB["running"]:
            return self._json({"error": f"Đang bận: {JOB['name']}. Đợi xong rồi hỏi lại."}, 409)
        if not rag.load_index_cached(INDEX):
            return self._json({"error": "Chưa có chỉ mục. Bấm “Cập nhật chỉ mục” trước."}, 409)
        doc = body.get("doc")
        if doc is not None and not (isinstance(doc, str) and len(doc) <= 500):
            return self._json({"error": "Bộ lọc bài giảng không hợp lệ."}, 400)
        only = body.get("only")
        kinds = {str(x) for x in only} if isinstance(only, list) and only else None
        try:
            k = min(max(int(body.get("k") or 8), 1), 20)
        except (TypeError, ValueError, OverflowError):     # k = inf/NaN không làm rơi kết nối
            k = 8
        subj = body.get("subject")
        subj = None if subj in (None, "__all__") else ("" if subj == "(chung)" else str(subj))
        check = not body.get("no_check")
        try:                                                     # v2.14: lọc theo ngày bài giảng (YYYY-MM-DD)
            dfrom, dto = (date.fromisoformat(str(body[x])[:10]) if body.get(x) else None for x in ("date_from", "date_to"))
        except ValueError:
            return self._json({"error": "Ngày lọc không hợp lệ."}, 400)
        if dfrom and dto and dfrom > dto:
            return self._json({"error": "Ngày bắt đầu sau ngày kết thúc."}, 400)
        if kinds and not kinds <= {"lecture", "summary", "board", "pdf", "table", "note"}:
            return self._json({"error": "Loại nguồn không hợp lệ."}, 400)
        try:
            with LLM_LOCK:          # trả lời trước; kiểm tra chéo chạy ở yêu cầu thứ hai (/api/check)
                res = rag.answer(INDEX, q, k=k, lang="ru" if body.get("lang") == "ru" else "vi",
                                 kinds=kinds, doc_filter=(doc or None), check=False,
                                 second=bool(body.get("second")), subject=subj, thesis=False,
                                 date_from=dfrom, date_to=dto)
        except SystemExit as e:
            return self._json({"error": "Không xử lý được yêu cầu"}, 500)
        except Exception as e:
            return self._json({"error": self._err(e)}, 500)
        out = self._payload(res)
        out.update(answer_id=feedback.new_answer_id(), subject=subj, saved=body.get("save") is True)
        if check and res.get("hits"):
            cid = secrets.token_urlsafe(18)
            PENDING.clear()                          # chỉ giữ câu hỏi mới nhất
            PENDING[cid] = {"answer_id":out["answer_id"], "subject":subj, "res": res, "question": q, "strict": bool(body.get("strict")),
                            "save": body.get("save") is True}
            out["check_id"] = cid
        elif body.get("save") is True:
            self._save(q, out)
        self._json(out)

    def _check(self, body: dict):
        item = PENDING.pop(str(body.get("id") or ""), None)
        if not item:
            return self._json({"error": "Câu trả lời này đã cũ, không kiểm tra nữa."}, 404)
        try:
            with LLM_LOCK:
                res = rag.verify_answer(item["res"], item["question"], strict=item["strict"])
        except Exception as e:
            return self._json({"error": self._err(e)}, 500)
        res["seconds"] = round((res.get("seconds") or 0) + (res.get("verify_seconds") or 0), 1)
        out = self._payload(res)
        out.update(answer_id=item["answer_id"], subject=item["subject"], saved=item["save"])
        if item["save"]:
            self._save(item["question"], out)
        self._json(out)

    # ---- v2.15: Nhiệm vụ học tập ----
    def _assign_get(self, path: str, qs: dict):
        one = lambda k: (qs.get(k) or [None])[0]                                   # noqa: E731
        if path == "/api/assignments":
            subj = one("subject")
            subj = None if subj in (None, "", "__all__") else ("" if subj == "(chung)" else subj)
            rows = assignments.list_tasks(DATA, subj, one("status"), one("completion"), one("due"))
            for r in rows:
                a = audio_for(r["lecture_id"]) if r.get("lecture_id") else None
                if a and r.get("ts_start") is not None:
                    r["audio"] = "/media/lectures/" + urllib.parse.quote(
                        str(a.relative_to(DATA / "lectures")).replace("\\", "/"))
                r.pop("context_ru", None) if not one("context") else None
            import lecture_dates
            conf = [d for d in lecture_dates.table(DATA) if d["status"] != "ok"]
            reviewed = []
            if assignments.db_path(DATA).exists():
                con = assignments.connect(DATA)
                try:
                    reviewed = [r[0] for r in con.execute("SELECT lecture_id FROM reviewed_lectures")]
                finally:
                    con.close()
            return self._json({"tasks": rows, "reviewed": reviewed, "date_issues": conf})
        if path == "/api/assignments/history":
            tid = one("id") or ""
            if not re.fullmatch(r"[0-9a-f]{12}", tid):
                return self._json({"error": "Mã không hợp lệ."}, 400)
            return self._json(assignments.history(DATA, tid))
        if path in ("/api/assignments/export.md", "/api/assignments/export.ics"):
            rows = assignments.list_tasks(DATA)
            stamp = time.strftime("%Y%m%d-%H%M")
            if path.endswith(".md"):
                body, ctype, ext = assignments.export_md(rows).encode("utf-8"), "text/markdown; charset=utf-8", "md"
            else:
                body = assignments.export_ics(rows, one("pending") == "1").encode("utf-8")
                ctype, ext = "text/calendar; charset=utf-8", "ics"
            return self._send(200, body, ctype, {"Content-Disposition": f'attachment; filename="nhiem_vu-{stamp}.{ext}"'})
        return self._send(404, b"not found", "text/plain")

    def _assign_post(self, action: str, body: dict):
        try:
            if action == "scan":
                ok = run_job("Quét nhiệm vụ học tập", lambda: assignments.scan(DATA))
                return self._json({"started": ok, "busy": not ok})
            if JOB["running"]:
                return self._json({"error": f"Đang bận: {JOB['name']}."}, 409)
            if action == "update":
                tid = str(body.get("id") or "")
                if not re.fullmatch(r"[0-9a-f]{12}", tid):
                    return self._json({"error": "Mã không hợp lệ."}, 400)
                fields = body.get("fields") if isinstance(body.get("fields"), dict) else None
                row = assignments.update(DATA, tid, str(body.get("action") or ""), fields)
                return self._json({"ok": True, "task": row})
            if action == "add":
                lid = str(body.get("lecture_id") or "")[:200]
                ts = body.get("ts_start")
                ts = float(ts) if isinstance(ts, (int, float)) and 0 <= ts < 86400 else None
                if body.get("deadline_date") is not None and not isinstance(body.get("deadline_date"), str):
                    return self._json({"error": "Hạn không hợp lệ."}, 400)
                tid = assignments.add_manual(DATA, str(body.get("subject") or "")[:100], lid,
                                             str(body.get("title") or ""), str(body.get("description_vi") or ""),
                                             str(body.get("quote_ru") or ""), ts, body.get("deadline_date") or None)
                return self._json({"ok": True, "id": tid})
            if action == "reviewed":
                lid = str(body.get("lecture_id") or "")[:200]
                if not lid:
                    return self._json({"error": "Thiếu bài giảng."}, 400)
                assignments.mark_reviewed(DATA, lid, bool(body.get("reviewed", True)))
                return self._json({"ok": True})
        except (ValueError, KeyError) as e:
            return self._json({"error": str(e.args[0]) if e.args else "Dữ liệu không hợp lệ."}, 400)
        except Exception as e:
            return self._json({"error": self._err(e)}, 500)
        return self._send(404, b"not found", "text/plain")

    @staticmethod
    def _err(e: Exception) -> str:
        return f"{type(e).__name__}: Không xử lý được yêu cầu cục bộ."

    @staticmethod
    def _payload(res: dict) -> dict:
        hits = res.get("hits", [])
        return {
            "answer": res.get("answer", ""), "used": res.get("used", []), "bad": sorted(set(res.get("bad", []))),
            "claims": [{"text": c["text"], "verdict": c["verdict"], "note": c.get("note", ""),
                        "quote": c.get("quote", ""), "status": c.get("status"),
                        "status_reason": c.get("status_reason", "")} for c in res.get("claims", [])],
            "status_counts": res.get("status_counts"),
            "sources": [source_payload(c, i) for i, c in enumerate(hits, 1)],
            "second": res.get("second"), "seconds": res.get("seconds"), "queries": res.get("queries"),
            "timings": res.get("timings", {}),
        }

    @staticmethod
    def _save(q: str, out: dict) -> None:
        with open(INDEX / "lecture_history.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"id":out["answer_id"], "subject":out["subject"], "time": time.strftime("%Y-%m-%d %H:%M:%S"), "question": q,
                                "answer": out["answer"],
                                "sources": [s["label"] for s in out["sources"] if s["n"] in out["used"]],
                                "checks": out["claims"], "timings": out.get("timings", {})},
                               ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- #
# Trang web (một file, không tải gì từ Internet)
# --------------------------------------------------------------------------- #

PAGE = r"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Trợ lý bài giảng · 2.16.0-dev</title>
<style>
:root{--bg:#f7f6f3;--card:#fff;--text:#1f1e1c;--muted:#6b6963;--line:#e4e1da;--accent:#2f5fb3;--accent-bg:#e8eefa;
--ok:#2e6b1f;--ok-bg:#eaf3de;--warn:#8a5a00;--warn-bg:#fdf1d8;--bad:#9b2c2c;--bad-bg:#fbe9e9;--radius:10px}
@media (prefers-color-scheme:dark){:root{--bg:#1b1b1a;--card:#252523;--text:#ecebe7;--muted:#a8a69f;--line:#3a3936;
--accent:#8fb0ee;--accent-bg:#26324a;--ok:#a8d58a;--ok-bg:#24341c;--warn:#f0c674;--warn-bg:#3d3018;--bad:#f2a3a3;--bad-bg:#432222}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.wrap{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:20px;max-width:1240px;margin:0 auto;padding:20px}
@media (max-width:900px){.wrap{grid-template-columns:minmax(0,1fr)}}
h1{font-size:20px;font-weight:600;margin:0 0 4px}h2{font-size:15px;font-weight:600;margin:0 0 10px}
.sub{color:var(--muted);font-size:13px;margin:0 0 16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin-bottom:16px}
textarea{width:100%;min-height:72px;resize:vertical;font:inherit;color:inherit;background:var(--bg);border:1px solid var(--line);border-radius:var(--radius);padding:10px 12px}
textarea:focus,input:focus,select:focus{outline:2px solid var(--accent);outline-offset:0}
input,select{font:inherit;color:inherit;background:var(--bg);border:1px solid var(--line);border-radius:var(--radius);padding:6px 8px}
button{font:inherit;color:inherit;background:transparent;border:1px solid var(--line);border-radius:var(--radius);padding:7px 14px;cursor:pointer}
button:hover{background:var(--bg)}button.primary{background:var(--text);color:var(--card);border-color:var(--text)}
button.primary:hover{opacity:.9}button:disabled{opacity:.5;cursor:default}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.opts{font-size:13px;color:var(--muted);margin-top:10px}
.opts label{display:inline-flex;gap:5px;align-items:center;margin-right:14px}
.answer{font-size:16px;line-height:1.75;white-space:pre-wrap}
.cite{display:inline-block;min-width:22px;padding:0 5px;margin:0 1px;border-radius:6px;background:var(--accent-bg);color:var(--accent);font-size:12px;font-weight:600;text-align:center;cursor:pointer;text-decoration:none;vertical-align:1px}
.s-unsupported,.s-no_citation,.s-off_topic{background:var(--bad-bg);border-bottom:2px solid var(--bad)}
.s-partial{background:var(--warn-bg);border-bottom:2px dotted var(--warn)}
.check{font-size:13px;margin-top:12px;border-top:1px solid var(--line);padding-top:10px}
.check .item{margin:4px 0}.tag{display:inline-block;font-size:12px;padding:1px 8px;border-radius:999px;margin-right:6px}
.t-ok{background:var(--ok-bg);color:var(--ok)}.t-warn{background:var(--warn-bg);color:var(--warn)}.t-bad{background:var(--bad-bg);color:var(--bad)}
.src{border:1px solid var(--line);border-radius:var(--radius);padding:10px 12px;margin:8px 0;font-size:14px}
.src.hl{outline:2px solid var(--accent)}.src.unused{opacity:.65}
.src .h{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:4px}
.src .lbl{font-weight:600}.src .txt{color:var(--muted);font-size:13px;max-height:4.8em;overflow:hidden;cursor:pointer}
.src .txt.open{max-height:none}.kind{font-size:11px;padding:1px 7px;border-radius:999px;background:var(--bg);border:1px solid var(--line);color:var(--muted)}
.player{position:sticky;top:0;z-index:5;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px;margin-bottom:16px;display:none}
.player audio{width:100%}.player .now{font-size:13px;color:var(--muted);margin-bottom:4px}
.err{color:var(--bad);font-size:14px;margin-top:8px}.muted{color:var(--muted);font-size:13px}
.spin{display:inline-block;width:14px;height:14px;border:2px solid var(--line);border-top-color:var(--accent);border-radius:50%;animation:s 1s linear infinite;vertical-align:-2px}
@keyframes s{to{transform:rotate(360deg)}}
.doclist{font-size:13px;max-height:260px;overflow:auto}.doclist div{display:flex;justify-content:space-between;gap:8px;padding:3px 0;border-bottom:1px dashed var(--line)}
.log{font:12px/1.5 ui-monospace,Consolas,monospace;background:var(--bg);border-radius:8px;padding:8px;max-height:200px;overflow:auto;white-space:pre-wrap;margin-top:8px}
.hist div{font-size:13px;padding:5px 0;border-bottom:1px dashed var(--line);cursor:pointer}.hist div:hover{color:var(--accent)}
.second{margin-top:12px;border-top:1px solid var(--line);padding-top:10px;font-size:14px;white-space:pre-wrap}
.thumbs{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}.thumbs a{display:block;text-align:center;font-size:11px;color:var(--muted);text-decoration:none}
.thumbs img{height:110px;max-width:180px;object-fit:cover;border-radius:8px;border:1px solid var(--line);display:block}
.quote{color:var(--muted);font-size:12.5px;margin:2px 0 6px 0;padding-left:10px;border-left:2px solid var(--line)}
details.all summary{cursor:pointer;color:var(--accent);font-size:13px;margin-top:8px}
.s-unverified{background:var(--warn-bg);border-bottom:2px dotted var(--warn)}

.tabs{display:flex;gap:6px;margin:4px 0 14px}.tabs button.on{background:var(--accent-bg);border-color:var(--accent);color:var(--accent)}
.task{border-top:1px solid var(--line);padding:10px 0}.task:first-child{border-top:0}.task h3{font-size:15px;margin:0 0 4px}
.task .meta{font-size:13px;color:var(--muted)}.task .ru{font-size:14px;margin-top:6px;padding:6px 10px;background:var(--bg);border-radius:8px}
.task .acts{margin-top:6px}.task .acts button{font-size:13px;padding:3px 10px;margin:2px 4px 2px 0}
.task.done h3{text-decoration:line-through;color:var(--muted)}.task.rejected{opacity:.55}
.task .edit input,.task .edit select,.task .edit textarea{margin:3px 0;font-size:14px}
:root{--bg:#f4f7fa;--card:white;--text:#182e3b;--muted:#566b79;--line:#dbe4ea;--accent:#096e64;--accent-bg:#e6f5f1;--cta:#08695f;--hero:#e0f4ee;--edge:#bfdfd6}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#101a20;--card:#18272f;--text:#e9f4f6;--muted:#b1c4cf;--line:#32444e;--accent:#81dfcf;--accent-bg:#1d403e;--cta:#106f65;--hero:#153937;--edge:#31625a}}
body{font:15px/1.55 "Segoe UI",system-ui,sans-serif}
.ico{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round;flex:none}
.mast{background:var(--card);border-bottom:1px solid var(--line)}
.bar,.wrap{max-width:1280px;margin:auto;padding:0 36px}
.bar,.bar h1,.tabs button,.local,.actions button,aside h2,.sendrow,.tools,.tools button,summary,button.primary,.scope,.scope label,.actions label{display:flex;align-items:center;gap:10px}
.bar{min-height:76px;gap:52px}
.bar h1{margin:0;letter-spacing:-.55px;font-size:21px;font-weight:700}
.mark{display:grid;place-items:center;border-radius:12px;background:var(--cta);color:white;width:39px;height:39px}
.mark .ico{width:24px;height:24px}
.local{margin-left:auto;color:var(--muted);font-size:14px}
.tabs{align-self:stretch;margin:0;gap:22px}
.tabs button,.tabs button.on{border:none;border-radius:0;background:none;font-weight:600;padding:0 6px;color:var(--muted);border-bottom:3px solid transparent}
.tabs button.on,.tabs button:hover{color:var(--accent);border-color:var(--accent)}
.wrap{padding-top:36px;grid-template-columns:minmax(0,1fr) 332px;gap:32px;padding-bottom:42px}
main,aside,section,.scope label,.opts label{min-width:0}
.card{padding:22px;border-radius:16px;box-shadow:0 3px 10px #21364904;margin-bottom:20px}
#welcome:not([hidden]){display:flex;align-items:center;justify-content:space-between;gap:16px}
#welcome{background:var(--hero);border:1px solid var(--edge);padding:24px 30px;border-radius:18px;margin-bottom:32px}
#welcome h2{font-size:23px;letter-spacing:-.5px;margin:0;font-weight:700}
#welcome p{max-width:420px;margin:6px 0 17px}
.books{width:31%;max-width:232px;flex:none}
.heading{font-size:27px;font-weight:700;letter-spacing:-.7px;margin:0 0 6px}
.intro{margin:0 0 18px;color:var(--muted)}
button{font-weight:500;transition:background .15s}
button.primary{background:var(--cta);border-color:var(--cta);color:white;padding:10px 17px;font-weight:600}
button:focus-visible,summary:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
.compose{padding:0;overflow:visible}
.scope,.sendrow,.tools{flex-wrap:wrap}
.scope{padding:18px 22px 0;gap:14px 24px}
.scope label{font-size:14px;color:var(--muted)}
select,input{max-width:100%;min-width:0}
.scope select{font-weight:500;color:var(--text);padding:6px 10px}
#q{display:block;background:transparent;border:0;font-size:18px;padding:15px 0;width:calc(100% - 44px);margin:8px 22px;min-height:112px;border-radius:0;resize:vertical}
#q::placeholder{color:var(--muted);opacity:.85}
#q:focus{outline:none}
.compose:focus-within{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-bg)}
.sendrow{padding:2px 22px 18px}
#ask{margin-left:auto}
#refine{border-top:1px solid var(--line);padding:0 22px}
summary{cursor:pointer;font-size:14px;color:var(--accent);font-weight:600;list-style:none;padding:14px 0}
summary::-webkit-details-marker{display:none}
summary:after{content:"";margin-left:auto;width:7px;height:7px;border:solid currentColor;border-width:0 1.7px 1.7px 0;transform:rotate(45deg)}
details[open]>summary:after{transform:rotate(225deg)}
.fields,.checks{display:grid;gap:12px;grid-template-columns:repeat(2,minmax(0,1fr));margin:0 0 16px}
.fields label{display:grid;margin:0}.fields select,.fields input{width:100%}
input[type=checkbox]{accent-color:var(--accent);width:16px;height:16px;margin:0;flex:none}
.opts label{gap:8px;font-size:14px}
.remember{margin:0 22px 16px}.err:empty{display:none}#err:not(:empty){padding:0 22px 16px}
.tools{margin-bottom:22px}.tools button{background:var(--card);color:var(--text);border:1px solid var(--line);font-size:14px;flex-wrap:wrap}
.tools small{color:var(--muted);font-size:12px}
aside h2{font-size:17px;font-weight:650;margin-bottom:12px}
aside .ico,.tools .ico{color:var(--accent)}
aside .muted,.hist div,.doclist{font-size:14px;overflow-wrap:anywhere}
.actions{display:grid;gap:6px;margin-top:16px}
.actions button{padding:10px 12px;text-align:left;width:100%;font-size:14px}
.actions button:hover,.tools button:hover{background:var(--accent-bg)}
.actions label{font-size:14px;margin:10px 0 16px}
.guide{border-top:1px solid var(--line)}.guide summary{padding-bottom:0}.guide[open] summary{padding-bottom:10px}
.guide code{overflow-wrap:anywhere}
@media(max-width:950px){.wrap{grid-template-columns:minmax(0,1fr);gap:10px}.bar,.wrap{padding-left:20px;padding-right:20px}.bar{gap:20px}.tabs{gap:10px}.local{font-size:12px}}
@media(max-width:720px){.bar{flex-wrap:wrap;gap:8px;padding-top:14px}.bar h1{font-size:18px}.mark{width:32px;height:32px}.tabs{order:3;width:100%;gap:12px}.tabs button{padding:10px 2px;font-size:14px;gap:6px}.wrap{padding:20px 14px}.bar{padding-inline:14px}.books{display:none}#welcome{padding:20px;margin-bottom:20px}.heading{font-size:23px}.scope{padding:16px 16px 0;gap:8px}.scope label{justify-content:space-between;width:100%}.scope select{max-width:70%}.fields,.checks{grid-template-columns:1fr}.sendrow{padding:0 16px 16px}.sendrow>span:first-child{display:none}.card:not(.compose){padding:16px}.local .ico{display:none}.tools button{justify-content:center;width:100%}#q{font-size:16px;min-height:86px}.opts label{max-width:100%}}
body:has(#paneAsk:not([hidden]) #welcome:not([hidden])) #btnIndex{display:none}
#paneTasks .opts label{margin-bottom:8px}
#paneTasks button{max-width:100%}
#paneTasks input{max-width:100%}
#paneTasks a{max-width:100%}

body.reading:not(:has(#paneTasks:not([hidden]))) .wrap{grid-template-columns:minmax(0,1fr) minmax(360px,37%);gap:24px}
body.reading #welcome,body:has(#paneTasks:not([hidden])) #reader,body:has(#paneTasks:not([hidden])) #newQuestion,body:not(.reading) #newQuestion{display:none}
#reader{position:sticky;top:16px;z-index:2;max-height:calc(100dvh - 140px);overflow:auto;scroll-margin:16px}
body.reading:has(#questionBox[hidden]):not(:has(#paneTasks:not([hidden]))) aside:has(#reader:not([hidden]))>.card:not(#reader){display:none}
#reader h2,.references h2{font-size:17px;margin:0}
#sourceTabs{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0 22px;padding-bottom:17px;border-bottom:1px solid var(--line)}
#sourceTabs button,.num{display:inline-grid;place-items:center;font-size:14px;font-weight:650;min-width:32px;height:32px;border-radius:9px;background:var(--bg);color:var(--muted);border:1px solid var(--line)}
.answer .cite,.second .cite{border:none;font-size:13px;line-height:1.7;min-width:23px;padding:0 5px}
#sourceTabs [aria-pressed=true],.cite[aria-pressed=true],.sourceRow[aria-pressed=true] .num{background:var(--cta);color:white;border-color:var(--cta)}
#reader h3{font-size:19px;line-height:1.4;margin:6px 0;overflow-wrap:anywhere}
.sourceMeta,.eyebrow,.sourceTime{font-size:13px;color:var(--accent);font-weight:600}
#reader blockquote{margin:18px 0;border-left:3px solid var(--accent);padding:12px 16px;border-radius:0 10px 10px 0;background:var(--accent-bg);line-height:1.65;font-size:16px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:34vh;overflow:auto}
#reader .thumbs:empty{display:none}
.hear{justify-content:center;flex:1}
#toAnswer,.openFile{border:0;color:var(--accent);font-size:14px;padding:8px 0;background:transparent}
#toAnswer{margin-top:10px}
#result .question{font-size:26px;line-height:1.32;letter-spacing:-.6px;margin:0 0 24px;overflow-wrap:anywhere}
#newQuestion{display:block;margin:0 0 16px auto;color:var(--accent);background:var(--card);font-size:14px}
.response{padding:26px}
.eyebrow{display:flex;gap:12px;align-items:center;justify-content:space-between;margin-bottom:14px}
.eyebrow small{font-size:13px;font-weight:400;color:var(--muted)}
.answer{font-size:17px;line-height:1.78;overflow-wrap:anywhere}
.response .check{font-size:14px;margin-top:20px;padding-top:16px}
.response .check summary{padding:6px 0}
.sourceRow{width:100%;display:flex;gap:12px;align-items:center;text-align:left;border:none;border-radius:10px;padding:10px;font-weight:500}
.sourceRow[aria-pressed=true]{background:var(--accent-bg)}
.sourceName{flex:1;overflow-wrap:anywhere}
.references h2{margin:0 0 12px}
#player:not([hidden]){display:flex;align-items:center;gap:14px;position:fixed;top:auto;bottom:14px;left:50%;transform:translateX(-50%);width:min(1208px,96%);z-index:12;box-shadow:0 5px 30px #122f3826;margin:0;padding:12px 18px;background:var(--card);border-radius:16px}
#player .now{font-size:14px;color:var(--text);font-weight:600;max-width:230px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;margin:0}
#player audio{min-width:240px;flex:1;height:42px}
#player button,#rate{font-size:14px;white-space:nowrap;padding:7px 10px}
.transport{display:flex;align-items:center;gap:6px}
#soundError{font-size:12px;color:var(--bad)}
body.listening{padding-bottom:130px}
@media(max-width:950px){
body.reading:not(:has(#paneTasks:not([hidden]))) .wrap{grid-template-columns:minmax(0,1fr)}
#reader{position:static;max-height:none}
#player:not([hidden]){flex-wrap:wrap;gap:6px;padding:12px;bottom:6px}
#player audio{flex-basis:100%;order:2}
.transport{order:3;width:100%;justify-content:center}
#player .now{max-width:74vw}#closeAudio{margin-left:auto}
body.listening{padding-bottom:190px}
#reader,#result,.cite{scroll-margin-bottom:190px}
#result .question{font-size:22px}
}

#paneAsk:has(#questionBox[hidden]) #newQuestion{float:right;margin:0 0 12px 14px}
#paneAsk:has(#questionBox:not([hidden])) #newQuestion{font-size:0}
#paneAsk:has(#questionBox:not([hidden])) #newQuestion:after{content:"Đóng ô hỏi";font-size:14px}
#result .response{clear:both}
#result .question{padding-top:3px}
#result .answer .cite:hover{outline:2px solid var(--accent)}
.sourceRow:focus-visible,.cite:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
#reader .hear{font-weight:600}
#reader .sourceMeta:first-letter{text-transform:uppercase}
#result .answer .cite{vertical-align:2px}
#reader:focus{outline:2px solid var(--accent)}
@media(max-width:720px){#paneAsk:has(#questionBox[hidden]) #newQuestion{float:none;margin:0 0 12px auto}}

[hidden]{display:none!important}
body.inlog aside,body.inlog #newQuestion{display:none}
body.inlog .wrap{grid-template-columns:minmax(0,1fr)!important}
.logbar{display:flex;flex-wrap:wrap;align-items:center;gap:12px 18px}.logbar label{display:flex;align-items:center;gap:8px;font-size:14px;color:var(--muted)}
#logPick{max-width:min(460px,100%);color:var(--text)}#logFind{flex:1 1 180px;max-width:280px}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:9px;overflow:hidden}.seg button{border:0;border-radius:0;font-size:14px;padding:7px 13px}
.seg button[aria-pressed=true]{background:var(--cta);color:white}
#logTr{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin-top:14px;padding-top:14px;border-top:1px solid var(--line);font-size:14px}
.lhead,.lrow{display:grid;grid-template-columns:86px minmax(0,1fr) minmax(0,1fr);gap:8px 24px}
.lhead{position:sticky;top:0;z-index:1;background:var(--card);font-size:13px;font-weight:650;color:var(--accent);padding:10px 12px;border-bottom:1px solid var(--line)}
.lrow{padding:14px 12px;border-bottom:1px solid var(--line);border-left:3px solid transparent;scroll-margin:60px 0 190px}
.lrow.now{background:var(--accent-bg);border-left-color:var(--accent)}
.lrow p{margin:0;font-size:16px;line-height:1.7;overflow-wrap:anywhere}.lrow p.none{color:var(--muted);font-size:14px}
.lrow .again{border:0;background:none;color:var(--accent);font-size:13px;padding:4px 0}
.ltime{align-self:start;justify-self:start;font-size:13px;font-weight:600;color:var(--accent);padding:4px 8px;font-variant-numeric:tabular-nums}span.ltime{padding-left:0}
.lgap{padding:8px 12px;font-size:13px;color:var(--muted);border-bottom:1px solid var(--line);text-align:center}
.lnum{display:block;font-size:13px;color:var(--warn)}
.sumnote{background:var(--warn-bg);border-radius:10px;padding:10px 14px;font-size:14px;margin:0 0 18px}
#logSum h3{font-size:18px;margin:26px 0 8px}#logSum h3:first-of-type{margin-top:0}#logSum p,#logSum li{font-size:16px;line-height:1.7;overflow-wrap:anywhere}#logSum ul,#logSum ol{margin:0;padding-left:22px}
#logSum section{border-top:1px solid var(--line);padding:14px 0}#logSum h4{font-size:16px;margin:0 0 6px;display:flex;flex-wrap:wrap;gap:8px 12px;align-items:baseline}
#logSum details{border-top:1px solid var(--line)}#logSum dt{font-weight:650;margin-top:10px}#logSum dd{margin:2px 0 0;line-height:1.6}
.kws{display:flex;flex-wrap:wrap;gap:8px;padding-bottom:12px}.kws button{font-size:13px;padding:5px 10px}
body.logsum .onlytext{display:none!important}
math{font-family:"Cambria Math","Latin Modern Math","STIX Two Math",math;font-size:1.1em}math[display=block]{margin:.5em 0}
.mwide{display:block;overflow-x:auto;overflow-y:hidden;max-width:100%;padding:4px 0}
.fc{display:grid;align-content:center;gap:10px;width:100%;min-height:260px;padding:30px;margin:14px 0;text-align:left;background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:0 8px 24px #21364914;cursor:pointer}
.fc b{font-size:clamp(22px,3.6vw,32px);line-height:1.3;letter-spacing:-.4px;overflow-wrap:anywhere}.fc span{font-size:15px;color:var(--muted);overflow-wrap:anywhere;font-weight:400}
.meter{height:6px;border-radius:3px;background:var(--line);overflow:hidden;margin:16px 0 6px}.meter i{display:block;height:100%;background:var(--accent)}
.fcinfo{display:flex;justify-content:space-between;gap:10px;font-size:14px;color:var(--muted)}
.fc.long b{font-size:19px;line-height:1.6;letter-spacing:0;font-weight:500}.fc q{font-size:14px;color:var(--muted);border-left:3px solid var(--accent);padding-left:12px;quotes:none}
.quiz h3{font-size:clamp(20px,3vw,27px);line-height:1.35;margin:6px 0 18px;overflow-wrap:anywhere}.opt{display:flex;gap:12px;width:100%;text-align:left;padding:14px 16px;margin:0 0 10px;font-size:16px;line-height:1.5;border-radius:12px;overflow-wrap:anywhere}
.opt span{flex:1;min-width:0}.opt i{font-style:normal;color:var(--muted);flex:none}.opt:disabled{opacity:1;cursor:default;color:var(--text)}.opt.good{background:var(--ok-bg);border-color:var(--ok);color:var(--ok)}.opt.bad{background:var(--bad-bg);border-color:var(--bad);color:var(--bad)}
.miss{padding:10px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
.fcnav{display:flex;flex-wrap:wrap;gap:8px}#fcKnow{margin-left:auto}
.fcmore{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px;font-size:14px;align-items:center}
.vlist{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr) auto;gap:0 18px}.vlist>*{padding:9px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere;font-size:15px}.vlist button{font-size:13px}
.map{display:grid;grid-template-columns:minmax(0,1fr) 210px minmax(0,1fr);position:relative;gap:18px 0}
.map svg.links{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;overflow:visible}.map svg.links path{fill:none;stroke-width:2.5}
.hub{grid-column:2;grid-row:1/span 99;align-self:start;justify-self:center;position:sticky;top:120px;width:160px;height:160px;border-radius:50%;background:var(--cta);color:white;display:grid;place-content:center;text-align:center;padding:14px;outline:7px solid var(--accent-bg);z-index:1;overflow-wrap:anywhere;font-size:13px}
.hub b{font-size:17px;line-height:1.25;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.node{border:1px solid var(--line);border-top:4px solid var(--hue);border-radius:14px;padding:16px;background:var(--card);min-width:0;align-self:start}
.node:nth-of-type(odd){grid-column:1}.node:nth-of-type(even){grid-column:3}
.node h3{font-size:17px;margin:0 0 4px;line-height:1.35;overflow-wrap:anywhere}.node p,.node li{font-size:15px;line-height:1.6;overflow-wrap:anywhere}.node p{margin:8px 0}.node ul{margin:0;padding-left:18px}
.node summary{padding:8px 0}.chips{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}.chips span{font-size:13px;padding:4px 10px;border-radius:14px;background:var(--bg);border:1px solid var(--line)}
.node .row button{font-size:13px;padding:6px 11px}
@media(max-width:820px){.map{grid-template-columns:minmax(0,1fr)}.map svg.links{display:none}.hub{grid-column:1;grid-row:auto;position:static;width:auto;height:auto;border-radius:16px;justify-self:stretch}.map .node{grid-column:1!important}.fc{min-height:210px;padding:20px}#fcKnow{margin-left:0}.vlist{grid-template-columns:minmax(0,1fr) auto}.vlist>:nth-child(3n+1){border:0;padding-bottom:0;grid-column:1/-1}}
@media(max-width:720px){.tabs{overflow-x:auto}.tabs button{white-space:nowrap;flex:none}.tabs .ico{display:none}}
#logRows[data-mode=ru] .vi,#logRows[data-mode=vi] .ru{display:none}
#logRows:not([data-mode=both]) .lhead,#logRows:not([data-mode=both]) .lrow{grid-template-columns:86px minmax(0,1fr)}
@media(max-width:720px){.lhead{display:none}#logRows .lrow{grid-template-columns:minmax(0,1fr)!important;padding:12px 4px 14px 10px}.lrow .vi{color:var(--text);border-top:1px dashed var(--line);padding-top:8px}#logRows[data-mode=vi] .lrow .vi{border:0;padding:0}.logbar label{width:100%}#logPick{flex:1}#logFind{max-width:none}}
</style></head><body>
<header class="mast"><div class="bar">
  <h1><span class="mark"><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M12 6Q7 3 2 5v15q5-2 10 1 5-3 10-1V5q-5-2-10 1v15"/></svg></span>Trợ lý bài giảng</h1>
  <nav class="tabs" aria-label="Khu vực học tập">
    <button id="tabAsk" class="on" aria-pressed="true" aria-controls="paneAsk"><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M6 18H5a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3h14a3 3 0 0 1 3 3v9a3 3 0 0 1-3 3h-8l-5 4z M7 8h10M7 12h6"/></svg>Hỏi đáp</button>
    <button id="tabTasks" aria-pressed="false" aria-controls="paneTasks"><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M8 4H4v17h16V4h-4M8 2h8v5H8zM8 14l3 3 5-6"/></svg>Nhiệm vụ học tập</button>
    <button id="tabLog" aria-pressed="false" aria-controls="paneLog"><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M4 3h16v18H4zM12 3v18M7 8h2M7 12h2M15 8h2M15 12h2"/></svg>Đọc bài giảng</button>
    <button id="tabStudy" aria-pressed="false" aria-controls="paneStudy"><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M7 3h13v14H7zM17 17v4H4V7h3M11 8h5M11 12h5"/></svg>Ôn tập</button>
  </nav>
  <span class="local"><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M2 4h20v13H2zM9 21h6M12 17v4"/></svg>Trên máy này</span>
</div></header>
<div class="wrap">
<main>
  <div class="player" id="player" hidden role="region" aria-label="Nghe lại bài giảng">
    <div><div class="now" id="now"></div><div id="soundError" role="alert"></div></div>
    <audio id="audio" controls preload="none"></audio>
    <div class="transport">
      <button id="rewind" aria-label="Lùi 5 giây">−5 s</button>
      <button id="replay">Nghe lại</button>
      <button id="forward" aria-label="Tiến 5 giây">+5 s</button>
      <select id="rate" aria-label="Tốc độ phát"><option value="0.75">0.75×</option><option value="1" selected>1×</option><option value="1.25">1.25×</option><option value="1.5">1.5×</option><option value="2">2×</option></select>
    </div>
    <button id="closeAudio" aria-label="Dừng và đóng trình phát">✕</button>
  </div>
  <section id="paneStudy" hidden>
    <h2 class="heading">Ôn tập</h2>
    <p class="intro">Từ vựng và sơ đồ rút từ tóm tắt máy của bài giảng. Nghĩa có thể sai: sửa hoặc ẩn thẻ, và mở lời giảng gốc để đối chiếu.</p>
    <div class="card"><div class="logbar">
      <label>Môn <select id="stSubj"></select></label>
      <div class="seg" id="stView" role="group" aria-label="Kiểu ôn tập"><button data-v="map" aria-pressed="true">Sơ đồ tư duy</button><button data-v="cards" aria-pressed="false">Thẻ từ vựng</button><button data-v="deep" aria-pressed="false">Thẻ khái niệm</button><button data-v="quiz" aria-pressed="false">Quiz</button><button data-v="list" aria-pressed="false">Danh sách từ</button></div>
      <label>Bài <select id="stLesson"></select></label>
    </div><div class="err" id="stErr" role="alert"></div></div>
    <div id="stMap"></div>
    <div class="card" id="stGen" hidden><div class="logbar"><button class="primary" id="genGo">Tạo thẻ cho bài này</button><span id="genInfo" class="muted" role="status"></span></div></div>
    <div id="stQuiz" hidden></div>
    <div id="stCards" hidden>
      <div class="logbar">
        <div class="seg" id="fcDir" role="group" aria-label="Chiều hỏi"><button data-d="ru" aria-pressed="true">Nga → Việt</button><button data-d="vi" aria-pressed="false">Việt → Nga</button></div>
        <button id="fcMix">Trộn thẻ</button>
        <label><input type="checkbox" id="fcNew"> chỉ thẻ chưa thuộc</label>
        <button id="fcAll" hidden></button>
      </div>
      <div class="meter"><i id="fcBar"></i></div>
      <div class="fcinfo"><span id="fcPos"></span><span id="fcKnown"></span></div>
      <div id="fcBox"></div>
    </div>
    <div class="card" id="stList" hidden></div>
  </section>
  <section id="paneLog" hidden>
    <h2 class="heading">Đọc lại bài giảng</h2>
    <p class="intro">Toàn bộ lời giảng theo thời gian trên lớp. Bấm mốc giờ để nghe đúng đoạn đó.</p>
    <div class="card">
      <div class="logbar">
        <label>Bài <select id="logPick"></select></label>
        <div class="seg" id="logView" role="group" aria-label="Nội dung hiển thị"><button data-view="text" aria-pressed="true">Lời giảng</button><button data-view="sum" aria-pressed="false">Tóm tắt</button></div>
        <div class="seg onlytext" id="logMode" role="group" aria-label="Ngôn ngữ hiển thị"><button data-mode="both" aria-pressed="true">Song ngữ</button><button data-mode="ru" aria-pressed="false">Tiếng Nga</button><button data-mode="vi" aria-pressed="false">Tiếng Việt</button></div>
        <label id="logClockBox" class="onlytext" title="Theo giờ bắt đầu ghi lưu trong tệp ghi âm"><input type="checkbox" id="logClock"> giờ thật trên lớp</label>
        <label class="onlytext"><input type="checkbox" id="logFollow" checked> cuộn theo âm thanh</label>
        <input id="logFind" class="onlytext" type="search" placeholder="Tìm trong bài…" aria-label="Tìm trong bài">
      </div>
      <div id="logTr" class="onlytext"><button class="primary" id="logGo">Dịch sang tiếng Việt</button><button id="logStop" hidden>Dừng dịch</button><span id="logInfo" class="muted" role="status"></span></div>
      <div class="err" id="logErr" role="alert"></div>
    </div>
    <div class="card" id="logSum" hidden></div>
    <div class="card onlytext" id="logRows" data-mode="both"><span class="muted">Đang tải…</span></div>
  </section>
  <section id="paneTasks" hidden>
    <h2 class="heading">Nhiệm vụ học tập</h2>
    <div class="card">
      <div class="opts" style="margin-top:0">
        <label>Môn <select id="tSubj"><option value="__all__">tất cả các môn</option></select></label>
        <label>Trạng thái <select id="tStatus"><option value="">tất cả</option><option value="pending">chưa xác nhận</option><option value="confirmed">đã xác nhận</option><option value="edited">đã sửa</option><option value="rejected">đã từ chối</option></select></label>
        <label>Hạn <select id="tDue"><option value="">tất cả</option><option value="week">7 ngày tới</option><option value="overdue">quá hạn (chưa xong)</option><option value="none">chưa có hạn cụ thể</option></select></label>
        <label>Tiến độ <select id="tComp"><option value="">tất cả</option><option value="open">chưa xong</option><option value="done">đã xong</option></select></label>
      </div>
      <div class="row" style="margin-top:10px">
        <button id="tScan">Quét lại bài giảng</button>
        <a href="/api/assignments/export.md" download><button type="button">Xuất Markdown</button></a>
        <a href="/api/assignments/export.ics" download title="Chỉ nhiệm vụ đã xác nhận có hạn cụ thể. Tệp nằm trên máy bạn — không tự thêm vào lịch nào."><button type="button">Xuất lịch (.ics)</button></a>
        <button id="tAddOpen">Thêm nhiệm vụ bị sót</button>
      </div>
      <div id="tAdd" hidden style="margin-top:8px">
        <input id="tAddTitle" placeholder="Tiêu đề (bắt buộc)"> <input id="tAddLec" placeholder="Bài giảng (tên file)">
        <input id="tAddDue" type="date" title="Hạn (nếu biết)"> <textarea id="tAddDesc" placeholder="Mô tả / câu gốc"></textarea>
        <button id="tAddSave">Lưu</button>
      </div>
      <p class="muted" style="margin:8px 0 0">Phát hiện bằng luật từ bản phiên âm. Mọi mục là <b>gợi ý</b> cho tới khi bạn xác nhận; hạn chỉ được quy đổi từ ngày bài giảng. Không gửi email, không tạo lịch bên ngoài, không tự đánh dấu hoàn thành.</p>
      <div class="err" id="tErr"></div>
      <div id="tDates"></div>
    </div>
    <div class="card"><div id="tList" class="muted">Đang tải…</div></div>
  </section>
  <section id="paneAsk">
    <button id="newQuestion">＋ Hỏi tiếp</button>
    <div id="questionBox">
    <div id="welcome" hidden>
      <div><h2>Tạo chỉ mục đầu tiên</h2>
      <p>Thêm bài giảng hoặc tài liệu theo môn, rồi tạo chỉ mục để tìm câu trả lời kèm nguồn.</p>
      <button id="firstIndex" class="primary"><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M20 10a8 8 0 0 0-14-4L3 9m0-6v6h6M4 14a8 8 0 0 0 14 4l3-3m0 6v-6h-6"/></svg>Cập nhật chỉ mục</button></div>
      <svg class="books" viewBox="0 0 240 158" aria-hidden="true" fill="none">
<ellipse cx="120" cy="134" rx="100" ry="10" fill="#addad0"/>
<g stroke="#155b55" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
<g transform="rotate(10 165 70)"><rect x="121" y="17" width="74" height="100" rx="6" fill="#7cc7b6"/>
<rect x="115" y="13" width="74" height="100" rx="6" fill="#fffef8"/>
<path d="M129 33h21m-21 10h46m-46 9h36m-36 10h40" stroke="#68a898"/><path d="M159 12v20l7-5 7 5V12" fill="#fbb660"/></g>
<path d="M46 108h132v26H46a13 13 0 0 1 0-26Z" fill="#20796e"/>
<path d="M49 113h129q-5 8 0 16H49a8 8 0 1 1 0-16Z" fill="#fffef7"/>
<path d="M62 121h108" stroke="#9bc3b8"/>
<path d="M63 83h123a13 13 0 0 1 0 26H63Z" fill="#f5b463"/>
<path d="M63 88h122a8 8 0 0 1 0 16H63q5-8 0-16Z" fill="#fffef7"/>
<path d="M72 96h94" stroke="#d1b68c"/>
<path d="M90 91h14v24l-7-5-7 5Z" fill="#ec8258"/>
<circle cx="86" cy="60" r="34" fill="#e7fffb" fill-opacity=".9"/>
<circle cx="86" cy="60" r="28" stroke="#69b9ab"/>
<path d="m61 84-22 23a5 5 0 0 1-8-8l23-22Z" fill="#174b4a"/>
<path d="M70 49h33M70 59h25M70 69h16" stroke-width="3"/>
<path d="M31 32v16m-8-8h16m171 17v14m-7-7h14M53 12v8m-4-4h8" stroke="#359989"/>
</g></svg>

    </div>
    <h2 class="heading"><label for="q">Bạn muốn hỏi gì?</label></h2>
    <p class="intro">Hỏi bằng tiếng Việt hoặc tiếng Nga. Mở trích dẫn để xem nguồn và nghe lại bài giảng.</p>
    <div class="card compose">
      <div class="scope"><label>Môn <select id="subj"><option value="__all__">tất cả các môn</option></select></label><label>Trả lời <select id="lang"><option value="vi">tiếng Việt</option><option value="ru">tiếng Nga</option></select></label></div>
      <textarea id="q" placeholder="Ví dụ: Điều kiện biên tự nhiên là gì?"></textarea>
      <div class="sendrow"><span class="muted">Shift + Enter để xuống dòng</span><span id="busy" role="status" class="muted"></span>
        <button class="primary" id="ask">Gửi câu hỏi<svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M5 12h14m-6-6 6 6-6 6"/></svg></button></div>
      <details id="refine"><summary><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zM13 15h4v4h-4z"/></svg>Bộ lọc và tùy chọn <span id="filterCount"></span></summary>
        <div class="opts fields"><label>Chỉ tìm trong <select id="doc"><option value="">tất cả tài liệu</option></select></label><label>Loại nguồn <select id="kind"><option value="">tất cả</option><option value="lecture">lời giảng</option><option value="summary">tóm tắt máy</option><option value="pdf">PDF</option><option value="table">bảng tính</option><option value="board">ảnh bảng</option><option value="note">ghi chú</option></select></label><label>Từ ngày <input type="date" id="dfrom"></label><label>Đến ngày <input type="date" id="dto"></label></div>
        <div class="opts checks"><label><input type="checkbox" id="check" checked> kiểm tra chéo</label><label><input type="checkbox" id="strict"> bỏ câu không có nguồn</label><label><input type="checkbox" id="second"> ý kiến thứ hai</label></div>
      </details>
      <div class="opts remember"><label><input type="checkbox" id="save"> Lưu câu hỏi và trả lời trên máy</label></div>
      <div class="err" role="alert" id="err"></div>
    </div>
    <div class="tools"><button id="btnTask"><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M5 2h10l4 4v15H5zM14 2v6h5M8 12h8M8 16h5"/></svg>Phân tích đề</button></div>
  </div>
  <div id="result" tabindex="-1"></div>
  </section>
</main>
<aside>
  <div class="card" id="reader" hidden tabindex="-1">
    <h2><svg class="ico" aria-hidden="true" viewBox="0 0 24 24"><path d="M12 6Q7 3 2 5v15q5-2 10 1 5-3 10-1V5q-5-2-10 1v15"/></svg>Trích đoạn gốc</h2>
    <div id="sourceTabs" aria-label="Chọn nguồn"></div>
    <div id="evidence" aria-live="polite"></div>
    <button id="toAnswer">← Về câu trả lời</button>
  </div>
  <div class="card">
    <h2><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M2 6q0-2 2-2h6l2 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2zM3 10h18"/></svg>Kho tài liệu</h2>
    <div id="docinfo" class="muted">Đang tải…</div>
    <div class="doclist" id="docs"></div>
    <div class="actions">
      <button id="btnIndex"><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M20 10a8 8 0 0 0-14-4L3 9m0-6v6h6M4 14a8 8 0 0 0 14 4l3-3m0 6v-6h-6"/></svg>Cập nhật chỉ mục</button>
      <button id="btnProc"><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M3 10v4m5-9v14m4-17v20m4-16v12m5-8v4"/></svg>Xử lý bài giảng mới</button>
      <button id="btnExam" title="Câu hỏi + đáp án + phút thầy nói cho môn đang chọn -> data\\exam\\&lt;môn&gt;_on_thi.html (mở được trên điện thoại)"><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M2 9l10-5 10 5-10 5zM6 11v6q6 5 12 0v-6M22 9v8"/></svg>Tạo bộ ôn thi</button>
      <label title="Thả file ghi âm vào data\\lectures\\<môn>; chép xong ~2 phút app tự phiên âm, tóm tắt, cập nhật chỉ mục"><input type="checkbox" id="auto"> tự xử lý ghi âm mới</label>
    </div>
    <details class="guide"><summary>Đặt tài liệu ở đâu?</summary><div class="muted">Mỗi môn một thư mục con: <code>data\lectures\&lt;môn&gt;</code>, <code>data\papers\&lt;môn&gt;</code>, <code>data\notes\&lt;môn&gt;</code>. Ảnh bảng: <code>data\boards\&lt;môn&gt;\&lt;tên bài&gt;</code>. Sửa thuật ngữ: <code>data\glossary\&lt;môn&gt;.txt</code>.</div></details>
    <div class="log" id="log" style="display:none"></div>
  </div>
  <div class="card"><h2><svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="M3 11a9 9 0 1 1 2 7M3 5v6h6m3-4v6l4 2"/></svg>Câu hỏi gần đây</h2><div class="hist" id="hist"><span class="muted">Câu hỏi bạn chọn lưu sẽ xuất hiện ở đây.</span></div></div>
</aside>
</div>
<script>
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt=t=>{t=Math.max(0,Math.floor(t||0));const h=Math.floor(t/3600),m=Math.floor(t%3600/60),s=t%60;return[h,m,s].map(x=>String(x).padStart(2,"0")).join(":")};
const KIND={lecture:"bài giảng",summary:"tóm tắt máy",board:"ảnh bảng",pdf:"PDF",table:"bảng",note:"ghi chú"};
const VERD={supported:["t-ok","có nguồn xác nhận"],partial:["t-warn","đúng một phần"],unsupported:["t-bad","nguồn không nói điều này"],
 no_citation:["t-bad","không trích nguồn"],off_topic:["t-bad","đúng nguồn nhưng lạc đề"],not_found:["t-ok","báo không tìm thấy"],unchecked:["t-warn","chưa kiểm được"],
 unverified:["t-warn","không dẫn được câu gốc"],conclusion:["t-ok","câu kết luận"]};
const STAT={SUPPORTED:["t-ok","có nguồn gốc xác nhận"],PARTIALLY_SUPPORTED:["t-warn","đúng một phần"],INFERRED:["t-warn","suy luận / chỉ có tóm tắt máy"],
 CONTRADICTED:["t-bad","nguồn nói ngược lại"],NOT_FOUND:["t-bad","không có trong nguồn"]};
let lastTask=null;
function renderTask(t){
  if(!t||!t.sections)return;
  resetReader();$("questionBox").hidden=false;
  let s=`<div class="card"><h2>Phân tích: ${esc(t.doc)}</h2><div class="muted">${t.sections.length} bước · môn ${esc(t.subject||"tất cả")} · ${t.seconds} s · bản lưu: index\\tasks\\</div></div>`;
  t.sections.forEach((x,si)=>{
    let a=esc(x.answer||"");
    for(const c of (x.claims||[])){if(["unsupported","no_citation","off_topic","partial","unverified"].includes(c.verdict)){const tt=esc(c.text),i=a.indexOf(tt);
      if(i>=0)a=a.slice(0,i)+`<span class="s-${c.verdict}" title="${esc((VERD[c.verdict]||["",c.verdict])[1])}">`+tt+"</span>"+a.slice(i+tt.length)}}
    a=md(a.replace(/\[(\d+)\]/g,(m,n)=>`<a class="cite" data-n="s${si}-${n}">${n}</a>`));
    const used=new Set(x.used||[]);
    let src="";
    for(const y of x.sources.filter(y=>used.has(y.n))){
      let act="";if(y.audio&&y.start!=null)act+=`<button data-play="${esc(y.audio)}" data-start="${y.start}" data-label="${esc(y.label)}">Nghe từ ${fmt(y.start)}</button>`;
      src+=`<div class="src" id="srcs${si}-${y.n}"><div class="h"><a class="cite" data-n="s${si}-${y.n}">${y.n}</a><span class="lbl">${esc(y.label)}</span>${y.date?`<span class="muted">${esc(y.date)}</span>`:""}<span style="flex:1"></span>${act}</div>
        <div class="txt" title="Bấm để xem đủ">${esc(y.text)}</div>${(y.images&&y.images.length)?`<div class="thumbs">${y.images.map(im=>`<a href="${esc(im.url)}" target="_blank"><img loading="lazy" src="${esc(im.url)}" alt="ảnh bảng">${fmt(im.t)}</a>`).join("")}</div>`:""}</div>`}
    s+=`<div class="card"><h2>${esc(x.id)} ${esc(x.title)}</h2><details class="all"><summary>Nội dung bước này trong file</summary><div class="quote" style="white-space:pre-wrap">${esc(x.text)}</div></details>
      <div class="answer" style="margin-top:8px">${a}</div>${src}</div>`;
  });
  $("result").innerHTML=s;
}
async function loadTask(){try{const t=await (await fetch("/api/task")).json();if(t&&t.time&&t.time!==lastTask){lastTask=t.time;renderTask(t)}}catch(e){}}
const STEP={rewrite:"dịch câu hỏi",embed:"tìm",answer:"trả lời",verify:"kiểm tra chéo",second:"ý kiến 2"};
let lastJobRunning=false;

const sound=$("audio");
let activeUrl="",cue=0,originCite=null,answerQuestion="";
const stamp=t=>fmt(Number.isFinite(t)?t:0).replace(/^00:/,"");
function closeAudio(){
  sound.pause();sound.onloadedmetadata=null;sound.removeAttribute("src");sound.load();
  activeUrl="";$("player").hidden=true;document.body.classList.remove("listening");
}
function play(url,start,label){
  if(!url||!Number.isFinite(start))return;
  $("player").hidden=false;document.body.classList.add("listening");
  cue=Math.max(0,start);$("now").textContent=label+" · "+stamp(cue);
  $("soundError").textContent="";
  const go=()=>{
    sound.currentTime=Math.min(cue,Number.isFinite(sound.duration)?sound.duration:cue);
    sound.playbackRate=Number($("rate").value);
    sound.play().catch(e=>{if(e.name!=="AbortError"&&activeUrl===url)$("soundError").textContent="Không phát được âm thanh. Kiểm tra bản ghi."});
  };
  sound.onloadedmetadata=null;
  if(activeUrl===url&&sound.readyState>=1){go();return}
  sound.onloadedmetadata=go;activeUrl=url;sound.src=url;sound.load();
}
sound.onerror=()=>{if(activeUrl)$("soundError").textContent="Không mở được bản ghi."};
$("rate").onchange=()=>{sound.playbackRate=Number($("rate").value)};
$("closeAudio").onclick=closeAudio;
$("replay").onclick=()=>{sound.currentTime=cue;sound.play().catch(()=>{$("soundError").textContent="Không phát được bản ghi."})};
for(const [id,by] of [["rewind",-5],["forward",5]])$(id).onclick=()=>{
  if(Number.isFinite(sound.duration))sound.currentTime=Math.max(0,Math.min(sound.duration,sound.currentTime+by));
};
function resetReader(){
  $("reader").hidden=true;$("evidence").replaceChildren();$("sourceTabs").replaceChildren();
  document.body.classList.remove("reading");originCite=null;
}
function selectSource(n,trigger){
  const target=$("src"+n);
  if(!target||!$("evidence").contains(target))return;
  if(trigger&&!$("reader").contains(trigger))originCite=trigger;
  if(trigger&&$("reader").dataset.source!==String(n)&&!sound.paused)sound.pause();
  for(const el of $("evidence").children)el.hidden=el!==target;
  for(const b of document.querySelectorAll("#result [data-n],#sourceTabs [data-n]")){
    b.setAttribute("aria-pressed",String(b.dataset.n===String(n)));
  }
  $("reader").dataset.source=n;
  if(trigger&&!$("reader").contains(trigger)){
    if(matchMedia("(max-width:950px)").matches){
      $("reader").focus({preventScroll:true});$("reader").scrollIntoView({block:"start"});
    }else if($("reader").getBoundingClientRect().top>innerHeight-150){
      $("reader").scrollIntoView({block:"nearest"});
    }
  }
}
$("toAnswer").onclick=()=>{
  const el=originCite?.isConnected?originCite:$("result");
  el.focus({preventScroll:true});el.scrollIntoView({block:"center"});
};
$("newQuestion").onclick=()=>{
  $("questionBox").hidden=!$("questionBox").hidden;
  if(!$("questionBox").hidden){$("q").focus();$("q").select()}
  else $("result").scrollIntoView({block:"start"});
};
function citation(n){
  return '<button type="button" class="cite" data-n="'+n+'" aria-label="Xem nguồn '+n+'">'+n+'</button>';
}

function md(h){
  return h.replace(/\*\*([^*\n]+)\*\*/g,"<b>$1</b>")
          .replace(/^[-*] /gm,"• ");
}
function render(r,pending){
  let html=esc((r.answer||"").replace(/\s*⚠/g,""));
  for(const c of (r.claims||[])){
    if(["unsupported","no_citation","off_topic","partial","unverified"].includes(c.verdict)){
      const t=esc(c.text);const i=html.indexOf(t);
      if(i>=0)html=html.slice(0,i)+`<span class="s-${c.verdict}" title="${esc(VERD[c.verdict][1]+(c.note?": "+c.note:""))}">`+t+"</span>"+html.slice(i+t.length);
    }
  }
  html=html.replace(/\[(\d+)\]/g,(m,n)=>citation(n));
  html=md(html);
  let s=`<h2 class="question">${esc(answerQuestion)}</h2><div class="card response"><div class="eyebrow">Câu trả lời <small>${(r.used||[]).length} nguồn được trích</small></div><div class="answer">${html}</div>`;
  const usedSubj=[...new Set((r.sources||[]).filter(x=>(r.used||[]).includes(x.n)).map(x=>x.subject||"(chung)"))];
  if(usedSubj.length>1&&$("subj").value==="__all__")
    s+=`<div class="check" style="background:var(--warn-bg)">⚠ Câu trả lời lấy nguồn từ <b>${usedSubj.length} môn</b> (${usedSubj.map(esc).join(", ")}). Nếu câu hỏi thuộc một môn, chọn ô <b>Môn</b> rồi hỏi lại để không bị lẫn khái niệm.</div>`;
  if(r.claims&&r.claims.length){
    const hasSt=r.claims.some(c=>c.status);
    const ok=r.claims.filter(c=>hasSt?c.status==="SUPPORTED":c.verdict==="supported").length;
    s+=`<div class="check"><b>Kiểm tra chéo:</b> ${ok}/${r.claims.length} câu được nguồn ${hasSt?"gốc ":""}xác nhận`;
    if(r.status_counts)s+=`<div class="muted">${Object.entries(r.status_counts).filter(([k,v])=>v).map(([k,v])=>`${(STAT[k]||["",k])[1]}: ${v}`).join(" · ")}</div>`;
    for(const c of r.claims){if(c.status==="SUPPORTED"||(!c.status&&["supported","not_found","conclusion"].includes(c.verdict))||(c.status===null&&["not_found","conclusion","task"].includes(c.verdict)))continue;
      const v=c.status?STAT[c.status]:(VERD[c.verdict]||["t-warn",c.verdict]);const why=c.status_reason||c.note;
      s+=`<div class="item"><span class="tag ${v[0]}">${v[1]}</span>${esc(c.text.replace(/\s*\[\d+\]/g,"").slice(0,140))}${why?` <span class="muted">— ${esc(why)}</span>`:""}</div>`}
    const q=r.claims.filter(c=>c.quote);
    if(q.length){s+=`<details class="all"><summary>Xem câu gốc trong nguồn cho từng câu (${q.length})</summary>`;
      for(const c of q)s+=`<div class="item"><span class="tag ${(VERD[c.verdict]||["t-warn"])[0]}">${(VERD[c.verdict]||["",c.verdict])[1]}</span>${esc(c.text.replace(/\s*\[\d+\]/g,"").slice(0,160))}<div class="quote">«${esc(c.quote)}»</div></div>`;
      s+="</details>"}
    s+="</div>";
  }else if(pending){s+=`<div class="check muted"><span class="spin"></span> Đang kiểm tra chéo từng câu với nguồn… (có thể đọc câu trả lời trước)</div>`}
  if(r.bad&&r.bad.length)s+=`<div class="muted" style="margin-top:6px">Đã gỡ trích dẫn không tồn tại: ${r.bad.join(", ")}</div>`;
  if(r.second)s+=`<div class="second"><b>Ý kiến thứ hai</b> (model khác, cùng nguồn):\n${md(esc(r.second)).replace(/\[(\d+)\]/g,(m,n)=>citation(n))}</div>`;
  const tm=Object.entries(r.timings||{}).filter(([k,v])=>v).map(([k,v])=>(STEP[k]||k)+" "+v).join(" · ");
  if(r.seconds!=null)s+='<div class="muted" title="'+esc(tm)+'">'+esc(r.seconds)+' giây</div>';
  const used=new Set(r.used||[]);
  const order=[...r.sources].sort((a,b)=>(used.has(b.n)-used.has(a.n))||a.n-b.n);
  const previous=$("reader").hidden?null:$("reader").dataset.source;
  let tabs="",quotes="",rows="";
  for(const x of order){
    const n=Number(x.n);if(!Number.isInteger(n)||n<1)continue;
    const audio=x.audio&&x.start!=null&&Number.isFinite(Number(x.start));
    const time=audio?stamp(Number(x.start)):"";
    const label=esc(x.label),kind=esc(KIND[x.kind]||x.kind);
    tabs+=citation(n);
    const meta=[x.subject,x.date,used.has(x.n)?"":"Không trích dẫn"].filter(Boolean).map(esc).join(" · ");
    let links="";
    if(audio)links+='<button class="primary hear" data-play="'+esc(x.audio)+'" data-start="'+Number(x.start)+'" data-label="'+label+'"><span aria-hidden="true">▶</span> Nghe từ '+time+'</button>';
    if(x.kind==="lecture"&&x.start!=null)links+='<button data-log="'+esc(x.doc)+'" data-subject="'+esc(x.subject||"")+'" data-at="'+Number(x.start)+'">Đọc cả bài</button>';
    if(x.open)links+='<a class="openFile" href="'+esc(x.open)+'" target="_blank" rel="noopener">'+(x.kind==="pdf"?"Mở trang":"Mở tệp")+'</a>';
    const images=(x.images||[]).map(im=>'<a href="'+esc(im.url)+'" target="_blank" rel="noopener"><img loading="lazy" src="'+esc(im.url)+'" alt="Ảnh bảng">'+fmt(im.t)+'</a>').join("");
    quotes+='<article id="src'+n+'" hidden><div class="sourceMeta">'+kind+(time?" · "+time:"")+'</div><h3>'+label+'</h3><div class="muted">'+meta+'</div><blockquote dir="auto">'+esc(x.text)+'</blockquote><div class="thumbs">'+images+'</div><div class="row">'+links+'</div></article>';
    rows+='<button class="sourceRow" data-n="'+n+'"><span class="num">'+n+'</span><span class="sourceName">'+label+'</span><span class="sourceTime">'+(time||kind)+'</span><span aria-hidden="true">›</span></button>';
  }
  s+='</div>';
  if(rows)s+='<div class="card references"><h2>Nguồn đối chiếu</h2>'+rows+'</div>';
  $("result").innerHTML=s;
  $("sourceTabs").innerHTML=tabs;$("evidence").innerHTML=quotes;
  $("reader").hidden=!quotes;
  if(!document.body.classList.contains("reading"))$("questionBox").hidden=true;   // lần vẽ sau kiểm tra chéo: giữ ô hỏi đang mở
  document.body.classList.add("reading");
  const first=(r.answer||"").match(/\[(\d+)\]/)?.[1];
  const chosen=[previous,first].find(n=>n&&order.some(x=>String(x.n)===n));
  if(quotes)selectSource(chosen||$("evidence").firstElementChild.id.slice(3));
  if(!pending&&$("result").getBoundingClientRect().top<0)$("result").scrollIntoView({block:"start"});
  if(r.saved && !pending && r.answer_id){
    const form=document.createElement("form");
    form.className="card";
    form.innerHTML='<b>Phản hồi trên máy</b> <select name="rating"><option value="correct">Chính xác</option><option value="wrong_content">Sai nội dung</option><option value="wrong_source">Sai nguồn</option><option value="bad_translation">Dịch sai</option><option value="wrong_formula">Sai công thức</option><option value="missing_info">Thiếu thông tin</option></select> <textarea name="correction" placeholder="Đáp án đúng (tuỳ chọn)" maxlength="5000"></textarea><label><input type="checkbox" name="candidate"> Dùng làm câu kiểm thử</label> <button type="submit">Lưu phản hồi</button> <output></output>';
    form.onsubmit=async e=>{
      e.preventDefault();
      const b=form.querySelector("button"), msg=form.querySelector("output"), f=form.elements;
      b.disabled=true;
      try{
        const resp=await fetch("/api/feedback",{method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({answer_id:r.answer_id,labels:[f.rating.value],correct_answer:f.correction.value,use_as_test:f.candidate.checked})});
        if(!resp.ok)throw Error();
        msg.textContent="Đã lưu trên máy.";
      }catch{msg.textContent="Chưa lưu được phản hồi.";b.disabled=false}
    };
    $("result").append(form);
  }
}

document.addEventListener("click",e=>{
  const c=e.target.closest(".cite");
  const pick=e.target.closest("#result .sourceRow,#result button.cite,#sourceTabs button");
  if(pick){selectSource(pick.dataset.n,pick);return}
  if(c){const el=$("src"+c.dataset.n);if(el){document.querySelectorAll(".src.hl").forEach(x=>x.classList.remove("hl"));el.classList.add("hl");el.scrollIntoView({behavior:"smooth",block:"center"})}return}
  const b=e.target.closest("[data-play]");if(b){play(b.dataset.play,parseFloat(b.dataset.start),b.dataset.label);return}
  const t=e.target.closest(".src .txt");if(t){t.classList.toggle("open");return}
  const h=e.target.closest(".hist [data-q]");if(h){showPane("ask");$("questionBox").hidden=false;$("q").value=h.dataset.q;$("q").focus()}
});

function checkFailed(msg){                       // ô hỏi đang ẩn -> báo ngay trong câu trả lời, dừng vòng xoay
  const box=$("result").querySelector(".check .spin")?.parentElement;
  if(!box)return false;
  box.setAttribute("role","alert");box.textContent="⚠ Chưa kiểm tra chéo được: "+msg+" — câu trả lời này chưa được xác nhận.";
  return true;
}
async function ask(){
  const q=$("q").value.trim();$("err").textContent="";
  if(!q){$("err").textContent="Nhập câu hỏi trước đã.";return}
  if($("ask").disabled)return;
  answerQuestion=q;resetReader();$("result").replaceChildren();
  $("ask").disabled=true;const t0=Date.now();
  const tick=setInterval(()=>{$("busy").innerHTML=`<span class="spin"></span> Đang tìm và trả lời… ${Math.round((Date.now()-t0)/1000)} s`},500);
  try{
    const r=await fetch("/api/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question:q,doc:$("doc").value,subject:$("subj").value,
      date_from:$("dfrom").value||null,date_to:$("dto").value||null,only:$("kind").value?[$("kind").value]:null,
      lang:$("lang").value,no_check:!$("check").checked,strict:$("strict").checked,second:$("second").checked,save:$("save").checked})});
    const j=await r.json();
    if(!r.ok||j.error){$("err").textContent=j.error||("Lỗi "+r.status)}
    else{render(j,!!j.check_id);
      if(j.check_id){
        const r2=await fetch("/api/check",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:j.check_id})});
        const j2=await r2.json();if(r2.ok&&!j2.error)render(j2,false);else checkFailed(j2.error||("lỗi "+r2.status));
      }
      loadHist()}
  }catch(e){const m="Không kết nối được tới app. Cửa sổ đen (app.py) còn mở không?";if(!checkFailed(m))$("err").textContent=m}
  finally{clearInterval(tick);$("busy").textContent="";$("ask").disabled=false}
}
$("ask").onclick=ask;$("q").addEventListener("keydown",e=>{if(e.key==="Enter"&&(e.ctrlKey||!e.shiftKey)){e.preventDefault();ask()}});

let subjRestored=false;
function savedSubj(){try{return localStorage.getItem("ra_subj")}catch(e){return null}}
function filterCount(){
  const n=["doc","kind","dfrom","dto"].filter(id=>$(id).value).length;
  $("filterCount").textContent=n?"("+n+")":"";
}
$("refine").addEventListener("change",filterCount);
$("firstIndex").onclick=()=>$("btnIndex").click();
async function status(){
  try{
    const j=await (await fetch("/api/status")).json();
    $("welcome").hidden=!!j.index;
    $("docinfo").textContent=j.index?`${j.chunks} đoạn · cập nhật ${j.built_at}`:"Chưa có chỉ mục.";
    const seen=new Set(),sel=$("doc"),cur=sel.value,ss=$("subj"),scur=ss.value;
    const subjects=[...new Set(j.docs.map(d=>d.subject||"(chung)"))];
    ss.innerHTML='<option value="__all__">tất cả các môn</option>'+subjects.map(x=>`<option>${esc(x)}</option>`).join("");
    const wantS=subjRestored?scur:(savedSubj()||scur);subjRestored=true;   // nhớ môn đã chọn lần trước
    ss.value=subjects.includes(wantS)?wantS:"__all__";
    const inSubj=d=>ss.value==="__all__"||(d.subject||"(chung)")===ss.value;
    let lastS=null;
    $("docs").innerHTML=j.docs.filter(d=>d.kind!=="summary").map(d=>{const sj=d.subject||"(chung)";const head=sj!==lastS?`<div style="border:0;font-weight:600;padding-top:8px;color:var(--text)">${esc(sj)}</div>`:"";lastS=sj;
      return head+`<div><span>${esc(d.doc)}</span><span class="muted">${KIND[d.kind]||d.kind}${d.date?" · "+esc(d.date):""}</span></div>`}).join("");
    sel.innerHTML='<option value="">tất cả tài liệu</option>'+j.docs.filter(d=>inSubj(d)&&!seen.has(d.doc)&&seen.add(d.doc)).map(d=>`<option>${esc(d.doc)}</option>`).join("");
    sel.value=[...sel.options].some(o=>o.value===cur)?cur:"";
    const L=$("log"),run=j.job.running;
    if(run||j.job.log.length){L.style.display="block";L.textContent=(run?"⏳ ":(j.job.ok?"✓ ":"✗ "))+j.job.name+"\n"+j.job.log.join("\n");L.scrollTop=L.scrollHeight}
    filterCount();
    $("firstIndex").disabled=$("btnIndex").disabled=$("btnProc").disabled=$("btnExam").disabled=run;
    if(j.auto&&document.activeElement!==$("auto"))$("auto").checked=j.auto.on;
    if(lastJobRunning&&!run){loadHist();if(j.task_time&&j.task_time!==lastTask)loadTask()}lastJobRunning=run;
  }catch(e){$("docinfo").textContent="Mất kết nối với app."}
}
async function job(url,body){await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body||{})});status()}
$("btnIndex").onclick=()=>job("/api/index");
$("btnTask").onclick=()=>{const d=$("doc").value;$("err").textContent="";
  if(!d){$("refine").open=true;$("doc").focus();$("err").textContent="Chọn file đề ở ô “Chỉ tìm trong” trước (vd Задание_3.7.pdf), rồi bấm Phân tích đề.";return}
  resetReader();$("result").innerHTML=`<div class="card muted"><span class="spin"></span> Đang phân tích «${esc(d)}»… mỗi bước ~15–25 s, tiến độ hiện ở khung bên phải.</div>`;
  job("/api/task",{doc:d,subject:$("subj").value,check:$("check").checked})};
$("subj").onchange=()=>{try{localStorage.setItem("ra_subj",$("subj").value)}catch(e){}status()};
$("btnExam").onclick=()=>{const s=$("subj").value;if(!s||s==="__all__"||s==="(chung)"){alert("Chọn một môn ở ô “Môn” trước.");return}job("/api/exam",{subject:s})};
$("auto").onchange=async e=>{await fetch("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({auto_process:e.target.checked})});status()};
$("btnProc").onclick=()=>{const s=prompt("Bài nằm trong thư mục môn sẽ tự lấy tên môn theo thư mục.\nTên môn (tiếng Nga) cho các bài nằm thẳng trong data\\lectures:","Строительная механика");if(s!==null)job("/api/process",{subject:s,lang:$("lang").value})};
async function loadHist(){try{const h=await (await fetch("/api/history")).json();
  $("hist").innerHTML=h.length?h.slice(0,15).map(x=>`<div data-q="${esc(x.question)}" title="${esc(x.time)}">${esc(x.question)}</div>`).join(""):'<span class="muted">Câu hỏi bạn chọn lưu sẽ xuất hiện ở đây.</span>'}catch(e){}}
status();loadHist();setInterval(status,3000);

// ---- v2.15: Nhiệm vụ học tập ----
const CAT={homework:"Bài tập về nhà",required_assignment:"Bài bắt buộc",optional_assignment:"Bài không bắt buộc",correction:"Sửa bài",
 submission:"Hạn nộp",exam:"Thi / kiểm tra",consultation:"Консультация",defence:"Bảo vệ (защита)",software:"Phần mềm",format:"Định dạng",grading:"Tiêu chí chấm",instruction:"Dặn dò"};
const OBL={mandatory:"bắt buộc",optional:"không bắt buộc",cancelled:"đã huỷ / không cần",unknown:"chưa rõ mức bắt buộc"};
const UST={pending:["t-warn","chưa xác nhận"],confirmed:["t-ok","đã xác nhận"],edited:["t-ok","đã sửa"],rejected:["t-bad","đã từ chối"]};
const REL={duplicate:"trùng với",deadline_changed:"đổi hạn so với",cancelled:"huỷ yêu cầu ở",supplemented:"bổ sung cho"};
let TASKS=[],REVIEWED=[];const EDIT=new Set();
function showPane(t){
  for(const [k,tab,pane] of [["ask","tabAsk","paneAsk"],["tasks","tabTasks","paneTasks"],["log","tabLog","paneLog"],["study","tabStudy","paneStudy"]]){
    $(tab).setAttribute("aria-pressed",t===k);$(tab).classList.toggle("on",t===k);$(pane).hidden=t!==k;
  }
  document.body.classList.toggle("inlog",t==="log"||t==="study");
  if(t==="tasks")loadTasks();
}
$("tabAsk").onclick=()=>showPane("ask");$("tabTasks").onclick=()=>showPane("tasks");
// ---- Đọc lại bài giảng: Nga – Việt theo mốc thời gian ----
let LOG=null,LOGS=[],logSeq=0,logNow=-1;
$("tabLog").onclick=async()=>{showPane("log");await loadLogs();if(!LOG&&LOGS.length)openLog($("logPick").value)};
async function loadLogs(){
  try{LOGS=await (await fetch("/api/transcripts")).json()}catch(e){$("logErr").textContent="Không kết nối được tới app.";return}
  const by={};for(const x of LOGS)(by[x.subject||"(chung)"]??=[]).push(x);
  let last=LOG?.id;try{last=last||localStorage.getItem("ra_log")}catch(e){}
  $("logPick").innerHTML=Object.entries(by).map(([k,v])=>`<optgroup label="${esc(k)}">`+v.map(x=>`<option value="${esc(x.id)}">${esc(x.doc)}${x.date?" · "+esc(x.date):""}${x.duration?" · "+Math.round(x.duration/60)+" phút":""}</option>`).join("")+"</optgroup>").join("");
  if(LOGS.some(x=>x.id===last))$("logPick").value=last;
  $("logGo").disabled=!LOGS.length;
  if(!LOGS.length)$("logRows").innerHTML='<span class="muted">Chưa có bài nào được phiên âm. Thêm ghi âm rồi bấm “Xử lý bài giảng mới”.</span>';
}
async function getLog(id){const r=await fetch("/api/transcript?id="+encodeURIComponent(id));const j=await r.json();if(!r.ok)throw Error(j.error||r.status);return j}
async function openLog(id,at){
  const seq=++logSeq;$("logErr").textContent="";
  if(LOG?.id!==id)$("logRows").innerHTML='<span class="spin"></span> Đang tải…';
  try{const j=await getLog(id);if(seq!==logSeq)return;LOG=j}catch(e){if(seq===logSeq)$("logErr").textContent="Không mở được bài: "+e.message;return}
  try{localStorage.setItem("ra_log",id)}catch(e){}
  $("logPick").value=id;$("logErr").textContent=LOG.error;logNow=-1;$("logFind").value="";drawLog();logStatus();
  if(at!=null)setView("text");else if(document.body.classList.contains("logsum"))loadSum();
  if(at!=null)jumpLog(at);
}
function logTime(t){
  const base=$("logClock").checked&&LOG.recorded_at?new Date(LOG.recorded_at).getTime():NaN;
  return Number.isFinite(base)?new Date(base+t*1000).toLocaleTimeString("vi-VN",{hour12:false}):fmt(t);
}
function viCell(x){
  const again=`<button class="again" data-tr="${x.n}">${x.vi?"Dịch lại":"Dịch đoạn này"}</button>`;
  return x.vi?`<p lang="vi">${esc(x.vi)}</p>${x.numbers.length?`<span class="lnum">⚠ Số trong bản gốc chưa thấy ở bản dịch: ${x.numbers.map(esc).join(", ")}</span>`:""}${again}`:`<p class="none">Chưa dịch.</p>${again}`;
}
function drawLog(){
  $("logClockBox").hidden=!LOG.recorded_at;
  $("logRows").innerHTML='<div class="lhead"><span>Thời gian</span><span class="ru">Bản gốc tiếng Nga</span><span class="vi">Bản dịch tiếng Việt</span></div>'+LOG.rows.map(x=>
    (x.gap?`<div class="lgap">Khoảng ${Math.round(x.gap/60)} phút không có lời ghi được</div>`:"")+
    `<div class="lrow" data-i="${x.n}">`+(LOG.audio?`<button class="ltime" data-play="${esc(LOG.audio)}" data-start="${x.start}" data-label="${esc(LOG.doc)}" title="Nghe từ đây">${logTime(x.start)}</button>`:`<span class="ltime">${logTime(x.start)}</span>`)+
    `<div class="ru"><p lang="ru">${esc(x.text)}</p></div><div class="vi">${viCell(x)}</div></div>`).join("");
  findLog();
}
function findLog(){
  const q=$("logFind").value.trim().normalize("NFC").toLowerCase();
  for(const el of $("logRows").querySelectorAll(".lrow")){const x=LOG.rows[el.dataset.i];el.hidden=!!q&&!(x.text+"\n"+x.vi).normalize("NFC").toLowerCase().includes(q);el.style.display=el.hidden?"none":""}
  for(const el of $("logRows").querySelectorAll(".lgap"))el.style.display=q?"none":"";
}
function logStatus(){
  const j=LOG.job,run=!!(j&&j.running),n=LOG.rows.length;
  $("logStop").hidden=!run;$("logGo").hidden=run||LOG.done>=n;$("logGo").disabled=LOG.busy||!!LOG.error;
  $("logGo").textContent=LOG.done?"Dịch tiếp phần còn lại":"Dịch sang tiếng Việt";
  for(const b of $("logRows").querySelectorAll("[data-tr]"))b.disabled=LOG.busy||!!LOG.error;
  let m=`Đã dịch ${LOG.done}/${n} đoạn.`;
  if(run)m=`Đang dịch trên máy: ${j.done}/${j.total} đoạn. Hỏi đáp tạm dừng trong lúc này.`;
  else if(LOG.busy)m+=" Máy đang bận việc khác, chờ xong rồi dịch.";
  else if(j&&j.ok===false)m+=" Dịch bị dừng. Kiểm tra Ollama rồi thử lại.";
  else if(j&&j.failed)m+=` ${j.failed} đoạn model dịch không đạt, đã bỏ qua.`;
  $("logInfo").textContent=m+(LOG.done?" Bản dịch máy có thể sai, hãy đối chiếu bản gốc.":"");
}
function setView(v){
  document.body.classList.toggle("logsum",v==="sum");$("logSum").hidden=v!=="sum";
  for(const b of $("logView").children)b.setAttribute("aria-pressed",b.dataset.view===v);
  if(v==="sum"&&LOG)loadSum();
}
async function loadSum(){
  const box=$("logSum"),id=LOG.id;if(box.dataset.id===id)return;
  box.dataset.id="";box.innerHTML='<span class="spin"></span> Đang tải…';
  let d;try{const r=await fetch("/api/transcript/summary?id="+encodeURIComponent(id));d=await r.json();if(!r.ok)throw 0}catch(e){if(LOG.id===id)box.textContent="Không tải được tóm tắt.";return}
  if(LOG.id!==id)return;
  if(!d.exists){box.textContent=d.error||"Bài này chưa có tóm tắt. Bấm “Xử lý bài giảng mới” ở tab Hỏi đáp để tạo.";return}
  box.dataset.id=id;
  const ul=a=>"<ul>"+a.map(x=>`<li>${esc(x)}</li>`).join("")+"</ul>",go=(t,s)=>`<button class="ltime" data-goto="${Number(t)}" title="Mở lời giảng gốc tại đây">${s||fmt(t)}</button>`;
  const adm=d.sections.filter(x=>x.admin);
  box.innerHTML='<p class="sumnote">⚠ Tóm tắt do máy viết, có thể sai công thức và số liệu. Bấm mốc giờ để mở lời giảng gốc và đối chiếu.</p>'+
    (d.overview?`<h3>Tổng quan</h3><p>${esc(d.overview)}</p>`:"")+
    (adm.length?"<h3>Thông báo của giảng viên</h3><ul>"+adm.map(x=>`<li>${go(x.start)} ${esc(x.admin)}</li>`).join("")+"</ul>":"")+
    (d.takeaways.length?"<h3>Ý chính cần nhớ</h3>"+ul(d.takeaways):"")+
    (d.sections.length?"<h3>Nội dung theo thời gian</h3>"+d.sections.map(x=>`<section><h4>${go(x.start)}<span>${esc(x.title)}</span></h4>${ul(x.points)}</section>`).join(""):"")+
    (d.questions.length?`<details><summary>Câu hỏi ôn tập (${d.questions.length})</summary><ol>${d.questions.map(x=>`<li>${esc(x)}</li>`).join("")}</ol></details>`:"")+
    (d.terms.length?`<details><summary>Thuật ngữ (${d.terms.length})</summary><dl>${d.terms.map(x=>`<dt lang="ru">${esc(x.term)}</dt><dd>${esc(x.explain)}</dd>`).join("")}</dl></details>`:"")+
    (d.keywords.length?`<details><summary>Từ khóa trong lời giảng (${d.keywords.length})</summary><div class="kws">${d.keywords.map(x=>`<button data-goto="${x.first}" lang="ru" title="Mở chỗ xuất hiện đầu tiên">${esc(x.term)} · ${x.count}</button>`).join("")}</div></details>`:"");
}
$("logView").onclick=e=>{const v=e.target.dataset.view;if(v)setView(v)};
$("logSum").onclick=e=>{const b=e.target.closest("[data-goto]");if(b){$("logFind").value="";findLog();setView("text");jumpLog(Number(b.dataset.goto))}};
function jumpLog(at){let i=0;LOG.rows.forEach((x,n)=>{if(x.start<=at+0.5)i=n});markLog(i,true)}
async function pollLog(){
  if($("paneLog").hidden||!LOG||!(LOG.busy))return;
  const id=LOG.id,seq=logSeq;
  try{
    const j=await getLog(id);if(seq!==logSeq||LOG.id!==id)return;
    if(j.rows.length!==LOG.rows.length||j.rows.some((x,i)=>x.text!==LOG.rows[i].text)){LOG=j;drawLog()}
    else{const old=LOG;LOG=j;j.rows.forEach((x,i)=>{if(x.vi!==old.rows[i].vi){const c=$("logRows").querySelector(`[data-i="${i}"] .vi`);if(c)c.innerHTML=viCell(x)}})}
    logStatus();$("logErr").textContent=LOG.error;
  }catch(e){$("logErr").textContent="Mất kết nối hoặc phiên đã hết hạn. Phần đã dịch vẫn được lưu; mở lại ứng dụng để xem."}
}
setInterval(pollLog,2500);
async function trLog(n){
  $("logErr").textContent="";
  try{
    const r=await fetch("/api/transcript/translate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(n==null?{id:LOG.id}:{id:LOG.id,n})});
    const j=await r.json();if(!r.ok){$("logErr").textContent=j.error||"Không dịch được.";return}
    LOG.busy=true;LOG.job={running:true,done:0,total:n==null?LOG.rows.length-LOG.done:1};logStatus();
  }catch(e){$("logErr").textContent="Không kết nối được tới app."}
}
$("logGo").onclick=()=>trLog();
$("logStop").onclick=()=>{$("logInfo").textContent="Đang dừng sau đoạn này…";fetch("/api/transcript/stop",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"}).catch(()=>{})};
$("logPick").onchange=()=>openLog($("logPick").value);
$("logFind").oninput=()=>{if(LOG)findLog()};
$("logClock").onchange=()=>{if(LOG)$("logRows").querySelectorAll(".lrow").forEach(el=>{el.firstElementChild.textContent=logTime(LOG.rows[el.dataset.i].start)})};
$("logMode").onclick=e=>{const m=e.target.dataset.mode;if(!m)return;$("logRows").dataset.mode=m;for(const b of $("logMode").children)b.setAttribute("aria-pressed",b===e.target)};
$("logRows").addEventListener("click",e=>{const b=e.target.closest("[data-tr]");if(b)trLog(Number(b.dataset.tr))});
function markLog(i,scroll){
  if(i===logNow&&!scroll)return;
  $("logRows").querySelector(".now")?.classList.remove("now");logNow=i;
  const el=$("logRows").querySelector(`[data-i="${i}"]`);if(!el)return;
  el.classList.add("now");if(scroll)el.scrollIntoView({block:"center"});
}
sound.addEventListener("timeupdate",()=>{
  if(!LOG||!LOG.audio||activeUrl!==LOG.audio||$("paneLog").hidden||sound.paused)return;
  let i=-1;for(const x of LOG.rows)if(x.start<=sound.currentTime+0.2)i=x.n;else break;
  if(i>=0&&i!==logNow)markLog(i,$("logFollow").checked);
});
document.addEventListener("click",async e=>{
  const b=e.target.closest("[data-log]");if(!b)return;
  showPane("log");await loadLogs();
  const x=LOGS.find(x=>x.doc===b.dataset.log&&(x.subject||"")===b.dataset.subject)||LOGS.find(x=>x.doc===b.dataset.log);
  if(x)openLog(x.id,Number(b.dataset.at));else $("logErr").textContent="Không tìm thấy bản ghi của bài này.";
});
// ---- Công thức LaTeX -> MathML (trình duyệt tự vẽ, không thư viện, không mạng) ----
// Chỉ tạo nút bằng createElementNS + textContent: nội dung công thức không bao giờ thành HTML.
const MNS="http://www.w3.org/1998/Math/MathML";
const mel=(t,kids,at)=>{const e=document.createElementNS(MNS,t);if(typeof kids==="string")e.textContent=kids;else for(const k of kids||[])e.appendChild(k);for(const k in at||{})e.setAttribute(k,at[k]);return e};
const GREEK={alpha:"α",beta:"β",gamma:"γ",delta:"δ",epsilon:"ε",varepsilon:"ε",zeta:"ζ",eta:"η",theta:"θ",vartheta:"ϑ",iota:"ι",kappa:"κ",lambda:"λ",mu:"μ",nu:"ν",xi:"ξ",pi:"π",rho:"ρ",sigma:"σ",tau:"τ",upsilon:"υ",phi:"φ",varphi:"φ",chi:"χ",psi:"ψ",omega:"ω",Gamma:"Γ",Delta:"Δ",Theta:"Θ",Lambda:"Λ",Xi:"Ξ",Pi:"Π",Sigma:"Σ",Phi:"Φ",Psi:"Ψ",Omega:"Ω",ell:"ℓ",hbar:"ℏ",infty:"∞",partial:"∂",nabla:"∇",emptyset:"∅"};
const MOPS={cdot:"·",times:"×",div:"÷",pm:"±",mp:"∓",le:"≤",leq:"≤",ge:"≥",geq:"≥",ne:"≠",neq:"≠",approx:"≈",sim:"∼",equiv:"≡",propto:"∝",to:"→",rightarrow:"→",leftarrow:"←",Rightarrow:"⇒",Leftrightarrow:"⇔",mapsto:"↦",ll:"≪",gg:"≫",in:"∈",notin:"∉",subset:"⊂",cup:"∪",cap:"∩",forall:"∀",exists:"∃",ldots:"…",dots:"…",cdots:"⋯",vdots:"⋮",ddots:"⋱",circ:"∘",prime:"′",perp:"⊥",parallel:"∥",angle:"∠",mid:"|",vert:"|",Vert:"‖",langle:"⟨",rangle:"⟩",lbrace:"{",rbrace:"}",ast:"∗",star:"⋆",bullet:"•"};
const MBIG={sum:"∑",prod:"∏",int:"∫",iint:"∬",oint:"∮"};
const MFUN=new Set("sin cos tan cot tg ctg arcsin arccos arctan arctg sinh cosh tanh exp ln log lg max min lim det sup inf rank diag sgn".split(" "));
const MACC={dot:"˙",ddot:"¨",bar:"¯",overline:"¯",hat:"^",widehat:"^",tilde:"˜",widetilde:"˜",vec:"→"};
function texTokens(s){return s.match(/\\[a-zA-Z]+|\\[^]|\d+(?:[.,]\d+)?|\s+|[^]/g)||[]}
function texToMath(src,block){
  const T=texTokens(src);let i=0,depth=0;
  const ws=()=>{while(i<T.length&&/^\s+$/.test(T[i]))i++};
  const row=k=>k.length===1?k[0]:mel("mrow",k);
  const raw=()=>{ws();if(T[i]!=="{")return T[i++]||"";let d=1,o="";i++;while(i<T.length){if(T[i]==="{")d++;if(T[i]==="}"&&!--d){i++;return o}o+=T[i++]}throw Error("thiếu }")};
  const arg=()=>{ws();if(i>=T.length)throw Error("thiếu đối số");if(T[i]==="{"){i++;const k=list(t=>t==="}");if(T[i]!=="}")throw Error("thiếu }");i++;return row(k)}return atom()};
  const word=w=>{w=w.trim();return GREEK[w]?mel("mi",GREEK[w]):MFUN.has(w)?mel("mi",w):null};
  function delim(){ws();let d=T[i++]||"";if(d[0]==="\\")d=MOPS[d.slice(1)]||({"\\{":"{","\\}":"}","\\|":"‖"})[d]||"";return d==="."?"":d}
  function table(env){
    const rows=[[]];
    for(;;){
      const k=list(t=>t==="&"||t==="\\\\"||t==="\\end");rows[rows.length-1].push(mel("mtd",k));
      const t=T[i++];if(t==="&")continue;if(t==="\\\\"){rows.push([]);continue}
      if(t==="\\end"){raw();break}throw Error("thiếu \\end");
    }
    const last=rows[rows.length-1];if(rows.length>1&&last.length===1&&!last[0].childNodes.length)rows.pop();
    const tb=mel("mtable",rows.map(r=>mel("mtr",r)),env==="cases"||env.startsWith("align")?{columnalign:"left"}:{});
    const [a,b]={pmatrix:["(",")"],bmatrix:["[","]"],vmatrix:["|","|"],Bmatrix:["{","}"],cases:["{",""]}[env]||["",""];
    return mel("mrow",[...(a?[mel("mo",a,{stretchy:"true"})]:[]),tb,...(b?[mel("mo",b,{stretchy:"true"})]:[])]);
  }
  function atom(){
    ws();const t=T[i++];if(t===undefined)throw Error("hết sớm");
    if(t==="{"){const k=list(x=>x==="}");if(T[i]!=="}")throw Error("thiếu }");i++;return row(k)}
    if(t==="}"||t==="&")throw Error("thừa "+t);
    if(t[0]==="\\"){
      const c=t.slice(1);
      if(GREEK[c])return mel("mi",GREEK[c]);
      if(MBIG[c])return mel("mo",MBIG[c],{largeop:"true",movablelimits:"false"});
      if(MOPS[c])return mel("mo",MOPS[c],"|‖⟨⟩{}".includes(MOPS[c])?{stretchy:"false"}:{});
      if(MFUN.has(c))return mel("mi",c);
      if(/^[dtc]?frac$/.test(c)){const a=arg();return mel("mfrac",[a,arg()])}
      if(c==="binom"){const a=arg();return mel("mrow",[mel("mo","("),mel("mfrac",[a,arg()],{linethickness:"0"}),mel("mo",")")])}
      if(c==="sqrt"){ws();if(T[i]==="["){i++;const n=list(x=>x==="]");i++;const b=arg();return mel("mroot",[b,row(n)])}return mel("msqrt",[arg()])}
      if(MACC[c]){const a=arg();return mel("mover",[a,mel("mo",MACC[c],{stretchy:c==="overline"||c.startsWith("wide")?"true":"false"})],{accent:"true"})}
      if(["text","mathrm","textbf","textit","mbox","operatorname","textrm"].includes(c)){const w=raw(),g=word(w);if(g)return g;return c==="mathrm"||c==="operatorname"?mel("mi",w.trim(),{mathvariant:"normal"}):mel("mtext",w.replace(/^ | $/g,"\u00a0"))}
      if(["mathbf","boldsymbol","bm"].includes(c))return mel("mstyle",[arg()],{style:"font-weight:bold"});
      if(["mathit","mathcal","mathbb","displaystyle","textstyle","limits","nolimits","big","Big","bigg","Bigg"].includes(c))return c.startsWith("math")?arg():mel("mrow",[]);
      if(c==="left"){
        const a=delim(),k=list(x=>x==="\\right");if(T[i]!=="\\right")throw Error("thiếu \\right");i++;const b=delim(),o={stretchy:"true"};
        return mel("mrow",[...(a?[mel("mo",a,o)]:[]),...k,...(b?[mel("mo",b,o)]:[])]);
      }
      if(c==="begin"){const env=raw().replace("*","");if(env==="array"){ws();if(T[i]==="{")raw()}return table(env)}
      if(c==="quad"||c==="qquad")return mel("mspace",[],{width:c==="quad"?"1em":"2em"});
      if(",:; ".includes(c))return mel("mspace",[],{width:".2em"});
      if(c==="!")return mel("mrow",[]);
      if("{}%$#&_|".includes(c))return mel("mo",c==="|"?"‖":c,{stretchy:"false"});
      if(c==="\\")return mel("mspace",[],{width:"1em"});
      throw Error("lệnh lạ "+c);
    }
    if(/^\d/.test(t))return mel("mn",t);
    if(/^\p{L}$/u.test(t)){
      if(/[а-яё]/i.test(t)){let w=t;while(i<T.length&&/^[а-яё]$/i.test(T[i]))w+=T[i++];return mel("mtext",w)}
      let w=t,j=i;while(j<T.length&&/^[a-z]$/i.test(T[j]))w+=T[j++];                    // sin(x) viết thiếu dấu \
      if(MFUN.has(w)){i=j;return mel("mi",w)}
      return mel("mi",t);
    }
    if(t==="'")return mel("mo","′");
    if(t==="-")return mel("mo","−");
    return mel("mo",t,"()[]|".includes(t)?{stretchy:"false"}:t==="/"?{lspace:"0",rspace:"0"}:{});
  }
  function list(end){
    if(++depth>40)throw Error("lồng quá sâu");
    const out=[];
    for(ws();i<T.length&&!end(T[i]);ws()){
      let b,big=false;
      if(T[i]==="^"||T[i]==="_")b=mel("mrow",[]);
      else{big=["\\sum","\\prod","\\lim","\\max","\\min"].includes(T[i]);b=atom()}
      let sub=null,sup=null;
      for(ws();i<T.length;ws()){
        if(T[i]==="_"&&!sub){i++;sub=arg()}
        else if(T[i]==="^"&&!sup){i++;sup=arg()}
        else if(T[i]==="'"&&!sup){let p="";while(T[i]==="'"){p+="′";i++}sup=mel("mo",p)}
        else break;
      }
      if(sub||sup)b=mel(sub&&sup?(big?"munderover":"msubsup"):sub?(big?"munder":"msub"):big?"mover":"msup",[b,...(sub?[sub]:[]),...(sup?[sup]:[])]);
      const base=sub||sup?b.firstChild:b,fn=base.localName==="mi"&&MFUN.has(base.textContent);
      if(fn&&out.length&&out[out.length-1].localName!=="mo")out.push(mel("mspace",[],{width:".17em"}));
      out.push(b);
      if(fn&&i<T.length&&!"()[],^_".includes(T[i])&&T[i]!=="\\left")out.push(mel("mspace",[],{width:".17em"}));
    }
    depth--;return out;
  }
  const k=list(()=>false);
  const m=mel("math",[mel("mrow",k)],{display:block?"block":"inline",displaystyle:"true"});m.setAttribute("aria-label",src.trim());return m;
}
const TEX=/\$\$([^$]{1,600})\$\$|\\\[([^]{1,600}?)\\\]|\\\(([^]{1,400}?)\\\)|\$([^$\n]{1,400})\$/g;
const isTex=s=>/[\\^_=<>']/.test(s)||/^\s*[\p{L}\d.,+\-*/()|\s]{1,12}\s*$/u.test(s)&&!/\s\p{L}{2,}|\p{L}{4,}/u.test(s);      // "5$ và 7$" không phải công thức
function mathify(root){
  if(typeof MathMLElement==="undefined")return;
  const w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,{acceptNode:n=>/\$|\\[(\[]/.test(n.data)&&!n.parentElement?.closest("script,style,textarea,input,select,pre,code,math")?NodeFilter.FILTER_ACCEPT:NodeFilter.FILTER_REJECT});
  const found=[];while(w.nextNode())found.push(w.currentNode);
  for(const n of found){
    const s=n.data,out=document.createDocumentFragment();let last=0,hit=false;
    for(const m of s.matchAll(TEX)){
      const src=m[1]??m[2]??m[3]??m[4];
      if(m[4]!=null&&!isTex(src))continue;
      let e;try{e=texToMath(src,m[1]!=null||m[2]!=null)}catch(err){continue}
      out.append(s.slice(last,m.index),e);last=m.index+m[0].length;hit=true;
    }
    if(hit){const box=n.parentElement;out.append(s.slice(last));n.replaceWith(out);fitMath(box)}
  }
}
function fitMath(box){                          // công thức dài hơn khung: cuộn ngang riêng, không tràn trang
  requestAnimationFrame(()=>{
    const block=box?.closest(".opt span,p,li,div,article,section,button,dd,blockquote");if(!block?.isConnected)return;
    for(const e of box.querySelectorAll("math"))if(!e.closest(".mwide")&&e.getBoundingClientRect().width>block.clientWidth-8){const s=document.createElement("span");s.className="mwide";e.replaceWith(s);s.append(e)}
  });
}
new MutationObserver(L=>{for(const m of L)for(const n of m.addedNodes){if(n.nodeType===1)mathify(n);else if(n.nodeType===3&&n.parentElement)mathify(n.parentElement)}}).observe(document.body,{childList:true,subtree:true});
// ---- Ôn tập: sơ đồ tư duy + từ vựng Nga – Việt ----
const HUES=["#2f6fed","#d6336c","#0b8f7a","#c77700","#7a4fe0","#e0602b","#1493c4","#5c6b7a"];
let ST=null,stView="map",deck=[],pos=0,flipped=false,dir="ru",only=null,edit=false,stSeq=0;
$("tabStudy").onclick=()=>{showPane("study");if(!ST)loadStudy()};
async function loadStudy(keep){
  const seq=++stSeq;let want=$("stSubj").value;if(!want)try{want=localStorage.getItem("ra_study")||""}catch(e){}
  $("stErr").textContent="";
  let j;try{const r=await fetch("/api/study?subject="+encodeURIComponent(want));j=await r.json();if(!r.ok)throw 0}catch(e){if(seq===stSeq)$("stErr").textContent="Không tải được. Kiểm tra ứng dụng còn chạy hoặc phiên đã hết hạn.";return}
  if(seq!==stSeq)return;
  ST=j;ST.known=new Set(j.progress.known);ST.hidden=new Set(j.progress.hidden);ST.ok=new Set(j.progress.approved);ST.by=new Map(j.cards.map(c=>[c.id,c]));only=null;
  $("stErr").textContent=j.error;
  $("stSubj").innerHTML=j.subjects.map(x=>`<option value="${esc(x)}">${esc(x||"(chung)")}</option>`).join("");$("stSubj").value=j.subject;
  try{localStorage.setItem("ra_study",j.subject)}catch(e){}
  $("stLesson").innerHTML='<option value="">cả môn</option>'+j.lessons.map((x,i)=>`<option value="${i}">${esc(x.doc)}${x.date?" · "+esc(x.date):""}</option>`).join("");
  if(keep){const i=j.lessons.findIndex(x=>x.id===keep);if(i>=0)$("stLesson").value=i}
  drawStudy();
}
const lesson=()=>$("stLesson").value===""?null:ST.lessons[$("stLesson").value];
const vi=c=>ST.progress.fixes[c.id]||c.vi;
const lessonIds=l=>new Set(l.sections.flatMap(s=>s.terms));
function pool(){
  const l=lesson();
  if(stView==="deep")return ST.concepts.filter(c=>!l||c.refs[0].id===l.id);
  const ids=only?only.ids:l?lessonIds(l):null;return ST.cards.filter(c=>!ids||ids.has(c.id));
}
function drawStudy(){
  for(const b of $("stView").children)b.setAttribute("aria-pressed",b.dataset.v===stView);
  $("stMap").hidden=stView!=="map";$("stCards").hidden=stView!=="cards"&&stView!=="deep";$("stList").hidden=stView!=="list";$("stQuiz").hidden=stView!=="quiz";$("stGen").hidden=stView!=="deep";$("fcDir").hidden=stView==="deep";
  if(!ST.lessons.length){for(const k of ["stMap","stCards","stList","stQuiz","stGen"])$(k).hidden=k!=="stMap";$("stMap").innerHTML='<div class="card muted">Môn này chưa có bài nào được tóm tắt. Bấm “Xử lý bài giảng mới” ở tab Hỏi đáp trước.</div>';return}
  if(stView==="map")drawMap();else if(stView==="cards"||stView==="deep"){genStatus();newDeck(false)}else if(stView==="quiz")quizSetup();else drawList();
}
function drawMap(){
  const l=lesson(),chips=ids=>{const v=ids.map(i=>ST.by.get(i)).filter(c=>c&&!ST.hidden.has(c.id));return v.length?'<div class="chips">'+v.slice(0,6).map(c=>`<span lang="ru" title="${esc(vi(c).replace(/[$\\]/g,""))}">${esc(c.ru)}</span>`).join("")+(v.length>6?`<span>+${v.length-6}</span>`:"")+"</div>":""};
  const count=ids=>[...ids].filter(i=>ST.by.has(i)&&!ST.hidden.has(i)).length;
  let nodes,title,sub;
  if(l){
    title=l.doc;sub=l.sections.length+" mục";
    nodes=l.sections.map((s,i)=>`<h3>${esc(s.title)}</h3>${chips(s.terms)}<details><summary>${s.points.length} ý chính</summary><ul>${s.points.map(p=>`<li>${esc(p)}</li>`).join("")}</ul></details><div class="row"><button data-log="${esc(l.doc)}" data-subject="${esc(ST.subject)}" data-at="${Number(s.start)}">Lời giảng ${fmt(s.start)}</button>${count(s.terms)?`<button data-learn="${i}">Học ${count(s.terms)} từ</button>`:""}</div>`);
  }else{
    title=ST.subject||"(chung)";sub=ST.lessons.length+" bài";
    nodes=ST.lessons.map((x,i)=>{const ids=lessonIds(x);return `<h3>${esc(x.doc)}</h3>${x.date?`<div class="muted">${esc(x.date)}</div>`:""}${chips([...ids])}<details><summary>Tổng quan</summary><p>${esc(x.overview||"Chưa có.")}</p></details><div class="row"><button data-open="${i}">Mở sơ đồ bài</button></div>`});
  }
  const live=ST.cards.filter(c=>!ST.hidden.has(c.id)&&(!l||lessonIds(l).has(c.id)));
  $("stMap").innerHTML=`<div class="map"><svg class="links" aria-hidden="true"></svg><div class="hub"><b>${esc(title)}</b>${sub} · ${live.length} từ<br>đã thuộc ${live.filter(c=>ST.known.has(c.id)).length}</div>${nodes.map((h,i)=>`<article class="node" style="--hue:${HUES[i%8]}">${h}</article>`).join("")}</div>`;
  for(const d of $("stMap").querySelectorAll("details"))d.ontoggle=drawLinks;
  drawLinks();
}
function drawLinks(){
  const m=$("stMap").querySelector(".map");if(!m||$("paneStudy").hidden)return;
  const o=m.getBoundingClientRect(),h=m.querySelector(".hub").getBoundingClientRect(),hx=h.left-o.left+h.width/2,hy=h.top-o.top+h.height/2;
  m.querySelector(".links").innerHTML=[...m.querySelectorAll(".node")].map((n,i)=>{
    const r=n.getBoundingClientRect(),left=r.left+r.width/2<h.left,x=(left?r.right:r.left)-o.left,y=r.top-o.top+28,mid=(x+hx)/2;
    return `<path d="M${hx} ${hy}C${mid} ${hy} ${mid} ${y} ${x} ${y}" stroke="${HUES[i%8]}"/>`}).join("");
}
addEventListener("resize",()=>{if(ST&&stView==="map")drawLinks()});addEventListener("scroll",()=>{if(ST&&stView==="map")drawLinks()},{passive:true});
function newDeck(mix){
  const id=deck[pos]?.id;
  deck=pool().filter(c=>!ST.hidden.has(c.id)&&(!$("fcNew").checked||!ST.known.has(c.id)));
  if(mix)for(let i=deck.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[deck[i],deck[j]]=[deck[j],deck[i]]}
  pos=mix?0:Math.max(0,deck.findIndex(c=>c.id===id));flipped=edit=false;drawCard();
}
function drawCard(){
  const all=pool().filter(c=>!ST.hidden.has(c.id)),known=all.filter(c=>ST.known.has(c.id)).length,c=deck[pos];
  const deep=stView==="deep";$("fcAll").hidden=!only||deep;if(only)$("fcAll").textContent="✕ "+only.name;
  $("fcPos").textContent=deck.length?`Thẻ ${pos+1} / ${deck.length}`:"";$("fcKnown").textContent=`Đã thuộc ${known}/${all.length}`;
  $("fcBar").style.width=(all.length?known/all.length*100:0)+"%";
  if(!c){$("fcBox").innerHTML=`<div class="card muted" style="margin-top:14px">${all.length?"Bạn đã thuộc hết các thẻ ở đây.":deep?"Chưa có thẻ khái niệm. Chọn một bài rồi bấm “Tạo thẻ cho bài này”.":"Không có thẻ nào."}</div>`;return}
  if(deep){drawDeep(c);return}
  const front=dir==="ru"?`<b lang="ru">${esc(c.ru)}</b>`:`<b lang="vi">${esc(vi(c))}</b>`,back=dir==="ru"?`<b lang="vi">${esc(vi(c))}</b>`:`<b lang="ru">${esc(c.ru)}</b>`;
  $("fcBox").innerHTML=`<button class="fc" id="fcCard" aria-live="polite">${flipped?front.replace("<b","<span").replace("</b>","</span>")+back+(c.more&&!ST.progress.fixes[c.id]?`<span>${esc(c.more)}</span>`:"")+(ST.progress.fixes[c.id]?"<span>Nghĩa do bạn sửa.</span>":""):front+"<span>Bấm để xem nghĩa</span>"}</button>
  <div class="fcnav"><button id="fcPrev">← Trước</button><button id="fcFlip">Lật</button><button class="primary" id="fcNext">Sau →</button><button id="fcKnow" aria-pressed="${ST.known.has(c.id)}">${ST.known.has(c.id)?"✓ Đã thuộc":"Đánh dấu đã thuộc"}</button></div>
  <div class="fcmore">${c.refs.slice(0,3).map(r=>`<button data-log="${esc(r.doc)}" data-subject="${esc(ST.subject)}" data-at="${Number(r.start)}" title="Mở đầu mục có từ này">${esc(r.doc)} · từ ${fmt(r.start)}</button>`).join("")}<button id="fcEdit">Sửa nghĩa</button><button id="fcHide">Ẩn thẻ</button></div>
  ${edit?`<div class="fcmore"><input id="fcVi" maxlength="300" value="${esc(vi(c))}" aria-label="Nghĩa tiếng Việt" style="flex:1 1 240px"><button class="primary" id="fcSave">Lưu</button>${ST.progress.fixes[c.id]?'<button id="fcReset">Dùng lại nghĩa máy</button>':""}</div>`:""}
  <p class="muted">Phím tắt: ← → chuyển thẻ, Space lật, K đánh dấu đã thuộc.</p>`;
  if(edit)$("fcVi").focus();
}
function drawDeep(c){
  const ok=ST.ok.has(c.id);
  $("fcBox").innerHTML=`<button class="fc${flipped?" long":""}" id="fcCard" aria-live="polite">${flipped?`<span lang="ru">${esc(c.ru)}</span><b lang="vi">${esc(vi(c))}</b><q lang="ru">${esc(c.quote)}</q>`:`<b lang="ru">${esc(c.ru)}</b><span lang="vi">${esc(c.q_vi)}</span><span>Bấm để xem đáp án</span>`}</button>
  <div class="fcnav"><button id="fcPrev">← Trước</button><button id="fcFlip">Lật</button><button class="primary" id="fcNext">Sau →</button><button id="fcKnow" aria-pressed="${ST.known.has(c.id)}">${ST.known.has(c.id)?"✓ Đã thuộc":"Đánh dấu đã thuộc"}</button></div>
  <div class="fcmore"><button id="fcOk" class="${ok?"":"primary"}">${ok?"✓ Đã duyệt, dùng cho quiz":"Duyệt: đáp án đúng"}</button><button data-log="${esc(c.refs[0].doc)}" data-subject="${esc(ST.subject)}" data-at="${Number(c.refs[0].start)}">Lời giảng ${fmt(c.refs[0].start)}</button><button id="fcEdit">Sửa đáp án</button><button id="fcHide">Ẩn thẻ</button></div>
  ${edit?`<div class="fcmore"><textarea id="fcVi" maxlength="2000" rows="4" aria-label="Đáp án" style="flex:1 1 100%">${esc(vi(c))}</textarea><button class="primary" id="fcSave">Lưu</button>${ST.progress.fixes[c.id]?'<button id="fcReset">Dùng lại đáp án máy</button>':""}</div>`:""}
  <p class="muted">${ST.progress.fixes[c.id]?"Đáp án do bạn sửa. ":"Đáp án do máy viết từ lời giảng, có thể sai. "}Phím tắt: ← → chuyển thẻ, Space lật, K đánh dấu đã thuộc.</p>`;
  if(edit)$("fcVi").focus();
}
let genTimer=0;
function genStatus(){
  const l=lesson(),g=ST.gen;$("genGo").disabled=!l||!!genTimer;
  if(genTimer)return;
  let m=!l?"Chọn một bài ở ô “Bài” để tạo thẻ. Ollama viết khoảng 2 câu cho mỗi 10 phút giảng.":l.concepts==null?"Bài này chưa có thẻ.":`Bài này có ${l.concepts} thẻ.`;
  if(l&&g.id===l.id){if(!g.parts)m="Lời giảng ghi được của bài này quá ngắn để tạo thẻ.";else if(g.failed)m+=` ${g.failed}/${g.parts} phần bị lỗi, bấm lại để làm tiếp.`}
  $("genInfo").textContent=m;$("genGo").textContent=l&&l.concepts!=null?"Tạo tiếp phần còn thiếu":"Tạo thẻ cho bài này";
}
$("genGo").onclick=async()=>{
  const l=lesson();if(!l||genTimer)return;$("stErr").textContent="";
  try{const r=await fetch("/api/study/generate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:l.id})});const j=await r.json();if(!r.ok){$("stErr").textContent=j.error||"Không tạo được.";return}}
  catch(e){$("stErr").textContent="Không kết nối được tới app.";return}
  $("genGo").disabled=true;const t0=Date.now(),id=l.id,subj=ST.subject;
  genTimer=setInterval(async()=>{
    $("genInfo").innerHTML='<span class="spin"></span> Ollama đang viết thẻ… '+Math.round((Date.now()-t0)/1000)+" s. Hỏi đáp tạm dừng trong lúc này.";
    let j;try{j=await (await fetch("/api/status")).json()}catch(e){clearInterval(genTimer);genTimer=0;$("stErr").textContent="Mất kết nối hoặc phiên đã hết hạn. Mở lại ứng dụng để xem kết quả.";genStatus();return}
    if(j.job.running||!genTimer)return;
    clearInterval(genTimer);genTimer=0;
    if(ST.subject===subj)await loadStudy(lesson()?.id||id);
    if(j.job.ok===false)$("stErr").textContent="Tạo thẻ bị dừng. Kiểm tra Ollama rồi thử lại.";
  },2000);
};
// ---- Quiz: 4 lựa chọn, đáp án nhiễu lấy từ thẻ khác cùng môn ----
let QZ=null;
const words=s=>s.normalize("NFC").toLowerCase().match(/[\p{L}\d]+/gu)||[];
const same=(a,b)=>{const x=[...new Set(words(a))],y=[...new Set(words(b))];return !x.length||!y.length||x.every(w=>y.includes(w))||y.every(w=>x.includes(w))};
function shuffle(a){a=[...a];for(let i=a.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[a[i],a[j]]=[a[j],a[i]]}return a}
function quizPool(src){const l=lesson();return src==="deep"?ST.concepts.filter(c=>ST.ok.has(c.id)&&!ST.hidden.has(c.id)&&(!l||c.refs[0].id===l.id)):ST.cards.filter(c=>!ST.hidden.has(c.id)&&(!l||lessonIds(l).has(c.id)))}
const quizAll=src=>src==="deep"?ST.concepts.filter(c=>ST.ok.has(c.id)&&!ST.hidden.has(c.id)):ST.cards.filter(c=>!ST.hidden.has(c.id));
function choices(c,all,src){
  const rw=new Set(words(c.ru)),len=vi(c).length,out=[c];
  const cand=shuffle(all).filter(x=>x.id!==c.id).map(x=>({x,s:(src==="deep"?0:words(x.ru).filter(w=>rw.has(w)).length)-Math.abs(vi(x).length-len)/Math.max(len,vi(x).length)})).sort((a,b)=>b.s-a.s);
  for(const {x} of cand){if(out.length===4)break;if(!out.some(o=>same(vi(o),vi(x))))out.push(x)}
  return out.length===4?shuffle(out):null;
}
function quizSetup(){
  QZ=null;const v=quizPool("vocab").length,d=quizPool("deep").length,w=ST.concepts.filter(c=>!ST.ok.has(c.id)&&!ST.hidden.has(c.id)).length;
  $("stQuiz").innerHTML=`<div class="card"><h3 style="margin-top:0">Chọn bộ câu hỏi</h3><div class="row">
  <button class="primary" data-start="ru" ${v?"":"disabled"}>Từ vựng Nga → Việt (${v})</button><button class="primary" data-start="vi" ${v?"":"disabled"}>Từ vựng Việt → Nga (${v})</button><button class="primary" data-start="deep" ${d?"":"disabled"}>Khái niệm đã duyệt (${d})</button>
  <label>Số câu <select id="qzN"><option>10</option><option>20</option><option value="999">tất cả</option></select></label></div>
  <p class="muted">Từ vựng dùng nghĩa máy viết, trừ thẻ bạn đã ẩn hoặc sửa. Khái niệm chỉ dùng thẻ bạn đã duyệt${w?`, còn ${w} thẻ chờ duyệt`:""}. Cần ít nhất 4 đáp án khác nhau trong môn.</p></div>`;
}
function startQuiz(kind,cards){
  const src=kind==="deep"?"deep":"vocab",all=quizAll(src),n=Number($("qzN")?.value||999);
  const qs=shuffle(cards||quizPool(src)).map(c=>({c,opts:choices(c,all,src),pick:-1})).filter(q=>q.opts).slice(0,n);
  if(!qs.length){$("stErr").textContent="Chưa đủ đáp án khác nhau để ra câu hỏi. Cần ít nhất 4 thẻ khác nghĩa trong môn.";return}
  $("stErr").textContent="";QZ={kind,qs,i:0};drawQuiz();
}
function drawQuiz(){
  const {kind,qs,i}=QZ,right=qs.filter(q=>q.pick>=0&&q.opts[q.pick].id===q.c.id).length;
  if(i>=qs.length){
    const miss=qs.filter(q=>q.opts[q.pick].id!==q.c.id);
    $("stQuiz").innerHTML=`<div class="card quiz"><h3>Đúng ${right}/${qs.length} câu</h3>${miss.map(q=>`<div class="miss"><b lang="ru">${esc(q.c.ru)}</b><br>${esc(vi(q.c))}</div>`).join("")}<div class="row" style="margin-top:16px">${miss.length?'<button class="primary" data-again>Làm lại câu sai</button>':""}<button data-setup>Chọn bộ khác</button></div></div>`;return}
  const q=qs[i],done=q.pick>=0,ask=kind==="vi"?vi(q.c):q.c.ru,r=q.c.refs[0];
  $("stQuiz").innerHTML=`<div class="meter"><i style="width:${i/qs.length*100}%"></i></div><div class="fcinfo"><span>Câu ${i+1}/${qs.length}</span><span>Đúng ${right}</span></div>
  <div class="card quiz" style="margin-top:14px"><h3 lang="${kind==="vi"?"vi":"ru"}">${esc(ask)}</h3>${kind==="deep"&&q.c.q_vi?`<p class="muted">${esc(q.c.q_vi)}</p>`:""}
  ${q.opts.map((o,k)=>`<button class="opt${done?(o.id===q.c.id?" good":k===q.pick?" bad":""):""}" data-opt="${k}" ${done?"disabled":""}><i>${k+1}</i><span>${esc(kind==="vi"?o.ru:vi(o))}</span></button>`).join("")}
  ${done?`<p role="status">${q.opts[q.pick].id===q.c.id?"✓ Đúng.":"✗ Chưa đúng. Đáp án đúng được tô xanh."} ${kind!=="deep"&&q.c.more&&!ST.progress.fixes[q.c.id]?esc(q.c.more):""}</p>${q.c.quote?`<p class="muted" lang="ru">«${esc(q.c.quote)}»</p>`:""}<div class="row"><button class="primary" data-next>${i+1<qs.length?"Câu sau →":"Xem kết quả"}</button><button data-log="${esc(r.doc)}" data-subject="${esc(ST.subject)}" data-at="${Number(r.start)}">Lời giảng ${fmt(r.start)}</button><button data-wrong>Đáp án máy sai: ẩn thẻ</button></div>`:""}</div>`;
}
$("stQuiz").onclick=async e=>{
  const b=e.target.closest("button");if(!b)return;const d=b.dataset;
  if(d.start)startQuiz(d.start);else if("setup" in d)quizSetup();
  else if("again" in d)startQuiz(QZ.kind,QZ.qs.filter(q=>q.opts[q.pick].id!==q.c.id).map(q=>q.c));
  else if(d.opt!=null&&QZ){QZ.qs[QZ.i].pick=Number(d.opt);drawQuiz()}
  else if("next" in d&&QZ){QZ.i++;drawQuiz()}
  else if("wrong" in d&&QZ){const z=QZ;if(await mark(z.qs[z.i].c.id,"hide")&&QZ===z){z.qs.splice(z.i,1);if(z.qs.length)drawQuiz();else quizSetup()}}
};
document.addEventListener("keydown",e=>{
  if($("paneStudy").hidden||stView!=="quiz"||!QZ||QZ.i>=QZ.qs.length||e.ctrlKey||e.altKey||e.metaKey||e.target.closest("input,select,textarea,dialog"))return;
  const q=QZ.qs[QZ.i];
  if(q.pick<0&&"1234".includes(e.key)&&e.key){q.pick=Number(e.key)-1;drawQuiz()}
  else if(q.pick>=0&&e.key==="Enter"&&!e.target.closest("button")){QZ.i++;drawQuiz()}
});
async function mark(id,action,vi){
  $("stErr").textContent="";
  try{const r=await fetch("/api/study/mark",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id,action,vi:vi||""})});const j=await r.json();
    if(!r.ok){$("stErr").textContent=j.error||"Không lưu được.";return false}
    ST.progress=j;ST.known=new Set(j.known);ST.hidden=new Set(j.hidden);ST.ok=new Set(j.approved);return true;
  }catch(e){$("stErr").textContent="Không lưu được: mất kết nối hoặc phiên đã hết hạn.";return false}
}
const go=n=>{if(deck.length){pos=(pos+n+deck.length)%deck.length;flipped=edit=false;drawCard()}};
const flip=()=>{if(deck.length){flipped=!flipped;drawCard()}};
async function know(){const c=deck[pos];if(c&&await mark(c.id,ST.known.has(c.id)?"unknown":"known"))drawCard()}
$("fcBox").onclick=async e=>{
  const c=deck[pos],id=e.target.closest("button")?.id;if(!c||!id)return;
  if(id==="fcCard"||id==="fcFlip")flip();else if(id==="fcPrev")go(-1);else if(id==="fcNext")go(1);else if(id==="fcKnow")know();
  else if(id==="fcOk"){if(await mark(c.id,ST.ok.has(c.id)?"unapprove":"approve"))drawCard()}
  else if(id==="fcEdit"){edit=!edit;drawCard()}
  else if(id==="fcSave"){const v=$("fcVi").value;if(await mark(c.id,"fix",v)){edit=false;flipped=true;drawCard()}}
  else if(id==="fcReset"){if(await mark(c.id,"fix","")){edit=false;drawCard()}}
  else if(id==="fcHide"&&await mark(c.id,"hide")){deck.splice(pos,1);if(pos>=deck.length)pos=0;flipped=edit=false;drawCard()}
};
document.addEventListener("keydown",e=>{
  if($("paneStudy").hidden||(stView!=="cards"&&stView!=="deep")||!ST||e.ctrlKey||e.altKey||e.metaKey||e.target.closest("input,select,textarea,dialog"))return;
  const f={ArrowLeft:()=>go(-1),ArrowRight:()=>go(1)," ":flip,k:know,K:know}[e.key];
  if(f&&!(e.key===" "&&e.target.closest("#fcBox button")&&e.target.id!=="fcCard")){e.preventDefault();f()}
});
function drawList(){
  const v=pool();
  $("stList").innerHTML=`<div class="fcinfo" style="margin-bottom:8px"><span>${v.length} từ · ${v.filter(c=>ST.hidden.has(c.id)).length} đang ẩn</span></div><div class="vlist">`+v.map(c=>{const h=ST.hidden.has(c.id);return `<b lang="ru"${h?' class="muted"':""}>${ST.known.has(c.id)?"✓ ":""}${esc(c.ru)}</b><span${h?' class="muted"':""}>${esc(vi(c))}</span><span><button data-vis="${c.id}">${h?"Hiện lại":"Ẩn"}</button></span>`}).join("")+"</div>";
}
$("stList").onclick=async e=>{const id=e.target.dataset.vis;if(id&&await mark(id,ST.hidden.has(id)?"show":"hide"))drawList()};
$("stView").onclick=e=>{const v=e.target.dataset.v;if(v&&ST){stView=v;only=null;drawStudy()}};
$("stSubj").onchange=()=>{$("stLesson").value="";QZ=null;loadStudy()};
$("stLesson").onchange=()=>{only=null;drawStudy()};
$("stMap").onclick=e=>{
  const o=e.target.dataset.open,n=e.target.dataset.learn;
  if(o!=null){$("stLesson").value=o;drawMap();$("paneStudy").scrollIntoView()}
  if(n!=null){const s=lesson().sections[n];only={ids:new Set(s.terms),name:s.title};stView="cards";drawStudy();$("paneStudy").scrollIntoView()}
};
$("fcDir").onclick=e=>{const d=e.target.dataset.d;if(!d)return;dir=d;for(const b of $("fcDir").children)b.setAttribute("aria-pressed",b===e.target);flipped=false;drawCard()};
$("fcMix").onclick=()=>newDeck(true);$("fcNew").onchange=()=>newDeck(false);$("fcAll").onclick=()=>{only=null;newDeck(false)};
async function loadTasks(){
  const p=new URLSearchParams({subject:$("tSubj").value,status:$("tStatus").value,due:$("tDue").value,completion:$("tComp").value});
  try{const j=await (await fetch("/api/assignments?"+p)).json();TASKS=j.tasks||[];REVIEWED=j.reviewed||[];
    const subs=[...new Set($("subj").innerHTML.match(/<option>([^<]*)<\/option>/g)?.map(x=>x.replace(/<\/?option>/g,""))||[])],cur=$("tSubj").value;
    $("tSubj").innerHTML='<option value="__all__">tất cả các môn</option>'+subs.map(x=>`<option>${x}</option>`).join("");$("tSubj").value=[...$("tSubj").options].some(o=>o.value===cur)?cur:"__all__";
    const di=j.date_issues||[];
    $("tDates").innerHTML=di.length?`<details class="all" style="margin-top:8px"><summary>${di.length} bài chưa xác định được ngày (hạn của các bài này không được quy đổi)</summary>${di.map(d=>`<div class="item">${esc(d.doc)} — ${d.status==="conflict"?`tên file ${esc(d.candidates.filename)} ≠ ghi âm ${esc(d.candidates.recorded)}`:"không có ngày"}</div>`).join("")}<div class="muted">Khai ngày đúng trong <code>data\\lecture_dates.json</code>, ví dụ {"11. 11 динамика": "2026-11-11"}, rồi bấm Quét lại.</div></details>`:"";
    renderTasks()}catch(e){$("tList").textContent="Không tải được danh sách."}}
function renderTasks(){
  if(!TASKS.length){$("tList").innerHTML='<span class="muted">Chưa có nhiệm vụ nào. Bấm “Quét lại bài giảng”.</span>';return}
  const byLec={};for(const t of TASKS)(byLec[t.lecture_id||"(không rõ bài)"]??=[]).push(t);
  let s="";
  for(const [lec,ts] of Object.entries(byLec)){
    const rv=REVIEWED.includes(lec);
    s+=`<div style="margin:14px 0 4px;font-weight:600">${esc(lec)} <span class="muted">${esc(ts[0].subject||"")} · ngày bài ${esc(ts[0].lecture_date||"?")}</span>
      <button data-rev="${esc(lec)}" data-on="${rv?0:1}" style="font-size:12px;padding:2px 8px;margin-left:6px">${rv?"✓ đã duyệt xong bài này":"Đánh dấu đã duyệt xong bài"}</button></div>`;
    for(const t of ts){
      const u=UST[t.user_status]||["",t.user_status];
      const due=t.deadline_date?(t.deadline_precision==="week"&&t.deadline_end?`tuần ${esc(t.deadline_date)} → ${esc(t.deadline_end)}`:esc(t.deadline_date)):(t.deadline_raw?`chưa quy đổi «${esc(t.deadline_raw)}»`:"không nêu hạn");
      const links=(t.links||[]).map(l=>`${REL[l.relation]||l.relation} một mục khác${l.detail&&l.detail.from?` (${esc(l.detail.from)} → ${esc(l.detail.to)})`:""}`).join("; ");
      s+=`<div class="task ${t.completion==="done"?"done":""} ${t.user_status==="rejected"?"rejected":""}" data-id="${esc(t.id)}">
        <h3><span class="tag ${u[0]}">${u[1]}</span>${esc(t.title)}</h3>
        <div class="meta">${esc(CAT[t.category]||t.category||"")} · ${esc(OBL[t.obligation]||"")} · hạn: <b>${due}</b>${t.deadline_basis?` <span title="${esc(t.deadline_basis)}">ⓘ</span>`:""} · bằng chứng: ${esc(t.evidence_status||"")}${t.origin==="manual"?" · bạn tự thêm":""}</div>
        <div style="margin-top:4px">${esc(t.description_vi||"")}</div>
        ${t.quote_ru?`<div class="ru">«${esc(t.quote_ru)}»</div>`:""}
        ${links?`<div class="meta" style="margin-top:4px">⚠ ${links}</div>`:""}
        ${EDIT.has(t.id)?`<div class="edit"><input data-f="title" value="${esc(t.title)}"><textarea data-f="description_vi">${esc(t.description_vi||"")}</textarea>
          <label>Hạn <input type="date" data-f="deadline_date" value="${esc(t.deadline_date||"")}"></label>
          <label>Mức <select data-f="obligation">${Object.entries(OBL).map(([k,v])=>`<option value="${k}" ${k===t.obligation?"selected":""}>${v}</option>`).join("")}</select></label>
          <button data-act="save">Lưu sửa</button><button data-act="cancel">Huỷ</button></div>`:""}
        <div class="acts">${t.audio&&t.ts_start!=null?`<button data-play="${esc(t.audio)}" data-start="${t.ts_start}" data-label="${esc(lec)}">Nghe từ ${fmt(t.ts_start)}</button>`:""}
          ${t.user_status!=="confirmed"&&t.user_status!=="edited"?`<button data-act="confirm">Xác nhận</button>`:""}
          ${t.user_status!=="rejected"?`<button data-act="reject">Từ chối</button>`:`<button data-act="reset">Bỏ từ chối</button>`}
          <button data-act="edit">Sửa</button>
          ${t.completion==="done"?`<button data-act="reopen">Mở lại</button>`:`<button data-act="done">Đánh dấu hoàn thành</button>`}
          <button data-act="hist">Lịch sử</button></div><div class="hist-out muted"></div></div>`}}
  $("tList").innerHTML=s}
async function tPost(path,body){const r=await fetch("/api/assignments/"+path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const j=await r.json().catch(()=>({}));if(!r.ok||j.error){$("tErr").textContent=j.error||("Lỗi "+r.status);return null}$("tErr").textContent="";return j}
$("tList").addEventListener("click",async e=>{
  const rv=e.target.closest("[data-rev]");if(rv){if(await tPost("reviewed",{lecture_id:rv.dataset.rev,reviewed:rv.dataset.on==="1"}))loadTasks();return}
  const b=e.target.closest("[data-act]");if(!b)return;const card=b.closest(".task"),id=card.dataset.id,a=b.dataset.act;
  if(a==="edit"){EDIT.add(id);renderTasks();return}if(a==="cancel"){EDIT.delete(id);renderTasks();return}
  if(a==="hist"){const h=await (await fetch("/api/assignments/history?id="+id)).json();card.querySelector(".hist-out").innerHTML=(Array.isArray(h)?h:[]).map(x=>`${esc(x.time)} · ${esc(x.kind)}`).join("<br>");return}
  if(a==="save"){const f={};card.querySelectorAll("[data-f]").forEach(x=>f[x.dataset.f]=x.value);if(!f.deadline_date)delete f.deadline_date;
    if(await tPost("update",{id,action:"edit",fields:f})){EDIT.delete(id);loadTasks()}return}
  if(await tPost("update",{id,action:a}))loadTasks()});
["tSubj","tStatus","tDue","tComp"].forEach(k=>$(k).onchange=loadTasks);
$("tScan").onclick=async()=>{await tPost("scan",{});$("tList").innerHTML='<span class="spin"></span> Đang quét… (tiến độ ở khung bên phải)';setTimeout(loadTasks,4000)};
$("tAddOpen").onclick=()=>{$("tAdd").hidden=!$("tAdd").hidden};
$("tAddSave").onclick=async()=>{const s=$("tSubj").value;
  if(await tPost("add",{title:$("tAddTitle").value,lecture_id:$("tAddLec").value,deadline_date:$("tAddDue").value||null,description_vi:$("tAddDesc").value,subject:s==="__all__"?"":s})){$("tAdd").hidden=true;$("tAddTitle").value="";loadTasks()}};

</script></body></html>
"""


class Server(ThreadingHTTPServer):
    """Mỗi cổng chỉ một bản. http.server bật SO_REUSEADDR: trên Windows điều đó cho HAI tiến trình cùng nghe một cổng,
    trang mới có thể bị bản cũ trả lời -> "phiên hết hạn"."""
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    global BOOT_DEADLINE
    try:
        srv = Server((HOST, PORT), H)
    except OSError:
        sys.exit(f"Cổng {PORT} đang được dùng. Trợ lý có thể đang mở ở cửa sổ khác: đóng cửa sổ đó rồi mở lại.")
    BOOT_DEADLINE = time.monotonic() + 120
    url = f"http://{HOST}:{PORT}/"
    print(f"Trợ lý bài giảng đang chạy: {url}")
    print("Phiên riêng tư 30 phút. Khởi động lại để mở phiên mới.")
    print("Đóng cửa sổ này (hoặc Ctrl+C) để tắt.")
    threading.Thread(target=auto_loop, daemon=True).start()
    if settings().get("auto_process"):
        print("Tự xử lý ghi âm mới: BẬT (thả file vào data\\lectures\\<môn>, tắt bằng ô trên web).")
    if "--no-browser" in sys.argv:
        print("Chế độ không mở trình duyệt: API khóa, chỉ xử lý nền.")
    else:
        threading.Timer(1.0, lambda: webbrowser.open(url + "open#" + BOOT)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
