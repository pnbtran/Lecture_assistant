"""
review.py — bản sửa của người học và kết quả phiên âm lại, để RIÊNG với bản gốc.

  <bài>.review.json : {"patches": [...đang dùng...], "history": [...bản sửa đã thay hoặc hoàn tác...]}
  <bài>.retry.json  : {"tries": [...mỗi lần phiên âm lại một đoạn, đủ các cấu hình đã thử...]}

.segments.jsonl không bao giờ bị sửa. Mỗi bản sửa gắn với đúng một đoạn (hoặc khoảng trống) và mã băm chữ gốc của nó:
phiên âm lại cả bài (--force) làm chữ gốc đổi thì bản sửa cũ thôi áp dụng, nhưng vẫn nằm trong tệp.
source="removed" (rows=[]): người học đã nghe và bỏ câu máy bịa. Các bước sau không thấy đoạn đó, trang đọc vẫn hiện gạch ngang.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path

import integrity

_IO = threading.RLock()
MAX_ROWS, MAX_TEXT = 1000, 20000
SOURCES = ("manual", "retry", "checked", "removed")


def _side(seg_path: Path, ext: str) -> Path:
    return seg_path.with_name(seg_path.name[:-len(".segments.jsonl")] + ext)


def patch_path(seg_path: Path) -> Path:
    return _side(seg_path, ".review.json")


def digest(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:24]


def _read(path: Path, field: str) -> dict:
    """Tệp hỏng -> ValueError: không coi là trống, để không ghi đè mất bản sửa đã có."""
    with _IO:
        if not path.exists():
            return {"version": 1, field: []}
        d = json.loads(path.read_text("utf-8"))
    if not isinstance(d, dict) or not isinstance(d.get(field), list):
        raise ValueError("Tệp bản sửa hỏng")
    return d


def patches(seg_path: Path) -> list[dict]:
    return _read(patch_path(seg_path), "patches")["patches"]


def signature(seg_path: Path) -> str:
    try:
        return hashlib.sha256(patch_path(seg_path).read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


def _valid(raw: list[dict], p: dict) -> bool:
    k = (p["start"], p["end"])
    if p["orig"]:
        return any(integrity.key(s) == k and digest(s["text"]) == p["orig"] for s in raw)
    return not any(min(k[1], s["end"]) - max(k[0], s["start"]) > 0.5 for s in raw)      # khoảng trống nay đã có chữ


def spoken(rows: list[dict]) -> bool:
    """Có lời: ít nhất một chữ cái hoặc chữ số. Khoảng trắng, ký tự tàng hình hay dấu câu đứng một mình thì không."""
    return any(c.isalnum() for r in rows for c in r["text"])


def speech_keys(shown: list[dict]) -> set[tuple]:
    """Mốc các đoạn máy đang hiện là có lời. shown: các đoạn máy đã lọc câu rác."""
    return {integrity.key(s) for s in shown if spoken([s])}


def in_use(raw: list[dict], shown: list[dict], items: list[dict]) -> dict[tuple, dict]:
    """Các bản sửa đang áp dụng, theo mốc đoạn. Bản sửa trống cho đoạn đang có lời mà không phải thao tác bỏ
    (v2.17 từng cho lưu) thì không áp dụng: lời hiện lại, bản sửa vẫn nằm trong tệp."""
    speech, key = speech_keys(shown), lambda p: (p["start"], p["end"])
    return {key(p): p for p in items
            if _valid(raw, p) and (spoken(p["rows"]) or p["source"] == "removed" or key(p) not in speech)}


def apply(segs: list[dict], raw: list[dict], items: list[dict]) -> list[dict]:
    """segs: các đoạn đã lọc + sửa thuật ngữ. Chữ người học đã duyệt không bị glossary sửa tiếp."""
    use = in_use(raw, segs, items)
    if not use:
        return segs
    out = [s for s in segs if integrity.key(s) not in use]
    for k, p in use.items():
        out += [{"start": float(r["start"]), "end": float(r["end"]), "text": r["text"], "patch": list(k),
                 "source": p["source"]} for r in p["rows"] if r["text"]]
    return sorted(out, key=lambda s: (s["start"], s["end"]))


def _target(raw: list[dict], duration: float | None, start, end) -> tuple[float, float, str, str]:
    if not all(type(x) in (int, float) and x == x and 0 <= x < 1e6 for x in (start, end)):
        raise ValueError("Mốc giờ không hợp lệ")
    k = (round(float(start), 2), round(float(end), 2))
    for s in raw:
        if integrity.key(s) == k:
            return *k, digest(s["text"]), s["text"].strip()
    if any((g["start"], g["end"]) == k for g in integrity.gaps(raw, duration)):
        return *k, "", ""
    raise ValueError("Không có đoạn này")


def _rows(rows, start: float, end: float) -> list[dict]:
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError("Bản sửa không hợp lệ")
    out = []
    for r in rows:
        a, b, t = (r.get("start"), r.get("end"), r.get("text")) if isinstance(r, dict) else (None, None, None)
        if not isinstance(t, str) or len(t) > MAX_TEXT or type(a) not in (int, float) or type(b) not in (int, float) \
                or not start - 1 <= a <= b <= end + 1:
            raise ValueError("Bản sửa không hợp lệ")
        t = re.sub(r"[\x00-\x1f\x7f\s]+", " ", t).strip()
        if t:
            out.append({"start": round(float(a), 2), "end": round(float(b), 2), "text": t})
    return out


def save(seg_path: Path, raw: list[dict], duration: float | None, start, end, rows, source: str) -> None:
    """Lưu bản sửa cho một đoạn. rows=None: hoàn tác. Bị từ chối thì không ghi gì. Bản sửa không có lời chỉ nhận khi:
      source="checked" : chỗ máy không hiện lời nào (khoảng trống, câu rác đã ẩn), người học đã nghe và xác nhận
      source="removed" : đoạn máy đang hiện lời, người học bỏ vì máy bịa (transcript.save_review kiểm mã chữ đang hiện)"""
    a, b, orig, _ = _target(raw, duration, start, end)
    if source not in SOURCES:
        raise ValueError("Bản sửa không hợp lệ")
    if rows is not None:
        import lecture_tool as lt
        rows, speech = _rows(rows, a, b), (a, b) in speech_keys(lt.clean_segments(raw))
        if source == "removed":
            if spoken(rows) or not speech:
                raise ValueError("Chỉ bỏ được đoạn mà máy đang ghi là có lời.")
            rows = []
        elif not spoken(rows):
            if speech:
                raise ValueError("Ô đang trống nên không lưu gì. Nếu máy ghi lời không có thật, dùng nút “Đoạn này không có lời”.")
            if source != "checked":
                raise ValueError("Bản sửa không có lời nào. Nếu đã nghe và không có lời, chọn “Đã nghe, không có lời cần ghi”.")
    with _IO:
        d = _read(patch_path(seg_path), "patches")
        old = [p for p in d["patches"] if (p["start"], p["end"]) == (a, b)]
        d["patches"] = [p for p in d["patches"] if p not in old]
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        d["history"] = (d.get("history") or []) + [{**p, "replaced_at": now} for p in old]
        if rows is not None:
            d["patches"].append({"start": a, "end": b, "orig": orig, "rows": rows, "source": source, "at": now})
        integrity.write_json(patch_path(seg_path), d)


def tries(seg_path: Path) -> list[dict]:
    return _read(_side(seg_path, ".retry.json"), "tries")["tries"]


def add_try(seg_path: Path, item: dict) -> None:
    with _IO:
        d = _read(_side(seg_path, ".retry.json"), "tries")
        d["tries"].append(item)
        integrity.write_json(_side(seg_path, ".retry.json"), d)
