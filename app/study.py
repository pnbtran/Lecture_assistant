"""
study.py — dữ liệu cho tab Ôn tập: từ vựng Nga–Việt, sơ đồ tư duy, thẻ khái niệm và quiz.

  Nguồn   : data\\lecture_out\\<môn>\\<bài>\\<bài>.summary.json (chỉ đọc)
  Khái niệm: data\\study\\concepts\\*.json — câu hỏi–đáp do Ollama trên máy viết từ lời giảng (exam.gen_cards);
             câu nào không dẫn được nguyên văn lời giảng thì bị bỏ. Không cần chỉ mục.
  Tiến độ : data\\study\\progress.json — thẻ đã thuộc, đã duyệt, đã ẩn, nội dung bạn tự sửa, số liệu bạn đã đối chiếu.
  Số liệu : mỗi thẻ khái niệm được so với lời giảng (verification.check_quantities). Chỉ cảnh báo: không tự sửa, ẩn,
             xoá hay chặn thẻ. Bạn đối chiếu rồi xác nhận; sửa đáp án thì xác nhận cũ hết hiệu lực.

Không dùng mạng ngoài. Nội dung do máy viết nên có thể sai: chỉ thẻ khái niệm bạn đã duyệt mới vào quiz.
"""
from __future__ import annotations

import difflib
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
import review
import transcript
import verification

_LOCK = threading.Lock()
ID_RE = re.compile(r"[0-9a-f]{16}")
ACTIONS = {"known", "unknown", "hide", "show", "approve", "unapprove", "fix", "numok", "numundo"}
MAX_FIX = 2000
GEN = {"id": "", "cards": 0, "failed": 0, "parts": 0, "added": None}      # added: số thẻ viết thêm; None = chưa chạy xong


def _path(data: Path) -> Path:
    return data / "study" / "progress.json"


def _read(data: Path) -> dict:
    """Tệp hỏng -> ValueError, để không ghi đè mất tiến độ cũ."""
    p = _path(data)
    if not p.exists():
        return {"known": [], "hidden": [], "approved": [], "fixes": {}}
    d = json.loads(p.read_text("utf-8"))
    if not (isinstance(d, dict) and isinstance(d.get("known"), list) and isinstance(d.get("hidden"), list)
            and isinstance(d.get("fixes"), dict) and isinstance(d.setdefault("approved", []), list)
            and isinstance(d.get("checked", {}), dict)):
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
    if action == "numok" and not ID_RE.fullmatch(vi):       # mã của đúng đáp án đang hiện trên màn hình
        raise TypeError("Yêu cầu không hợp lệ")
    with _LOCK:
        d = _read(data)
        known, hidden, ok = set(d["known"]), set(d["hidden"]), set(d["approved"])
        if action == "fix":                         # nghĩa trống = bỏ bản sửa, dùng lại nghĩa máy viết
            d["fixes"].pop(cid, None)
            if vi:
                d["fixes"][cid] = vi
        elif action == "numok":
            d.setdefault("checked", {})[cid] = vi
        elif action == "numundo":
            d.get("checked", {}).pop(cid, None)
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


