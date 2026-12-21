"""
feedback.py — phản hồi của bạn cho từng câu trả lời, lưu CỤC BỘ: data\\feedback\\feedback.jsonl (chỉ ghi thêm).

Nhãn: Chính xác · Sai nội dung · Sai nguồn · Dịch sai · Sai công thức · Thiếu thông tin (+ đáp án đúng do bạn nhập).
Phản hồi có tick "dùng làm câu kiểm thử" -> `eval.py candidates --from feedback` tạo câu ứng viên (pending_review).
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path

LABELS = {
    "correct": "Chính xác", "wrong_content": "Sai nội dung", "wrong_source": "Sai nguồn",
    "bad_translation": "Dịch sai", "wrong_formula": "Sai công thức", "missing_info": "Thiếu thông tin",
}
_LOCK = threading.Lock()
ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def feedback_path(data: Path) -> Path:
    return data / "feedback" / "feedback.jsonl"


def new_answer_id() -> str:
    return uuid.uuid4().hex[:12]


def validate(body: dict) -> tuple[dict | None, str | None]:
    aid = str(body.get("answer_id") or "")
    if not ID_RE.match(aid):
        return None, "Thiếu mã câu trả lời."
    labels = body.get("labels") or []
    if not isinstance(labels, list) or any(str(x) not in LABELS for x in labels):
        return None, "Nhãn phản hồi không hợp lệ."
    labels = list(dict.fromkeys(str(x) for x in labels))
    if "correct" in labels and len(labels) > 1:
        return None, "“Chính xác” không đi cùng nhãn lỗi."
    correct = str(body.get("correct_answer") or "").strip()[:5000]
    comment = str(body.get("comment") or "").strip()[:2000]
    if not labels and not correct and not comment:
        return None, "Chọn ít nhất một nhãn hoặc nhập đáp án đúng."
    return {"answer_id": aid, "labels": labels, "correct_answer": correct, "comment": comment,
            "use_as_test": body.get("use_as_test") is True}, None


def record(data: Path, fb: dict, context: dict | None = None) -> dict:
    """Ghi một phản hồi. context = câu hỏi/câu trả lời/nguồn lấy từ lịch sử phía máy chủ (không tin dữ liệu trình duyệt)."""
    ctx = context or {}
    rec = {"id": uuid.uuid4().hex[:12], "time": time.strftime("%Y-%m-%d %H:%M:%S"), **fb,
           "question": str(ctx.get("question") or "")[:3000], "answer": str(ctx.get("answer") or "")[:6000],
           "sources": [str(s)[:300] for s in (ctx.get("sources") or [])][:20],
           "subject": ctx.get("subject"), "found_in_history": bool(ctx)}
    p = feedback_path(data)
    p.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def load(data: Path) -> list[dict]:
    p = feedback_path(data)
    out = []
    if p.exists():
        with open(p, encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return out


def latest_by_answer(items: list[dict]) -> dict[str, dict]:
    """Một câu trả lời có thể được phản hồi nhiều lần: lấy lần cuối."""
    out = {}
    for f in items:
        out[f.get("answer_id")] = f
    return out


def stats(items: list[dict]) -> dict:
    """Chỉ số do NGƯỜI DÙNG xác nhận: tỉ lệ câu trả lời được đánh dấu Chính xác trong số được phản hồi."""
    last = list(latest_by_answer(items).values())
    rated = [f for f in last if f.get("labels")]
    by = {k: sum(k in (f.get("labels") or []) for f in rated) for k in LABELS}
    return {"answers_rated": len(rated), "human_correct_rate": (by["correct"] / len(rated)) if rated else None,
            "labels": by, "marked_for_test": sum(bool(f.get("use_as_test")) for f in last)}


def find_history(history: list[dict], answer_id: str) -> dict | None:
    for h in reversed(history):
        if h.get("id") == answer_id:
            return h
    return None
