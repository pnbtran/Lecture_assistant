"""One private lecture per authenticated local session. No background sends."""
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import re
import secrets
import threading
import time
from types import SimpleNamespace

import claude_optin as api
import lecture_tool as lt


class KeyBinding:
    """Ràng buộc lượt duyệt với ĐÚNG khóa API có lúc xem trước (để phát hiện khóa bị đổi/gỡ trước khi gửi).

    Không băm, không sao chép khóa: chỉ giữ tham chiếu tới chuỗi đã có sẵn trong os.environ của tiến trình này
    (trước đây là SHA-256 của khóa — CodeQL py/weak-sensitive-data-hashing). So khớp thời gian hằng.
    Không in ra được (repr che), không pickle/deepcopy/JSON được; sau một lần so khớp thì BỎ tham chiếu (`forget`).
    Giới hạn: bỏ tham chiếu KHÔNG xoá trắng bộ nhớ (chuỗi Python bất biến, khóa vẫn còn trong os.environ);
    `same_secret` tạo bytes tạm khi so. Không có xoá trắng bộ nhớ an toàn (secure zeroization).
    """
    __slots__ = ("_key",)

    def __init__(self, key):
        if not api.valid_key(key):          # rỗng / sai kiểu / ngoài ASCII / có khoảng trắng -> không duyệt được
            raise PermissionError()
        self._key = key

    def matches(self, key) -> bool:
        return api.same_secret(self._key, key)

    def forget(self):
        self._key = None

    def __repr__(self):
        return "KeyBinding(<redacted>)"

    __str__ = __repr__

    def __reduce_ex__(self, protocol):
        raise TypeError("KeyBinding không được tuần tự hoá")

    def __deepcopy__(self, memo):
        raise TypeError("KeyBinding không được sao chép")

    def __copy__(self):
        raise TypeError("KeyBinding không được sao chép")


def _same(a, b) -> bool:
    """So chuỗi thời gian hằng (dùng chung claude_optin.same_secret); sai kiểu/rỗng -> False, không ném lỗi."""
    return api.same_secret(a, b)


@dataclass
class Review:
    session: str
    source: Path
    folder: Path
    model: str
    lang: str
    chunks: list
    notes: list = field(default_factory=list)
    text: str = ""
    body: str = ""
    task: str = ""
    ticket: str = ""
    code: str = ""
    deadline: float = 0.0
    credential: KeyBinding | None = field(default=None, repr=False, compare=False)


def drop_key(review):
    """Huỷ ràng buộc khóa của một lượt duyệt đã kết thúc (hết hạn / huỷ)."""
    if review is not None and review.credential is not None:
        review.credential.forget()
        review.credential = None


def audit(review, status):
    api.record(review.task, "private", status, actor="local-web")


def catalog(data, extensions):
    root = data / "lectures"
    if data.is_symlink() or data.is_junction() or root.is_symlink() or root.is_junction():
        raise PermissionError()
    result = {}
    for base, dirs, names in os.walk(root, followlinks=False):
        base = Path(base)
        dirs[:] = [d for d in dirs if not d.startswith(".") and not (base/d).is_symlink()
                   and not (base/d).is_junction()]
        for name in names:
            path = base / name
            if name.startswith((".", "~")) or path.suffix.lower() not in extensions:
                continue
            try:
                path = api.source_file(path, private=True)
            except (OSError, ValueError):
                continue
            label = path.relative_to(root).as_posix()
            stat = path.stat()
            identity = f"{label}|{stat.st_dev}|{stat.st_ino}|{stat.st_size}|{stat.st_mtime_ns}"
            result[hashlib.sha256(identity.encode()).hexdigest()] = (label, path)
    return result


