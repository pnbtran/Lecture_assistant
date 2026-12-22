"""
study.py — dữ liệu cho tab Ôn tập: từ vựng Nga–Việt, sơ đồ tư duy, thẻ khái niệm và quiz.

  Nguồn   : data\\lecture_out\\<môn>\\<bài>\\<bài>.summary.json (chỉ đọc)
  Khái niệm: data\\study\\concepts\\*.json — câu hỏi–đáp do Ollama trên máy viết từ lời giảng (exam.gen_cards);
             câu nào không dẫn được nguyên văn lời giảng thì bị bỏ. Không cần chỉ mục.
  Tiến độ : data\\study\\progress.json — thẻ đã thuộc, đã duyệt, đã ẩn, nội dung bạn tự sửa.

Không dùng mạng ngoài. Nội dung do máy viết nên có thể sai: chỉ thẻ khái niệm bạn đã duyệt mới vào quiz.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections import Counter
from pathlib import Path

import exam
import lecture_tool as lt
import rag
import transcript

_LOCK = threading.Lock()
ID_RE = re.compile(r"[0-9a-f]{16}")
ACTIONS = {"known", "unknown", "hide", "show", "approve", "unapprove", "fix"}
MAX_FIX = 2000
GEN = {"id": "", "cards": 0, "failed": 0, "parts": 0}


def _path(data: Path) -> Path:
    return data / "study" / "progress.json"


def _read(data: Path) -> dict:
    """Tệp hỏng -> ValueError, để không ghi đè mất tiến độ cũ."""
    p = _path(data)
    if not p.exists():
        return {"known": [], "hidden": [], "approved": [], "fixes": {}}
    d = json.loads(p.read_text("utf-8"))
    if not (isinstance(d, dict) and isinstance(d.get("known"), list) and isinstance(d.get("hidden"), list)
            and isinstance(d.get("fixes"), dict) and isinstance(d.setdefault("approved", []), list)):
        raise ValueError("Tệp tiến độ hỏng")
    return d


def progress(data: Path) -> dict:
    with _LOCK:
        return _read(data)


def mark(data: Path, cid: str, action: str, vi: str = "") -> dict:
    if not isinstance(cid, str) or not ID_RE.fullmatch(cid) or action not in ACTIONS or not isinstance(vi, str):
        raise TypeError("Yêu cầu không hợp lệ")
    vi = re.sub(r"\s+", " ", vi).strip()
    if len(vi) > MAX_FIX:
        raise TypeError(f"Nội dung quá dài (tối đa {MAX_FIX} ký tự)")
    with _LOCK:
        d = _read(data)
        known, hidden, ok = set(d["known"]), set(d["hidden"]), set(d["approved"])
        if action == "fix":                         # nghĩa trống = bỏ bản sửa, dùng lại nghĩa máy viết
            d["fixes"].pop(cid, None)
            if vi:
                d["fixes"][cid] = vi
        else:
            {"known": known.add, "unknown": known.discard, "hide": hidden.add, "show": hidden.discard,
             "approve": ok.add, "unapprove": ok.discard}[action](cid)
        d.update(known=sorted(known), hidden=sorted(hidden), approved=sorted(ok))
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
    if "$" in s:                                    # không cắt ngang công thức
        return ""
    return s[:1].lower() + s[1:] if 1 < len(s) <= 60 and not s[1:2].isupper() else s if 1 < len(s) <= 60 else ""


def subjects(data: Path) -> list[str]:
    return sorted({x["subject"] for x in transcript.lessons(data)})


def _concept_path(data: Path, lesson: str) -> Path:
    return data / "study" / "concepts" / (hashlib.sha256(lesson.encode("utf-8")).hexdigest()[:24] + ".json")


def concepts(data: Path, key: str, doc: str) -> list[dict] | None:
    """Thẻ khái niệm đã tạo của một bài; None = chưa tạo (hoặc tệp hỏng: tạo lại được)."""
    try:
        d = json.loads(_concept_path(data, key).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("id") != key or not isinstance(d.get("cards"), list):
        return None
    out = []
    for c in d["cards"]:
        if not isinstance(c, dict) or not all(isinstance(c.get(k), str) for k in ("q_ru", "a_vi")) \
                or not transcript.is_time(c.get("t")):
            continue
        cid = hashlib.sha256(f"{key}|{c['q_ru']}|{c['a_vi']}".encode("utf-8")).hexdigest()[:16]
        out.append({"id": cid, "ru": lt.mend_tex(c["q_ru"]), "q_vi": lt.mend_tex(str(c.get("q_vi") or "")),
                    "vi": lt.mend_tex(c["a_vi"]), "more": "", "quote": str(c.get("quote") or ""),
                    "refs": [{"id": key, "doc": doc, "start": c["t"]}]})
    return out


def generate(data: Path, key: str, per: int = 2) -> dict:
    """Tạo thẻ khái niệm cho MỘT bài bằng Ollama. Phần đã làm được nhớ trong .cache.json, lần sau chỉ làm phần thiếu."""
    p = transcript._files(data).get(key)
    if not p:
        raise ValueError("Không có bài này")
    subject = transcript._subject(key)
    chunks = rag.chunks_from_lecture(p, data=data, subject=subject)
    parts = [w for w in exam.windows(chunks) if len(w["text"]) >= 600]
    GEN.update(id=key, cards=0, failed=0, parts=len(parts))
    if not parts:
        return dict(GEN)
    rag.check_ollama()
    out = _concept_path(data, key)
    out.parent.mkdir(parents=True, exist_ok=True)
    cache_p = out.with_name(out.stem + ".cache.json")
    try:
        cache = json.loads(cache_p.read_text("utf-8"))
        cache = cache if isinstance(cache, dict) else {}
    except (OSError, ValueError):
        cache = {}
    cards = exam.gen_cards(lt.subject_name(subject, data), chunks, per, cache, cache_p)
    failed = sum(exam.window_id(w, per) not in cache for w in parts)      # phần lỗi không được nhớ: lần sau làm lại
    GEN.update(cards=len(cards), failed=failed)
    if cards or not failed:
        exam._save(out, {"id": key, "cards": cards})
    return dict(GEN)


def build(data: Path, subject: str) -> dict:
    lessons, found, deep = [], {}, []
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
        cc = concepts(data, x["id"], x["doc"])
        deep += cc or []
        lessons.append({"id": x["id"], "doc": x["doc"], "date": x["date"], "overview": s["overview"],
                        "concepts": None if cc is None else len(cc),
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
    return {"subject": subject, "lessons": lessons, "cards": cards, "concepts": deep}