def _deck(data: Path, key: str) -> list[dict] | None:
    """Thẻ khái niệm của một bài đúng như đã lưu, bỏ mục hỏng; None = chưa tạo (hoặc tệp hỏng: tạo lại được)."""
    try:
        d = json.loads(_concept_path(data, key).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("id") != key or not isinstance(d.get("cards"), list):
        return None
    return [c for c in d["cards"] if isinstance(c, dict) and all(isinstance(c.get(k), str) for k in ("q_ru", "a_vi"))
            and transcript.is_time(c.get("t"))]


def concepts(data: Path, key: str, doc: str) -> list[dict] | None:
    """Thẻ khái niệm đã tạo của một bài; None = chưa tạo."""
    cards = _deck(data, key)
    if cards is None:
        return None
    out = []
    for c in cards:
        cid = hashlib.sha256(f"{key}|{c['q_ru']}|{c['a_vi']}".encode("utf-8")).hexdigest()[:16]
        out.append({"id": cid, "ru": lt.mend_tex(c["q_ru"]), "q_vi": lt.mend_tex(str(c.get("q_vi") or "")),
                    "vi": lt.mend_tex(c["a_vi"]), "more": "", "quote": str(c.get("quote") or ""),
                    "refs": [{"id": key, "doc": doc, "start": c["t"]}]})
    return out


def generate(data: Path, key: str, per: int = 2) -> dict:
    """Tạo thẻ khái niệm cho MỘT bài bằng Ollama. Phần đã làm được nhớ trong .cache.json, lần sau chỉ làm phần thiếu.

    Thẻ đang có không bao giờ bị viết lại hay bỏ đi: người học có thể đã duyệt hoặc sửa chúng."""
    p = transcript._files(data).get(key)
    if not p:
        raise ValueError("Không có bài này")
    subject = transcript._subject(key)
    chunks = rag.chunks_from_lecture(p, data=data, subject=subject)
    ws = exam.windows(chunks)
    parts = [w for w in ws if len(w["text"]) >= 600]
    GEN.update(id=key, cards=0, failed=0, parts=len(parts), added=None)
    if not parts:
        return dict(GEN)
    out = _concept_path(data, key)
    cache_p = out.with_name(out.stem + ".cache.json")
    try:
        cache = json.loads(cache_p.read_text("utf-8"))
        cache = cache if isinstance(cache, dict) else {}
    except (OSError, ValueError):
        cache = {}
    deck = _deck(data, key)
    old = deck or []
    # khoá bộ nhớ đệm đổi theo câu lệnh, glossary và bản sửa phiên âm, nên phần nào đang có thẻ (theo mốc giờ) là đã làm
    for w, end in zip(ws, [x["start"] for x in ws[1:]] + [float("inf")]):
        mine = [c for c in old if w["start"] <= c["t"] < end]
        if mine:
            cache[exam.window_id(w, per)] = mine
    if any(exam.window_id(w, per) not in cache for w in parts):
        rag.check_ollama()
    out.parent.mkdir(parents=True, exist_ok=True)
    cards = exam.gen_cards(lt.subject_name(subject, data), chunks, per, cache, cache_p, keep=old)
    failed = sum(exam.window_id(w, per) not in cache for w in parts)      # phần lỗi không được nhớ: lần sau làm lại
    added = len(cards) - len(old)
    GEN.update(cards=len(cards), failed=failed, added=added)
    if added or deck is None and not failed:
        exam._save(out, {"id": key, "cards": cards})
    return dict(GEN)


# --------------------------------------------------------------------------- #
# Đối chiếu số liệu của thẻ khái niệm với lời giảng
# --------------------------------------------------------------------------- #

NEAR_SEC = 60                    # lời giảng trước/sau câu trích được coi là căn cứ
SEARCH_SEC = 900                 # câu trích nằm trong đoạn bắt đầu ở mốc của thẻ
MAX_SOURCE = 900
_CHECKS: dict[str, tuple] = {}   # mã thẻ -> (chữ ký nguồn + đáp án, kết quả); chỉ trong bộ nhớ


def _text_key(text: str) -> str:
    return hashlib.sha256(re.sub(r"\s+", " ", text).strip().encode("utf-8")).hexdigest()[:16]


def locate(segs: list[dict], quote: str, t: float) -> tuple[int, int] | None:
    """Các đoạn phiên âm [i, j] chứa câu trích, tìm từ mốc giờ của thẻ. None = không định vị được."""
    want = rag._qtoks(quote)
    words, owner = [], []
    for n, s in enumerate(segs):
        if s["end"] >= t - 1 and s["start"] <= t + SEARCH_SEC:
            w = rag._qtoks(s["text"])
            words += w
            owner += [n] * len(w)
    if not want or not words:
        return None
    m = difflib.SequenceMatcher(None, want, words, autojunk=False).find_longest_match(0, len(want), 0, len(words))
    if m.size < min(5, len(want)):
        return None
    first = max(0, m.b - m.a)
    return owner[first], owner[min(len(words), first + len(want)) - 1]


def check_card(segs: list[dict], card: dict, answer: str) -> dict:
    """Kết quả so số liệu + đoạn lời giảng gốc kèm mốc giờ để người học tự đối chiếu."""
    at = locate(segs, card["quote"], card["refs"][0]["start"])
    if not at:
        return verification.check_quantities(answer, card["quote"]) | {"source": None}
    part = segs[at[0]:at[1] + 1]
    lo, hi = part[0]["start"] - NEAR_SEC, part[-1]["end"] + NEAR_SEC
    text = " ".join(s["text"] for s in part)
    near = " ".join(s["text"] for s in segs if s["end"] >= lo and s["start"] <= hi)
    return verification.check_quantities(answer, text, near) | {
        "source": {"start": part[0]["start"], "end": part[-1]["end"], "text": text[:MAX_SOURCE]}}


def checks(data: Path, subject: str) -> dict[str, dict]:
    """{mã thẻ: {status, items, total, source, key, confirmed}} cho mọi thẻ khái niệm của môn. Chỉ đọc.
    So trên đáp án đang dùng (bản bạn sửa nếu có). Lời giảng hoặc glossary đổi thì tính lại."""
    try:
        prog = progress(data)
    except (OSError, ValueError):
        prog = {"fixes": {}}
    out = {}
    for key, p in transcript._files(data).items():
        if transcript._subject(key) != subject:
            continue
        cards = concepts(data, key, transcript._stem(p))
        if not cards:
            continue
        gl = lt.load_glossary(data, subject)
        sig, segs = (str(p), rag.file_sig(p), gl.sig if gl else "", review.signature(p)), None
        for c in cards:
            answer = str(prog["fixes"].get(c["id"]) or c["vi"])
            text = _text_key(answer)
            hit = _CHECKS.get(c["id"])
            evidence = (sig, text, c["quote"], c["refs"][0]["start"])
            if not hit or hit[0] != evidence:
                if segs is None:
                    segs = transcript._segments(data, key, p)
                if len(_CHECKS) > 5000:
                    _CHECKS.clear()
                hit = _CHECKS[c["id"]] = (evidence, check_card(segs, c, answer))
            out[c["id"]] = hit[1] | {"key": text, "confirmed": prog.get("checked", {}).get(c["id"]) == text}
    return out


def build(data: Path, subject: str) -> dict:
    lessons, found, deep = [], {}, []
    for x in transcript.lessons(data):
        if x["subject"] != subject:
            continue
        s = transcript.summary(data, x["id"]) or {}
        cc = concepts(data, x["id"], x["doc"])
        if not s.get("exists"):
            if not cc:
                continue
            # Thẻ đã lưu độc lập với tóm tắt. Vẫn cho đối chiếu và sửa khi nguồn thay đổi.
            s = {"sections": [], "takeaways": [], "overview": s.get("error") or "Chưa có tóm tắt."}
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
