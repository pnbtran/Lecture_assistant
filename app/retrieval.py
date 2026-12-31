"""
retrieval.py — cấu hình và thuật toán xếp hạng của bước TÌM (v2.14), tách khỏi rag.search để thử nghiệm được.

Mặc định (preset "baseline") = đúng thuật toán v2.12: RRF(k=60) của dense + BM25 theo từng truy vấn + danh sách
cụm từ ×2, tóm tắt ×0,6 (tối đa 2, kéo theo đoạn lời giảng khớp nhất), nối đoạn liền sau cho 4 đoạn đầu.
Có kiểm thử chứng minh tương đương (tests/test_retrieval.py).

Chọn preset khác (chỉ để thử nghiệm, có thể quay lại bất kỳ lúc nào bằng cách bỏ biến môi trường):
    $env:RAG_RETRIEVAL_PRESET = "rrf_k20"      # hoặc một tên trong PRESETS
Không đọc mạng, không tải model, không ghi file.
"""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import asdict, dataclass, field, replace

import numpy as np


@dataclass(frozen=True)
class RetrievalConfig:
    name: str = "baseline"
    rrf_k: int = 60                    # hằng số RRF: nhỏ hơn -> ưu tiên mạnh hơn các hạng đầu
    depth: int = 60                    # mỗi danh sách chỉ lấy N hạng đầu
    w_dense: float = 1.0
    w_bm25: float = 1.0
    w_phrase: float = 2.0
    norm_by_queries: bool = False      # chia trọng số dense/BM25 cho số truy vấn (câu VI có 3 truy vấn, câu RU có 1)
    summary_weight: float = 0.6
    max_summary: int = 2
    summary_pull_lecture: bool = True  # mỗi đoạn tóm tắt kéo theo đoạn lời giảng gốc khớp nhất
    append_next_top: int = 4           # nối đoạn liền sau cho N đoạn bài giảng đầu (0 = tắt)
    parent_window: float = 0.0         # >0: thay cho nối đoạn sau, lấy cửa sổ ±giây quanh đoạn tìm được (cùng bài)
    dedup: float = 0.0                 # >0: bỏ đoạn trùng nội dung (Jaccard từ ≥ ngưỡng) với đoạn xếp trên
    rerank: str = ""                   # "" = tắt; "onnx" = reranker cục bộ (xem rerank.py)
    rerank_top: int = 20
    auto_filter: bool = False          # dùng bộ lọc suy ra từ câu hỏi (ngày, môn) — mặc định TẮT

    def to_dict(self) -> dict:
        return asdict(self)


BASELINE = RetrievalConfig()
PRESETS: dict[str, RetrievalConfig] = {
    "baseline": BASELINE,
    "rrf_k20": replace(BASELINE, name="rrf_k20", rrf_k=20),
    "rrf_norm": replace(BASELINE, name="rrf_norm", norm_by_queries=True),
    "no_phrase": replace(BASELINE, name="no_phrase", w_phrase=0.0),
    "dense_only": replace(BASELINE, name="dense_only", w_bm25=0.0, w_phrase=0.0),
    "bm25_only": replace(BASELINE, name="bm25_only", w_dense=0.0),
    "no_summary": replace(BASELINE, name="no_summary", max_summary=0),
    "no_expand": replace(BASELINE, name="no_expand", append_next_top=0),
    "parent90": replace(BASELINE, name="parent90", parent_window=90.0),
    "dedup": replace(BASELINE, name="dedup", dedup=0.8),
    "rerank": replace(BASELINE, name="rerank", rerank="onnx"),
    "combined": replace(BASELINE, name="combined", norm_by_queries=True, dedup=0.8, parent_window=90.0),
}


def active_config() -> RetrievalConfig:
    name = os.environ.get("RAG_RETRIEVAL_PRESET", "baseline").strip() or "baseline"
    if name not in PRESETS:
        raise ValueError(f"RAG_RETRIEVAL_PRESET không hợp lệ: {name!r}. Có: {', '.join(PRESETS)}")
    return PRESETS[name]


# --------------------------------------------------------------------------- #
# Bộ lọc metadata
# --------------------------------------------------------------------------- #

@dataclass
class Filters:
    subject: str | None = None             # tên thư mục môn; "" = tài liệu chung
    kinds: set | None = None               # lecture / summary / board / pdf / table / note
    doc: str | None = None                 # chuỗi con tên tài liệu (buổi học)
    date_from: object | None = None        # datetime.date
    date_to: object | None = None
    exclude_files: set = field(default_factory=set)

    def active(self) -> bool:
        return any(x not in (None, set(), "") for x in (self.kinds, self.doc, self.date_from, self.date_to)) \
            or self.subject is not None or bool(self.exclude_files)


