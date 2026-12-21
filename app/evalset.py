"""
evalset.py — bộ câu hỏi chấm điểm: đọc/ghi, chia dev/test, sinh câu ỨNG VIÊN (luôn pending_review).

Định dạng = định dạng cũ của data\\eval\\questions.txt (Q/MON/SOURCE/MUST/NOT/NOTFOUND) + các khoá TUỲ CHỌN:

  ID: dyn-2711-01              mã ổn định (không có -> tự tạo từ câu hỏi)
  CAT: theory, formula         nhóm câu hỏi (nhiều nhóm, ngăn bằng dấu phẩy) — xem CATEGORIES
  SPLIT: dev | test            không ghi -> chia ổn định theo mã (≈ 30 % test)
  STATUS: verified | pending_review | rejected
                               không ghi = verified (giữ tương thích file cũ). Câu do AI hoặc lấy tự động từ lịch sử
                               luôn là pending_review và KHÔNG được chấm cho tới khi bạn đổi thành verified.
  ORIGIN: manual | history | feedback | ai | error_log
  REF: đáp án tham chiếu (một dòng) — chỉ dùng cho chỉ số do LLM chấm (correctness_ref)
  NOTE: ghi chú, bằng chứng

File cũ đọc được nguyên vẹn: khoá lạ bị bỏ qua, câu không có STATUS coi như đã duyệt.
"""
from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path

TS_RE = re.compile(r"(\d{1,2}):(\d\d)(?::(\d\d))?")
CATEGORIES = {
    "theory": "Kiến thức lý thuyết", "formula": "Công thức toán học", "numbers_units": "Số liệu và đơn vị",
    "assignment": "Yêu cầu bài tập", "deadline": "Deadline", "lang_vi": "Câu hỏi tiếng Việt",
    "lang_ru": "Câu hỏi tiếng Nga", "multi_lecture": "Liên quan nhiều buổi học",
    "conflicting": "Thông tin mâu thuẫn", "no_answer": "Không có đáp án trong tài liệu",
    "cross_subject": "Dễ nhầm giữa các môn",
}
STATUSES = ("verified", "pending_review", "rejected")
TEST_SHARE = 30            # % câu vào tập test khi không ghi SPLIT


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower().replace("ё", "е")).strip()


def _sec(m) -> float:
    a, b, c = m.groups()
    return int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)


def parse_source(val: str) -> dict:
    times = [_sec(x) for x in TS_RE.finditer(val)]
    doc = TS_RE.split(val)[0] if times else val
    doc = re.sub(r"\s+", " ", doc).strip().rstrip("-").strip()
    if len(times) >= 2:
        lo, hi = times[0] - 30, times[1] + 30
    elif times:
        lo, hi = times[0] - 120, times[0] + 120
    else:
        lo = hi = None
    return {"doc": doc, "lo": lo, "hi": hi, "raw": val}


def auto_id(q: str) -> str:
    return "q-" + hashlib.sha1(norm(q).encode("utf-8")).hexdigest()[:8]


def auto_split(qid: str, test_share: int = TEST_SHARE) -> str:
    return "test" if int(hashlib.sha1(qid.encode("utf-8")).hexdigest(), 16) % 100 < test_share else "dev"


def script_lang(q: str) -> str:
    cyr = len(re.findall(r"[А-Яа-яЁё]", q))
    lat = len(re.findall(r"[A-Za-zÀ-ɏḀ-ỿ]", q))
    return "ru" if cyr >= 0.6 * max(cyr + lat, 1) else "vi"


def _new(q: str) -> dict:
    return {"q": q, "sources": [], "must": [], "not": [], "mon": None, "notfound": False,
            "id": None, "cats": [], "split": None, "status": None, "origin": None, "ref": "", "note": ""}


def parse(text: str) -> list[dict]:
    """Đọc bộ câu hỏi (định dạng cũ hoặc mở rộng). Câu chưa có ID/SPLIT/STATUS được điền giá trị mặc định."""
    items, cur = [], None
    for raw in text.splitlines() + [""]:
        stripped = raw.lstrip()
        keep_hash = stripped.startswith(("Q:", "REF:", "NOTE:"))
        line = raw.rstrip() if keep_hash else raw.split("#", 1)[0].rstrip()
        if not line.strip():
            if cur and cur.get("q"):
                items.append(cur)
            cur = None
            continue
        m = re.match(r"\s*([A-Z]+)\s*:\s*(.*)$", line)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if key == "Q":
            if cur and cur.get("q"):
                items.append(cur)
            cur = _new(val)
        elif cur is None:
            continue
        elif key == "MON":
            cur["mon"] = val or None
        elif key == "SOURCE":
            cur["sources"].append(parse_source(val))
        elif key == "MUST":
            alts = [a.strip() for a in val.split("|") if a.strip()]
            if alts:
                cur["must"].append(alts)
        elif key == "NOT":
            if val:
                cur["not"].append(val)
        elif key == "NOTFOUND":
            cur["notfound"] = val.lower() in ("yes", "y", "1", "true", "có", "co")
        elif key == "ID":
            cur["id"] = val
        elif key == "CAT":
            cur["cats"] = [c.strip() for c in val.split(",") if c.strip()]
        elif key == "SPLIT":
            cur["split"] = val.lower() if val.lower() in ("dev", "test") else None
        elif key == "STATUS":
            cur["status"] = val.lower() if val.lower() in STATUSES else "pending_review"
        elif key == "ORIGIN":
            cur["origin"] = val
        elif key == "REF":
            cur["ref"] = val
        elif key == "NOTE":
            cur["note"] = (cur["note"] + " " + val).strip()
    for it in items:
        it["id"] = it["id"] or auto_id(it["q"])
        it["split"] = it["split"] or auto_split(it["id"])
        it["status"] = it["status"] or "verified"
        auto = {"lang_" + script_lang(it["q"])}
        if it["notfound"]:
            auto.add("no_answer")
        it["cats"] = list(dict.fromkeys(it["cats"] + sorted(auto - set(it["cats"]))))
    return items


