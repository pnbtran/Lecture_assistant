"""
query_understanding.py — hiểu câu hỏi bằng LUẬT (không gọi LLM, không mạng): ý định + thực thể.

Ý định: theory, formula, exercise, requirement, deadline, comparison, temporal, term_lookup.
Thực thể: môn học (theo tên thư mục môn + bí danh), số bài giảng, ngày, số bài tập, ký hiệu toán, thuật ngữ tiếng Nga.

Kết quả chỉ là GỢI Ý: rag.search ghi lại trong kết quả; bộ lọc suy ra chỉ được áp dụng khi cấu hình truy xuất bật
`auto_filter` (mặc định tắt) — tránh lọc nhầm làm mất đoạn đúng.
"""
from __future__ import annotations

import re
from datetime import date

INTENT_RULES = [
    ("deadline", r"\b(deadline|hạn( chót| nộp)?|nộp (bài|trước|khi nào)|khi nào (phải )?nộp|bao giờ nộp)\b|"
                 r"\b(срок|дедлайн|до како|когда сдавать|когда сдать|сдать до)\w*"),
    ("requirement", r"\b(thầy|cô|giảng viên) (yêu cầu|dặn|bảo|giao|nói phải)|\byêu cầu (gì|của)|\bphải (làm|nộp|chuẩn bị)|"
                    r"\b(нужно|необходимо|обязательно|требован|задал|задали)\w*"),
    ("exercise", r"\b(bài tập|giải bài|lời giải|cách giải|đề bài|bài số|РГР|ргр)\b|"
                 r"\b(задач|задани|решени|домашн)\w*"),
    ("formula", r"\b(công thức|phương trình|biểu thức|đạo hàm|tích phân|ma trận|tính (theo|bằng))\b|"
                r"\b(формул|уравнен|выражени|интеграл|производн|матриц)\w*|[=∫∑Σ∂√]"),
    ("comparison", r"\b(so sánh|khác (gì|nhau)|giống (gì|nhau)|khác biệt|phân biệt|vs\.?)\b|"
                   r"\b(сравн|отлич|разниц|в чём разница)\w*"),
    ("temporal", r"\b(buổi (trước|tới|sau|hôm|này|đầu|cuối)|tuần (trước|này|sau|tới)|hôm (nay|qua|trước)|"
                 r"gần (đây|nhất)|lần (trước|đầu)|ngày \d{1,2})\b|"
                 r"\b(на прошлой|на этой|на следующей|вчера|сегодня|в прошлый раз|последн)\w*"),
    ("term_lookup", r"\b(là gì|nghĩa là|thuật ngữ|dịch( là)?|tiếng nga (là|gọi)|định nghĩa)\b|"
                    r"\b(что такое|что значит|термин|как переводится|определени)\w*"),
]
_INTENT_RE = [(name, re.compile(p, re.IGNORECASE)) for name, p in INTENT_RULES]

# bí danh -> tên thư mục môn hay gặp. Môn chỉ được nhận khi thư mục đó THỰC SỰ có trong danh sách môn truyền vào.
SUBJECT_ALIASES = {
    "динамика": ["động lực học", "dong luc hoc", "динамик", "dynamics"],
    "стромех": ["cơ học kết cấu", "co hoc ket cau", "строительная механика", "строймех", "стромех", "механика",
                "cơ kết cấu"],
    "Мат": ["toán", "математик", "math"],
    "физика": ["vật lý", "vat ly", "физик", "physics"],
    "Металл_конструкции": ["kết cấu thép", "металлическ", "металлоконструкц"],
    "АЯ": ["tiếng anh", "английск"],
}