def metadata_mask(chunks: list[dict], f: Filters, subject_of, doc_date, date_of=None) -> np.ndarray:
    """True = được phép. Lọc theo ngày: tài liệu KHÔNG có ngày bị loại khi bộ lọc ngày bật (báo rõ trong UI).
    date_of(đoạn) nếu có thì thay doc_date(tên): biết cả thư mục của bài và ngày mâu thuẫn (lecture_dates.DateBook)."""
    allowed = np.ones(len(chunks), dtype=bool)
    date_cache: dict[tuple, object] = {}
    for i, c in enumerate(chunks):
        if f.kinds and c["kind"] not in f.kinds:
            allowed[i] = False
        elif f.doc and f.doc.lower() not in c["doc"].lower():
            allowed[i] = False
        elif f.subject is not None and subject_of(c.get("file", "")).lower() != f.subject.lower():
            allowed[i] = False
        elif f.exclude_files and c.get("file") in f.exclude_files:
            allowed[i] = False
        elif f.date_from or f.date_to:
            if c["kind"] not in ("lecture", "summary", "board"):
                allowed[i] = False
                continue
            key = (c["doc"], c.get("file") if date_of else None)
            if key not in date_cache:
                date_cache[key] = date_of(c) if date_of else doc_date(c["doc"])
            d = date_cache[key]
            if d is None or (f.date_from and d < f.date_from) or (f.date_to and d > f.date_to):
                allowed[i] = False
    return allowed


def date_exclusions(chunks: list[dict], f: Filters, subject_of, info_of) -> dict:
    """Khi bộ lọc ngày bật: bài nào bị bỏ vì KHÔNG RÕ ngày (khác với bài có ngày nằm ngoài khoảng).
    Chỉ xét tài liệu đã qua các bộ lọc khác. info_of(đoạn) -> dòng của lecture_dates.table."""
    ok = metadata_mask(chunks, replace(f, date_from=None, date_to=None), subject_of, lambda _: None)
    out: dict = {"conflict": [], "unknown": [], "other": 0}
    seen, other = set(), set()
    for c, passed in zip(chunks, ok):
        if not passed:
            continue
        if c["kind"] not in ("lecture", "summary", "board"):
            other.add(c.get("file") or c["doc"])
            continue
        subj = subject_of(c.get("file", ""))
        if (subj, c["doc"]) in seen:
            continue
        seen.add((subj, c["doc"]))
        r = info_of(c)
        if r["status"] != "ok":
            out[r["status"]].append({"doc": c["doc"], "subject": subj, **{k: (r.get("candidates") or {}).get(k)
                                                                         for k in ("filename", "recorded")}})
    out["other"] = len(other)
    return out


# --------------------------------------------------------------------------- #
# Xếp hạng (thuần: không gọi model, không đọc file)
# --------------------------------------------------------------------------- #

def fuse(dense: np.ndarray, bm25_lists: list[np.ndarray], phrase: np.ndarray | None, allowed: np.ndarray,
         cfg: RetrievalConfig) -> np.ndarray:
    """RRF có trọng số. dense: (n_chunks, n_queries)."""
    n_q = max(dense.shape[1], 1)
    wd = cfg.w_dense / (n_q if cfg.norm_by_queries else 1)
    wb = cfg.w_bm25 / (max(len(bm25_lists), 1) if cfg.norm_by_queries else 1)
    lists = [(dense[:, j], wd) for j in range(dense.shape[1])] + [(np.asarray(b), wb) for b in bm25_lists]
    if phrase is not None:
        lists.append((np.asarray(phrase), cfg.w_phrase))
    rrf = np.zeros(len(allowed))
    for sc, wt in lists:
        if wt == 0:
            continue
        sc = np.where(allowed, sc, -np.inf)
        order = np.argsort(-sc)[:cfg.depth]
        for r, i in enumerate(order):
            if np.isfinite(sc[i]) and sc[i] > 0:
                rrf[i] += wt / (cfg.rrf_k + r)
    rrf[~allowed] = 0
    return rrf


# Chữ cái được coi là một phần của từ — mỗi dải một khối Unicode, KHÔNG chồng lấn (CodeQL py/overly-large-range):
#   0-9 · A-Z a-z (tiếng Anh) · А-Я а-я Ё ё (tiếng Nga) · À-Ö Ø-ö ø-ɏ (Latin-1 + Latin mở rộng A/B, bỏ × và ÷)
#   Ḁ-ỿ (Latin mở rộng bổ sung: chữ tiếng Việt có dấu) · U+0300–U+036F (dấu kết hợp, khi văn bản ở dạng tách NFD).
_LETTERS = "0-9A-Za-zА-Яа-яЁёÀ-ÖØ-öø-ɏḀ-ỿ\u0300-\u036f"
_WORD = re.compile(f"[{_LETTERS}]{{3,}}")     # tối thiểu 3 ký tự — như trước


