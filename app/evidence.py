"""Đối chiếu ký hiệu và số liệu. Chỉ cảnh báo, không sửa nội dung, không tính biểu thức."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

import quantities as qt

_MATH = re.compile(r"\$\$?([^$]{1,400})\$\$?|\\\((.{1,400}?)\\\)|\\\[(.{1,400}?)\\\]")
_DECIMAL = re.compile(r"\d+(?:[.,]\d+)*")
_IDENT = re.compile(r"(?<!\d)\d+(?:[.,]\d+){2,}(?!\d)")


def formulas(text: str) -> list[str]:
    """So hình thức, bỏ khoảng trắng và ngoặc thừa quanh một chỉ số, giữ biến, dấu và nhóm."""
    out = []
    for match in _MATH.finditer(text):
        raw = next(g for g in match.groups() if g is not None)
        raw = unicodedata.normalize("NFC", raw).replace("−", "-")
        raw = re.sub(r"\s+", "", raw)
        raw = re.sub(r"([_^])\{([A-Za-z0-9])\}", r"\1\2", raw)
        out.append(raw)
    return out


def readings(text: str, *, every: bool = False) -> list[qt.Quantity]:
    # Áp dụng riêng cho bản dịch, không đổi chuẩn chấm ASR hay quy tắc cũ của thẻ.
    text = re.sub(r"(?i)\bâm\s+(?=\d)", "−", text)
    return qt.quantities(text, every=every)


def equivalent(a: qt.Quantity, b: qt.Quantity) -> bool:
    return (a.negative == b.negative and a.power == b.power
            and a.dim == b.dim and a.same_value(b))


def label(q: qt.Quantity) -> str:
    m = _DECIMAL.match(q.raw)
    value = m.group().replace(",", ".") if m else q.raw
    if q.power or "^" in q.raw or q.parts:
        value = ("^" if q.power else "") + q.raw
    return ("−" if q.negative else "") + value


def _written(src: str) -> list[qt.Quantity]:
    """Bỏ số 0–10 không đơn vị mà câu gốc viết bằng chữ («две задачи», «первая»).

    Tiếng Việt dịch thành «hai», «đầu tiên»: bộ đọc số không nhận ra nên trước đây báo nhầm."""
    digits = Counter(_DECIMAL.findall(src))
    out = []
    for q in readings(src, every=True):
        plain = not (q.dim or q.negative or q.power or q.formula or q.parts)
        if plain and re.fullmatch(r"\d|10", q.raw):
            if not digits[q.raw]:
                continue
            digits[q.raw] -= 1
        out.append(q)
    return out


def translation_warnings(src: str, vi: str) -> list[str]:
    """So cả số lần xuất hiện. Chấp nhận đổi đơn vị tương đương (25 мм = 2,5 cm)."""
    remaining = readings(vi, every=True)
    missing = []
    for q in _written(src):
        for i, other in enumerate(remaining):
            if equivalent(q, other):
                remaining.pop(i)
                break
        else:
            missing.append(label(q))
    # Không báo nhầm tháng bằng chữ được dịch thành số. Số đo mới vẫn phải đối chiếu.
    if not missing:
        missing.extend("thêm " + label(q) for q in remaining if q.dim or q.negative or q.power)
    ids = Counter(x.replace(",", ".") for x in _IDENT.findall(src))
    ids.subtract(x.replace(",", ".") for x in _IDENT.findall(vi))
    missing.extend(x for x, n in ids.items() if n > 0)
    if formulas(src) != formulas(vi):
        missing.append("công thức")
    return list(dict.fromkeys(missing))


def unsupported(claim: str, quote: str) -> list[str]:
    """Một số đo phải có trong chính câu trích, không mượn số từ đoạn khác."""
    need = [q for q in readings(claim) if q.dim or q.negative or q.power or q.formula
            or not all(v in (0, 1, 2) for v in q.values)]
    have = readings(quote)
    missing = [label(q) for q in need if not any(equivalent(q, s) for s in have)]
    if Counter(formulas(claim)) - Counter(formulas(quote)):
        missing.append("công thức")
    return missing


def literal_quote(quote: str, text: str) -> bool:
    """Trích số phải nguyên văn. Không cho '25' khớp một phần '125' hoặc '−25'."""
    def clean(s):
        return " ".join(unicodedata.normalize("NFC", s).replace("−", "-").split())

    wanted, source = clean(quote), clean(text)
    for match in re.finditer(re.escape(wanted), source):
        before, after = source[:match.start()], source[match.end():]
        if wanted[:1].isdigit():
            if re.search(r"(?:-|\bминус|\bâm)\s*$", before, re.I):
                continue
            if re.search(r"\d[.,]?$", before):
                continue
        if wanted[-1:].isalnum() and after[:1].isalnum():
            continue
        if wanted[-1:].isdigit() and re.match(r"[.,]\d", after):
            continue
        return True
    return False
