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
import lecture_dates  # noqa: E402
import progress  # noqa: E402
import integrity  # noqa: E402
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
JOB = {"running": False, "name": "", "log": [], "started": 0.0, "ok": None, "lesson": ""}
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
    dt = rag.hit_date(c)
    d["date"] = rag.fmt_date(dt) if dt else ""
    d["date_status"] = c.get("date_status", "")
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
    """Nuốt chữ in ra khi chạy nền: có thể chứa tên bài hay nội dung. Web chỉ nhận tiến độ dạng số (progress.py)."""

    def __init__(self, orig):
        self.orig = orig

    def write(self, s):
        return len(s)

    def flush(self):
        try:
            self.orig.flush()
        except Exception:
            pass


def _on_progress(step: str, line: str) -> None:
    if not JOB["running"]:
        return
    if step == "lesson":
        JOB["lesson"] = line
        JOB["log"][:] = [line]
    else:
        JOB["log"][:] = [x for x in (JOB["lesson"], line) if x]


progress.SINK = _on_progress
_JOB_LOCK = threading.Lock()


def run_job(name: str, fn) -> bool:
    with _JOB_LOCK:                  # bấm 2 lần liền: chỉ 1 việc được chạy (trước đây có thể chạy chồng)
        if JOB["running"]:
            return False
        JOB.update(running=True, name=name, log=["Đang xử lý cục bộ…"], started=time.time(), ok=None, lesson="")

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
        except rag.ExcludeError as e:                    # thông báo cố định, không chứa nội dung tệp
            JOB["log"].append(str(e))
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