def _wordset(text: str) -> set:
    # Chuẩn hoá NFC trước: 'ệ' gõ dạng tách (e + ̣ + ̂) hay dạng dựng sẵn đều cho cùng một từ.
    return {w.lower() for w in _WORD.findall(unicodedata.normalize("NFC", text or ""))}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def pick(chunks: list[dict], rrf: np.ndarray, sim: np.ndarray, allowed: np.ndarray, k: int,
         cfg: RetrievalConfig, order: list[int] | None = None) -> list[int]:
    """Chọn k đoạn theo thứ tự điểm; giới hạn tóm tắt + kéo đoạn lời giảng gốc; khử trùng (tuỳ chọn)."""
    best = order if order is not None else [int(i) for i in np.argsort(-rrf) if rrf[i] > 0]
    picked: list[int] = []
    n_sum = 0
    seen_words: list[set] = []
    for i in best:
        if i in picked:
            continue
        c = chunks[i]
        if cfg.dedup > 0:
            ws = _wordset(c["text"])
            if any(jaccard(ws, o) >= cfg.dedup for o in seen_words):
                continue
            seen_words.append(ws)
        if c["kind"] == "summary":
            if n_sum >= cfg.max_summary:
                continue
            n_sum += 1
            picked.append(i)
            if cfg.summary_pull_lecture and c.get("start") is not None and c.get("end") is not None:
                cand = [j for j, x in enumerate(chunks)
                        if x["kind"] == "lecture" and x["doc"] == c["doc"] and allowed[j]
                        and c["start"] - 1 <= x["start"] <= c["end"] + 1 and j not in picked]
                if cand:
                    picked.append(max(cand, key=lambda j: sim[j]))
        else:
            picked.append(i)
        if len(picked) >= k:
            break
    return picked


def _merge_texts(a: str, b: str) -> str:
    tail = a[-200:]
    cut = b.find(tail[-80:]) if len(tail) >= 80 else -1      # bỏ phần gối đầu trùng lặp
    if cut >= 0:
        b = b[cut + 80:]
    return a + " " + b.strip()


def build_hits(chunks: list[dict], picked: list[int], rrf: np.ndarray, sim: np.ndarray, k: int,
               cfg: RetrievalConfig, subject_of) -> list[dict]:
    out = []
    for rank, i in enumerate(picked[:k + 1]):
        c = dict(chunks[i])
        c["score"] = float(rrf[i])
        c["sim"] = float(sim[i])
        c["subject"] = subject_of(c.get("file", ""))
        if c["kind"] == "lecture" and cfg.parent_window > 0:
            c.update(parent_context(chunks, i, cfg.parent_window, picked))
        elif c["kind"] == "lecture" and rank < cfg.append_next_top and i + 1 < len(chunks):
            nx = chunks[i + 1]
            if nx["kind"] == "lecture" and nx["doc"] == c["doc"] and nx["start"] > c["start"] and (i + 1) not in picked:
                c["text"] = _merge_texts(c["text"], nx["text"])
                c["end"] = nx["end"]
        out.append(c)
    return out


def parent_context(chunks: list[dict], i: int, window: float, picked: list[int]) -> dict:
    """Cửa sổ 'cha' theo thời gian: các đoạn liền kề CÙNG bài trong [start−W, end+W] (đoạn trong chỉ mục nằm liền
    nhau theo từng file). Không lấy đoạn đã được chọn riêng, để không lặp nguồn."""
    c = chunks[i]
    lo, hi = c["start"] - window, c["end"] + window
    j0 = i
    while j0 - 1 >= 0 and chunks[j0 - 1]["kind"] == "lecture" and chunks[j0 - 1]["file"] == c["file"] \
            and chunks[j0 - 1]["start"] >= lo and (j0 - 1) not in picked:
        j0 -= 1
    j1 = i
    while j1 + 1 < len(chunks) and chunks[j1 + 1]["kind"] == "lecture" and chunks[j1 + 1]["file"] == c["file"] \
            and chunks[j1 + 1]["end"] <= hi and (j1 + 1) not in picked:
        j1 += 1
    text = chunks[j0]["text"]
    for j in range(j0 + 1, j1 + 1):
        text = _merge_texts(text, chunks[j]["text"])
    return {"text": text, "start": chunks[j0]["start"], "end": chunks[j1]["end"], "parent": [j0, j1]}


def rank(chunks: list[dict], dense: np.ndarray, bm25_lists: list[np.ndarray], phrase: np.ndarray | None,
         allowed: np.ndarray, k: int, cfg: RetrievalConfig, subject_of, reranker=None,
         query: str = "") -> list[dict]:
    """Toàn bộ bước xếp hạng sau khi đã có điểm dense/BM25. Reranker (nếu có) sắp lại `rerank_top` đoạn đầu."""
    rrf = fuse(dense, bm25_lists, phrase, allowed, cfg)
    sim = dense.max(axis=1) if dense.size else np.zeros(len(chunks))
    rrf = rrf.copy()
    is_sum = np.array([c["kind"] == "summary" for c in chunks], dtype=bool)
    rrf[is_sum] *= cfg.summary_weight
    order = None
    if reranker is not None and cfg.rerank:
        best = [int(i) for i in np.argsort(-rrf) if rrf[i] > 0]
        head, tail = best[:cfg.rerank_top], best[cfg.rerank_top:]
        if head:
            scores = reranker.score(query, [chunks[i]["text"] for i in head])
            head = [i for _, i in sorted(zip(scores, head), key=lambda x: -x[0])]
        order = head + tail
    picked = pick(chunks, rrf, sim, allowed, k, cfg, order)
    return build_hits(chunks, picked, rrf, sim, k, cfg, subject_of)
