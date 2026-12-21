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

import re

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
    cited = [hits[n - 1] for n in claim.get("cites", []) if 1 <= n <= len(hits)]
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
    if cited and not (kinds & ORIGINAL_KINDS):
        orig_ok = bool(lecture_lookup) and any(lecture_lookup(h, claim.get("quote", "")) for h in cited
                                               if h.get("kind") == "summary")
        if not orig_ok:
            return "INFERRED", "chỉ dựa trên bản tóm tắt máy / ảnh bảng máy đọc, chưa đối chiếu được lời giảng gốc"
    ok, missing = numbers_supported(claim.get("text", ""), [h.get("text", "") for h in cited])
    if not ok:
        return "PARTIALLY_SUPPORTED", "số liệu không có trong nguồn: " + ", ".join(missing[:5])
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
    by_doc: dict[str, list[dict]] = {}
    for c in chunks:
        if c.get("kind") == "lecture":
            by_doc.setdefault(c["doc"], []).append(c)

    def lookup(hit: dict, quote: str) -> bool:
        if not quote or hit.get("start") is None:
            return False
        lo, hi = hit["start"] - 60, (hit.get("end") or hit["start"]) + 60
        texts = [c["text"] for c in by_doc.get(hit.get("doc"), []) if c["end"] >= lo and c["start"] <= hi]
        return bool(texts) and quote_found(quote, texts)
    return lookup
