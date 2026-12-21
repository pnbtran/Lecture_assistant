"""
metrics.py — các hàm tính chỉ số chấm điểm (thuần Python, không gọi model, không đọc file).

Ba nhóm chỉ số, ghi rõ trong mọi báo cáo:
  auto   — code tự đo, lặp lại được (Recall@k, MRR, citation P/R, MUST/NOT, abstention, độ trễ)
  llm    — do model kiểm tra chéo chấm (faithfulness, hallucination, correctness so với đáp án tham chiếu):
           mang thiên vị của model chấm, chỉ dùng để so sánh tương đối giữa các lần chạy cùng model chấm
  human  — cần người dùng xác nhận (phản hồi trên web, câu hỏi đã duyệt)
"""
from __future__ import annotations

import math
import random

METRIC_KIND = {
    "recall@1": "auto", "recall@3": "auto", "recall@5": "auto", "recall@k": "auto", "mrr": "auto",
    "citation_precision": "auto", "citation_recall": "auto",
    "must": "auto", "answer_correct": "auto", "not_violations": "auto",
    "abstention_accuracy": "auto", "abstain_on_trap": "auto", "false_abstention": "auto",
    "latency_p50": "auto", "latency_p95": "auto", "latency_mean": "auto",
    "peak_ram_mb": "auto", "peak_vram_mb": "auto",
    "faithfulness": "llm", "hallucination_rate": "llm", "answers_with_hallucination": "llm",
    "unverified_rate": "llm", "correctness_ref": "llm",
    "human_correct_rate": "human",
}

# Các chỉ số mà giá trị NHỎ hơn là tốt hơn
LOWER_IS_BETTER = {"not_violations", "false_abstention", "latency_p50", "latency_p95", "latency_mean",
                   "peak_ram_mb", "peak_vram_mb", "hallucination_rate", "answers_with_hallucination",
                   "unverified_rate", "flagged", "unverified", "seconds"}

# Verdict của kiểm tra chéo (v2.12) và trạng thái 5 mức (v2.14) -> nhóm dùng để tính chỉ số
NON_CLAIM = {"not_found", "conclusion", "task"}                   # không phải khẳng định cần nguồn
SUPPORTED = {"supported", "SUPPORTED"}
HALLUCINATED = {"unsupported", "no_citation", "off_topic", "CONTRADICTED", "NOT_FOUND"}
WEAK = {"partial", "unverified", "PARTIALLY_SUPPORTED", "INFERRED", "unchecked"}


# --------------------------------------------------------------------------- #
# Truy xuất
# --------------------------------------------------------------------------- #

def first_relevant_rank(match: list[list[bool]]) -> int | None:
    """match[i][j] = đoạn tìm được thứ i (0-based) khớp nguồn đúng thứ j. Trả hạng (1-based) đầu tiên khớp."""
    for i, row in enumerate(match):
        if any(row):
            return i + 1
    return None


def recall_at_k(match: list[list[bool]], n_gold: int, k: int) -> float | None:
    """Tỉ lệ nguồn đúng được phủ trong k đoạn đầu (một nguồn đúng -> hit-rate@k). Không có nguồn đúng -> None."""
    if n_gold == 0:
        return None
    covered = {j for row in match[:k] for j, ok in enumerate(row) if ok}
    return len(covered) / n_gold


def reciprocal_rank(match: list[list[bool]]) -> float:
    r = first_relevant_rank(match)
    return 1.0 / r if r else 0.0


def citation_scores(match: list[list[bool]], n_gold: int, used: list[int]) -> tuple[float | None, float | None]:
    """(precision, recall) của trích dẫn: used = các số [n] (1-based) câu trả lời đã trích.
    precision = phần trích dẫn trỏ vào đoạn khớp nguồn đúng; recall = phần nguồn đúng được ít nhất một trích dẫn trỏ tới.
    Không trích gì -> precision None (không xác định), recall 0."""
    if n_gold == 0:
        return None, None
    used = [u for u in used if 1 <= u <= len(match)]
    if not used:
        return None, 0.0
    good = sum(1 for u in used if any(match[u - 1]))
    covered = {j for u in used for j, ok in enumerate(match[u - 1]) if ok}
    return good / len(used), len(covered) / n_gold


# --------------------------------------------------------------------------- #
# Câu trả lời
# --------------------------------------------------------------------------- #

def must_coverage(answer_norm: str, must: list[list[str]], norm) -> tuple[float | None, list[str]]:
    groups = [alts for alts in must if alts and not any("???" in a for a in alts)]
    if not groups:
        return None, []
    ok = [any(norm(a) in answer_norm for a in alts) for alts in groups]
    return sum(ok) / len(ok), [" | ".join(a) for a, k in zip(groups, ok) if not k]


def claim_stats(claims: list[dict]) -> dict:
    """Faithfulness / hallucination từ verdict của kiểm tra chéo (chỉ số do LLM chấm, có chốt câu gốc bằng code)."""
    vs = [c.get("status") or c.get("verdict") for c in claims or []]
    checkable = [v for v in vs if v not in NON_CLAIM]
    if not checkable:
        return {}
    n = len(checkable)
    return {
        "claims": n,
        "faithfulness": sum(v in SUPPORTED for v in checkable) / n,
        "hallucination_rate": sum(v in HALLUCINATED for v in checkable) / n,
        "unverified_rate": sum(v in WEAK for v in checkable) / n,
        "answer_has_hallucination": any(v in HALLUCINATED for v in checkable),
    }