MONTHS_RU = {"январ": 1, "феврал": 2, "март": 3, "апрел": 4, "ма": 5, "июн": 6, "июл": 7, "август": 8,
             "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12}
DATE_NUM = re.compile(r"(?<![\d.])(\d{1,2})[./-](\d{1,2})(?:[./-](20\d\d|\d\d))?(?![\d.])")
DATE_VI = re.compile(r"ngày (\d{1,2})(?:/| tháng )(\d{1,2})", re.IGNORECASE)
DATE_RU = re.compile(r"\b(\d{1,2})\s+(январ|феврал|март|апрел|мая|ма[ея]|июн|июл|август|сентябр|октябр|ноябр|декабр)\w*",
                     re.IGNORECASE)
LECTURE_NO = re.compile(r"\b(?:bài giảng|buổi|лекци[яиюей]|лек\.?|занятие)\s*(?:số\s*|№\s*)?(\d{1,2})\b", re.IGNORECASE)
EXERCISE_NO = re.compile(r"\b(?:bài tập|bài|задани[ея]|задача|ргр|РГР|упражнение)\s*(?:số\s*|№\s*)?"
                         r"(\d{1,2}(?:\.\d{1,2}){0,3})\b", re.IGNORECASE)
EXERCISE_KW = re.compile(r"(bài tập|задани[ея]|задача|ргр|упражнение)\s*(?:số\s*|№\s*)?$", re.IGNORECASE)
SECTION_NO = re.compile(r"(?<![\d.])(\d{1,2}\.\d{1,2}(?:\.\d{1,2})?)(?![\d.])")
MATH_SYM = re.compile(r"[α-ωΑ-Ω∫∑∂√∞≤≥≈π]|\b(EI|EA|GJ|EJ|M|N|Q|ω|δ|Δ|λ|σ|τ)\b|[A-Za-z]\s*[=<>]\s*[\w(]")


def detect_intents(q: str) -> list[str]:
    found = [name for name, rx in _INTENT_RE if rx.search(q)]
    return found or ["theory"]


def detect_subject(q: str, subjects: list[str]) -> str | None:
    ql = q.lower()
    hits = []
    for s in subjects:
        if s and s.lower() in ql:
            hits.append(s)
            continue
        for a in SUBJECT_ALIASES.get(s, []):
            if a.lower() in ql:
                hits.append(s)
                break
    hits = list(dict.fromkeys(hits))
    return hits[0] if len(hits) == 1 else None          # nhắc tới 0 hoặc ≥2 môn -> không đoán


def _mk_date(d: int, m: int, y: int | None, ref: date) -> date | None:
    try:
        if y is None:
            dt = date(ref.year, m, d)
            if dt > ref:                                   # không ghi năm và ở tương lai -> năm trước
                dt = date(ref.year - 1, m, d)
            return dt
        return date(y + (2000 if y < 100 else 0), m, d)
    except ValueError:
        return None


def detect_dates(q: str, ref: date | None = None) -> list[date]:
    """Ngày nêu rõ trong câu hỏi (27.11, ngày 27/11, 27 ноября). Không suy diễn 'tuần trước' thành ngày."""
    ref = ref or date.today()
    out = []
    for m in DATE_NUM.finditer(q):
        if SECTION_NO.fullmatch(m.group(0)) and EXERCISE_KW.search(q[max(0, m.start() - 20):m.start()].rstrip()):
            continue                                        # 'bài tập 3.7' không phải ngày
        dt = _mk_date(int(m.group(1)), int(m.group(2)), int(m.group(3)) if m.group(3) else None, ref)
        if dt:
            out.append(dt)
    for m in DATE_VI.finditer(q):
        dt = _mk_date(int(m.group(1)), int(m.group(2)), None, ref)
        if dt:
            out.append(dt)
    for m in DATE_RU.finditer(q):
        key = m.group(2).lower()
        mon = next((v for k, v in MONTHS_RU.items() if key.startswith(k)), None)
        dt = _mk_date(int(m.group(1)), mon, None, ref) if mon else None
        if dt:
            out.append(dt)
    return sorted(set(out))


def understand(q: str, subjects: list[str] | None = None, terms: list[str] | None = None,
               ref: date | None = None) -> dict:
    intents = detect_intents(q)
    dates = detect_dates(q, ref)
    ex = [m.group(1) for m in EXERCISE_NO.finditer(q)]
    lec = [int(m.group(1)) for m in LECTURE_NO.finditer(q)]
    ql = q.lower().replace("ё", "е")
    found_terms = [t for t in (terms or []) if len(t) >= 4 and t.lower().replace("ё", "е") in ql]
    out = {
        "intents": intents,
        "subject": detect_subject(q, subjects or []),
        "dates": [d.isoformat() for d in dates],
        "lecture_numbers": lec,
        "exercise_numbers": ex,
        "math_symbols": sorted({m.group(0).strip() for m in MATH_SYM.finditer(q)})[:10],
        "terms": found_terms[:10],
    }
    out["suggested_filters"] = suggest_filters(out, dates)
    return out


def suggest_filters(u: dict, dates: list[date]) -> dict:
    """Bộ lọc GỢI Ý (chỉ áp dụng khi auto_filter bật): một ngày cụ thể -> chỉ bài giảng đúng ngày đó."""
    f = {}
    if u.get("subject"):
        f["subject"] = u["subject"]
    if len(dates) == 1:
        f["date_from"] = f["date_to"] = dates[0].isoformat()
    return f
