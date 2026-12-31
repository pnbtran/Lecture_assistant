"""
retranscribe.py — phiên âm lại RIÊNG một đoạn nghi ngờ bằng vài cấu hình, lưu cạnh nhau để so. Không đổi bản gốc:
kết quả nằm ở <bài>.retry.json, chỉ thành lời giảng khi người học bấm "Dùng bản này" (review.py).

Chạy trên máy, dùng model Whisper có sẵn. Trước khi nạp, yêu cầu Ollama nhả model khỏi GPU (8 GB không chứa đủ cả hai).
"""
from __future__ import annotations

import argparse
import os
import time
from contextlib import contextmanager
from pathlib import Path

import integrity
import lecture_tool as lt
import offline
import review

SR = 16000
MAX_SPAN, SHORT, CONTEXT = 3600.0, 120.0, 10.0
_LOW = {"no_speech_threshold": None, "log_prob_threshold": None}
_SEQ = {"vad_filter": False, "word_timestamps": True, "hallucination_silence_threshold": 2.0,
        "condition_on_previous_text": False, **_LOW}


def _vad(**kw) -> dict:
    return {"vad_filter": True, "vad_parameters": {**lt.VAD, **kw}, "batch_size": 8, **_LOW}


# mã -> (tên hiển thị, theo lô?, tham số, giây ngữ cảnh mỗi bên, độ dài tối đa)
VARIANTS = {
    "hien_tai": ("Cấu hình hiện tại", True, _vad(), 0.0, MAX_SPAN),
    "vad_nhay": ("Bộ lọc lời nói nhạy hơn", True, _vad(threshold=0.1, min_silence_duration_ms=500, speech_pad_ms=800), 0.0, MAX_SPAN),
    "beam_10": ("Tìm rộng hơn (beam 10)", True, {**_vad(), "beam_size": 10}, 0.0, MAX_SPAN),
    "moc_min": ("Mốc giờ chi tiết", True, {**_vad(), "without_timestamps": False}, 0.0, MAX_SPAN),
    "cua_so": ("Cắt đều 28 giây, không lọc lời nói", True, {"windows": 0.0, "batch_size": 8, **_LOW}, 0.0, MAX_SPAN),
    "cua_so_lech": ("Cắt đều 28 giây, lệch 14 giây", True, {"windows": 14.0, "batch_size": 8, **_LOW}, 0.0, MAX_SPAN),
    "khong_vad": ("Không lọc lời nói", False, _SEQ, 0.0, SHORT),
    "ngu_canh": ("Không lọc, thêm 10 giây trước và sau", False, _SEQ, CONTEXT, SHORT),
}


def windows(seconds: float, shift: float, size: float = 28.0) -> list[dict]:
    """Chia đều, phủ kín từ đầu tới cuối, không bỏ giây nào. shift > 0: cửa sổ đầu ngắn hơn để các điểm cắt lệch đi."""
    cuts = [0.0]
    step = shift or size
    while cuts[-1] + step < seconds:
        cuts.append(cuts[-1] + step)
        step = size
    return [{"start": a, "end": b} for a, b in zip(cuts, cuts[1:] + [seconds])]


def default_args(**kw) -> argparse.Namespace:
    return argparse.Namespace(**{"model": "large-v3", "device": "auto", "compute_type": "auto", "threads": 0,
                                 "model_dir": os.environ.get("LECTURE_TOOL_MODEL_DIR"), **kw})


def free_gpu() -> None:
    """Nhả model Ollama khỏi VRAM. Không được thì thôi: Whisper sẽ báo lỗi nếu thiếu bộ nhớ, không mất dữ liệu."""
    try:
        import rag
        offline.request("/api/generate", timeout=30, json={"model": rag.CHAT_MODEL, "keep_alive": 0})
    except Exception:
        pass


@contextmanager
def retry_session():
    """Nhả Ollama trước khi bắt đầu đo tài nguyên của Whisper."""
    with lt.model_session():
        free_gpu()
        yield


def release() -> None:
    lt.release_model()