def abstention(should_abstain: bool, abstained: bool) -> dict:
    return {"abstain_correct": should_abstain == abstained, "should_abstain": should_abstain, "abstained": abstained}


# --------------------------------------------------------------------------- #
# Tổng hợp
# --------------------------------------------------------------------------- #

def percentile(values: list[float], p: float) -> float | None:
    """Percentile theo nearest-rank (không nội suy) — rõ ràng khi số mẫu nhỏ."""
    vals = sorted(v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool))
    if not vals:
        return None
    k = max(1, math.ceil(p / 100 * len(vals)))
    return float(vals[k - 1])


def mean(values) -> float | None:
    vals = [float(v) for v in values if isinstance(v, (int, float)) and v is not None]
    return sum(vals) / len(vals) if vals else None


def rate(values) -> float | None:
    vals = [bool(v) for v in values if isinstance(v, bool)]
    return sum(vals) / len(vals) if vals else None


def aggregate(rows: list[dict]) -> dict:
    """rows = kết quả từng câu (eval.score_item). Trả về các chỉ số tổng; None = không đo được trong lần chạy này."""
    ok = [r for r in rows if "error" not in r]
    lat = [r.get("seconds") for r in ok]
    traps = [r for r in ok if r.get("should_abstain") is True and "abstained" in r]
    answerable = [r for r in ok if r.get("should_abstain") is False and "abstained" in r]
    out = {
        "n": len(ok), "errors": len(rows) - len(ok),
        "recall@1": mean(r.get("recall@1") for r in ok if r.get("recall@1") is not None),
        "recall@3": mean(r.get("recall@3") for r in ok if r.get("recall@3") is not None),
        "recall@5": mean(r.get("recall@5") for r in ok if r.get("recall@5") is not None),
        "recall@k": mean(r.get("recall@k") for r in ok if r.get("recall@k") is not None),
        "mrr": mean(r.get("mrr") for r in ok if r.get("mrr") is not None),
        "citation_precision": mean(r.get("citation_precision") for r in ok if r.get("citation_precision") is not None),
        "citation_recall": mean(r.get("citation_recall") for r in ok if r.get("citation_recall") is not None),
        "must": mean(r.get("must") for r in ok if r.get("must") is not None),
        "answer_correct": rate(r.get("answer_correct") for r in ok),
        "not_violations": sum(len(r.get("not_hit") or []) for r in ok) if any("answer" in r for r in ok) else None,
        "abstention_accuracy": rate(r.get("abstain_correct") for r in ok if "abstain_correct" in r),
        "abstain_on_trap": rate(r.get("abstained") for r in traps),
        "false_abstention": rate(r.get("abstained") for r in answerable),
        "faithfulness": mean(r.get("faithfulness") for r in ok if r.get("faithfulness") is not None),
        "hallucination_rate": mean(r.get("hallucination_rate") for r in ok if r.get("hallucination_rate") is not None),
        "answers_with_hallucination": rate(r.get("answer_has_hallucination") for r in ok
                                           if "answer_has_hallucination" in r),
        "unverified_rate": mean(r.get("unverified_rate") for r in ok if r.get("unverified_rate") is not None),
        "correctness_ref": mean(r.get("correctness_ref") for r in ok if r.get("correctness_ref") is not None),
        "latency_p50": percentile(lat, 50), "latency_p95": percentile(lat, 95), "latency_mean": mean(lat),
    }
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in out.items()}


def legacy_summary(agg: dict, k: int) -> dict:
    """Các khoá cũ (v2.4–v2.12) để `eval.py compare` vẫn so được với kết quả trước đây."""
    return {"n": agg.get("n"), "found@k": agg.get("recall@k"), "mrr": agg.get("mrr"),
            "cited_right": agg.get("citation_recall"), "must": agg.get("must"),
            "notfound_ok": agg.get("abstain_on_trap"), "not_violations": agg.get("not_violations"),
            "supported": agg.get("faithfulness"), "flagged": agg.get("hallucination_rate"),
            "unverified": agg.get("unverified_rate"), "seconds": agg.get("latency_mean"), "k": k}


def paired_bootstrap(a: list[float], b: list[float], n_boot: int = 2000, seed: int = 13,
                     alpha: float = 0.05) -> dict | None:
    """Chênh lệch trung bình (b − a) trên CÙNG các câu hỏi + khoảng tin cậy bootstrap 95 %.
    Nếu khoảng chứa 0 -> chưa đủ bằng chứng là có thay đổi."""
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    if len(pairs) < 2:
        return None
    rnd = random.Random(seed)
    d = [y - x for x, y in pairs]
    n = len(d)
    boots = sorted(sum(d[rnd.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    lo = boots[int(alpha / 2 * n_boot)]
    hi = boots[min(n_boot - 1, int((1 - alpha / 2) * n_boot))]
    return {"n": n, "delta": sum(d) / n, "ci_low": lo, "ci_high": hi, "significant": lo > 0 or hi < 0}
