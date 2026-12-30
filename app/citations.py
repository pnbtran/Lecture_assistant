"""Tách câu, kiểm tra số trích dẫn và đối chiếu câu gốc. Không gọi model."""
from __future__ import annotations

import math
import re
import unicodedata

import evidence


CITE_RE = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")


def check_citations(answer: str, n: int) -> tuple[str, list[int], list[int]]:
    """Gỡ trích dẫn không tồn tại; trả về (câu trả lời đã sửa, các số hợp lệ đã dùng, các số bị gỡ)."""
    used, bad = [], []

    def fix(m):
        nums = [int(x) for x in re.split(r"\s*[,;]\s*", m.group(1))]
        if 0 in nums:                    # vd khoảng [0, 1] trong công thức — không phải trích dẫn
            return m.group(0)
        ok = [x for x in nums if 1 <= x <= n]
        bad.extend(x for x in nums if not 1 <= x <= n)
        for x in ok:
            if x not in used:
                used.append(x)
        return "".join(f"[{x}]" for x in ok)

    fixed = CITE_RE.sub(fix, answer)
    return fixed, used, bad


# --------------------------------------------------------------------------- #
# 5. Kiểm tra chéo: model thứ hai (khác họ) đối chiếu từng câu với đúng nguồn nó trích
# --------------------------------------------------------------------------- #

VERIFY_PROMPT = """\
You are a strict fact-checker. You get a QUESTION, numbered SOURCES and numbered CLAIMS (an answer split into
sentences, possibly in Vietnamese). For each claim decide whether the sources IT CITES support it.
Sources are Russian lecture transcripts from speech recognition (they contain recognition errors), research
papers, photos of the blackboard read by a machine, or table rows. Your own knowledge does NOT count as support.

Verdicts:
- "supported": the cited sources clearly state or directly imply the claim.
- "partial": part of the claim is supported, but some detail (number, condition, name, direction) is not.
- "unsupported": the cited sources do not say this, say the opposite, or are about another topic.
- "off_topic": the sources support it, but it is about a DIFFERENT event/situation than the QUESTION asks.
Watch for reversed meaning: "obtuse" (тупой, tù) vs "acute" (острый, nhọn), "equals zero" vs "is maximal",
"tension" vs "compression". If the claim reverses the source, the verdict is "unsupported".

For "supported" and "partial" you MUST give "quote": 5-25 consecutive words copied EXACTLY from one cited
source, in its original language, character by character (keep its recognition errors). Never translate or
paraphrase the quote. If you cannot find such words, the verdict is "unsupported" and "quote" is "".

QUESTION the answer was written for: {question}

SOURCES:
{sources}

Return ONLY JSON: {{"results": [{{"id": 1, "verdict": "supported|partial|unsupported|off_topic", "quote": "...", "note": "max 12 words, written in Vietnamese (tiếng Việt)"}}]}}

CLAIMS:
{claims}
"""

SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+|\n+")
CITE_AFTER_PUNCT = re.compile(r"([.!?…])\s*((?:\[\d+(?:\s*[,;]\s*\d+)*\]\s*)+)")


def normalize_citations(ans: str) -> str:
    """'… câu. [1][3] Câu sau' -> '… câu [1][3]. Câu sau' (trích dẫn thuộc về câu đứng TRƯỚC nó)."""
    def mv(m):
        cites = re.sub(r"\s+", "", m.group(2))
        return f" {cites}{m.group(1)} "
    return re.sub(r"[ \t]{2,}", " ", CITE_AFTER_PUNCT.sub(mv, ans)).strip()
NOT_FOUND_RE = re.compile(r"((không|chưa) (tìm thấy|có thông tin|đề cập|nêu|nói|cung cấp)|không chứa|"
                          r"нет (информации|сведений)|не содерж|не найден|не упомина)",
                          re.IGNORECASE)


CONCLUSION_RE = re.compile(r"\s*(do đó|vì vậy|vì thế|tóm lại|như vậy|nói cách khác|kết luận|"
                           r"таким образом|итак|следовательно|в итоге)\b", re.IGNORECASE)