def select(items: list[dict], split: str = "all", include_pending: bool = False,
           category: str | None = None) -> list[dict]:
    out = []
    for it in items:
        if it["status"] == "rejected" or (it["status"] == "pending_review" and not include_pending):
            continue
        if split in ("dev", "test") and it["split"] != split:
            continue
        if category and category not in it["cats"]:
            continue
        out.append(it)
    return out


def dump_item(it: dict) -> str:
    L = [f"Q: {it['q']}", f"ID: {it['id']}"]
    if it.get("cats"):
        L.append("CAT: " + ", ".join(it["cats"]))
    L.append(f"SPLIT: {it.get('split') or auto_split(it['id'])}")
    L.append(f"STATUS: {it.get('status') or 'pending_review'}")
    if it.get("origin"):
        L.append(f"ORIGIN: {it['origin']}")
    if it.get("mon"):
        L.append(f"MON: {it['mon']}")
    for s in it.get("sources", []):
        L.append(f"SOURCE: {s['raw'] if isinstance(s, dict) else s}")
    for alts in it.get("must", []):
        L.append("MUST: " + " | ".join(alts))
    for x in it.get("not", []):
        L.append(f"NOT: {x}")
    if it.get("notfound"):
        L.append("NOTFOUND: yes")
    if it.get("ref"):
        L.append("REF: " + re.sub(r"\s+", " ", it["ref"]).strip())
    if it.get("note"):
        L.append("NOTE: " + re.sub(r"\s+", " ", it["note"]).strip())
    return "\n".join(" ".join(line.splitlines()) for line in L)


def dataset_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


# --------------------------------------------------------------------------- #
# Ứng viên (KHÔNG phải đáp án chuẩn): luôn pending_review cho tới khi bạn duyệt
# --------------------------------------------------------------------------- #

def _src_from_label(label: str) -> str:
    """'27.11 динамика · 00:31:48' -> '27.11 динамика 00:31:48' (định dạng SOURCE)."""
    s = label.replace("(bản tóm tắt tự động)", "").replace(" · ", " ")
    return re.sub(r"\s+", " ", s).strip()


def candidates_from_history(history: list[dict], existing: set[str]) -> list[dict]:
    out, seen = [], set(existing)
    for h in history:
        q = str(h.get("question") or "").strip()
        if not q or norm(q) in seen:
            continue
        seen.add(norm(q))
        it = _new(q)
        it.update(id=auto_id(q), status="pending_review", origin="history",
                  note="Lấy tự động từ lịch sử hỏi: SOURCE là nguồn trợ lý ĐÃ DÙNG, chưa chắc đúng. "
                       "Kiểm tra SOURCE, điền MUST rồi đổi STATUS thành verified.")
        it["sources"] = [{"raw": _src_from_label(s) + "    # chưa xác minh"} for s in (h.get("sources") or [])[:2]]
        it["must"] = [["???"]]
        out.append(it)
    return out


def candidates_from_feedback(feedback: list[dict], existing: set[str]) -> list[dict]:
    """Phản hồi -> câu kiểm thử. Chỉ những phản hồi bạn tick 'dùng làm câu kiểm thử'.
    Đáp án bạn tự nhập là của bạn (không phải AI) -> ghi vào REF; vẫn cần bạn điền MUST/SOURCE để chấm tự động."""
    out, seen = [], set(existing)
    for f in feedback:
        if not f.get("use_as_test"):
            continue
        q = str(f.get("question") or "").strip()
        if not q or norm(q) in seen:
            continue
        seen.add(norm(q))
        it = _new(q)
        labels = f.get("labels") or []
        it.update(id=auto_id(q), origin="feedback", ref=str(f.get("correct_answer") or "").strip(),
                  status="pending_review",
                  note=f"Phản hồi {f.get('time', '')}: {', '.join(labels)}. {str(f.get('comment') or '').strip()}")
        if "correct" in labels:                     # bạn xác nhận câu trả lời + nguồn đúng
            it["sources"] = [{"raw": _src_from_label(s)} for s in (f.get("sources") or [])[:2]]
        it["must"] = [["???"]]
        out.append(it)
    return out


def write_candidates(eval_dir: Path, items: list[dict], tag: str) -> Path | None:
    """Ghi ra file MỚI (có giờ trong tên) — không bao giờ ghi đè bộ câu hỏi hiện có."""
    if not items:
        return None
    eval_dir.mkdir(parents=True, exist_ok=True)
    p = eval_dir / f"candidates-{tag}-{time.time_ns()}.txt"
    head = ("# ỨNG VIÊN câu kiểm thử — CHƯA phải đáp án chuẩn (STATUS: pending_review).\n"
            "# Duyệt từng câu: sửa SOURCE / MUST, đổi STATUS thành verified, rồi chép khối sang bộ câu hỏi chính.\n\n")
    with p.open("x",encoding="utf8") as stream:
        stream.write(head + "\n\n".join(dump_item(x) for x in items) + "\n")
    return p