def transcribe(source, folder):
    model_dir = os.getenv("LECTURE_TOOL_MODEL_DIR")
    if model_dir:
        path = Path(model_dir)
        if path.drive.startswith("\\\\") or str(path).startswith(("\\", "//")):
            raise PermissionError()
        if os.name == "nt":
            import ctypes
            if ctypes.windll.kernel32.GetDriveTypeW(path.absolute().anchor) != 3:
                raise PermissionError()
    args = SimpleNamespace(claude_data="private", model="large-v3", device="auto",
                           compute_type="auto", threads=0, model_dir=model_dir, force=False,
                           prompt=None, terms=None, beam_size=None, batch_size=8)
    try:
        segments, _ = lt.transcribe(source, folder, args)
    finally:
        lt._MODEL_CACHE.clear()
    return [x["text"] for x in lt.make_chunks(lt.make_paragraphs(segments), 600, 12000)]


class WebReview:
    def __init__(self):
        self.lock = threading.Lock()
        self.current = self.timer = None

    def clear(self):
        if self.timer:
            self.timer.cancel()
        self.timer = self.current = None

    def expire(self, ticket):
        with self.lock:
            if self.current and self.current.ticket == ticket:
                pending = self.current
                self.clear()
                drop_key(pending)
                try:
                    audit(pending, "expired")
                except OSError:
                    pass

    def preview(self, r, expires):
        total = len(r.chunks)
        i = len(r.notes)
        if not r.text:
            r.text = r.chunks[i] if i < total else "\n\n".join(r.notes)
        r.body = api.private_payload(r.source, r.model, r.text, r.lang)
        r.task = secrets.token_hex(10)
        r.ticket = secrets.token_urlsafe(32)
        previous = r.code
        while r.code == previous:
            r.code = f"{secrets.randbelow(1000000):06d}"
        drop_key(r)                                                       # lượt xem trước cũ (sau khi che chữ)
        now = time.monotonic()
        ttl = min(120.0, expires - now)       # tính trực tiếp: tránh sai số (now+120)-now > 120
        r.deadline = now + ttl
        if ttl < 1:
            raise PermissionError()
        r.credential = KeyBinding(os.environ.get("ANTHROPIC_API_KEY"))   # tạo SAU mọi bước có thể lỗi
        self.current = r
        self.timer = threading.Timer(ttl, self.expire, args=(r.ticket,))
        self.timer.daemon = True
        self.timer.start()
        return {"state":"review", "ticket":r.ticket, "code":r.code, "preview":r.body,
                "stage":f"Đoạn {i+1}/{total}" if i < total else "Tổng hợp toàn bài",
                "model":r.model, "ttl":ttl, "run":r.folder.name}

    def handle(self, action, body, *, session, expires, data, extensions, model_lock):
        # Reject concurrent clicks instead of queuing a second authorization.
        if not self.lock.acquire(blocking=False):
            return {"error":"Đang xử lý một yêu cầu. Không gửi lại."}, 409
        consumed = None              # lượt duyệt đã bị tiêu vé trong lần gọi này -> huỷ ràng buộc khóa ở finally
        try:
            now = time.monotonic()
            if not session or now >= expires:
                return {"error":"Phiên đã hết hạn."}, 403
            if self.current and now >= self.current.deadline:
                old = self.current
                self.clear()
                drop_key(old)
                audit(old, "expired")
            if action == "files" and not body:
                files = catalog(data, extensions)
                return {"files":sorted([{"id":i,"name":x[0]} for i,x in files.items()],
                                       key=lambda x:x["name"].casefold()),
                        "configured":api.valid_key(os.getenv("ANTHROPIC_API_KEY"))}, 200
            if action == "prepare":
                if self.current:
                    return {"error":"Còn một lượt đang chờ duyệt. Hãy hủy hoặc chờ hết hạn."}, 409
                if (set(body) != {"file","model","lang"} or not all(type(x) is str for x in body.values())
                        or not re.fullmatch(r"claude-[a-z0-9.-]{1,100}", body["model"])
                        or body["lang"] not in ("vi","ru") or not api.valid_key(os.getenv("ANTHROPIC_API_KEY"))):
                    return {"error":"Kiểm tra tệp, ID model Claude và cấu hình khóa trên máy."}, 400
                if not model_lock.acquire(blocking=False):
                    return {"error":"Máy đang xử lý tác vụ khác. Hãy chờ tác vụ kết thúc."}, 409
                try:
                    _, source = catalog(data, extensions)[body["file"]]
                    folder = api.private_folder()
                    chunks = transcribe(source, folder)
                finally:
                    model_lock.release()
                if not chunks:
                    return {"error":"Không có lời giảng để tóm tắt."}, 422
                return self.preview(Review(session, source, folder, body["model"], body["lang"], chunks), expires), 200

            r = self.current
            if (not r or not _same(r.session, session) or not _same(r.ticket, body.get("ticket"))):
                return {"error":"Lượt duyệt đã hết hạn hoặc không hợp lệ."}, 409
            self.clear()  # Consume the ticket before any I/O, including an attempted send.
            consumed = r
            if action == "cancel":
                drop_key(r)
                audit(r, "denied")
                return {"state":"cancelled"}, 200
            if action == "redact" and set(body) == {"ticket","phrase"}:
                phrase = body["phrase"]
                if isinstance(phrase,str) and phrase.strip() and phrase in r.text:
                    audit(r,"edited")
                    r.text = r.text.replace(phrase,"[đã ẩn]")
                    return self.preview(r, expires), 200
                audit(r,"denied")
                return {"error":"Không tìm thấy cụm cần che trong lời giảng. Đã hủy lượt."}, 400
            key = os.getenv("ANTHROPIC_API_KEY", "")
            binding, r.credential = r.credential, None      # mỗi ràng buộc khóa chỉ được so MỘT lần
            key_ok = binding is not None and binding.matches(key)
            if binding is not None:
                binding.forget()
            if (action != "confirm" or set(body) != {"ticket","code","consent","digest"}
                    or not key_ok
                    or body["consent"] is not True or not _same(body["code"], r.code)
                    or not _same(body["digest"], hashlib.sha256(r.body.encode("utf8")).hexdigest())
                    or api.private_payload(r.source,r.model,r.text,r.lang) != r.body):
                audit(r, "denied")
                return {"error":"Xác nhận không khớp. Đã hủy lượt."}, 403
            deadline = min(r.deadline, expires)
            audit(r,"approved")
            try:
                if time.monotonic() >= deadline or not _same(os.getenv("ANTHROPIC_API_KEY"), key):
                    audit(r, "invalidated")
                    return {"error":"Quyền gửi đã hết hiệu lực."}, 403
                note = api.send(r.body.encode("utf8"), key, deadline=deadline)
            except Exception:
                audit(r,"failed")
                return {"error":"Yêu cầu không hoàn tất. Có thể Claude đã nhận dữ liệu. Không tự gửi lại."}, 502
            audit(r,"completed")
            if not note.strip() or key in note:
                return {"error":"Phản hồi không thể hiển thị an toàn."}, 502
            if len(r.notes) < len(r.chunks):
                r.notes.append(note)
                with (r.folder / f"part-{len(r.notes):04d}.txt").open("x",encoding="utf8") as f:
                    f.write(note)
                if len(r.chunks) > 1:
                    if time.monotonic() >= expires:
                        return {"error":"Phiên đã hết hạn. Đã lưu phần hoàn tất tại máy."}, 403
                    r.text = ""
                    return self.preview(r,expires), 200
            with (r.folder / "summary.txt").open("x",encoding="utf8") as f:
                f.write(note)
            if time.monotonic() >= expires:
                return {"error":"Phiên đã hết hạn. Đã lưu tại máy."}, 403
            return {"state":"done","summary":note,"run":r.folder.name}, 200
        except (Exception, SystemExit):
            return {"error":"Không hoàn tất tác vụ. Kiểm tra tệp, phiên, dung lượng và model cục bộ. Không tự gửi lại."}, 400
        finally:
            if consumed is not None and consumed is not self.current:
                drop_key(consumed)   # thành công / thất bại / huỷ / lỗi: không giữ tham chiếu khóa của lượt đã xong
            self.lock.release()