TASKLINE_RE = re.compile(r"\s*(yêu cầu|đề yêu cầu|bước này yêu cầu)\s*:", re.IGNORECASE)


def split_claims(ans: str) -> list[dict]:
    """Tách câu trả lời thành các câu; mỗi câu kèm số nguồn nó trích."""
    out = []
    for part in SENT_SPLIT.split(ans):
        t = part.strip()
        if len(re.sub(CITE_RE, "", t).strip(" -*•.:")) < 8:
            continue
        cites = []
        for m in CITE_RE.finditer(t):
            for x in re.split(r"\s*[,;]\s*", m.group(1)):
                if x.isdigit() and int(x) not in cites:
                    cites.append(int(x))
        out.append({"text": t, "cites": cites})
    return out


_VI_ONLY = re.compile(r"[ăâđêôơưĂÂĐÊÔƠƯàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]")


def _qtoks(text: str) -> list[str]:
    # v2.14: gồm cả chữ tiếng Việt có dấu (trước đây 'Thông' bị cắt thành 'Th','ng' -> câu trích tiếng Việt
    # bị đổi nghĩa vẫn lọt qua). Tiếng Nga không đổi.
    text = unicodedata.normalize("NFC", text)
    return [w.lower().replace("ё", "е") for w in re.findall(r"[А-Яа-яЁёA-Za-zÀ-ɏḀ-ỿ]+|\d+", text)]


def quote_found(quote: str, texts: list[str]) -> bool:
    """Câu trích mà model kiểm tra đưa ra có THẬT SỰ nằm trong nguồn không (cho phép lệch vài từ).
    Đây là chốt chặn bằng code: model nhỏ hay 'gật đầu' cho qua, nhưng không bịa được câu có trong nguồn."""
    import difflib
    q = _qtoks(quote)
    if len(q) < 3:
        return False
    if any(c.isdigit() for c in quote) or evidence.formulas(quote):
        return any(evidence.literal_quote(quote, t) for t in texts)
    vi_quote = bool(_VI_ONLY.search(unicodedata.normalize("NFC", quote)))
    for t in texts:
        st = _qtoks(t)
        if not st:
            continue
        sset = set(st)
        # từ (≥ 4 chữ) của câu trích mà nguồn KHÔNG có: tối đa 1 (lỗi nhận dạng); 2+ = câu đã bị sửa.
        # 1 từ lệch chỉ được nhận nếu là lỗi chính tả, không phải từ trái nghĩa ('увеличивается' thay 'уменьшается')
        missing = [w for w in q if w not in sset and len(w) >= 4]
        if len(missing) > (1 if len(q) >= 8 else 0):
            continue
        if missing:
            w = missing[0]
            near = max((difflib.SequenceMatcher(None, w, x).ratio() for x in sset if abs(len(x) - len(w)) <= 3),
                       default=0.0)
            if near < 0.8 or any(w.startswith(a_) and any(x.startswith(b_) for x in sset)
                                 for a0, b0 in _ANTONYMS for a_, b_ in ((a0, b0), (b0, a0))):
                continue
        cov = sum(1 for w in q if w in sset) / len(q)
        run = difflib.SequenceMatcher(None, q, st, autojunk=False).find_longest_match(0, len(q), 0, len(st)).size
        if vi_quote:                     # v2.14: nguồn tiếng Việt do máy/người viết (không có lỗi nhận dạng):
            if run >= max(3, math.ceil(0.9 * len(q))):     # từ tiếng Việt là âm tiết ngắn -> đòi gần nguyên văn
                return True
            continue
        if (cov >= 0.8 and run >= min(5, len(q))) or (cov >= 0.95 and run >= 3):
            return True
    return False


_ANTONYMS = [("increas", "decreas"), ("увелич", "уменьш"), ("больш", "меньш"), ("выш", "ниж"), ("upper", "lower"),
             ("higher", "lower"), ("tensi", "compress"), ("растяж", "сжат"), ("шарнир", "защемл"), ("острый", "тупой"),
             ("остр", "туп"), ("stable", "unstable"), ("устойчив", "неустойчив"), ("возраст", "убыва"),
             ("положит", "отрицат"), ("maxim", "minim"), ("максим", "миним"), ("верн", "неверн")]
