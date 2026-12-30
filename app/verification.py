"""
verification.py — trạng thái kiểm chứng 5 mức cho từng câu của câu trả lời (v2.14).

  SUPPORTED            nguồn gốc (lời giảng / tài liệu) có câu trích thật, và mọi con số trong câu đều có trong nguồn
  PARTIALLY_SUPPORTED  có câu trích thật nhưng chỉ đỡ một phần (model chấm 'partial', hoặc số liệu không khớp nguồn)
  INFERRED             không dẫn được câu gốc, hoặc chỉ dựa trên bản TÓM TẮT do máy viết (không phải nguồn gốc)
  CONTRADICTED         nguồn nói NGƯỢC lại (model kiểm tra ghi rõ trái nghĩa / mâu thuẫn)
  NOT_FOUND            nguồn không nói điều này / không trích nguồn / nói về sự việc khác

Một câu trích có thật KHÔNG đủ để là SUPPORTED: còn kiểm (1) số liệu trong câu, (2) loại nguồn.
Mã chỉ hạ bậc, không bao giờ nâng bậc so với kết luận của model kiểm tra.
Câu không phải khẳng định (báo không tìm thấy, câu kết luận, nhắc lại đề) không có trạng thái.
"""
from __future__ import annotations

import math
import re

from pathlib import PurePosixPath

import evidence
import quantities as qt

STATUSES = ("SUPPORTED", "PARTIALLY_SUPPORTED", "INFERRED", "CONTRADICTED", "NOT_FOUND")
STATUS_VI = {
    "SUPPORTED": "có nguồn gốc xác nhận",
    "PARTIALLY_SUPPORTED": "chỉ đúng một phần",
    "INFERRED": "suy luận — chưa có câu gốc trong lời giảng/tài liệu",
    "CONTRADICTED": "nguồn nói ngược lại",
    "NOT_FOUND": "không tìm thấy trong nguồn",
}
ORIGINAL_KINDS = {"lecture", "pdf", "table", "note"}       # nguồn gốc; summary = máy viết; board = OCR máy đọc
CONTRA_NOTE = re.compile(r"ngược|trái (nghĩa|ngược)|mâu thuẫn|đối lập|opposite|contradict|reverse|противореч|наоборот",
                         re.IGNORECASE)
CITE_RE = re.compile(r"\[\d+(?:\s*[,;]\s*\d+)*\]")
NUM_RE = re.compile(r"(?<![\w.,])[-−]?\d+(?:[.,]\d+)?(?![\w])")
NUM_WORDS_OK = {"0", "1", "2"}           # số rất nhỏ hay xuất hiện ở dạng chữ trong lời nói -> không bắt buộc


def numbers(text: str) -> set[str]:
    t = CITE_RE.sub(" ", text)
    return {m.group(0).replace(",", ".").replace("−", "-").lstrip("-") for m in NUM_RE.finditer(t)}


def numbers_supported(claim: str, sources: list[str]) -> tuple[bool, list[str]]:
    need = numbers(claim) - NUM_WORDS_OK
    if not need:
        return True, []
    have = set()
    for s in sources:
        have |= numbers(s)
    missing = sorted(n for n in need if n not in have)
    return not missing, missing


