"""
study.py — dữ liệu cho tab Ôn tập: từ vựng Nga–Việt và sơ đồ tư duy, gom từ tóm tắt máy của các bài giảng.

  Nguồn   : data\\lecture_out\\<môn>\\<bài>\\<bài>.summary.json (chỉ đọc)
  Tiến độ : data\\study\\progress.json — thẻ đã thuộc, thẻ đã ẩn, nghĩa bạn tự sửa.

Không gọi model, không dùng mạng. Nghĩa do máy viết nên có thể sai: người dùng sửa hoặc ẩn từng thẻ.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections import Counter
from pathlib import Path

import rag
import transcript

_LOCK = threading.Lock()
ID_RE = re.compile(r"[0-9a-f]{16}")
ACTIONS = {"known", "unknown", "hide", "show", "fix"}


def _path(data: Path) -> Path:
    return data / "study" / "progress.json"


def _read(data: Path) -> dict:
    """Tệp hỏng -> ValueError, để không ghi đè mất tiến độ cũ."""
    p = _path(data)
    if not p.exists():
        return {"known": [], "hidden": [], "fixes": {}}
    d = json.loads(p.read_text("utf-8"))
    if not (isinstance(d, dict) and isinstance(d.get("known"), list) and isinstance(d.get("hidden"), list)
            and isinstance(d.get("fixes"), dict)):
        raise ValueError("Tệp tiến độ hỏng")
    return d


def progress(data: Path) -> dict:
    with _LOCK:
        return _read(data)


def mark(data: Path, cid: str, action: str, vi: str = "") -> dict:
    if not isinstance(cid, str) or not ID_RE.fullmatch(cid) or action not in ACTIONS or not isinstance(vi, str):
        raise TypeError("Yêu cầu không hợp lệ")
    vi = re.sub(r"\s+", " ", vi).strip()
    if len(vi) > 300:
        raise TypeError("Nghĩa quá dài (tối đa 300 ký tự)")
    with _LOCK:
        d = _read(data)
        known, hidden = set(d["known"]), set(d["hidden"])
        if action == "fix":                         # nghĩa trống = bỏ bản sửa, dùng lại nghĩa máy viết
            d["fixes"].pop(cid, None)
            if vi:
                d["fixes"][cid] = vi
        else:
            {"known": known.add, "unknown": known.discard, "hide": hidden.add, "show": hidden.discard}[action](cid)
        d.update(known=sorted(known), hidden=sorted(hidden))
        p = _path(data)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
        os.replace(tmp, p)
        return d


def _key(term: str) -> str:
    """Gộp số ít/số nhiều và cách của cùng một thuật ngữ (собственные частоты = собственная частота)."""
    return " ".join(rag.tokenize(term)) or term.lower()


def _short(explain: str) -> str:
    """'tần số riêng (tần số tự nhiên…)' -> 'tần số riêng'. Câu định nghĩa dài -> ''."""
    s = re.split(r"\s*[(;:]|\s+là\s|\s+—\s", explain, maxsplit=1)[0].strip(" .,-")
    return s[:1].lower() + s[1:] if 1 < len(s) <= 60 and not s[1:2].isupper() else s if 1 < len(s) <= 60 else ""


def subjects(data: Path) -> list[str]:
    return sorted({x["subject"] for x in transcript.lessons(data)})


def build(data: Path, subject: str) -> dict:
    lessons, found = [], {}
    for x in transcript.lessons(data):
        if x["subject"] != subject:
            continue
        s = transcript.summary(data, x["id"]) or {}
        if not s.get("exists"):
            continue
        secs = []
        for sec in s["sections"]:
            ids = []
            for t in sec["terms"]:
                if len(re.findall(r"[а-яё]", t["term"].lower())) < 3:
                    continue                        # ký hiệu, chữ Latin lẫn vào: không phải từ vựng tiếng Nga
                k = _key(t["term"])
                cid = hashlib.sha256(f"{subject}|{k}".encode("utf-8")).hexdigest()[:16]
                c = found.setdefault(cid, {"forms": Counter(), "short": Counter(), "explain": [], "refs": []})
                c["forms"][t["term"].lower() if t["term"][1:].islower() else t["term"]] += 1
                if t["explain"]:
                    c["explain"].append(t["explain"])
                    if _short(t["explain"]):
                        c["short"][_short(t["explain"])] += 1
                if not any(r["id"] == x["id"] for r in c["refs"]):
                    c["refs"].append({"id": x["id"], "doc": x["doc"], "start": sec["start"]})
                if cid not in ids:
                    ids.append(cid)
            secs.append({"start": sec["start"], "title": sec["title"], "points": sec["points"], "terms": ids})
        lessons.append({"id": x["id"], "doc": x["doc"], "date": x["date"], "overview": s["overview"],
                        "takeaways": s["takeaways"], "sections": secs})
    cards = []
    for cid, c in found.items():
        if not c["explain"]:
            continue
        ru = min(c["forms"], key=lambda f: (-c["forms"][f], len(f), f))
        vi = min(c["short"], key=lambda f: (-c["short"][f], len(f), f)) if c["short"] else min(c["explain"], key=len)
        more = max(c["explain"], key=len)
        cards.append({"id": cid, "ru": ru, "vi": vi, "more": more if more.lower().strip(" .") != vi.lower() else "",
                      "refs": c["refs"]})
    cards.sort(key=lambda c: (-len(c["refs"]), c["ru"]))
    return {"subject": subject, "lessons": lessons, "cards": cards}
