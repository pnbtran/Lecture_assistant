"""Từ khóa tiếng Nga và glossary địa phương. Không gọi model hoặc ghi tệp."""
from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


# --------------------------------------------------------------------------- #
# 2. Từ khóa (offline)
# --------------------------------------------------------------------------- #

WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]*|[А-Яа-яЁё]+(?:-[А-Яа-яЁё]+)*")
CHUNK_SPLIT = re.compile(r"[.,;:!?()\[\]«»\"…—–]+|\s-\s")
PHRASE_RE = re.compile(r"A{0,2}N(?:A?N){0,2}")

STOP_LEMMAS = {
    "раз", "вопрос", "случай", "вещь", "часть", "образ", "пример", "способ", "смысл",
    "сторона", "год", "день", "человек", "жизнь", "слово", "дело", "место", "вид", "тип",
    "число", "идея", "ответ", "урок", "лекция", "занятие", "минута", "секунда", "сегодня",
    "этот", "такой", "данный", "следующий", "другой", "новый", "большой", "маленький",
    "целый", "некоторый", "каждый", "любой", "первый", "второй", "третий", "тот", "весь",
    "свой", "наш", "ваш", "который", "какой", "самый", "нужный", "разный", "различный",
    "определённый", "известный", "правильный", "общий", "последний", "предыдущий",
}


@dataclass(frozen=True)
class Tok:
    surface: str
    lemma: str
    code: str            # 'N' danh từ / 'A' tính từ-phân từ
    case: str | None
    latin: bool
    spec: float          # độ "chuyên ngành" 0..1 (từ càng hiếm trong tiếng Nga phổ thông càng cao)


@lru_cache(maxsize=1)
def _morph():
    import pymorphy3
    return pymorphy3.MorphAnalyzer()


@lru_cache(maxsize=1)
def _zipf():
    try:
        from wordfreq import zipf_frequency
        return lambda w: zipf_frequency(w, "ru")
    except Exception:
        return None


def _spec(lemma: str) -> tuple[float, float]:
    z = _zipf()
    if z is None:
        return 0.6, 3.0
    zf = z(lemma)
    return min(1.0, max(0.08, (7.0 - zf) / 4.2)), zf


_VOTES: Counter = Counter()


def _build_votes(segs: list[dict]) -> None:
    """Từ điển có lemma trùng (vd. «эпюра» / «эпюр»). Mỗi dạng từ trong văn bản bỏ 1 phiếu cho
    mọi lemma khả dĩ; lemma đúng thường nhận được phiếu từ tất cả các dạng -> thắng."""
    _VOTES.clear()
    wc = Counter(w.lower() for s in segs for w in WORD_RE.findall(s["text"])
                 if not re.match(r"[A-Za-z]", w))
    for w, c in wc.items():
        parses = _morph().parse(w)
        for lem in {q.normal_form for q in parses if q.tag.POS == parses[0].tag.POS}:
            _VOTES[lem] += c * (2 if lem == w else 1)   # dạng gốc xuất hiện nguyên văn -> cộng thêm
    analyze.cache_clear()


def _best_parse(lw: str):
    parses = _morph().parse(lw)
    top = parses[0]
    same_pos = [q for q in parses if q.tag.POS == top.tag.POS]
    if len(same_pos) > 1:
        z = _zipf()
        return max(same_pos, key=lambda q: (_VOTES.get(q.normal_form, 0),
                                           z(q.normal_form) if z else 0.0, q.score))
    return top