def classify(claim: dict, hits: list[dict], lecture_lookup=None) -> tuple[str | None, str]:
    """(trạng thái, lý do). claim có 'verdict' (từ rag.verify), 'cites', 'text', 'quote', 'note'.
    lecture_lookup(hit, quote) -> True nếu câu trích có trong LỜI GIẢNG GỐC cùng bài/cùng khoảng thời gian
    (dùng cho nguồn là bản tóm tắt)."""
    v = claim.get("verdict")
    if v in ("not_found", "conclusion", "task", None):
        return None, ""
    if v == "unchecked":
        return None, "chưa kiểm được"
    refs = claim.get("matched_cites", claim.get("cites", []))
    cited = [hits[n - 1] for n in refs if 1 <= n <= len(hits)]
    if v == "contradicted" or (v == "unsupported" and CONTRA_NOTE.search(claim.get("note") or "")):
        return "CONTRADICTED", "model kiểm tra: nguồn nói ngược lại"
    if v in ("unsupported", "no_citation"):
        return "NOT_FOUND", "không trích nguồn" if v == "no_citation" else "nguồn không nói điều này"
    if v == "off_topic":
        return "NOT_FOUND", "nguồn nói về sự việc khác với câu hỏi"
    if v == "unverified":
        return "INFERRED", "không dẫn được câu gốc trong nguồn"
    # còn lại: supported / partial, đã có câu trích được code xác nhận
    status = "SUPPORTED" if v == "supported" else "PARTIALLY_SUPPORTED"
    reason = "" if status == "SUPPORTED" else "model kiểm tra: chỉ đúng một phần"
    kinds = {h.get("kind") for h in cited}
    if not cited:
        return "NOT_FOUND", "không có nguồn hợp lệ"
    if not (kinds & ORIGINAL_KINDS):
        orig_ok = bool(lecture_lookup) and any(lecture_lookup(h, claim.get("quote", "")) for h in cited
                                               if h.get("kind") == "summary")
        if not orig_ok:
            return "INFERRED", "chỉ dựa trên bản tóm tắt máy / ảnh bảng máy đọc, chưa đối chiếu được lời giảng gốc"
    text, quote = claim.get("text", ""), claim.get("quote", "")
    # verify đã xác nhận câu trích. Dữ liệu cũ chỉ lưu verdict vẫn dùng phép kiểm số cũ.
    if "matched_cites" in claim or any(c.isdigit() for c in quote) or evidence.formulas(quote):
        missing = evidence.unsupported(CITE_RE.sub(" ", text), quote)
    else:
        _, missing = numbers_supported(text, [h.get("text", "") for h in cited])
    if missing:
        return "PARTIALLY_SUPPORTED", "cần đối chiếu với câu trích: " + ", ".join(missing[:5])
    return status, reason


def annotate(claims: list[dict], hits: list[dict], lecture_lookup=None) -> dict:
    """Gắn claim['status'], claim['status_reason']; trả thống kê theo trạng thái."""
    counts = {s: 0 for s in STATUSES}
    for c in claims:
        st, why = classify(c, hits, lecture_lookup)
        c["status"], c["status_reason"] = st, why
        if st:
            counts[st] += 1
    return counts


def make_lecture_lookup(chunks: list[dict], quote_found):
    """Tra câu trích của đoạn TÓM TẮT trong đoạn lời giảng gốc cùng bài, cùng khoảng thời gian (±60 s)."""
    def key(hit):
        folder = PurePosixPath(hit.get("file", "").replace("\\", "/")).parent
        return (folder, hit.get("doc"))

    by_doc: dict[tuple, list[dict]] = {}
    for c in chunks:
        if c.get("kind") == "lecture":
            by_doc.setdefault(key(c), []).append(c)

    def lookup(hit: dict, quote: str) -> bool:
        if not quote or hit.get("start") is None:
            return False
        lo, hi = hit["start"] - 60, (hit.get("end") or hit["start"]) + 60
        texts = [c["text"] for c in by_doc.get(key(hit), []) if c["end"] >= lo and c["start"] <= hi]
        return bool(texts) and quote_found(quote, texts)
    return lookup


# --------------------------------------------------------------------------- #
# Số liệu của thẻ ôn tập (v2.16): chỉ CẢNH BÁO, không kết luận đúng sai
# --------------------------------------------------------------------------- #

NUM_CONFLICT, NUM_UNVERIFIED, NUM_OK, NUM_NONE = "conflict", "unverified", "ok", "none"
ROUNDING = 0.02                          # lệch tới 2%: có thể chỉ là làm tròn, không gọi là mâu thuẫn