def job_lectures(subject: str, lang: str, pending: list[Path] | None = None):
    import argparse
    lec = DATA / "lectures"
    exts = {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac", ".wma", ".mp4", ".mkv", ".webm", ".mov"}
    # Watcher đã lọc tệp chưa chép xong. Không quét lại cả kho khi có một bài mới.
    candidates = lec.rglob("*") if pending is None else pending
    files = sorted(p for p in candidates if p.is_relative_to(lec) and p.is_file() and p.suffix.lower() in exts)
    a = argparse.Namespace(
        out=str(DATA / "lecture_out"), subject=subject, lang=lang, model="large-v3", device="auto",
        compute_type="auto", beam_size=None, threads=0, model_dir=os.environ.get("LECTURE_TOOL_MODEL_DIR"),
        prompt=None, terms=None, keywords=30, llm="ollama", llm_model=None, chunk_min=10, chunk_chars=12000,
        force=False, batch_size=8, normalize=False, no_vad=False, vad_threshold=0.25, no_preemph=False,
        strict_conf=False)
    failed = False
    for i, p in enumerate(files, 1):
        progress.report("lesson", i, len(files))
        try:
            rag.checked_source(DATA, p.relative_to(DATA))
            lt.process(p, a)
        except Exception as e:
            failed = True
            print(f"[!] Lỗi với bài {i}: {type(e).__name__}")
    lt._MODEL_CACHE.clear()          # trả VRAM cho Ollama
    JOB["lesson"] = ""
    if settings().get("assignments_auto", True):         # v2.15: quét yêu cầu của giảng viên (luật, vài giây)
        try:
            assignments.scan(DATA)
        except Exception as e:
            failed = True
            print(f"[!] Quét nhiệm vụ lỗi: {type(e).__name__}")
    job_index()
    if failed:
        raise RuntimeError("Một phần công việc chưa hoàn tất. Các bài đã xong vẫn được giữ.")


def process_manual(subject: str, lang: str) -> None:
    import watch
    if not watch.take_lock(DATA):
        raise RuntimeError("Đang có tiến trình khác xử lý bài giảng.")
    try:
        job_lectures(subject, lang)
    finally:
        watch.release_lock(DATA)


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
RETRY_JOB = "Phiên âm lại một đoạn"


def lesson_audio(key: str) -> Path | None:
    """Ghi âm của đúng bài này: ưu tiên thư mục môn của bài, vì hai môn có thể có bài trùng tên."""
    p = transcript._files(DATA).get(key)
    if not p:
        return None
    subj, name = transcript._subject(key), transcript._meta(p).get("audio")
    if isinstance(name, str) and name:
        a = safe_under(DATA / "lectures", f"{subj}/{name}" if subj else name)
        if a:
            return a
    return audio_for(transcript._stem(p))


def job_retry(key: str, start: float, end: float) -> None:
    import retranscribe
    p, a = transcript._files(DATA)[key], lesson_audio(key)
    retranscribe.run(p, a, start, end, transcript._meta(p).get("duration"))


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
                    job_lectures("Строительная механика", "vi", pending=new)
                finally:
                    watch.release_lock(DATA)
            if run_job(f"Tự xử lý ghi âm mới ({len(new)} bài)", work):
                AUTO["last"] = time.strftime("%H:%M")
            else:
                watch.release_lock(DATA)
        except Exception as e:
            print(f"(tự xử lý: {type(e).__name__})")


def job_exam(subject: str):
    import exam
    exam.run(subject, 2, DATA, INDEX)


def _task_step(msg: str) -> None:
    m = re.match(r"\s*\[(\d+)/(\d+)\]", msg)             # chỉ lấy hai con số, không lấy tên bước
    if m:
        progress.report("task", int(m[1]), int(m[2]))


def job_task(name: str, subject: str | None, check: bool):
    res = rag.analyze_task(INDEX, DATA, name, subject=subject, check=check, progress=_task_step)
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
            docs, dates = {}, lecture_dates.book(DATA)
            try:
                out, exclude_error = rag.excluded_names(DATA), ""
            except rag.ExcludeError as e:
                out, exclude_error = set(), str(e)
            hidden = set()
            if loaded:
                for c in loaded[1]:
                    file = c.get("file", "")
                    if out and (file in hidden or rag.matched_exclusion(out, file)):
                        hidden.add(file)
                        continue
                    key = (rag.subject_of(file), c["kind"], c["doc"])
                    docs.setdefault(key, [0, file])[0] += 1

            def when(kind, doc, file):
                if kind not in rag.DATED_KINDS:
                    return {"date": "", "date_status": ""}
                r = dates.info(doc, file)
                return {"date": rag.fmt_date(date.fromisoformat(r["date"])) if r["date"] else "", "date_status": r["status"]}
            return self._json({
                "index": bool(loaded), "built_at": loaded[0].get("built_at") if loaded else None,
                "chunks": len(loaded[1]) if loaded else 0,
                "docs": [{"subject": sj, "kind": k, "doc": d, "n": n, **when(k, d, file)}
                         for (sj, k, d), (n, file) in sorted(docs.items())],
                "excluded": len(hidden), "exclude_error": exclude_error,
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
        if path == "/api/dates":
            return self._json(lecture_dates.book(DATA).rows)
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
        if path == "/api/study/check":
            subj = str((urllib.parse.parse_qs(u.query).get("subject") or [""])[0])
            return self._json(study.checks(DATA, subj) if subj in study.subjects(DATA) else {})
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
        if u.path == "/api/dates":
            try:
                return self._json(lecture_dates.declare(DATA, body.get("id"), body.get("date")))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            except OSError:
                return self._json({"error": "Không lưu được ngày. Kiểm tra data\\lecture_dates.json; tệp cũ được giữ nguyên."}, 409)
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
        if u.path == "/api/transcript/review":
            try:
                return self._transcript_json(transcript.save_review(DATA, body.get("id"), body))
            except LookupError:
                return self._json({"error": "Không có bài này."}, 404)
            except json.JSONDecodeError:
                return self._json({"error": "Tệp bản sửa bị hỏng nên không ghi thêm. Tệp cũ được giữ nguyên."}, 409)
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            except OSError:
                return self._json({"error": "Không lưu được bản sửa. Tệp cũ được giữ nguyên."}, 409)
        if u.path == "/api/transcript/retry":
            import retranscribe
            key = body.get("id")
            p = transcript._files(DATA).get(key) if isinstance(key, str) else None
            if not p or not lesson_audio(key):
                return self._json({"error": "Không tìm thấy bài hoặc bản ghi âm."}, 404)
            try:
                start, end = retranscribe.check_span(body.get("start"), body.get("end"), transcript._meta(p).get("duration"))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            ok = run_job(RETRY_JOB, lambda: job_retry(key, start, end))
            return self._json({"started": True} if ok else {"error": f"Đang bận: {JOB['name']}."}, 200 if ok else 409)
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
            ok = run_job("Phiên âm + tóm tắt bài mới", lambda: process_manual(subject, lang))
            return self._json({"started": ok, "busy": not ok})
        self._send(404, b"not found", "text/plain")

    def _transcript(self, key: str):
        d = transcript.load(DATA, key)
        if not d:
            return self._json({"error": "Không có bài này."}, 404)
        return self._transcript_json(d)

    def _transcript_json(self, d: dict):
        key, a = d["id"], lesson_audio(d["id"])
        mine = JOB["name"] == TRANSLATE_JOB and transcript.STATE["id"] == key
        return self._json(d | {"audio": audio_url(a) if a else "", "busy": JOB["running"],
                               "labels": integrity.LABEL, "retry": JOB["running"] and JOB["name"] == RETRY_JOB,
                               "retry_failed": JOB["name"] == RETRY_JOB and JOB["ok"] is False,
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
        except rag.ExcludeError as e:
            return self._json({"error": str(e)}, 409)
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
            "timings": res.get("timings", {}), "date_filter": res.get("date_filter"),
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
# Ghép trang ngay khi khởi động. Tên cố định, không mở route phục vụ tệp.
def _page() -> str:
    ui = Path(__file__).resolve().parent / "ui"
    html = (ui / "index.html").read_text("utf-8")
    css = (ui / "style.css").read_text("utf-8")
    scripts = ("core", "reader", "math", "study", "quiz", "dates")
    js = "".join((ui / (name + ".js")).read_text("utf-8") for name in scripts)
    return html.replace("@@STYLE@@", css).replace("@@SCRIPT@@", js)


PAGE = _page()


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