@lru_cache(maxsize=None)
def analyze(word: str) -> Tok | None:
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9\-]*", word):
        if len(word) < 3:
            return None
        return Tok(word, word.upper() if word.isupper() else word.lower(), "N", None, True, 1.0)
    if word.isupper() and 3 <= len(word) <= 6:           # аббревиатура: МКЭ, ЖБК, СНиП...
        return Tok(word, word, "N", None, True, 1.0)
    lw = word.lower()
    p = _best_parse(lw)
    pos = p.tag.POS
    if pos == "NOUN":
        code = "N"
    elif pos in ("ADJF", "PRTF"):
        code = "A"
    else:
        return None
    if any(g in p.tag for g in ("Name", "Surn", "Patr", "Geox")):
        return None
    lemma = p.normal_form
    if lemma in STOP_LEMMAS or len(lemma) < 3:
        return None
    spec, zf = _spec(lemma)
    if code == "A" and zf > 5.6:
        return None
    return Tok(lw, lemma, code, p.tag.case, False, spec)


def _inflect_adj(lemma: str, gender: str | None) -> str:
    try:
        f = _morph().parse(lemma)[0].inflect({"nomn", gender or "masc"})
        return f.word if f else lemma
    except Exception:
        return lemma


def _display(surfaces: tuple[str, ...]) -> str:
    toks = [analyze(w) for w in surfaces]
    if len(toks) == 1:
        return toks[0].lemma
    codes = "".join(t.code for t in toks)
    k = codes.index("N")
    head = toks[k]
    gender = None if head.latin else _morph().parse(head.lemma)[0].tag.gender
    out = []
    for i, t in enumerate(toks):
        if i < k:
            out.append(_inflect_adj(t.lemma, gender))
        elif i == k:
            out.append(head.lemma)
        else:
            out.append(t.surface if t.latin else t.surface.lower())
    return " ".join(out)


def read_terms(path: Path) -> list[str]:
    terms = []
    for line in path.read_text("utf-8").splitlines():
        line = line.split("#")[0].split("\t")[0].strip()
        if line:
            terms.append(line)
    return terms


def extract_keywords(segs: list[dict], top: int = 30) -> list[dict]:
    _build_votes(segs)
    counts: Counter = Counter()
    first: dict = {}
    surf: dict = defaultdict(Counter)

    for s in segs:
        for chunk in CHUNK_SPLIT.split(s["text"]):
            toks = [analyze(w) for w in WORD_RE.findall(chunk)]
            L = len(toks)
            for i in range(L):
                if toks[i] is None:
                    continue
                for n in range(1, 7):
                    if i + n > L or toks[i + n - 1] is None:
                        break
                    seq = toks[i:i + n]
                    codes = "".join(t.code for t in seq)
                    if n == 1:
                        if codes != "N":
                            continue
                    else:
                        if not PHRASE_RE.fullmatch(codes):
                            continue
                        nouns = [k for k, c in enumerate(codes) if c == "N"]
                        ok = True
                        for k2 in nouns[1:]:      # danh từ sau danh từ đầu phải ở sở hữu cách
                            if not (seq[k2].case == "gent" or seq[k2].latin):
                                ok = False
                            if codes[k2 - 1] == "A" and seq[k2 - 1].case != "gent":
                                ok = False
                        if not ok:
                            continue
                        if seq[0].latin and seq[0].lemma.islower():
                            continue
                    key = tuple(t.lemma for t in seq)
                    counts[key] += 1
                    first.setdefault(key, s["start"])
                    surf[key][tuple(t.surface if t.latin else t.surface.lower() for t in seq)] += 1

    def min_count(key) -> int:
        if len(key) == 1:
            return 2 if (key[0].isupper() or re.match(r"[A-Za-z]", key[0])) else 3
        return 2

    cands = {k: c for k, c in counts.items() if c >= min_count(k)}

    # Bỏ cụm ngắn nếu hầu như luôn nằm trong một cụm dài hơn (vd. "элемент" trong "конечный элемент")
    sub_max: dict = defaultdict(int)
    for key, c in cands.items():
        n = len(key)
        for a in range(n):
            for b in range(a + 1, n + 1):
                if b - a < n:
                    sub = key[a:b]
                    if c > sub_max[sub]:
                        sub_max[sub] = c

    scored = []
    for key, c in cands.items():
        if sub_max.get(key, 0) >= 0.6 * c:
            continue
        spec = sum(analyze(w).spec for w in surf[key].most_common(1)[0][0]) / len(key)
        score = c * spec * (1 + 0.35 * (len(key) - 1))
        scored.append((score, key, c))
    scored.sort(reverse=True)

    out = []
    for score, key, c in scored[:top]:
        best = surf[key].most_common(1)[0][0]
        out.append({"term": _display(best), "count": c, "first": first[key]})
    return out