def load_audio(path: Path):
    """Trả về (âm thanh gốc, âm thanh đã lọc nhấn cao tần đúng như lúc phiên âm cả bài)."""
    from faster_whisper import decode_audio
    wav = decode_audio(str(path), sampling_rate=SR)
    return wav, lt.preemphasis(wav)


def run_variant(model, wav, start: float, end: float, name: str) -> list[dict]:
    """Phiên âm [start, end] bằng một cấu hình. Mốc giờ trả về tính theo cả bản ghi."""
    _, batched, kw, ctx, _ = VARIANTS[name]
    a, b = max(0.0, start - ctx), min(len(wav) / SR, end + ctx)
    clip, kw = wav[int(a * SR):int(b * SR)], {"language": "ru", "beam_size": 5, "initial_prompt": None, **kw}
    if "windows" in kw:
        kw["clip_timestamps"] = windows(len(clip) / SR, kw.pop("windows"))     # có tham số này thì thư viện bỏ qua VAD
    if batched:
        from faster_whisper import BatchedInferencePipeline
        segs, _ = BatchedInferencePipeline(model=model).transcribe(clip, **kw)
    else:
        segs, _ = model.transcribe(clip, **kw)
    out = []
    for s in segs:
        rec = lt.segment_record(s, a)
        words = [w for w in (getattr(s, "words", None) or []) if start <= a + (w.start + w.end) / 2 <= end]
        if getattr(s, "words", None):
            if not words:
                continue
            rec.update(start=round(a + words[0].start, 2), end=round(a + words[-1].end, 2),
                       text="".join(w.word for w in words).strip(),
                       weak=[w.word.strip() for w in words if w.probability < 0.5])
        rec["start"], rec["end"] = max(start, min(rec["start"], end)), max(start, min(rec["end"], end))
        if rec["text"]:
            out.append(rec)
    return out


def compare(model, wav, start: float, end: float, names=None) -> list[dict]:
    out = []
    for name in names or VARIANTS:
        label, *_, limit = VARIANTS[name]
        c = {"variant": name, "label": label, "rows": []}
        if end - start > limit:
            c["skipped"] = f"Chỉ thử với đoạn dưới {round(limit)} giây"
        else:
            t0 = time.time()
            try:
                c["rows"] = run_variant(model, wav, start, end, name)
                for r in c["rows"]:
                    r["flags"] = integrity.segment_flags(r)
                    cut = lt.cut_junk(r["text"])
                    if cut != r["text"]:
                        r["flags"].insert(0, "trimmed" if cut else "hidden")
                        if cut:
                            r["raw"], r["text"] = r["text"], cut
            except Exception as e:                       # một cấu hình lỗi không làm mất kết quả của cấu hình khác
                c["error"] = type(e).__name__
            c["seconds"] = round(time.time() - t0, 1)
        out.append(c)
    return out


def check_span(start, end, duration) -> tuple[float, float]:
    if not all(type(x) in (int, float) and x == x for x in (start, end)) or not 0 <= start < end \
            or (duration and end > duration + 1):
        raise ValueError("Mốc giờ không hợp lệ")
    if end - start > MAX_SPAN:
        raise ValueError("Đoạn dài quá 60 phút. Dùng --force để phiên âm lại cả bài.")
    return round(float(start), 2), round(float(end), 2)


def run(seg_path: Path, audio: Path, start: float, end: float, duration: float | None = None, args=None) -> dict:
    start, end = check_span(start, end, duration)
    review.tries(seg_path)                               # tệp cũ hỏng thì dừng trước khi tốn GPU
    with retry_session():
        args = args or default_args()
        model, device = lt.get_model(args)
        raw, wav = load_audio(audio)
        if not integrity.load_levels(seg_path):
            integrity.save_levels(seg_path, len(raw) / SR, integrity.activity(raw))
        item = {"start": start, "end": end, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "model": args.model,
                "device": device, "candidates": compare(model, wav, start, end)}
        model = None
    review.add_try(seg_path, item)
    return item