def _close(a: qt.Quantity, b: qt.Quantity, tol: float) -> bool:
    return any(math.isclose(x * a.factor, y * b.factor, rel_tol=tol) for x in a.values for y in b.values)


def _supports(q: qt.Quantity, s: qt.Quantity) -> bool:
    if q.dim and s.dim:
        return q.dim == s.dim and q.same_value(s)
    if q.dim and q.dim == (("%", 1),):                        # 5% = 0,05
        return any(math.isclose(a / 100, b, rel_tol=1e-6) for a in q.values for b in s.values)
    if q.dim and q.dim != (("x", 1),):
        return False                                          # nguồn chỉ có con số, không nói đơn vị
    return q.same_number(s)


def check_quantities(answer: str, quote: str, context: str = "") -> dict:
    """So từng số liệu trong đáp án với câu trích và lời giảng quanh đó.

      conflict    câu trích có số CÙNG LOẠI ĐƠN VỊ nhưng khác giá trị, hoặc cùng con số nhưng khác đơn vị
      unverified  không thấy trong đoạn nguồn (thầy có thể nói chỗ khác, hoặc máy phiên âm sót), hoặc nguồn không nói đơn vị

    Trả {"status": conflict|unverified|ok|none, "items": [{raw, status, reason, found}], "total"}; items chỉ gồm số cần
    đối chiếu. Dấu âm/dương không được so."""
    mine = [q for q in qt.quantities(answer)
            if q.dim or q.parts or not all(f"{v:g}" in NUM_WORDS_OK for v in q.values)]
    near = qt.quantities(quote)
    have = near + qt.quantities(context) + qt.spoken_extras(quote + " \n " + context)
    bare = {v for s in have for v in s.values if s.dim is None}
    items, seen = [], set()
    for q in mine:
        if any(_supports(q, s) for s in have) or q.parts and all(p in bare or f"{p:g}" in NUM_WORDS_OK for p in q.parts):
            continue
        status, reason, found = NUM_UNVERIFIED, "không thấy trong đoạn lời giảng quanh câu trích", []
        same_unit = [s for s in near if q.dim and s.dim == q.dim]
        other = [s for s in same_unit if not any(_supports(m, s) for m in mine)]
        if any(_close(q, s, ROUNDING) for s in same_unit):
            reason, found = "gần bằng số trong câu trích, có thể do làm tròn", same_unit
        elif other:
            status, reason, found = NUM_CONFLICT, "câu trích nêu giá trị khác", other
        elif units := [s for s in near if q.dim and s.dim and s.dim != q.dim and q.same_number(s)]:
            status, reason, found = NUM_CONFLICT, "câu trích nêu cùng con số với đơn vị khác", units
        elif q.dim and any(s.dim is None and q.same_number(s) for s in have):
            reason = "nguồn có con số này nhưng không nói đơn vị"
        if q.raw not in seen:
            seen.add(q.raw)
            items.append({"raw": q.raw, "status": status, "reason": reason,
                          "found": list(dict.fromkeys(s.raw for s in found))[:3]})
    items.sort(key=lambda x: x["status"] != NUM_CONFLICT)
    return {"status": items[0]["status"] if items else NUM_OK if mine else NUM_NONE, "items": items, "total": len(mine)}


def quantity_warning(check: dict) -> list[str]:
    """Kết quả check_quantities -> các dòng chữ cho bản xuất (Markdown, Anki, HTML)."""
    out = []
    for st, head in ((NUM_CONFLICT, "Số liệu có thể mâu thuẫn với câu trích"), (NUM_UNVERIFIED, "Số liệu chưa xác minh")):
        got = [x for x in check["items"] if x["status"] == st]
        if got:
            out.append(f"{head}: " + "; ".join(x["raw"] + (f" (câu trích: {', '.join(x['found'])})" if x["found"] else "")
                                               for x in got) + ". Hãy nghe lại để đối chiếu.")
    return out
