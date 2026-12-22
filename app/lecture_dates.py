"""
lecture_dates.py — NGÀY của từng bài giảng, có nguồn gốc rõ ràng và báo mâu thuẫn (v2.15).

Ba nguồn, ưu tiên từ trên xuống:
  1. data\\lecture_dates.json   do bạn khai: {"11. 11 динамика": "2026-11-11", ...}   -> basis "declared"
  2. tên file (rag.doc_date)    '27.11 динамика', '261204_динамика'                    -> basis "filename"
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
import re
from datetime import date, datetime, timedelta
from pathlib import Path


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
        import rag
        filename_date = rag.doc_date(doc)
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


def table(data: Path) -> list[dict]:
    """Bảng ngày của mọi bài đã phiên âm (để xem/khai báo khi mâu thuẫn)."""
    declared = load_json(data / "lecture_dates.json")
    out = []
    lo = data / "lecture_out"
    if not lo.is_dir():
        return out
    for meta_p in sorted(lo.rglob("*.meta.json")):
        doc = meta_p.name[:-len(".meta.json")]
        rel = meta_p.relative_to(lo).parts
        subject = rel[0] if len(rel) > 2 else ""
        r = resolve(doc, load_json(meta_p), declared)
        out.append({"doc": doc, "subject": subject, **r, "date": r["date"].isoformat() if r["date"] else None})
    return out
