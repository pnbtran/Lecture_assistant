"""Luật phát hiện nhiệm vụ và thời hạn. Không truy cập SQLite, hệ thống tệp hoặc mạng."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta


# --------------------------------------------------------------------------- #
# 1. Từ vựng tiếng Nga (đã hạ chữ thường, ё -> е)
# --------------------------------------------------------------------------- #

OBLIG = r"(нужно|надо|необходимо|обязательно|должн[ыаои]?|требуется|следует|придется|прошу)"
OPTIONAL = r"(можно|по желанию|не обязательно|необязательно|желательно|если хотите|если захотите|дополнительно|" \
           r"кто хочет|на дополнительн)"
NEGATE = r"(не нужно|не надо|не требуется|не придется|не сдавать|не делайте|не надо сдавать|отменя\w*|отмен[аеуы]\w*|" \
         r"(контрольн|экзамен|зачет|заняти|пар[ыа]?|консультаци|лекци)\w*(\s+[^\s.,;!?]+){0,4}\s+не будет|" \
         r"не будет\s+(контрольн|экзамен|зачет|заняти|пар|консультаци|лекци)\w*)"
# 'не обязательно' = KHÔNG bắt buộc (optional), không phải huỷ
STRONG_ACTION = r"(сдать|сда[её]те|сда[её]м|сдавать|принести|принесите|прислать|пришлите|отправить|отправьте|" \
                r"защитить|защищать|защитите|оформить|оформите|распечатать|распечатайте|загрузить|загрузите|" \
                r"исправить|исправьте|переделать|переделайте|доделать|доделайте)"
ADDRESS = r"(\bвам\b|\bвы\b|\bвас\b|\bваш\w*|\w+(ите|айте|яйте|уйте)\b|\bкаждый\b|\bкаждому\b|студент\w*)"
WE_FORM = r"(\bнам\b|\bмы\b|давайте|\bнаш\w*|\bздесь\b|\bтут\b|\bтеперь\b)"
ACTION = r"(сдать|сда[её]те|сда[её]м|сдавать|сдаете|сдаем|принести|принесите|прислать|пришлите|отправить|отправьте|" \
         r"подготовить|подготовьте|выполнить|выполните|сделать|сделайте|доделать|доделайте|решить|решите|" \
         r"исправить|исправьте|переделать|переделайте|защитить|защищать|защитите|оформить|оформите|" \
         r"распечатать|распечатайте|загрузить|загрузите|написать|напишите|посчитать|посчитайте|досчитать)"
HOMEWORK = r"(домашн\w* задани\w*|домашк\w*|\bдз\b|на дом\b|дома\b|домой\b|ргр\b|расчетно[- ]графическ\w*|" \
           r"курсов\w*|контрольн\w*|реферат\w*|отчет\w*|лабораторн\w*|задани[еяю]\w*|задач[уи]\b|работ[уы]\b)"
EXAM = r"(экзамен\w*|зачет\w*|коллоквиум\w*|рубежн\w* контрол\w*|модул[ья]\b)"
CONSULT = r"(консультаци\w*)"
DEFENCE = r"(защит[аиуе]\w*|защищать|защитить)"
CORRECTION = r"(исправить|исправьте|переделать|переделайте|доделать|доделайте|исправлени\w*|ошибк\w* .{0,20}исправ)"
SOFTWARE = r"\b(лир[аеуы]|scad|скад\w*|mathcad|маткад\w*|autocad|автокад\w*|excel|эксел\w*|python|питон\w*|" \
           r"matlab|матлаб\w*|ansys|ансис\w*|revit|ревит\w*|sap ?2000|мономах\w*|компас\w*|robot)\b"
FORMAT = r"(формат\w* а4|гост\w*|пояснительн\w* записк\w*|титульн\w*|шрифт\w*|распечат\w*|в электронном виде|" \
         r"\bpdf\b|\bворд\w*|\bword\b|оформлени\w*|от руки)"
GRADING = r"(балл\w*|оценк\w*|рейтинг\w*|критери\w*|допуск\w*|зачтено|автомат\w*|не допущ\w*)"
IN_CLASS = r"(сейчас|давайте (решим|посмотрим|сделаем|запишем|начнем|рассмотрим)|на этой паре|прямо сейчас|" \
           r"у доски|записываем|запишите|пишите|на занятии решаем|сегодня решаем|сейчас решаем)"
EXAMPLE = r"(например|допустим|предположим|\bпусть\b|если бы|представим)"
PAST = r"(на прошлой неделе|в прошлый раз|на прошлом занятии|прошлое занятие|прошлый раз)"
QUESTION_START = r"^(а )?(можно ли|нужно ли|надо ли|а можно|а нужно|а надо|когда|как|что|почему|зачем|а если|" \
                 r"скажите|подскажите|а мы|а нам)\b"
ADDED = r"(еще|также|кроме того|плюс к этому|добав\w*)"
HOME_CUE = r"(дома\b|домой\b|на дом\b|к следующему|к следующей|до (понедельник|вторник|сред|четверг|пятниц|суббот|" \
           r"воскресень)|на следующей неделе|через неделю|через (две|2|три|3) недел|домашн)"

WEEKDAYS = [("понедельник", 0), ("вторник", 1), ("сред", 2), ("четверг", 3), ("пятниц", 4), ("суббот", 5),
            ("воскресень", 6)]
MONTHS = {"январ": 1, "феврал": 2, "март": 3, "апрел": 4, "мая": 5, "мае": 5, "май": 5, "июн": 6, "июл": 7,
          "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12}
_ORD = {"перв": 1, "втор": 2, "трет": 3, "четверт": 4, "пят": 5, "шест": 6, "седьм": 7, "восьм": 8, "девят": 9,
        "десят": 10, "одиннадцат": 11, "двенадцат": 12, "тринадцат": 13, "четырнадцат": 14, "пятнадцат": 15,
        "шестнадцат": 16, "семнадцат": 17, "восемнадцат": 18, "девятнадцат": 19, "двадцат": 20, "тридцат": 30}
ORD_DAY = r"((?:двадцать|тридцать)\s+)?(перв|втор|трет|четверт|пят|шест|седьм|восьм|девят|десят|одиннадцат|" \
          r"двенадцат|тринадцат|четырнадцат|пятнадцат|шестнадцат|семнадцат|восемнадцат|девятнадцат|двадцат|тридцат)" \
          r"(?:ого|ое|ому|ым|ье|ья|ьего|ьему)"


def ord_day(m) -> int | None:
    """'двадцать пятого' -> 25 (ngày nói bằng chữ — Whisper hay viết chữ thay số)."""
    base = _ORD.get(m.group(2))
    if base is None:
        return None
    tens = {"двадцать": 20, "тридцать": 30}.get((m.group(1) or "").strip(), 0)
    if tens and base >= 10:
        return None
    d = tens + base
    return d if 1 <= d <= 31 else None


NUM_WORDS = {"одну": 1, "один": 1, "одна": 1, "две": 2, "два": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6,
             "семь": 7, "десять": 10}

CATEGORY_VI = {
    "homework": "Bài tập về nhà", "required_assignment": "Bài bắt buộc", "optional_assignment": "Bài không bắt buộc",
    "correction": "Yêu cầu sửa bài", "submission": "Hạn nộp", "exam": "Thông báo thi / kiểm tra",
    "consultation": "Buổi tư vấn (консультация)", "defence": "Bảo vệ bài (защита)",
    "software": "Phần mềm cần dùng", "format": "Định dạng tài liệu", "grading": "Tiêu chí chấm điểm",
    "instruction": "Dặn dò quan trọng",
}
OBLIGATION_VI = {"mandatory": "bắt buộc", "optional": "không bắt buộc", "cancelled": "đã huỷ / không cần",
                 "unknown": "chưa rõ"}


def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.IGNORECASE)


R = {k: _rx(v) for k, v in dict(OBLIG=OBLIG, OPTIONAL=OPTIONAL, NEGATE=NEGATE, ACTION=ACTION, HOMEWORK=HOMEWORK,
                                 EXAM=EXAM, CONSULT=CONSULT, DEFENCE=DEFENCE, CORRECTION=CORRECTION,
                                 SOFTWARE=SOFTWARE, FORMAT=FORMAT, GRADING=GRADING, IN_CLASS=IN_CLASS,
                                 EXAMPLE=EXAMPLE, PAST=PAST, QUESTION_START=QUESTION_START, ADDED=ADDED,
                                 HOME_CUE=HOME_CUE, STRONG_ACTION=STRONG_ACTION, ADDRESS=ADDRESS,
                                 WE_FORM=WE_FORM).items()}
REF_RE = _rx(r"(ргр|расчетно[- ]графическ\w*( работ\w*)?|курсов\w*( работ\w*| проект\w*)?|контрольн\w*( работ\w*)?|"
             r"лабораторн\w*( работ\w*)?|реферат\w*|задани[еяю]|задач[аеиу]|домашн\w* задани\w*|экзамен\w*|зачет\w*|"
             r"консультаци\w*)\s*(№\s*)?(\d{1,2}(?:\.\d{1,2}){0,2})?")


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower().replace("ё", "е")).strip()


# --------------------------------------------------------------------------- #
# 2. Quy đổi thời hạn — CHỈ dựa trên ngày bài giảng
# --------------------------------------------------------------------------- #

@dataclass
class Deadline:
    raw: str = ""
    date: date | None = None
    end: date | None = None
    precision: str = "none"         # day | week | none
    basis: str = ""                 # giải thích cách quy đổi / vì sao chưa quy đổi


def _next_weekday(after: date, wd: int) -> date:
    d = (wd - after.weekday()) % 7
    return after + timedelta(days=d or 7)


def _explicit_date(day: int, month: int, lecture: date) -> date | None:
    try:
        d = date(lecture.year, month, day)
    except ValueError:
        return None
    if (lecture - d).days > 60:          # tháng 1 nói trong bài tháng 12 -> năm sau
        try:
            d = date(lecture.year + 1, month, day)
        except ValueError:
            return None
    return d


DEADLINE_PATTERNS = [
    ("today", _rx(r"\b(сегодня|до конца пары|к концу пары)\b")),
    ("day_after", _rx(r"\bпослезавтра\b")),
    ("tomorrow", _rx(r"\bзавтра\b")),
    ("weekday", _rx(r"\b(?:до|к|в|ко|на|во)\s+(?:следующ\w+\s+)?(понедельник|вторник|сред|четверг|пятниц|суббот|"
                    r"воскресень)\w*")),
    ("next_class", _rx(r"\b(к следующему занятию|к следующей паре|на следующем занятии|на следующей паре|"
                       r"к следующей лекции|на следующей лекции|к следующему разу|в следующий раз)\b")),
    ("next_week", _rx(r"\b(на следующей неделе|на будущей неделе)\b")),
    ("in_weeks", _rx(r"\bчерез (неделю|(одну|две|два|три|четыре|\d) недел\w*)")),
    ("in_days", _rx(r"\bчерез (\d{1,2}|один|два|три|четыре|пять|шесть|семь|десять) (дн\w*|день)")),
    ("end_week", _rx(r"\bдо конца (этой )?недели\b")),
    ("end_month", _rx(r"\bдо конца месяца\b")),
    ("end_semester", _rx(r"\b(до конца семестра|до сессии|к сессии|до зачетной недели)\b")),
    ("date_num", _rx(r"(?<![\d.])(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?(?![\d.])")),
    ("date_word", _rx(r"\b(\d{1,2})(?:-?го)?\s+(январ|феврал|март|апрел|мая|мае|май|июн|июл|август|сентябр|октябр|"
                      r"ноябр|декабр)\w*")),
    ("date_ord", _rx(r"\b" + ORD_DAY + r"\s+(январ|феврал|март|апрел|мая|мае|май|июн|июл|август|сентябр|октябр|"
                     r"ноябр|декабр)\w*")),
]


def resolve_deadline(text: str, lecture: date | None, subject: str = "", schedule: dict | None = None,
                     date_status: str = "ok") -> Deadline:
    t = norm(text)
    for kind, rx in DEADLINE_PATTERNS:
        m = rx.search(t)
        if not m:
            continue
        if kind == "date_num" and REF_RE.search(t[max(0, m.start() - 25):m.start()]):
            continue                                   # 'задание 3.7' không phải ngày
        dl = Deadline(raw=m.group(0))
        if lecture is None:
            dl.basis = ("ngày bài giảng mâu thuẫn giữa tên file và metadata — khai ở data\\lecture_dates.json"
                        if date_status == "conflict" else "chưa biết ngày bài giảng — không quy đổi")
            return dl
        if kind == "today":
            dl.date, dl.precision, dl.basis = lecture, "day", "ngày bài giảng"
        elif kind == "tomorrow":
            dl.date, dl.precision, dl.basis = lecture + timedelta(days=1), "day", "ngày bài giảng + 1"
        elif kind == "day_after":
            dl.date, dl.precision, dl.basis = lecture + timedelta(days=2), "day", "ngày bài giảng + 2"
        elif kind == "weekday":
            wd = next(v for k, v in WEEKDAYS if m.group(1).startswith(k))
            nxt = "следующ" in m.group(0)
            d = _next_weekday(lecture, wd)
            if nxt and (d - lecture).days < 7:
                d += timedelta(days=7)
            dl.date, dl.precision = d, "day"
            dl.basis = f"{m.group(1)}… gần nhất SAU ngày bài giảng" + (" (+1 tuần vì 'следующ…')" if nxt else "")
        elif kind == "next_class":
            import lecture_dates
            d = lecture_dates.next_class(subject, lecture, schedule or {})
            if d:
                dl.date, dl.precision, dl.basis = d, "day", "buổi kế tiếp theo data\\schedule.json"
            else:
                dl.basis = "“buổi tới” — chưa có lịch học (data\\schedule.json) nên không đổi ra ngày"
        elif kind == "next_week":
            mon = lecture - timedelta(days=lecture.weekday()) + timedelta(days=7)
            dl.date, dl.end, dl.precision, dl.basis = mon, mon + timedelta(days=6), "week", "tuần sau ngày bài giảng"
        elif kind == "in_weeks":
            w = m.group(1)
            n = 1 if w == "неделю" else NUM_WORDS.get(w.split()[0], int(w.split()[0]) if w.split()[0].isdigit() else 1)
            dl.date, dl.precision, dl.basis = lecture + timedelta(days=7 * n), "day", f"ngày bài giảng + {n} tuần"
        elif kind == "in_days":
            w = m.group(1)
            n = int(w) if w.isdigit() else NUM_WORDS.get(w, 1)
            dl.date, dl.precision, dl.basis = lecture + timedelta(days=n), "day", f"ngày bài giảng + {n} ngày"
        elif kind == "end_week":
            dl.date, dl.precision, dl.basis = lecture + timedelta(days=6 - lecture.weekday()), "day", \
                "Chủ nhật của tuần có bài giảng"
        elif kind == "end_month":
            nm = date(lecture.year + (lecture.month == 12), lecture.month % 12 + 1, 1)
            dl.date, dl.precision, dl.basis = nm - timedelta(days=1), "day", "cuối tháng của bài giảng"
        elif kind == "end_semester":
            dl.basis = "cuối học kỳ / kỳ thi — chưa có ngày cụ thể"
        elif kind == "date_num":
            day, mon = int(m.group(1)), int(m.group(2))
            d = _explicit_date(day, mon, lecture) if 1 <= mon <= 12 else None
            if d:
                dl.date, dl.precision, dl.basis = d, "day", "ngày nói rõ (năm theo ngày bài giảng)"
            else:
                continue
        elif kind == "date_word":
            mon = next((v for k, v in MONTHS.items() if m.group(2).startswith(k)), None)
            d = _explicit_date(int(m.group(1)), mon, lecture) if mon else None
            if not d:
                continue
            dl.date, dl.precision, dl.basis = d, "day", "ngày nói rõ (năm theo ngày bài giảng)"
        elif kind == "date_ord":
            day = ord_day(m)
            mon = next((v for k, v in MONTHS.items() if m.group(3).startswith(k)), None)
            d = _explicit_date(day, mon, lecture) if day and mon else None
            if not d:
                continue
            dl.date, dl.precision, dl.basis = d, "day", "ngày nói bằng chữ (năm theo ngày bài giảng)"
        return dl
    return Deadline()


# --------------------------------------------------------------------------- #
# 3. Phát hiện
# --------------------------------------------------------------------------- #

@dataclass
class Detection:
    category: str
    obligation: str
    quote: str
    context: str
    start: float
    end: float
    deadline: Deadline
    evidence: str                  # explicit | context | weak
    confidence: float
    ref: str = ""
    speaker_role: str = "unknown"
    added: bool = False
    flags: list = field(default_factory=list)


def _ref(t: str) -> str:
    m = REF_RE.search(t)
    if not m:
        return ""
    head = m.group(1).split()[0]
    for stem, key in (("ргр", "ргр"), ("расчетно", "ргр"), ("курсов", "курсовая"), ("контрольн", "контрольная"),
                      ("лаборатор", "лабораторная"), ("реферат", "реферат"), ("домашн", "задание"),
                      ("задани", "задание"), ("задач", "задача"), ("экзамен", "экзамен"), ("зачет", "зачет"),
                      ("консультац", "консультация")):
        if head.startswith(stem):
            return (key + (" " + m.group(m.lastindex) if m.group(m.lastindex) and m.group(m.lastindex)[0].isdigit()
                           else "")).strip()
    return ""


def classify_unit(text: str, before: str = "", after: str = "") -> dict | None:
    """Một câu (đoạn Whisper) + câu trước/sau -> loại yêu cầu, hoặc None nếu không phải yêu cầu."""
    t = norm(text)
    ctx = norm(" ".join((text, after)))
    if len(t) < 8:
        return {"skip": "short"}
    is_question = t.endswith("?") or bool(R["QUESTION_START"].search(t))
    if is_question:
        return {"skip": "question"}                     # câu hỏi (thường của sinh viên) không phải yêu cầu
    ex = R["EXAMPLE"].search(t)
    if ex and (ex.start() <= 12 or not R["HOME_CUE"].search(t)):
        return {"skip": "example"}                      # ví dụ minh hoạ / giả định, không phải yêu cầu thật
    in_class = bool(R["IN_CLASS"].search(t)) and not R["HOME_CUE"].search(ctx)
    if in_class:
        return {"skip": "in_class"}
    has = {k: bool(R[k].search(t)) for k in ("OBLIG", "OPTIONAL", "NEGATE", "ACTION", "HOMEWORK", "EXAM",
                                             "CONSULT", "DEFENCE", "CORRECTION", "SOFTWARE", "FORMAT",
                                             "GRADING", "PAST", "ADDED", "HOME_CUE", "STRONG_ACTION",
                                             "ADDRESS", "WE_FORM")}
    dl_here = any(rx.search(t) for k, rx in DEADLINE_PATTERNS if k not in ("date_num",)) or \
        bool(re.search(r"\b\d{1,2}[./]\d{1,2}\b", t))
    # loại
    cat = None
    if has["CONSULT"] and (dl_here or has["OBLIG"] or "будет" in t):
        cat = "consultation"
    elif has["EXAM"] and (dl_here or "будет" in t or has["OBLIG"]) and not has["ACTION"]:
        cat = "exam"
    elif has["DEFENCE"] and (has["OBLIG"] or dl_here or has["HOMEWORK"]):
        cat = "defence"
    elif has["CORRECTION"] and (has["OBLIG"] or has["ACTION"]) and (has["HOMEWORK"] or has["PAST"] or "ошибк" in t
                                                                     or dl_here):
        cat = "correction"
    elif has["ACTION"] and (has["HOMEWORK"] or dl_here or has["HOME_CUE"]
                            or (has["OBLIG"] and has["STRONG_ACTION"])
                            or (has["OBLIG"] and has["ADDRESS"] and not has["WE_FORM"])):
        # 'нам надо решить уравнение' (giảng giải) KHÔNG phải nhiệm vụ; 'вам нужно решить' / 'сдать' / có hạn thì có
        if has["HOMEWORK"] and R["HOMEWORK"].search(t) and re.search(r"домашн|домашк|\bдз\b|на дом|дома\b|домой",
                                                                       t):
            cat = "homework"
        elif dl_here:
            cat = "submission"
        else:
            cat = "required_assignment"
    elif has["HOMEWORK"] and has["HOME_CUE"]:
        cat = "homework"
    elif has["SOFTWARE"] and (has["OBLIG"] or re.search(r"\b(используем|использовать|работаем|считаем|считать)\b", t)):
        cat = "software"
    elif has["FORMAT"] and (has["OBLIG"] or has["ACTION"]):
        cat = "format"
    elif has["GRADING"] and (has["OBLIG"] or "будет" in t or "получит" in t or "ставлю" in t or "ставить" in t):
        cat = "grading"
    elif has["OBLIG"] and re.search(r"обязательно|прошу|запомните|важно", t) and len(t) > 25 \
            and has["ADDRESS"] and not has["WE_FORM"]:
        cat = "instruction"
    if cat == "required_assignment" and has["SOFTWARE"]:
        cat = "software"                                  # 'расчёт выполнить в Лире' = yêu cầu phần mềm
    elif cat == "required_assignment" and has["FORMAT"]:
        cat = "format"                                    # 'записку оформить по ГОСТу' = yêu cầu định dạng
    if cat is None:
        return None
    # mức bắt buộc
    if has["NEGATE"] and not re.search(r"не забудьте|не забывайте|не опаздывайте", t):
        obligation = "cancelled"
    elif has["OPTIONAL"] and not re.search(r"\b(нужно|надо|необходимо|обязательно)\b", t.replace("не обязательно", "")
                                           .replace("необязательно", "")):
        obligation = "optional"
        if cat in ("required_assignment", "submission", "homework"):
            cat = "optional_assignment" if cat == "required_assignment" else cat
    elif has["OBLIG"] or cat in ("submission", "homework", "defence", "correction") and has["ACTION"]:
        obligation = "mandatory"
    else:
        obligation = "unknown"
    if obligation == "mandatory" and cat == "required_assignment" and not (has["HOMEWORK"] or dl_here):
        cat = "required_assignment"
    if cat in ("exam", "consultation") and dl_here:
        evidence = "explicit"
    elif (has["OBLIG"] or has["NEGATE"] or has["OPTIONAL"]) and (dl_here or has["HOMEWORK"]
                                                                 or cat in ("exam", "consultation")):
        evidence = "explicit"
    else:
        evidence = "weak" if obligation == "unknown" else "context"
    conf = {"explicit": 0.8, "context": 0.6, "weak": 0.4}[evidence]
    if has["PAST"] and cat not in ("correction",):
        conf -= 0.2
    return {"category": cat, "obligation": obligation, "evidence": evidence, "confidence": round(max(conf, 0.1), 2),
            "added": has["ADDED"], "deadline_here": dl_here, "past": has["PAST"]}


EVENT_SPLIT = re.compile(r"[,;]\s*(?=(?:а\s+|и\s+)?(?:экзамен|консультаци|зачет|защит|коллоквиум))", re.IGNORECASE)


def detect(segs: list[dict], lecture_date: date | None, subject: str = "", schedule: dict | None = None,
           date_status: str = "ok") -> list[Detection]:
    """segs: [{start, end, text}] (đã lọc ảo giác + sửa thuật ngữ). Trả danh sách phát hiện, theo thứ tự thời gian."""
    out: list[Detection] = []
    units = []
    for i, s in enumerate(segs):            # tách mệnh đề khi một câu báo NHIỀU sự kiện (консультация …, экзамен …)
        parts = [p.strip() for p in EVENT_SPLIT.split(str(s.get("text") or "")) if p and p.strip()]
        units += [(i, p, len(parts) > 1) for p in parts]
    for k, (i, text, split) in enumerate(units):
        s = segs[i]
        before = segs[i - 1]["text"] if i > 0 else ""
        after = "" if split and k + 1 < len(units) and units[k + 1][0] == i else \
            " ".join(str(x.get("text") or "") for x in segs[i + 1:i + 3]
                     if float(x.get("start", 0)) - float(s.get("end", 0)) <= 25)
        c = classify_unit(text, before, after)
        if not c or "skip" in c:
            continue
        dl = resolve_deadline(text, lecture_date, subject, schedule, date_status)
        evidence = c["evidence"]
        if not dl.raw and after and c["category"] in ("homework", "submission", "required_assignment",
                                                      "optional_assignment", "correction", "defence", "exam",
                                                      "consultation"):
            dl2 = resolve_deadline(after, lecture_date, subject, schedule, date_status)
            if dl2.raw:
                dl = dl2
                dl.basis = (dl.basis + " · hạn lấy từ câu liền sau").strip(" ·")
                if evidence == "explicit":
                    evidence = "context"
        if c["past"] and dl.raw:
            dl = Deadline(raw=dl.raw, basis="câu nhắc tới việc đã qua — không lấy làm hạn")
        ref = _ref(norm(text)) or _ref(norm(after))
        out.append(Detection(category=c["category"], obligation=c["obligation"], quote=text,
                             context=" ".join(x for x in (before, text, after) if x).strip()[:800],
                             start=float(s.get("start") or 0), end=float(s.get("end") or 0), deadline=dl,
                             evidence=evidence, confidence=c["confidence"], ref=ref, added=c["added"],
                             flags=(["past_reference"] if c["past"] else []) + (["added"] if c["added"] else [])))
    return merge_adjacent(out)


def merge_adjacent(dets: list[Detection], gap: float = 20.0) -> list[Detection]:
    """Một yêu cầu thường kéo dài 2-3 câu: gộp phát hiện cùng loại, liền nhau (≤ gap giây)."""
    out: list[Detection] = []
    for d in dets:
        p = out[-1] if out else None
        if p and p.category == d.category and d.start - p.end <= gap and (not d.ref or not p.ref or d.ref == p.ref):
            p.quote = (p.quote + " " + d.quote).strip()
            p.end = d.end
            p.ref = p.ref or d.ref
            if not p.deadline.raw and d.deadline.raw:
                p.deadline = d.deadline
            if d.obligation == "cancelled" or (p.obligation == "unknown" and d.obligation != "unknown"):
                p.obligation = d.obligation
            p.confidence = max(p.confidence, d.confidence)
            continue
        out.append(d)
    return out
