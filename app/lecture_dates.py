"""
lecture_dates.py — NGÀY của từng bài giảng, có nguồn gốc rõ ràng và báo mâu thuẫn (v2.15).

Ba nguồn, ưu tiên từ trên xuống:
  1. data\\lecture_dates.json   do bạn khai: {"11. 11 динамика": "2026-11-11", ...}   -> basis "declared"
  2. tên file (doc_date)    '27.11 динамика', '261204_динамика'                    -> basis "filename"
  3. metadata audio (meta.json 'recorded_at', đổi sang giờ máy)                       -> basis "recorded"

Nếu (2) và (3) cùng có mà KHÁC ngày -> trạng thái "conflict", ngày = None (không tự chọn), cho tới khi bạn khai ở (1).
Tên file không ghi năm: lấy năm theo metadata nếu ngày/tháng khớp; không có metadata thì năm suy ra (flag year_inferred).
Không bao giờ dùng "hôm nay" làm ngày bài giảng.

Lịch học (tuỳ chọn) cho "к следующему занятию": data\\schedule.json
  {"динамика": {"weekdays": [4]},            # 0 = thứ Hai ... 6 = Chủ nhật
   "стромех":  {"dates": ["2026-12-11", "2026-12-18"]}}
"""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from document_rules import SKIP_DIR, doc_date

FILE = "lecture_dates.json"
_LOCK = threading.Lock()


