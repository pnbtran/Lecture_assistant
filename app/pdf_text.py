"""Đọc chữ trong trang PDF, trả lại chỉ số và ký hiệu Cambria Math bị thiếu mã Unicode.

"Microsoft Print to PDF" không ghi mã Unicode cho glyph chỉ số và ngoặc lớn. pypdf khi đó in số thứ tự glyph
như một ký tự, nên M₁ thành «M» kèm một chữ Oriya. Bảng dưới lấy từ GSUB (ssty) và MATH của Cambria Math 6.99.
Cùng một glyph dùng cho chỉ số dưới và số mũ, nên phải xét vị trí dòng: 10⁴ không được thành 104."""
from __future__ import annotations

import re

VERSION = 1                    # đổi khi cách đọc đổi, để chỉ mục đọc lại PDF

_LOWER = "abcdefghijklmnopqrstuvwxyz"
_GREEK = "αβγδεζηθικλμνξοπρςστυφχψω"
SCRIPT = {**{0x0B34 + i: c for i, c in enumerate("0123456789+−=")},
          **{0x0BBA + i: c for i, c in enumerate(_LOWER.upper() + _LOWER)},
          **{0x0C08 + i: c for i, c in enumerate(_GREEK)}}
LARGE = {0x0D6E: "(", 0x0D72: ")", 0x0DA8: "√", 0x0DB1: "∫", 0x0DCD: "∑", 0x1242: "[", 0x1243: "]"}
# Glyph có mã Unicode đúng, dùng để nhận ra Cambria Math vì tên font trong PDF đã bị ẩn.
_KNOWN = {**{0x0372 + i: c for i, c in enumerate("0123456789")},
          **{0x0723 + i: chr(0x1D434 + i) for i in range(26)},
          **{0x073D + i: chr(0x1D44E + i) for i in range(26) if i != 7},
          0x0D45: "+", 0x0D46: "−", 0x0D4C: "=", 0x123A: "(", 0x123B: ")", 0x123E: "[", 0x123F: "]"}
_SUB = dict(zip("0123456789+−=aehijklmnoprstuvxβγρφχ", "₀₁₂₃₄₅₆₇₈₉₊₋₌ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓᵦᵧᵨᵩᵪ"))
_SUP = dict(zip("0123456789+−=in", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼ⁱⁿ"))
_PAIR = re.compile(rb"<([0-9A-Fa-f]{4})>\s*<((?:[0-9A-Fa-f]{4})+)>")


def _codes(font) -> set | None:
    """Các glyph đã có mã Unicode nếu đây là Cambria Math, ngược lại None."""
    try:
        if font["/Encoding"] != "/Identity-H":
            return None
        raw = font["/ToUnicode"].get_object().get_data()
    except (KeyError, TypeError, AttributeError):
        return None
    if b"beginbfrange" in raw:                 # chưa gặp ở loại PDF này, không đoán
        return None
    found = {}
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", raw, re.S):
        for code, value in _PAIR.findall(block):
            found[int(code, 16)] = bytes.fromhex(value.decode()).decode("utf-16-be", "replace")
    same = [found[c] == ch for c, ch in _KNOWN.items() if c in found]
    return set(found) if same and all(same) else None


def page_text(page) -> str:
    out, seen, base = [], {}, None             # base: (độ cao, cỡ chữ) của dòng chữ chính gần nhất

    def visit(text, cm, tm, font, size):
        nonlocal base
        if not text:
            return
        key = id(font)
        if key not in seen:
            seen[key] = (font, _codes(font) if font else None)
        known = seen[key][1]
        y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
        height = abs(tm[3] * cm[3]) * (size or 0)
        fixed, script = [], False
        for ch in text:
            code = ord(ch)
            if known is None or code in known or code not in SCRIPT and code not in LARGE:
                fixed.append(ch)
            elif code in LARGE:
                fixed.append(LARGE[code])
            else:
                script = True
                c = SCRIPT[code]
                rise = y - base[0] if base else 0
                limit = 0.1 * base[1] if base else 0
                if rise > limit:
                    fixed.append(_SUP.get(c, "^" + c))
                elif rise < -limit:
                    fixed.append(_SUB.get(c, "_" + c))
                else:
                    fixed.append("_" + c)      # không rõ vị trí: tách khỏi số đứng trước
        out.append((text, "".join(fixed)))
        if text.strip() and not script and (base is None or height >= 0.95 * base[1] or abs(y - base[0]) > base[1]):
            base = (y, height)

    plain = page.extract_text(visitor_text=visit) or ""
    # pypdf ghép trang từ chính các mẩu này. Nếu một phiên bản khác ghép khác đi thì giữ nguyên chữ của pypdf.
    return "".join(new for _, new in out) if "".join(old for old, _ in out) == plain else plain
