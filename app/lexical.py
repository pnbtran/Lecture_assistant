"""Tách từ, cặp từ và xếp hạng BM25, không đọc chỉ mục."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

import lecture_terms as lt


TOKEN_RE = re.compile(r"\d{1,4}(?:\.\d{1,4}){1,4}(?!\d)|[A-Za-zÀ-ɏḀ-ỿ0-9]+|[А-Яа-яЁё]+")   # giới hạn độ dài số mục (phòng xa theo cảnh báo CodeQL #6)
TOKENIZER_VERSION = 3          # 2: giữ số mục kiểu "3.7" làm một từ khoá; 3: chuẩn hoá NFC trước khi tách


def _norm_tok(w: str) -> str:
    w = w.lower().replace("ё", "е")
    if re.match(r"[а-я]", w):
        try:
            p = lt._morph().parse(w)
            if p:
                return p[0].normal_form.replace("ё", "е")
        except Exception:
            pass
        return w[:6] if len(w) > 6 else w            # dự phòng: cắt gốc thô
    return w


def tokenize(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text)        # "й" ghép dấu (NFD) không còn bị cắt thành "и" + dấu
    return [_norm_tok(w) for w in TOKEN_RE.findall(text) if len(w) > 1 or w.isdigit()]


PAIR_STOP = {"для", "как", "что", "это", "при", "или", "его", "так", "все", "весь", "этот", "который", "такой",
             "быть", "мочь", "свой", "она", "они", "оно", "наш", "ваш", "тот", "там", "тут", "где", "когда"}


def query_pairs(queries: list[str]) -> set:
    """Cặp từ liền nhau trong các câu hỏi tiếng Nga (sau khi dịch) — dùng để ưu tiên đoạn khớp đúng cụm."""
    out = set()
    for q in queries:
        toks = [t for t in tokenize(q) if re.match(r"[а-я]", t)]
        for a, b in zip(toks, toks[1:]):
            if len(a) >= 3 and len(b) >= 3 and a not in PAIR_STOP and b not in PAIR_STOP and a != b:
                out.add((a, b))
    return out


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = [len(d) for d in docs]
        self.avg = sum(self.len) / max(len(docs), 1)
        df = Counter()
        for d in self.tf:
            df.update(d.keys())
        n = len(docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
        # cặp từ liền nhau (cho phép xen 1 từ) để khớp CỤM thuật ngữ: «матрица масс» khác «матрица жёсткости»
        self.pairs = [set(zip(d, d[1:])) | set(zip(d, d[2:])) for d in docs]

    def phrase_scores(self, q_pairs: set) -> list[float]:
        """Điểm cho đoạn chứa đúng cụm từ của câu hỏi; cụm càng hiếm trong chỉ mục càng nặng ký."""
        n = len(self.pairs)
        w = {}
        for pr in q_pairs:
            df = sum(1 for ps in self.pairs if pr in ps)
            if df:
                w[pr] = math.log(1 + (n - df + 0.5) / (df + 0.5))
        if not w:
            return [0.0] * n
        return [sum(v for pr, v in w.items() if pr in ps) for ps in self.pairs]

    def scores(self, q: list[str]) -> list[float]:
        out = []
        for tf, ln in zip(self.tf, self.len):
            s = 0.0
            for t in q:
                f = tf.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * ln / self.avg))
            out.append(s)
        return out
