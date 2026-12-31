"""Quy tắc tên tài liệu và thư mục dùng chung, chỉ phụ thuộc thư viện chuẩn."""
import re

SKIP_DIR = re.compile(r"^(bench|test_.*|_.*|\..*)$", re.IGNORECASE)


def doc_date(name: str):
    from datetime import date
    today = date.today()
    explicit_year = True
    m = re.search(r"(20\d\d)[-._](\d{1,2})[-._](\d{1,2})", name)
    m6 = None if m else re.match(r"(\d{2})(\d{2})(\d{2})(?=[_\-\s]|$)", name)
    if m6 and 20 <= int(m6.group(1)) <= 39:          # v2.14: '261204_динамика' = YYMMDD (máy ghi âm)
        try:
            dt6 = date(2000 + int(m6.group(1)), int(m6.group(2)), int(m6.group(3)))
            if (dt6 - today).days <= 1:
                return dt6
        except ValueError:
            pass
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.match(r"\D{0,3}(\d{1,2})\s?[-._]\s?(\d{1,2})(?:[-._](20\d\d|\d\d))?(?!\d)", name)
        if not m:                                     # '1610 динамика' = 16.10 (4 chữ số liền, đứng đầu tên)
            m = re.match(r"\D{0,3}(\d{2})(\d{2})(?:\s|$|[-_])()", name)
        if not m:
            return None
        d, mo = int(m.group(1)), int(m.group(2))
        if m.group(3):
            y = int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0)
        else:
            y, explicit_year = today.year, False
    try:
        dt = date(y, mo, d)
    except ValueError:
        return None
    if not explicit_year and dt > today:      # năm không ghi và ngày ở tương lai -> năm ngoái
        dt = date(y - 1, mo, d)
    return dt