def load_json(path: Path) -> dict:
    try:
        d = json.loads(path.read_text("utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _name_has_year(doc: str) -> bool:
    return bool(re.search(r"20\d\d", doc) or re.match(r"\d{6}(?=[_\-\s]|$)", doc)
                or re.match(r"\D{0,3}\d{1,2}[-._]\d{1,2}[-._]\d{2}(?!\d)", doc))


def _recorded_local(meta: dict) -> date | None:
    raw = (meta or {}).get("recorded_at")
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return (dt.astimezone() if dt.tzinfo else dt).date()
    except ValueError:
        return None


def resolve(doc: str, meta: dict | None, declared: dict | None = None, filename_date=None) -> dict:
    """Trả {date, basis, status, year_inferred, candidates}. status: ok | conflict | unknown."""
    declared = declared or {}
    if doc in declared:
        try:
            d = date.fromisoformat(str(declared[doc])[:10])
            return {"date": d, "basis": "declared", "status": "ok", "year_inferred": False, "candidates": {}}
        except ValueError:
            pass
    if filename_date is None:
        filename_date = doc_date(doc)
    rec = _recorded_local(meta or {})
    cand = {"filename": filename_date.isoformat() if filename_date else None,
            "recorded": rec.isoformat() if rec else None}
    if filename_date and rec:
        if (filename_date.month, filename_date.day) == (rec.month, rec.day):
            return {"date": rec, "basis": "filename+recorded", "status": "ok", "year_inferred": False,
                    "candidates": cand}
        return {"date": None, "basis": None, "status": "conflict", "year_inferred": False, "candidates": cand}
    if filename_date:
        return {"date": filename_date, "basis": "filename", "status": "ok", "year_inferred": not _name_has_year(doc),
                "candidates": cand}
    if rec:
        return {"date": rec, "basis": "recorded", "status": "ok", "year_inferred": False, "candidates": cand}
    return {"date": None, "basis": None, "status": "unknown", "year_inferred": False, "candidates": cand}


def next_class(subject: str, after: date, schedule: dict) -> date | None:
    """Buổi học kế tiếp của môn SAU ngày `after`, chỉ khi có lịch khai trong schedule.json."""
    s = (schedule or {}).get(subject) or {}
    dates = []
    for x in s.get("dates", []) or []:
        try:
            dates.append(date.fromisoformat(str(x)[:10]))
        except ValueError:
            continue
    later = sorted(d for d in dates if d > after)
    if later:
        return later[0]
    wds = [int(w) for w in s.get("weekdays", []) or [] if str(w).isdigit() and 0 <= int(w) <= 6]
    if wds:
        for i in range(1, 8):
            d = after + timedelta(days=i)
            if d.weekday() in wds:
                return d
    return None


def declared_for(declared: dict, subject: str, doc: str) -> dict:
    """Ngày bạn khai cho đúng bài này. Khoá "<môn>/<bài>" (khi hai môn có bài trùng tên) ưu tiên hơn "<bài>"."""
    for key in (f"{subject}/{doc}", doc):
        if key in declared:
            return {doc: declared[key]}
    return {}


def table(data: Path) -> list[dict]:
    """Bảng ngày của mọi bài đã phiên âm (để xem/khai báo khi mâu thuẫn). Bỏ thư mục thử nghiệm như chỉ mục."""
    declared = load_json(data / FILE)
    out = []
    lo = data / "lecture_out"
    if not lo.is_dir():
        return out
    for meta_p in sorted(lo.rglob("*.meta.json")):
        doc = meta_p.name[:-len(".meta.json")]
        rel = meta_p.relative_to(lo).parts
        if any(SKIP_DIR.match(x) for x in rel[:-1]):
            continue
        subject = rel[0] if len(rel) > 2 else ""
        meta = load_json(meta_p)
        r = resolve(doc, meta, declared_for(declared, subject, doc))
        if r["basis"] == "declared":                # vẫn cho xem hai ngày gốc để bạn kiểm lại điều đã khai
            r["candidates"] = resolve(doc, meta)["candidates"]
        out.append({"id": f"{subject}/{doc}", "dir": meta_p.parent.relative_to(data).as_posix(), "doc": doc,
                    "subject": subject, **r, "date": r["date"].isoformat() if r["date"] else None})
    return out


# --------------------------------------------------------------------------- #
# Một nguồn ngày duy nhất cho hỏi đáp, bộ lọc, thư viện, ôn tập và nhiệm vụ (v2.16)
# --------------------------------------------------------------------------- #

class DateBook:
    """Tra ngày theo THƯ MỤC của bài (chính xác) hoặc theo tên bài. Trùng tên mà khác ngày -> mâu thuẫn, không chọn hộ."""

    def __init__(self, rows: list[dict]):
        self.rows = rows
        self._dir = {r["dir"]: r for r in rows}
        self._doc: dict[str, list[dict]] = {}
        for r in rows:
            self._doc.setdefault(r["doc"], []).append(r)

    def info(self, doc: str, file: str = "") -> dict:
        r = self._dir.get(file.replace("\\", "/").rpartition("/")[0]) if file else None
        if r is not None:
            return r
        same = self._doc.get(doc, [])
        if same:
            if len({(x["status"], x["date"]) for x in same}) == 1:
                return same[0]
            return {"date": None, "basis": None, "status": "conflict", "year_inferred": False, "candidates": {}}
        r = resolve(doc, None)                      # tài liệu không còn metadata: chỉ có tên tệp, như trước v2.16
        return {**r, "date": r["date"].isoformat() if r["date"] else None}

    def date(self, doc: str, file: str = "") -> date | None:
        d = self.info(doc, file)["date"]
        return date.fromisoformat(d) if d else None


_BOOKS: dict[str, tuple] = {}


def book(data: Path) -> DateBook:
    """Bảng tra, dựng lại khi tệp khai báo hoặc metadata của bài nào đó đổi. Chỉ đọc."""
    def stat(p):
        try:
            st = p.stat()
            return str(p), st.st_mtime_ns, st.st_size
        except OSError:
            return str(p), 0, 0
    lo = data / "lecture_out"
    metas = sorted(lo.rglob("*.meta.json")) if lo.is_dir() else []
    sig = (date.today(), stat(data / FILE), tuple(map(stat, metas)))
    hit = _BOOKS.get(str(data))
    if not hit or hit[0] != sig:
        hit = _BOOKS[str(data)] = (sig, DateBook(table(data)))
    return hit[1]


def declare(data: Path, lesson: str, day: str | None) -> dict:
    """Ghi ngày bạn xác nhận vào data\\lecture_dates.json (None = bỏ khai báo). KHÔNG sửa tên tệp hay metadata gốc."""
    if not isinstance(lesson, str) or not (day is None or isinstance(day, str)):
        raise ValueError("Yêu cầu không hợp lệ.")
    if day is not None:
        try:
            d = date.fromisoformat(day) if re.fullmatch(r"\d{4}-\d\d-\d\d", day) else None
        except ValueError:
            d = None
        if d is None or not date(2015, 1, 1) <= d <= date.today() + timedelta(days=1):
            raise ValueError("Ngày không hợp lệ.")
    p = data / FILE
    with _LOCK:
        rows = table(data)
        row = next((r for r in rows if r["id"] == lesson), None)
        if not row:
            raise ValueError("Không có bài này.")
        try:
            known = json.loads(p.read_text("utf-8-sig")) if p.exists() else {}
        except ValueError:
            known = None
        if not isinstance(known, dict):
            raise OSError("Tệp khai báo ngày hỏng")          # không ghi đè tệp bạn tự viết
        alone = sum(r["doc"] == row["doc"] for r in rows) == 1
        known.pop(row["id"], None)
        if alone:
            known.pop(row["doc"], None)
        if day is not None:
            known[row["doc"] if alone else row["id"]] = day
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(known, ensure_ascii=False, indent=1), "utf-8")
        os.replace(tmp, p)
    return next(r for r in table(data) if r["id"] == lesson)
