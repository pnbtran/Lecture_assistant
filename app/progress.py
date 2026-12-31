"""
progress.py — tiến độ dạng SỐ của việc chạy nền, để web hiện phần trăm mà không lộ nội dung.

Chỉ nhận tên bước trong danh sách cố định và hai con số: không có đường nào để tên tệp, đường dẫn, câu hỏi hay
lời giảng đi lọt vào nhật ký (quy tắc 17). Không đặt SINK (chạy dòng lệnh) thì không làm gì.
"""
from __future__ import annotations

import math

STEPS = {"lesson": "Bài", "transcribe": "Phiên âm", "summary": "Tóm tắt", "index": "Lập chỉ mục",
         "cards": "Tạo thẻ", "translate": "Dịch", "task": "Phân tích đề"}
PERCENT = {"transcribe"}               # đơn vị là giây âm thanh -> hiện %, các bước khác hiện i/n
SINK = None                            # app.py đặt hàm nhận (bước, chữ hiển thị)


def text(step: str, done: float, total: float) -> str:
    if step in PERCENT:
        return f"{STEPS[step]} {min(100, max(0, int(100 * done / total)))}%"
    return f"{STEPS[step]} {int(done)}/{int(total)}"


def report(step: str, done: float, total: float) -> None:
    if step not in STEPS:
        raise ValueError("Bước tiến độ không hợp lệ")
    done, total = float(done), float(total)
    if SINK is None or not (math.isfinite(done) and math.isfinite(total)) or total <= 0:
        return
    SINK(step, text(step, done, total))
