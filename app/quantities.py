"""
quantities.py — đọc số liệu kỹ thuật trong câu tiếng Nga và tiếng Việt: chữ số, số viết bằng chữ tiếng Nga, dấu phẩy
thập phân, đơn vị, công thức LaTeX đơn giản. Thuần Python, không model, không mạng, không đọc ghi tệp.

  «двадцать пять герц» = 25 Гц = 25 Hz        «двенадцать целых пять десятых» = 12,5        0,025 м = 25 mm
  «два на десять в пятой степени» = 2·10^5     «тридцать килоньютон на метр» = 30 kN/m

Dùng để so thẻ ôn tập với lời giảng (verification.check_quantities) và chấm số liệu của bản phiên âm (asr_eval.py).
Đây là bộ luật, có thể đọc sót: với thẻ ôn tập, kết quả chỉ được dùng để CẢNH BÁO, không để kết luận đúng sai.
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass

# --------------------------------------------------------------------------- #
# Số viết bằng chữ tiếng Nga -> chữ số
# --------------------------------------------------------------------------- #

_I = "(?:ь|и|ью)"
_CARD = [
    (0, "ноль|нол[яюе]м?|нул[ьяюе]м?"), (1, "один|одн(?:а|о|ого|ому|им|ой|у|ом)"), (2, "два|две|двух|двум|двумя"),
    (3, "три|трех|трем|тремя"), (4, "четыре|четырех|четырем|четырьмя"), (5, "пят" + _I), (6, "шест" + _I),
    (7, "сем" + _I), (8, "вос(?:емь|ьми|емью|ьмью)"), (9, "девят" + _I), (10, "десят" + _I),
    (11, "одиннадцат" + _I), (12, "двенадцат" + _I), (13, "тринадцат" + _I), (14, "четырнадцат" + _I),
    (15, "пятнадцат" + _I), (16, "шестнадцат" + _I), (17, "семнадцат" + _I), (18, "восемнадцат" + _I),
    (19, "девятнадцат" + _I), (20, "двадцат" + _I), (30, "тридцат" + _I), (40, "сорока?"),
    (50, "пят(?:ь|и|ью)десят[иь]?ю?"), (60, "шест(?:ь|и|ью)десят[иь]?ю?"), (70, "сем(?:ь|и|ью)десят[иь]?ю?"),
    (80, "вос(?:емь|ьми|емью|ьмью)десят[иь]?ю?"), (90, "девяност[оа]"), (100, "ст[оа]"),
    (200, "двести|двухсот|двумстам"), (300, "триста|трехсот|тремстам"), (400, "четыреста|четырехсот|четыремстам"),
    (500, "пят(?:ь|и)сот"), (600, "шест(?:ь|и)сот"), (700, "сем(?:ь|и)сот"), (800, "вос(?:емь|ьми)сот"),
    (900, "девят(?:ь|и)сот"), (1000, "тысяч(?:а|и|у|ей|ами|ью|ам)?"), (10**6, "миллион(?:а|ов|у|ам|ами|ы)?"),
    (10**9, "миллиард(?:а|ов|у|ам|ами|ы)?")]
_ORD_END = "(?:ый|ой|ий|ого|ому|ым|ом|ая|ую|ое|ые|ых|ыми)"
_ORD = [(1, "перв" + _ORD_END), (2, "втор" + _ORD_END), (3, "трет(?:ий|ьего|ьему|ьим|ьем|ья|ьей|ью|ье|ьи|ьих|ей|и)"),
        (4, "четверт" + _ORD_END + "|четверт(?:ь|и|ей|ью)"), (5, "пят" + _ORD_END), (6, "шест" + _ORD_END),
        (7, "седьм" + _ORD_END), (8, "восьм" + _ORD_END), (9, "девят" + _ORD_END), (10, "десят" + _ORD_END)] + [
        (n, stem + _ORD_END) for n, stem in (
            (11, "одиннадцат"), (12, "двенадцат"), (13, "тринадцат"), (14, "четырнадцат"), (15, "пятнадцат"),
            (16, "шестнадцат"), (17, "семнадцат"), (18, "восемнадцат"), (19, "девятнадцат"), (20, "двадцат"),
            (30, "тридцат"), (40, "сороков"), (50, "пятидесят"), (60, "шестидесят"), (70, "семидесят"),
            (80, "восьмидесят"), (90, "девяност"), (100, "сот"), (1000, "тысячн"), (10**4, "десятитысячн"),
            (10**6, "миллионн"))]
_CARD_RX = [(v, re.compile(p)) for v, p in _CARD]
_ORD_RX = [(v, re.compile(p)) for v, p in _ORD]
_HALF = {"полтора": 1.5, "полторы": 1.5, "полутора": 1.5, "половина": 0.5, "половину": 0.5, "половины": 0.5,
         "половине": 0.5, "половиной": 0.5, "треть": 1 / 3, "четверть": 0.25}
_WORD = re.compile(r"[А-Яа-я]+|\d+(?:[.,]\d+)?")


def _lookup(table, w):
    return next((v for v, rx in table if rx.fullmatch(w)), None)


def _fmt(v: float) -> str:
    return f"{v:.12g}" if abs(v) < 1e12 else repr(v)


class _Words:
    """Các từ liền nhau (chỉ cách nhau bằng khoảng trắng) của một đoạn văn."""

    def __init__(self, text: str):
        self.text = text
        self.t = []
        prev = None
        for m in _WORD.finditer(text):
            joined = prev is not None and text[prev:m.start()].isspace()
            self.t.append((m.start(), m.end(), m.group(0).lower(), joined))
            prev = m.end()

    def word(self, i, first=False):
        """Từ thứ i nếu nối liền với từ trước (hoặc là từ đầu của cụm)."""
        return self.t[i][2] if i < len(self.t) and (first or self.t[i][3]) else None

    def cardinal(self, i, first=True):
        """(giá trị, chỉ số sau cụm, có chữ không) hoặc None."""
        total, cur, last, used, spelled = 0.0, 0.0, math.inf, False, False
        while (w := self.word(i, first and not used)) is not None:
            if w[0].isdigit():
                if used:
                    break
                v, digit = float(w.replace(",", ".")), True
                if v > 1e15:
                    break
            else:
                v, digit = _lookup(_CARD_RX, w), False
                if v is None:
                    break
            if v >= 1000 and not digit:
                if v >= last:
                    break
                total, cur, last = total + (cur or 1) * v, 0.0, v
            elif used and (v == 0 or cur % (1000 if v >= 100 else 100 if v >= 10 else 10) or 10 < cur % 100 < 20
                           or cur != int(cur) or (cur == 10 and v < 10)):
                break
            else:
                cur += v
            used, spelled, i = True, spelled or not digit, i + 1
            if v == 0 or digit and self.word(i) is not None and (_lookup(_CARD_RX, self.word(i)) or 0) < 1000:
                break
        return (total + cur, i, spelled) if used else None

    def number(self, i):
        """Số đầy đủ bắt đầu ở từ i: (chuỗi chữ số, chỉ số sau cụm) hoặc None nếu không có chữ nào cần đổi."""
        w = self.word(i, True)
        if w in _HALF:
            return _fmt(_HALF[w]), i + 1
        c = self.cardinal(i)
        if not c:
            o = _lookup(_ORD_RX, w) if not w[0].isdigit() else None
            return (f"{o}-й", i + 1) if o else None
        n, j, spelled = c
        whole = bool(re.fullmatch("цел(?:ых|ая|ой|ую|ые)", self.word(j) or ""))
        k = j + 1 if whole else j
        if self.word(k) == "и":                                   # «две целых и пять десятых», «два и пять десятых»
            k += 1
        if k > j and (f := self.cardinal(k, False)):              # phần thập phân: … десятых / сотых / тысячных
            d = _lookup(_ORD_RX, self.word(f[1]) or "")
            if d in (10, 100, 1000, 10**4) and f[0] < d:
                return _fmt(n + f[0] / d), f[1] + 1
        if whole:
            return _fmt(n), j + 1
        if self.word(j) == "с" and self.word(j + 1) == "половиной":
            return _fmt(n + 0.5), j + 2
        nx = self.word(j) or ""
        d = _lookup(_ORD_RX, nx)
        if d and n == int(n):
            if n >= 20 and n % 10 == 0 and d < 10 and not re.fullmatch("трет[иь]|четверт[иь]", nx):
                return f"{_fmt(n + d)}-й", j + 1                  # «двадцать пятого» = 25-й
            if d > 1 and (n == 1 and re.search("(?:ая|ой|ую|ь)$", nx) or n > 1 and re.search("(?:ых|ым|ыми|и|ей)$", nx)):
                return _fmt(n / d), j + 1                         # «три четверти», «одна вторая», «пять десятых»
        return (_fmt(n), j) if spelled else None


def spell_to_digits(text: str) -> str:
    """Đổi số viết bằng chữ tiếng Nga thành chữ số; phần còn lại giữ nguyên. Thứ tự: «пятой» -> «5-й»."""
    text = unicodedata.normalize("NFC", text).replace("ё", "е").replace("Ё", "Е")
    w = _Words(text)
    out, pos, i = [], 0, 0
    while i < len(w.t):
        r = w.number(i)
        if not r:
            i += 1
            continue
        out += [text[pos:w.t[i][0]], r[0]]
        pos, i = w.t[r[1] - 1][1], r[1]
    return "".join(out) + text[pos:]


# --------------------------------------------------------------------------- #
# Đơn vị: quy về SI bằng thứ nguyên (dài, khối lượng, thời gian, góc, khác)
# --------------------------------------------------------------------------- #

_L, _M, _T, _A, _PCT, _TIMES = ({"L": 1}, {"M": 1}, {"T": 1}, {"A": 1}, {"%": 1}, {"x": 1})
_HZ, _F, _P, _J, _W = {"T": -1}, {"M": 1, "L": 1, "T": -2}, {"M": 1, "L": -1, "T": -2}, \
    {"M": 1, "L": 2, "T": -2}, {"M": 1, "L": 2, "T": -3}
_SYM = {}
for _names, _k, _d in (
        (("Hz", "Гц", "гц"), 1, _HZ), (("kHz", "кГц", "кгц"), 1e3, _HZ), (("MHz", "МГц"), 1e6, _HZ),
        (("m", "м"), 1, _L), (("mm", "мм"), 1e-3, _L), (("cm", "см"), 1e-2, _L), (("dm", "дм"), 1e-1, _L),
        (("km", "км"), 1e3, _L), (("s", "сек", "с"), 1, _T), (("ms", "мс"), 1e-3, _T), (("min", "мин"), 60, _T),
        (("N", "Н"), 1, _F), (("kN", "кН", "кн"), 1e3, _F), (("MN", "МН"), 1e6, _F),
        (("Nm", "Нм"), 1, _J), (("kNm", "кНм"), 1e3, _J), (("MNm", "МНм"), 1e6, _J),
        (("Pa", "Па"), 1, _P), (("kPa", "кПа", "кпа"), 1e3, _P), (("MPa", "МПа", "мпа"), 1e6, _P), (("GPa", "ГПа", "гпа"), 1e9, _P),
        (("kg", "кг"), 1, _M), (("Дж", ), 1, _J), (("кДж", ), 1e3, _J), (("Вт", ), 1, _W), (("кВт", "kW"), 1e3, _W),
        (("rad", "рад"), 1, _A), (("°", "град"), math.pi / 180, _A), (("об", ), 2 * math.pi, _A), (("%", ), 1, _PCT)):
    for _n in _names:
        _SYM[_n] = (_k, _d)
_RU = "(?:а|ов|ы|у|ом|ам|ах|ами|е)?"
_WORDS = [(re.compile(p, re.IGNORECASE), k, d) for p, k, d in (
    ("килогерц" + _RU, 1e3, _HZ), ("мегагерц" + _RU, 1e6, _HZ), ("герц" + _RU + "|hertz|héc", 1, _HZ),
    ("квадратн[а-я]+ миллиметр" + _RU + "|mi-?li-?mét vuông", 1e-6, {"L": 2}),
    ("квадратн[а-я]+ сантиметр" + _RU + "|(?:xen|cen)timét vuông", 1e-4, {"L": 2}),
    ("квадратн[а-я]+ метр" + _RU + "|mét vuông", 1, {"L": 2}), ("кубическ[а-я]+ метр" + _RU + "|mét khối", 1, {"L": 3}),
    ("миллиметр" + _RU + "|mi-?li-?mét", 1e-3, _L), ("сантиметр" + _RU + "|(?:xen|cen)timét", 1e-2, _L),
    ("дециметр" + _RU, 1e-1, _L), ("километр" + _RU + "|ki-?l[oô]-?mét", 1e3, _L), ("метр" + _RU + "|mét", 1, _L),
    ("миллисекунд[аыуе]?(?:ами|ах|ам)?|mi-?li-?giây", 1e-3, _T), ("секунд[аыуе]?(?:ами|ах|ам)?|giây", 1, _T),
    ("минут[аыуе]?(?:ами|ах|ам)?|phút", 60, _T), ("час(?:а|ов|у)?(?![а-я])", 3600, _T),
    ("килоньютон" + _RU + "|ki-?l[oô]-?ni[uư]-?tơn", 1e3, _F), ("меганьютон" + _RU, 1e6, _F),
    ("ньютон" + _RU + "|ni[uư]-?tơn|newton", 1, _F),
    ("килопаскал[а-я]*|kilopascal", 1e3, _P), ("мегапаскал[а-я]*|megapascal", 1e6, _P),
    ("гигапаскал[а-я]*|gigapascal", 1e9, _P), ("паскал[а-я]*|pascal", 1, _P),
    ("килограмм" + _RU + "|ki-?l[oô]-?gam", 1, _M), ("тонн[аыуе]?|tấn", 1e3, _M),
    ("радиан" + _RU + "|radian", 1, _A), ("градус" + _RU + "|độ(?! (?:cứng|bền|lớn|dài|võng|dày|cao|lệch))", math.pi / 180, _A),
    ("оборот" + _RU + "|vòng", 2 * math.pi, _A), ("процент" + _RU + "|phần trăm", 1, _PCT),
    ("раза?(?![а-я])|lần", 1, _TIMES))]
_SYM_RX = re.compile("(?:" + "|".join(sorted(map(re.escape, _SYM), key=len, reverse=True)) + r")(?![^\W\d_])")
_POW = re.compile(r"\^?\(?(-?[234])\)?(?![\d.,]\d)")
_S_PREPOSITION = re.compile(r"\s*(?:$|[.,;:)!?/·*\x03]|\^)")        # «равна 5 с учётом»: «с» là giới từ, không phải giây


def _atom(text: str, i: int):
    m = _SYM_RX.match(text, i)
    if m:
        if m.group(0) == "с" and not _S_PREPOSITION.match(text, m.end()):
            return None
        k, d = _SYM[m.group(0)]
    else:
        for rx, k, d in _WORDS:
            m = rx.match(text, i)
            if m and not (m.end() < len(text) and text[m.end()].isalpha()):
                break
        else:
            return None
    end, p = m.end(), 1
    if q := _POW.match(text, end):
        p, end = int(q.group(1)), q.end()
    elif q := re.compile(r"\s+(?:в (квадрате|кубе))").match(text, end):
        p, end = 2 if q.group(1) == "квадрате" else 3, q.end()
    return k ** p, {a: b * p for a, b in d.items()}, end


def _unit(text: str, i: int):
    """Đơn vị ghép bắt đầu ở i: (hệ số về SI, thứ nguyên, vị trí cuối) hoặc None."""
    a = _atom(text, i)
    if not a:
        return None
    k, dims, end = a[0], dict(a[1]), a[2]
    while True:
        for rx, sign in ((_MUL, 1), (_DIV, -1), (_PER_TIME, -1), (_GAP, 1)):
            m = rx.match(text, end)
            b = _atom(text, m.end()) if m else None
            if not b or rx is _PER_TIME and set(b[1]) != {"T"} or rx is _GAP and (dims != _F or b[1] != _L):
                continue
            k *= b[0] ** sign
            for d, p in b[1].items():
                dims[d] = dims.get(d, 0) + sign * p
            end = b[2]
            break
        else:
            return k, tuple(sorted((d, p) for d, p in dims.items() if p)), end


_MUL, _DIV = re.compile(r"\s*[·*∙⋅×]\s*"), re.compile(r"\s*/\s*|\s+(?:на|trên|mỗi)\s+")
_PER_TIME, _GAP = re.compile(r"\s+в\s+"), re.compile(r"\s+")

# --------------------------------------------------------------------------- #
# Tìm số liệu
# --------------------------------------------------------------------------- #

_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_NUM = re.compile(r"(?<![\w.,])(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)|\d+)(?:[.,]\d+)*")
_SCI = re.compile(r"\s*(?:[·*∙⋅×]|на)\s*10\s*(?:\^\s*\(?\s*([-−]?\d{1,4})\s*\)?|в\s+(минус\s+)?(\d{1,4})(?:-й)?(?:\s+степени)?)")
_TEN = re.compile(r"\^\s*\(?\s*([-−]?\d{1,4})\s*\)?|\s+в\s+(минус\s+)?(\d{1,4})-й(?:\s+степени)?")
_FRAC = re.compile(r"\(?(?<![\w.,])(\d+)\)?\s*/\s*\(?(\d+)\)?(?![\w.,]\d)")
_REF = re.compile(r"(?:công thức|phương trình|hình|bảng|chương|mục|bài|ví dụ|câu|bước|phần|лекци[яи]|формул[аеы]|рис\.?|№)"
                  r"\s*(?:số\s*)?\(?\s*\d+(?:\.\d+)*\)?(?!\s*(?:%|\d))", re.IGNORECASE)
_LIST = re.compile(r"(?:^|\n)[ \t]*\d{1,2}[.)](?=\s+\D)|(?<=\s)\d{1,2}\)(?=\s)|\(\d{1,2}\)(?=\s)")
_CITE = re.compile(r"\[\d+(?:\s*[,;]\s*\d+)*\]")

_DASH = "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe63\uff0d"      # mọi loại gạch có thể được gõ làm dấu trừ
_PAUSE = "\u2014\u2015"                                                   # gạch dài: thường là gạch câu «— 25 метров»
_BEFORE_SIGN = "=<>≤≥≈~+*/×·⋅∙^:([{|«\"'…\x01\x02" + _DASH                # đứng ngay trước dấu trừ thì đó là dấu âm
_MINUS = re.compile(r"(?<![\w-])минус\s+$")


def is_negative(text: str, i: int) -> bool:
    """Số bắt đầu ở text[i] có mang dấu âm không.

      có    : «-3,7» «− 3,7» «M = - 25» «момент -25» «момент − 25» «10^-3» «минус 25» «12 -6 -12» (hàng ma trận)
      không : «10–15» «10 - 15» «СП-20» «5 минус 3» «длина – 3 м» (gạch câu) «— 25 метров» «плюс-минус 5»"""
    p = text[max(0, i - 40):i].lower().replace("...", "…")
    if m := _MINUS.search(p):
        left = p[:m.start()].rstrip()
        return not left[-1:].isdigit() and not left.endswith("плюс")
    s = p.rstrip()
    if not s or s[-1] not in _DASH:
        return False
    dash, left = s[-1], s[:-1].rstrip()
    glued, spaced, prev = p == s, left != s[:-1], left[-1:]      # dính liền số? có khoảng trắng trước gạch? ký tự đứng trước
    if not prev or prev in _BEFORE_SIGN:
        return glued or dash not in _PAUSE
    if glued:
        return spaced and dash not in _PAUSE or prev in ",;"
    return dash == "\u2212" and not prev.isdigit() and prev not in ")]}%°"      # «−» không bao giờ là gạch câu


@dataclass(frozen=True)
class Quantity:
    raw: str                       # đúng như viết trong câu (sau khi đổi chữ thành số)
    values: tuple                  # các cách đọc hợp lệ của con số ("1.000" = 1 hoặc 1000), CHƯA nhân hệ số đơn vị
    factor: float = 1.0
    dim: tuple | None = None       # None = không có đơn vị
    formula: bool = False          # nằm trong công thức $…$
    power: bool = False            # số mũ
    parts: tuple = ()              # phân số a/b: (a, b)
    negative: bool = False         # có dấu âm; values, same_value và same_number chỉ nói về TRỊ TUYỆT ĐỐI

    def same_value(self, other: "Quantity") -> bool:
        return any(math.isclose(a * self.factor, b * other.factor, rel_tol=1e-6, abs_tol=1e-15)
                   for a in self.values for b in other.values)

    def same_number(self, other: "Quantity") -> bool:
        return any(math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-15) for a in self.values for b in other.values)


def _tex(m) -> str:
    s = m.group(1) or m.group(2)
    s = re.sub(r"\\(?:text|mathrm|operatorname|rm)\s*\{([^{}]*)\}", lambda u: "\x01" + u.group(1).strip() + " ", s)
    s = s.replace("{,}", ",").replace(r"\%", "\x01%")
    s = re.sub(r"\^\s*\{?\s*\\circ\s*\}?", "\x01°", s)
    s = re.sub(r"_\s*(?:\{[^{}]*\}|\\?\w)", "", s)                                 # chỉ số dưới không phải số liệu
    for _ in range(3):
        s = re.sub(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"(\1)/(\2)", s)
    s = re.sub(r"\\[dt]?frac\s*(\d)\s*(\d)", r"(\1)/(\2)", s)
    s = re.sub(r"\\(?:cdot|times)(?![a-zA-Z])", "·", s)
    s = re.sub(r"\^\s*\{([^{}]*)\}", r"^(\1)", s)
    s = re.sub(r"\\(?:[,;:! ]|quad|qquad)", " ", s)
    s = re.sub(r"\\[a-zA-Z]+", " ", s)
    return "\x02" + s.replace("{", "(").replace("}", ")") + "\x03"


def superscripts(text: str) -> str:
    """10⁻³ -> 10^(-3)"""
    return re.sub("[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+", lambda m: "^(" + m.group(0).translate(_SUP) + ")", text)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"\$\$?([^$]{1,400})\$\$?|\\\((.{1,400}?)\\\)", _tex, text)
    text = text.replace(r"\%", "%")
    return spell_to_digits(superscripts(text))


def _readings(s: str) -> tuple:
    s = re.sub(r"[ \u00a0\u202f]", "", s)
    seps = re.findall(r"[.,]", s)
    if not seps:
        return (float(s),)
    if len(seps) > 1:                                # 1.234,5 hoặc 1.234.567; còn lại (3.7.2, 16.01.2026) không phải số đo
        groups = re.split(r"[.,]", s)
        mixed = len(set(seps)) == 2 and len(set(seps[:-1])) == 1
        if len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:-1]) and (mixed or len(groups[-1]) == 3):
            return (float("".join(groups[:-1]) + ("." if mixed else "") + groups[-1]),)
        return ()
    a, b = re.split(r"[.,]", s)
    dec = float(a + "." + b)
    return (dec, float(a + b)) if len(b) == 3 and a != "0" and len(a) <= 3 else (dec,)


def quantities(text: str, every: bool = False) -> list[Quantity]:
    """Mọi số liệu trong câu, theo thứ tự xuất hiện. Bỏ số trích dẫn [n], số thứ tự và số hiệu hình/công thức
    (every=True: giữ cả các số đó, để chấm phiên âm)."""
    t = normalize(text if every else _CITE.sub(" ", text))
    skip = [] if every else [m.span() for rx in (_REF, _LIST) for m in rx.finditer(t)]
    out, done, waiting = [], 0, []
    for m in _NUM.finditer(t):
        if m.start() < done or any(a <= m.start() < b for a, b in skip):
            continue
        inside = t.rfind("\x02", 0, m.start()) > t.rfind("\x03", 0, m.start())
        power = bool(re.search(r"\^\s*\(?\s*[-−]?$", t[:m.start()]))
        vals, at, end, parts = _readings(m.group(0)), m.start(), m.end(), ()
        if not vals:
            continue
        f = _FRAC.match(t, m.start() - (t[m.start() - 1:m.start()] == "(")) if not power else None
        if f and float(f.group(2)):
            parts = (float(f.group(1)), float(f.group(2)))
            vals, at, end = (parts[0] / parts[1],), f.start(), f.end()
        elif not power and (x := _SCI.match(t, end)):
            e = int((x.group(1) or x.group(3)).replace("−", "-")) * (-1 if x.group(2) else 1)
            vals, end = tuple(v * _ten(e) for v in vals), x.end()
        elif m.group(0) == "10" and not power and (x := _TEN.match(t, end)):
            e = int((x.group(1) or x.group(3)).replace("−", "-")) * (-1 if x.group(2) else 1)
            vals, end = (_ten(e),), x.end()
        # đơn vị: ngay sau số. Trong công thức chữ cái thường là BIẾN (2m, 3N) nên chỉ nhận \text{…}; ngoài công thức,
        # chữ hoa đơn lẻ dính liền số ("2N") cũng coi là biến.
        gap = re.compile(r"\s*\x01\s*|\s*\x03\s*|\s*(?=[°%])" if inside else r"[ \u00a0]*").match(t, end)
        u = _unit(t, gap.end()) if gap and not power else None
        if u and not inside and gap.end() == end and re.match(r"[NНsсmм](?![\w/])", t[end:]) and t[end] in "NНsс":
            u = None
        q = Quantity(_clean(t[m.start():u[2] if u else end]).rstrip(")") if parts else _clean(t[m.start():u[2] if u else end]), vals, u[0] if u else 1.0, u[1] if u else None,
                     inside, power, parts, is_negative(t, at))
        out.append(q)
        if u:                                        # «10–15 Гц», «10 и 15 герц»: chung đơn vị với số sau
            for k in waiting:
                out[k] = Quantity(f"{out[k].raw} {_clean(t[gap.end():u[2]])}", out[k].values, u[0], u[1], out[k].formula,
                                  negative=out[k].negative)
        done = u[2] if u else end
        dash = re.compile(r"\s*(?:[–—-]|до|đến|…|\.\.\.|и|или)\s*(?=\d)").match(t, done)
        waiting = waiting + [len(out) - 1] if dash and not u and not power else []
        if dash:
            done = dash.end()
    return out


def _ten(e: int) -> float:
    return 10.0 ** max(-300, min(300, e))


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x01-\x03]", " ", s.replace(")/(", "/"))).strip()


def spoken_extras(text: str) -> list[Quantity]:
    """Cách nói tắt trong lời giảng, chỉ dùng làm CĂN CỨ ỦNG HỘ: «два и пять» có thể là 2,5; «в кубе» = mũ 3."""
    t = normalize(text).lower()
    out = [Quantity(m.group(0), (float(f"{m.group(1)}.{m.group(2)}"),))
           for m in re.finditer(r"(?<![\w.,])(\d+) (?:и|точка|запятая) (\d{1,3})(?![\w.,]\d)", t)]
    for rx, v in ((r"квадрат", 2), (r"\bкуб|трет\w+ степен", 3), (r"вдвое|удво|пополам", 2), (r"втрое|утро(?:ен|ит)", 3)):
        if re.search(rx, t):
            out.append(Quantity(rx, (float(v),)))
    return out