def count_glossary(segs: list[dict], terms: list[str]) -> list[dict]:
    """Đếm số lần các thuật ngữ trong danh sách riêng của bạn xuất hiện (so khớp theo nguyên dạng)."""
    def lemmas(text: str) -> list[str]:
        res = []
        for w in WORD_RE.findall(text):
            if re.match(r"[A-Za-z]", w):
                res.append(w.lower())
            else:
                res.append(_best_parse(w.lower()).normal_form)
        return res

    seg_lem = [(s["start"], " " + " ".join(lemmas(s["text"])) + " ") for s in segs]
    rows = []
    for t in terms:
        needle = " " + " ".join(lemmas(t)) + " "
        cnt, first = 0, None
        for start, text in seg_lem:
            c = text.count(needle)
            if c:
                cnt += c
                first = start if first is None else first
        rows.append({"term": t, "count": cnt, "first": first})
    return rows


# --------------------------------------------------------------------------- #
# 2b. Sửa thuật ngữ theo danh sách của bạn (data\glossary\<môn>.txt)
# --------------------------------------------------------------------------- #
#
# Mỗi dòng của file glossary là MỘT trong hai loại:
#   Лагранж                      thuật ngữ ĐÚNG -> từ lạ (không có trong từ điển) mà gần giống
#                                một dạng biến cách của nó sẽ được sửa tự động (vd. огранжа -> Лагранжа)
#   вагонн* => погонн*           sửa CỐ ĐỊNH, luôn áp dụng; dấu * = giữ nguyên đuôi biến cách
#   Берну Лейлера => Бернулли–Эйлера   (sửa cụm nhiều từ: viết nguyên cụm, không dùng *)
# Dòng bắt đầu bằng # là ghi chú. File _chung.txt áp dụng cho mọi môn.
# Bản phiên âm GỐC (.segments.jsonl) không bị sửa; mọi chỗ đã sửa được ghi vào <bài>.corrections.tsv.

CYR_WORD_RE = re.compile(r"[А-Яа-яЁё]+")


@dataclass
class Glossary:
    fixes: list            # [(regex, replacement-function)]
    forms: dict            # dạng viết thường -> dạng hiển thị (đủ các biến cách)
    sig: str = ""          # chữ ký file (kích thước + thời gian sửa) để biết khi nào cần làm lại chỉ mục

    def __bool__(self) -> bool:
        return bool(self.fixes or self.forms)


def glossary_files(data_dir: Path | None, subject_folder: str) -> list[Path]:
    if not data_dir:
        return []
    gdir = data_dir / "glossary"
    out = [gdir / "_chung.txt"]
    if subject_folder:
        out.append(gdir / f"{subject_folder}.txt")
    return [p for p in out if p.is_file()]


def _fix_rule(wrong: str, right: str):
    """'вагонн* => погонн*' (giữ đuôi) hoặc 'cụm sai => cụm đúng' (khớp nguyên từ, không phân biệt hoa thường)."""
    w, r = wrong.strip(), right.strip()
    if w.endswith("*"):
        stem, rstem = w[:-1], r.rstrip("*")
        rx = re.compile(rf"(?<![А-Яа-яЁёA-Za-z]){re.escape(stem)}([А-Яа-яЁё]*)", re.IGNORECASE)

        def rep(m, rstem=rstem, stem=stem):
            head = rstem
            if m.group(0)[:1].isupper() and rstem[:1].islower():
                head = rstem[:1].upper() + rstem[1:]
            return head + m.group(1)
    else:
        rx = re.compile(rf"(?<![А-Яа-яЁёA-Za-z]){re.escape(w)}(?![А-Яа-яЁёA-Za-z])", re.IGNORECASE)

        def rep(m, r=r):
            if m.group(0)[:1].isupper() and r[:1].islower():
                return r[:1].upper() + r[1:]
            return r
    return rx, rep


@lru_cache(maxsize=16)
def _load_glossary_cached(key: tuple) -> Glossary:
    fixes, forms = [], {}
    for payload in key:
        for line in payload.decode("utf-8-sig").splitlines():
            line = line.split("#")[0].strip()
            if not line:
                continue
            if "=>" in line:
                wrong, right = line.split("=>", 1)
                if wrong.strip() and right.strip():
                    fixes.append(_fix_rule(wrong, right))
                continue
            for word in CYR_WORD_RE.findall(line):          # mỗi từ trong thuật ngữ + mọi dạng biến cách
                if len(word) < 4:
                    continue
                proper = word[:1].isupper()
                variants = {word.lower()}
                try:
                    for p in _morph().parse(word.lower())[:2]:
                        variants.update(f.word for f in p.lexeme if "V-" not in str(f.tag))  # bỏ dạng cổ: балкою
                except Exception:
                    pass
                for v in variants:
                    v = v.replace("ё", "е")
                    forms.setdefault(v, v[:1].upper() + v[1:] if proper else v)
    sig = ";".join(hashlib.sha256(payload).hexdigest() for payload in key)
    return Glossary(fixes=fixes, forms=forms, sig=sig)


def load_glossary(data_dir: Path | None, subject_folder: str) -> Glossary:
    files = glossary_files(data_dir, subject_folder)
    key = tuple(p.read_bytes() for p in files)  # cùng dữ liệu cho cả chữ ký và bộ đọc
    return _load_glossary_cached(key) if key else Glossary([], {}, "")


def _known_word(w: str) -> bool:
    try:
        return bool(_morph().word_is_known(w))
    except Exception:
        return False


def apply_glossary(segs: list[dict], gl: Glossary) -> tuple[list[dict], list[tuple]]:
    """Trả về (đoạn đã sửa, danh sách thay đổi [(giây, trước, sau, cách)]). Không sửa tại chỗ."""
    if not gl:
        return segs, []
    import difflib
    keys = list(gl.forms)
    by_len: dict[int, list[str]] = defaultdict(list)
    for k in keys:
        by_len[len(k)].append(k)
    cache: dict[str, str | None] = {}

    def fuzzy(word: str) -> str | None:
        lw = word.lower().replace("ё", "е")
        if lw in cache:
            return cache[lw]
        best = None
        if len(lw) >= 5 and lw not in gl.forms and not _known_word(lw):
            pool = [k for n in range(len(lw) - 2, len(lw) + 3) for k in by_len.get(n, ())]
            m = difflib.get_close_matches(lw, pool, n=1, cutoff=0.8)
            if m:
                best = gl.forms[m[0]]
                if word[:1].isupper() and best[:1].islower():
                    best = best[:1].upper() + best[1:]
        cache[lw] = best
        return best

    out, changes = [], []
    for s in segs:
        text = s["text"]
        for rx, rep in gl.fixes:
            new = rx.sub(rep, text)
            if new != text:
                for m in rx.finditer(text):
                    changes.append((s["start"], m.group(0), rep(m), "cố định"))
                text = new
        if gl.forms:
            def sub_word(m):
                w = m.group(0)
                fix = fuzzy(w)
                if fix and fix.lower() != w.lower():
                    changes.append((s["start"], w, fix, "gần giống"))
                    return fix
                return w
            text = CYR_WORD_RE.sub(sub_word, text)
        out.append({**s, "text": text})
    return out, changes
