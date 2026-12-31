#!/usr/bin/env python3
"""
lecture_tool.py — Audio bài giảng tiếng Nga  ->  văn bản + tóm tắt + từ khóa.

Quy trình (mỗi bước lưu file riêng, chạy lại sẽ bỏ qua bước đã xong):
  1. Phiên âm  : faster-whisper (chạy offline trên máy bạn), có VAD, ghi dần ra đĩa
                 -> nếu bị ngắt giữa chừng thì chạy lại sẽ làm tiếp từ chỗ dở.
  2. Từ khóa   : pymorphy3 (đưa về nguyên dạng) + wordfreq (loại từ thông dụng), chạy offline.
  3. Tóm tắt   : map-reduce qua LLM (Ollama offline) -> outline theo mốc thời gian,
                 thuật ngữ + giải thích, thông báo của giảng viên, câu hỏi ôn tập.
  4. Báo cáo   : <tên>.report.md

Ví dụ:
  python lecture_tool.py bai1.mp3 --subject "Строительная механика" --lang vi
  python lecture_tool.py bai1.mp3 --llm none            # chỉ phiên âm + từ khóa
"""
from __future__ import annotations

import offline
import progress
import safe_files
from lecture_terms import (
    Glossary, Tok, _morph, analyze, apply_glossary, count_glossary, extract_keywords,
    glossary_files, load_glossary, read_terms,
)

import argparse
import gc
import threading
from contextlib import contextmanager
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime

for _st in (sys.stdout, sys.stderr):          # tránh lỗi mã hóa (cp1251/cp1258) khi --help hoặc chuyển hướng ra file
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
from pathlib import Path
from string import Template

# Ollama chạy ngay trên máy: KHÔNG gửi qua proxy hệ thống của Windows, nếu không
# Python sẽ báo "Không kết nối được Ollama" dù Ollama đang chạy.
for _k in ("NO_PROXY", "no_proxy"):
    _v = os.environ.get(_k, "")
    if "127.0.0.1" not in _v:
        os.environ[_k] = (_v + "," if _v else "") + "localhost,127.0.0.1"

# --------------------------------------------------------------------------- #
# Tiện ích
# --------------------------------------------------------------------------- #

def log(msg: str = "", end: str = "\n") -> None:
    print(msg, end=end, file=sys.stderr, flush=True)


def fmt_ts(sec: float, ms: bool = False) -> str:
    sec = max(0.0, float(sec))
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    base = f"{h:02d}:{m:02d}:{s:02d}"
    if ms:
        base += f",{int((sec - int(sec)) * 1000):03d}"
    return base


def read_jsonl(path: Path) -> list[dict]:
    out = []
    if path.exists():
        with open(path, encoding="utf-8", errors="replace") as f:      # chỗ cắt có thể rơi vào giữa một chữ Nga (2 byte)
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue  # dòng bị cắt dở khi ngắt đột ngột: bỏ đúng dòng đó, không bỏ các dòng sau
    return out


# --------------------------------------------------------------------------- #
# 1. Phiên âm
# --------------------------------------------------------------------------- #

DEFAULT_PROMPT = (
    "Лекция по строительной механике и расчёту строительных конструкций. "
    "Сопротивление материалов, метод конечных элементов, железобетон, балка, рама, "
    "арка, жёсткость, изгибающий момент, поперечная сила, продольная сила, "
    "статически определимая система, степень свободы, собственная частота, ЛИРА, SCAD."
)

HALLUCINATION_RE = re.compile(
    r"(субтитры\s+(сделал|подогнал|создавал|делал)|dimatorzok|редактор субтитров|"
    r"корректор\s+[а-я]\.|продолжение следует\.{0,3}$)",
    re.IGNORECASE,
)

_MODEL_CACHE: dict = {}
_MODEL_LOCK = threading.RLock()
VAD = {"threshold": 0.25, "min_silence_duration_ms": 1500, "speech_pad_ms": 600}      # mặc định của phiên âm


def setup_cuda_dlls() -> None:
    """Windows: faster-whisper cần cuBLAS + cuDNN. Nếu đã `pip install nvidia-cublas-cu12
    nvidia-cudnn-cu12` thì thêm thư mục bin của chúng vào PATH để CTranslate2 tìm thấy."""
    if sys.platform != "win32":
        return
    import site
    roots = list(site.getsitepackages()) + [site.getusersitepackages()]
    for r in roots:
        nv = Path(r) / "nvidia"
        if not nv.is_dir():
            continue
        for b in nv.glob("*/bin"):
            if b.is_dir() and str(b) not in os.environ.get("PATH", ""):
                os.add_dll_directory(str(b))
                os.environ["PATH"] = str(b) + os.pathsep + os.environ.get("PATH", "")


def check_gpu(args) -> None:
    """python lecture_tool.py --check-gpu : thử chạy Whisper nhỏ trên GPU để biết môi trường đã ổn chưa."""
    setup_cuda_dlls()
    import ctranslate2
    n = ctranslate2.get_cuda_device_count()
    log(f"Số GPU CUDA mà CTranslate2 thấy: {n}")
    if n == 0:
        log("-> Không dùng được GPU. Cập nhật driver NVIDIA (RTX 50 cần driver dòng 570 trở lên) "
            "và kiểm tra đã cài nvidia-cublas-cu12 / nvidia-cudnn-cu12. Tạm thời có thể chạy --device cpu.")
        return
    log(f"Kiểu tính toán GPU hỗ trợ: {sorted(ctranslate2.get_supported_compute_types('cuda'))}")
    try:
        import numpy as np
        from faster_whisper import WhisperModel
        m = WhisperModel("tiny", device="cuda", compute_type="float16", local_files_only=True, download_root=args.model_dir)
        segs, _ = m.transcribe(np.zeros(16000 * 5, dtype=np.float32), language="ru")
        list(segs)
        log("OK: Whisper chạy được trên GPU (float16).")
    except Exception as e:
        log(f"LỖI: {type(e).__name__}: {e}")
        log("Gợi ý: (1) cập nhật driver NVIDIA; (2) pip install -U \"nvidia-cublas-cu12>=12.8\" "
            "\"nvidia-cudnn-cu12>=9.11\"; (3) giữ compute type = float16 (đừng dùng int8_float16 trên RTX 50); "
            "(4) nếu vẫn lỗi, chạy --device cpu.")


def pick_device(args) -> tuple[str, str]:
    device = args.device
    if device == "auto":
        try:
            import ctranslate2
            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            device = "cpu"
    compute = args.compute_type
    if compute == "auto":
        compute = "float16" if device == "cuda" else "int8"
    return device, compute


def release_model() -> None:
    """Bỏ tham chiếu của cache. CUDA có thể vẫn giữ bộ nhớ của tiến trình."""
    with _MODEL_LOCK:
        if _MODEL_CACHE:
            _MODEL_CACHE.clear()
            gc.collect()


@contextmanager
def model_session():
    """Giữ quyền dùng Whisper cho một lượt xử lý, kể cả khi đổi model."""
    with _MODEL_LOCK:
        try:
            yield
        finally:
            release_model()


def get_model(args):
    with _MODEL_LOCK:
        return _get_model(args)


def _get_model(args):
    device, compute = pick_device(args)
    key = (args.model, device, compute, args.model_dir, args.threads)
    if key not in _MODEL_CACHE:
        setup_cuda_dlls()
        from faster_whisper import WhisperModel
        log(f"[1/4] Nạp model Whisper '{args.model}' ({device}, {compute}) "
            f"— chỉ dùng model có sẵn")
        # Chỉ giữ một model Whisper khi đổi cấu hình trên GPU 8 GB.
        release_model()
        _MODEL_CACHE[key] = WhisperModel(
            args.model, device=device, compute_type=compute,
            cpu_threads=args.threads, local_files_only=True, download_root=args.model_dir,
        )
    return _MODEL_CACHE[key], device


def _leak_re(prompt: str | None):
    """Regex bắt chuỗi >=3 mục liên tiếp chép lại từ câu gợi ý (Whisper hay 'đọc lại' prompt)."""
    if not prompt:
        return None
    items = [x.strip() for x in re.split(r"[.,;]", prompt) if len(x.strip()) >= 3]
    if len(items) < 3:
        return None
    alt = "|".join(re.escape(x) for x in sorted(items, key=len, reverse=True))
    return re.compile(rf"(?:(?:{alt})[\s.,;]*){{3,}}", re.IGNORECASE)


def cut_junk(text: str) -> str:
    """Cắt câu rác quen thuộc, giữ lời thật đứng cạnh. Còn dưới 20 chữ cái thì coi cả đoạn là rác -> ''."""
    if not HALLUCINATION_RE.search(text):
        return text
    kept = []
    for sent in re.split(r"(?<=[.!?…])\s+", text):
        m = HALLUCINATION_RE.search(sent)
        kept.append(sent[:m.start()].strip() if m else sent)
    left = " ".join(x for x in kept if x)
    return left if sum(c.isalpha() for c in left) >= 20 else ""


def clean_segments(segs: list[dict], prompt: str | None = None) -> list[dict]:
    """Bỏ câu ảo giác quen thuộc của Whisper, đoạn lặp liên tiếp và phần chép lại câu gợi ý."""
    leak = _leak_re(prompt)
    out: list[dict] = []
    repeat = 0
    for s in segs:
        text = s["text"].strip()
        if leak is not None:
            text = leak.sub(" ", text).strip()
            text = re.sub(r"\s{2,}", " ", text)
        text = cut_junk(text)
        if not text:
            continue
        if out and text.lower() == out[-1]["text"].lower():
            repeat += 1
            if repeat >= 2:      # cho phép lặp 1 lần, từ lần thứ 3 trở đi coi là vòng lặp ảo giác
                continue
        else:
            repeat = 0
        out.append({"start": float(s["start"]), "end": float(s["end"]), "text": text})
    return out


def normalize_audio(wav):
    """Khuếch đại âm thanh quá nhỏ (ghi âm lớp học xa micro) lên mức hợp lý, không làm méo."""
    import numpy as np
    if wav.size == 0:
        return wav, 1.0
    p99 = float(np.percentile(np.abs(wav[::8]), 99))
    if p99 <= 1e-4 or p99 >= 0.5:
        return wav, 1.0
    gain = min(10.0, 0.5 / p99)
    return np.clip(wav * gain, -1.0, 1.0).astype("float32"), gain


def preemphasis(wav):
    """Nhấn cao tần + chuẩn hoá mức: làm rõ phụ âm khi tiếng bị 'đục' (ghi từ chỗ ngồi, xa bảng)."""
    import numpy as np
    if wav.size < 2:
        return wav
    y = np.empty_like(wav)
    y[0] = wav[0]
    y[1:] = wav[1:] - 0.95 * wav[:-1]
    p99 = float(np.percentile(np.abs(y[::8]), 99)) or 1e-4
    return np.clip(y * min(30.0, 0.3 / p99), -1, 1).astype("float32")


def build_prompt(args) -> str | None:
    """Mặc định KHÔNG dùng câu gợi ý: thử nghiệm cho thấy Whisper hay chép lại nó vào bản phiên âm."""
    prompt = args.prompt if args.prompt else None
    if prompt == "default":
        prompt = DEFAULT_PROMPT
    if prompt and args.terms:
        prompt = (prompt + " " + ", ".join(read_terms(Path(args.terms))[:40])).strip()
    return prompt


def keep_original(seg_path: Path, meta_path: Path) -> list[Path]:
    """--force: đổi tên bản phiên âm cũ thành <bài>.segments.bak-<giờ>.jsonl, KHÔNG xoá. Tên mới không khớp
    '*.segments.jsonl' / '*.meta.json' nên không lọt vào chỉ mục. Khôi phục: đổi tên ngược lại."""
    stamp, n = time.strftime("%Y%m%d-%H%M%S"), 0
    while True:
        tag = stamp + (f"-{n}" if n else "")
        pairs = [(p, p.with_name(p.name[:-len(ext)] + f".bak-{tag}" + ext))
                 for p, ext in ((seg_path, ".jsonl"), (meta_path, ".json"))]
        if not any(new.exists() for _, new in pairs):
            break
        n += 1
    kept = []
    for old, new in reversed(pairs):        # meta trước: đứt giữa chừng thì bài thành "chưa xong", không mất lời giảng
        if old.exists():
            old.rename(new)
            kept.append(new)
    if kept:
        log("      Đã giữ bản phiên âm cũ (.bak-…), không xoá.")
    return kept


def segment_record(s, offset: float = 0.0) -> dict:
    """Một đoạn Whisper -> dòng jsonl. Số đo độ tin cậy là trường thêm: mã cũ chỉ đọc start/end/text nên không ảnh hưởng."""
    rec = {"start": round(s.start + offset, 2), "end": round(s.end + offset, 2), "text": s.text.strip()}
    for k in ("avg_logprob", "no_speech_prob", "compression_ratio"):
        v = getattr(s, k, None)
        if isinstance(v, float) and v == v and abs(v) != float("inf"):
            rec[k] = round(v, 3)
    return rec


def close_last_line(path: Path) -> None:
    """Lần trước tắt máy giữa lúc ghi: thêm dấu xuống dòng để đoạn mới không dính vào dòng dở."""
    if path.exists() and path.stat().st_size:
        with open(path, "rb+") as f:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                f.write(b"\n")


def transcribe(audio: Path, outdir: Path, args) -> tuple[list[dict], dict]:
    stem = audio.stem
    seg_path = outdir / f"{stem}.segments.jsonl"
    meta_path = outdir / f"{stem}.meta.json"

    if meta_path.exists() and not args.force:
        meta = json.loads(meta_path.read_text("utf-8"))
        if not seg_path.is_file():
            raise ValueError("Thiếu bản máy. Phục hồi cặp segments và meta trước khi làm tiếp.")
        if meta.get("audio_sha256") and meta["audio_sha256"] != safe_files.digest(audio):
            raise ValueError("Ghi âm đã đổi. Giữ nguyên bản cũ và dùng tên bài mới.")
        rows = read_jsonl(seg_path)
        if meta.get("segment_count", len(rows)) != len(rows):
            raise ValueError("Số đoạn khác lúc hoàn tất. Hãy đối chiếu bản sao lưu.")
        log("[1/4] Đã có bản phiên âm — bỏ qua (dùng --force để làm lại).")
        return clean_segments(rows, build_prompt(args)), meta

    from faster_whisper import decode_audio

    checkpoint = outdir / f"{stem}.resume.json"
    identity = safe_files.digest(audio) if audio.is_file() else None
    if not args.force and seg_path.exists() and checkpoint.exists():
        if json.loads(checkpoint.read_text("utf-8")).get("audio_sha256") != identity:
            raise ValueError("Ghi âm khác lần trước, không nối vào bản máy đang dở.")
    model, device = get_model(args)
    log("      Đọc audio tại máy")
    wav = decode_audio(str(audio), sampling_rate=16000)
    total = len(wav) / 16000.0
    import numpy as np
    p99 = float(np.percentile(np.abs(wav[::8]), 99)) if len(wav) else 0.0
    log(f"      Mức âm lượng (p99): {p99:.3f}")
    if getattr(args, "normalize", False):
        wav, gain = normalize_audio(wav)
        log(f"      Đã khuếch đại x{gain:.1f} (--normalize).")
    levels = None
    try:                                           # đo trước khi lọc nhấn cao tần, không giữ thêm bản âm thanh trong RAM
        import integrity
        levels = integrity.activity(wav)
    except Exception as e:                         # chỉ là số đo phụ: lỗi ở đây không được làm mất bản phiên âm
        log(f"      (không đo được âm lượng: {type(e).__name__})")
    if not getattr(args, "no_preemph", False):
        wav = preemphasis(wav)
        log("      Đã lọc nhấn cao tần (tắt bằng --no-preemph).")

    if args.force:                      # chỉ cất bản cũ khi model và âm thanh đã đọc được
        keep_original(seg_path, meta_path)
    if identity:
        safe_files.write_json(checkpoint, {"audio_sha256": identity})
    close_last_line(seg_path)
    done = read_jsonl(seg_path)
    offset = done[-1]["end"] if done else 0.0
    if not 0 <= offset <= total + 1:
        raise ValueError("Mốc tiếp tục nằm ngoài bản ghi, cần kiểm tra bản máy.")
    if offset > 0:
        log(f"      Làm tiếp từ {fmt_ts(offset)} (đã có {len(done)} đoạn).")
    sub = wav[int(offset * 16000):]

    beam = args.beam_size or (5 if device == "cuda" else 2)
    prompt = build_prompt(args)

    kw = dict(
        language="ru",
        beam_size=beam,
        condition_on_previous_text=False,   # tránh vòng lặp ảo giác trên bài giảng dài
        initial_prompt=prompt or None,
    )
    if getattr(args, "no_vad", False):
        kw["vad_filter"] = False
    else:
        kw["vad_filter"] = True
        kw["vad_parameters"] = {**VAD, "threshold": getattr(args, "vad_threshold", VAD["threshold"])}
    if not getattr(args, "strict_conf", False):    # giữ cả đoạn "kém tự tin" (hay mất chữ ở lớp học ồn/xa mic)
        kw["no_speech_threshold"] = None
        kw["log_prob_threshold"] = None
    bs = getattr(args, "batch_size", 0)
    if bs and not getattr(args, "no_vad", False):
        # Chạy theo lô: chia audio thành các đoạn lời nói <=30 giây và phiên âm độc lập từng đoạn.
        # Cách này ít bị "nhảy cóc" bỏ qua cả phút lời nói như chế độ tuần tự trên bài giảng dài.
        from faster_whisper import BatchedInferencePipeline
        pipe = BatchedInferencePipeline(model=model)
        kw["batch_size"] = bs
        kw.pop("condition_on_previous_text", None)
        if getattr(args, "fine_timestamps", False):
            kw["without_timestamps"] = False
        log(f"      Chế độ theo lô (batch_size={bs}).")
        iterator, info = pipe.transcribe(sub, **kw)
    else:
        iterator, info = model.transcribe(sub, **kw)

    t0 = time.time()
    with open(seg_path, "a", encoding="utf-8") as f:
        for s in iterator:
            rec = segment_record(s, offset)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            elapsed = max(time.time() - t0, 1e-6)
            speed = (rec["end"] - offset) / elapsed
            progress.report("transcribe", rec["end"], total)
            log(f"\r      {100 * rec['end'] / max(total, 1):5.1f}%  "
                f"{fmt_ts(rec['end'])} / {fmt_ts(total)}   tốc độ x{speed:.2f}   ", end="")
        os.fsync(f.fileno())
    log("")
    all_segs = read_jsonl(seg_path)
    if identity and safe_files.digest(audio) != identity:
        raise ValueError("Ghi âm đã thay đổi khi đang xử lý. Chưa đánh dấu hoàn thành.")
    nchars = sum(len(x["text"]) for x in all_segs)
    per_min = nchars / max(total / 60.0, 1e-6)
    log(f"      Mật độ chữ: {per_min:.0f} ký tự/phút ({nchars} ký tự, {len(all_segs)} đoạn).")
    if per_min < 250:
        log("      ! Bản phiên âm khá THƯA. Nếu nghe lại thấy thầy nói liên tục, kiểm tra cách ghi âm "
            "(điện thoại hướng về bảng, xa laptop) hoặc thử --vad-threshold 0.15.")

    meta = {
        "audio": audio.name, "duration": round(total, 1), "model": args.model,
        "device": device, "language": "ru",
        "transcribed_at": datetime.now().isoformat(timespec="seconds"),
        "settings": {"beam_size": beam, "batch_size": kw.get("batch_size", 0), "vad": kw.get("vad_parameters"),
                     "preemphasis": not getattr(args, "no_preemph", False), "normalize": bool(getattr(args, "normalize", False)),
                     "fine_timestamps": kw.get("without_timestamps") is False},
    }
    if identity:
        meta.update(audio_sha256=identity, segment_count=len(all_segs))
    heard = getattr(info, "duration_after_vad", None)
    if isinstance(heard, (int, float)):            # phần âm thanh thật sự đưa vào Whisper, tính từ chỗ bắt đầu lần chạy này
        meta["heard"] = {"from": round(offset, 1), "seconds": round(float(heard), 1)}
    if levels:
        integrity.save_levels(seg_path, total, levels)
    safe_files.write_json(meta_path, meta, indent=2)
    return clean_segments(read_jsonl(seg_path), prompt), meta


def make_paragraphs(segs: list[dict], gap: float = 1.8, max_chars: int = 700) -> list[dict]:
    paras: list[dict] = []
    cur: dict | None = None
    for s in segs:
        if cur is not None:
            pause = s["start"] - cur["end"]
            ends_sentence = cur["text"].rstrip().endswith((".", "?", "!", "…"))
            if pause > gap or (len(cur["text"]) > max_chars and ends_sentence):
                paras.append(cur)
                cur = None
        if cur is None:
            cur = {"start": s["start"], "end": s["end"], "text": s["text"]}
        else:
            cur["text"] += " " + s["text"]
            cur["end"] = s["end"]
    if cur is not None:
        paras.append(cur)
    return paras


def write_transcripts(segs, paras, outdir: Path, stem: str) -> None:
    lines = [f"[{fmt_ts(p['start'])}] {p['text']}" for p in paras]
    safe_files.write_text(outdir / f"{stem}.transcript.txt", "\n\n".join(lines) + "\n")
    srt = []
    for i, s in enumerate(segs, 1):
        srt.append(f"{i}\n{fmt_ts(s['start'], True)} --> {fmt_ts(s['end'], True)}\n{s['text']}\n")
    safe_files.write_text(outdir / f"{stem}.srt", "\n".join(srt))
    safe_files.write_json(outdir / f"{stem}.transcript.json", segs)


def write_corrections(changes: list[tuple], path: Path) -> None:
    if not changes:
        path.unlink(missing_ok=True)
        return
    lines = ["thời điểm\ttrước\tsau\tcách sửa"]
    lines += [f"{fmt_ts(t)}\t{a}\t{b}\t{how}" for t, a, b, how in changes]
    path.write_text("\n".join(lines) + "\n", "utf-8")


def load_segments(seg_path: Path, data_dir: Path | None = None, subject_folder: str = "",
                  prompt: str | None = None) -> list[dict]:
    """Đọc .segments.jsonl -> lọc ảo giác -> sửa thuật ngữ theo glossary của môn (nếu có) -> bản sửa của người học."""
    raw = read_jsonl(seg_path)
    segs = clean_segments(raw, prompt)
    gl = load_glossary(data_dir, subject_folder)
    return with_review(apply_glossary(segs, gl)[0] if gl else segs, raw, seg_path)


def with_review(segs: list[dict], raw: list[dict], seg_path: Path) -> list[dict]:
    import review
    try:
        items = review.patches(seg_path)
        return review.apply(segs, raw, items) if items else segs
    except (OSError, ValueError, KeyError, TypeError):   # tab Đọc lại bài giảng báo lỗi này; ở đây dùng bản máy
        log("      ! Không đọc được bản sửa của người học, tạm dùng bản máy.")
        return segs


# --------------------------------------------------------------------------- #
# 3. Tóm tắt bằng LLM (map-reduce)
# --------------------------------------------------------------------------- #

class LLM:
    def __init__(self, kind: str, model: str | None):
        if kind != "ollama":
            raise ValueError("OFFLINE: chỉ cho phép Ollama")
        self.kind = kind
        self.model = model or "qwen3.5:9b"
        if self.model not in offline.MODELS:
            raise ValueError("OFFLINE: model chưa duyệt")

    def __call__(self, prompt: str, max_tokens: int = 4096) -> str:
        last = None
        for wait in (0, 5, 20):
            if wait:
                time.sleep(wait)
            try:
                return self._call(prompt, max_tokens)
            except Exception as e:          # mạng / quota / rate limit
                last = e
                log(f"      (lỗi gọi LLM: {type(e).__name__} — thử lại)")
        raise RuntimeError(f"Gọi LLM thất bại: {type(last).__name__}")

    def _call(self, prompt: str, max_tokens: int) -> str:
        if self.kind == "ollama":
            r = offline.request("/api/generate", timeout=1800,
                json={"model": self.model, "prompt": prompt, "stream": False, "format": "json",
                      "think": False,   # tắt "suy nghĩ" của Qwen3.x: nhanh hơn nhiều, JSON gọn hơn
                      "options": {"num_ctx": int(os.environ.get("LECTURE_TOOL_NUM_CTX", "8192")),
                                  "temperature": 0.2}})
            r.raise_for_status()
            return r.json()["response"]
        raise ValueError(self.kind)


# Model hay viết LaTeX trong JSON với MỘT dấu \ . "\beta", "\frac", "\tau" vẫn là JSON hợp lệ (\b \f \t) nên chữ bị
# hỏng âm thầm: <backspace>eta. "\nu" chỉ sửa trong $…$, vì ngoài công thức có thể là xuống dòng rồi tới chữ "u".
_TEX_BFRT = ("beta", "bar", "big", "binom", "boldsymbol", "frac", "forall", "rho", "right", "rightarrow", "rangle",
             "tau", "theta", "text", "times", "tan", "tilde", "to")
_TEX_N = ("nu", "neq", "ne", "nabla")
_ONE = r"(?<!\\)((?:\\\\)*)\\"                                  # dấu \ lẻ
_RAW_BFRT = re.compile(_ONE + "(?=(?:" + "|".join(_TEX_BFRT) + ")(?![a-zA-Z]))")
_RAW_N = re.compile(_ONE + "(?=(?:" + "|".join(_TEX_N) + ")(?![a-zA-Z]))")
_RAW_BAD = re.compile(_ONE + r'(?![\\"/bfnrtu])')              # \omega, \, … không phải JSON hợp lệ
_CTRL = {"b": "\b", "f": "\f", "r": "\r", "t": "\t", "n": "\n"}
_MATH = re.compile(r"\$[^$]{1,400}\$")


def mend_tex(text: str) -> str:
    """Chữ đã lưu bị hỏng: <backspace>eta -> \\beta. Chỉ nhận đúng tên lệnh LaTeX."""
    for cmd in _TEX_BFRT:
        text = re.sub(_CTRL[cmd[0]] + cmd[1:] + "(?![a-zA-Z])", lambda m, c=cmd: "\\" + c, text)

    def inner(m):
        s = m[0]
        for cmd in _TEX_N:
            s = re.sub("\n" + cmd[1:] + "(?![a-zA-Z])", lambda k, c=cmd: "\\" + c, s)
        return s
    return _MATH.sub(inner, text)


def _loads(t: str):
    double = lambda m: m[1] + "\\\\"
    t = _RAW_BAD.sub(double, _RAW_BFRT.sub(double, t))
    return json.loads(_MATH.sub(lambda m: _RAW_N.sub(double, m[0]), t))


def parse_json(text: str):
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return _loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, re.DOTALL)
        if m:
            try:
                return _loads(m.group(0))
            except json.JSONDecodeError:
                return None
    return None


LANG_NAME = {"vi": "Vietnamese", "ru": "Russian"}
LANG_RULE = {
    "vi": ("OUTPUT LANGUAGE: VIETNAMESE. Every title, bullet, overview sentence and explanation MUST be "
           "written in Vietnamese, even though the transcript is Russian. Russian (Cyrillic) is allowed ONLY "
           "for key technical terms, followed by the Vietnamese equivalent in parentheses at first use, "
           "e.g. «жёсткость (độ cứng)». In \"terms\": \"term\" = the Russian term only (no parentheses), "
           "\"explain\" = a Vietnamese explanation."),
    "ru": "Write in clear, simple Russian (B1-B2 level), short sentences.",
}

MAP_PROMPT = Template("""\
You are an assistant for a Vietnamese master's student of civil engineering studying at a Russian university.
Below is an automatic speech-recognition transcript (Whisper) of part $START–$END of a lecture in Russian.
Subject: $SUBJECT.
The transcript may contain recognition errors, especially in technical terms, names and formulas: silently
correct the obvious ones, but never invent content that is not in the text.
$LANG_RULE

Return ONLY valid JSON, no commentary, with exactly these keys:
{
  "title": "short heading for this part",
  "points": ["3-7 concise bullets: definitions, formulas, conditions, numbers, step-by-step logic"],
  "terms": [{"term": "Russian term as used by the lecturer", "explain": "one-sentence explanation"}],
  "admin": "announcements to the WHOLE group about FUTURE tests, deadlines, homework, grading or software, each starting with the [hh:mm:ss] marker where it is said; empty string if none"
}
"admin" must NOT include: a test or task that the students are doing during this very class, hints for
solving it, or private conversations with one student. If unsure, leave "admin" empty.
The transcript lines start with [hh:mm:ss] time markers.
"terms": at most 5 SPECIALISED technical terms of this part (skip everyday words like работа, сила, интеграл).

TRANSCRIPT:
$TEXT

FINAL REMINDER: $LANG_RULE
""")

REDUCE_PROMPT = Template("""\
You are an assistant for a Vietnamese master's student of civil engineering studying at a Russian university.
Below are structured notes of consecutive parts of ONE lecture in Russian. Subject: $SUBJECT.
$LANG_RULE

Return ONLY valid JSON with exactly these keys:
{
  "overview": "one paragraph (5-8 sentences): what the lecture is about and how it develops",
  "takeaways": ["5-10 most important things to remember"],
  "review_questions": ["5-8 self-check questions in Russian, as an examiner would ask"]
}
For Vietnamese output, add a short Vietnamese translation in parentheses after each review question.

NOTES:
$NOTES
""")


def _cyr_ratio(d: dict) -> float:
    """Tỉ lệ chữ Kirin trong tiêu đề + các ý (để phát hiện model 'quên' viết tiếng Việt)."""
    txt = " ".join([str(d.get("title", ""))] + [str(x) for x in d.get("points", [])])
    txt = re.sub(r"«[^»]*»|\([^)]*\)|\*\*[^*]*\*\*", " ", txt)   # bỏ thuật ngữ được trích
    cyr = len(re.findall(r"[А-Яа-яЁё]", txt))
    lat = len(re.findall(r"[A-Za-z\u00C0-\u024F\u1E00-\u1EFF]", txt))
    return cyr / max(cyr + lat, 1)


def _term_key(name: str) -> str:
    name = re.sub(r"\(.*?\)", "", name).strip().lower().replace("ё", "е")
    return re.sub(r"\s+", " ", name)


def make_chunks(paras: list[dict], max_sec: float, max_chars: int) -> list[dict]:
    chunks, cur = [], None
    for p in paras:
        if cur and (p["end"] - cur["start"] > max_sec or len(cur["text"]) + len(p["text"]) > max_chars):
            chunks.append(cur)
            cur = None
        line = f"[{fmt_ts(p['start'])}] {p['text']}"
        if cur is None:
            cur = {"start": p["start"], "end": p["end"], "text": line}
        else:
            cur["text"] += "\n" + line
            cur["end"] = p["end"]
    if cur:
        chunks.append(cur)
    return chunks


def summary_source(seg: Path, gl) -> str:
    import review
    inputs = (safe_files.digest(seg), gl.sig if gl else "", review.signature(seg))
    return hashlib.sha256("|".join(inputs).encode()).hexdigest()


def summary_current(seg: Path, data: Path, subject: str, saved: dict) -> bool:
    """Tệp cũ thiếu chữ ký: chỉ loại khi có dấu hiệu đã thay đổi."""
    import review
    patch = review.patch_path(seg)
    summary = seg.with_name(seg.name.removesuffix(".segments.jsonl") + ".summary.json")
    sources = [seg, patch, summary, *glossary_files(data, subject)]
    if any(not src.resolve().is_relative_to(data.resolve()) for src in sources):
        return False
    if saved.get("source_sha256"):
        return saved["source_sha256"] == summary_source(seg, load_glossary(data, subject))
    stamp = summary.stat().st_mtime_ns
    return not patch.exists() and not any(src.stat().st_mtime_ns > stamp for src in sources if src.is_file())


def summarize(paras: list[dict], llm: LLM, args, cache: Path, *, source: str = "") -> dict:
    subject = args.subject or "a university lecture on civil engineering / structural mechanics"
    chunks = make_chunks(paras, args.chunk_min * 60, args.chunk_chars)
    # So đúng nội dung đã chia đoạn, câu lệnh và cấu hình. Không dùng mốc giờ làm khóa.
    inputs = (chunks, subject, args.lang, LANG_RULE[args.lang], llm.kind, llm.model,
              MAP_PROMPT.template, REDUCE_PROMPT.template, os.getenv("LECTURE_TOOL_NUM_CTX", "8192"))
    signature = hashlib.sha256(json.dumps(inputs, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    partial = cache.with_name(cache.name + ".partial")
    done = []
    if not args.force:
        if cache.exists():
            data = json.loads(cache.read_text("utf-8"))
            if (data.get("input_sha256") == signature and data.get("overview") is not None
                    and (not source or source == data.get("source_sha256"))):
                log("[3/4] Đã có bản tóm tắt khớp nguồn.")
                return data
        if partial.exists():
            saved = json.loads(partial.read_text("utf-8"))
            if saved.get("input_sha256") == signature:
                done = saved["sections"]
    sections = []
    log(f"[3/4] Tóm tắt bằng {llm.kind} ({llm.model}) — {len(chunks)} phần.")
    for i, ch in enumerate(chunks):
        if i < len(done) and abs(done[i]["start"] - ch["start"]) < 1:
            sections.append(done[i])
            continue
        progress.report("summary", i + 1, len(chunks))
        log(f"      phần {i + 1}/{len(chunks)}  [{fmt_ts(ch['start'])}–{fmt_ts(ch['end'])}]")
        t0 = time.time()
        prompt = MAP_PROMPT.safe_substitute(
            START=fmt_ts(ch["start"]), END=fmt_ts(ch["end"]), SUBJECT=subject,
            LANG_RULE=LANG_RULE[args.lang], TEXT=ch["text"])
        raw = llm(prompt)
        d = parse_json(raw)
        if args.lang == "vi" and isinstance(d, dict) and _cyr_ratio(d) > 0.5:
            log("      (bản tóm tắt phần này lại viết bằng tiếng Nga — yêu cầu viết lại bằng tiếng Việt)")
            raw2 = llm(prompt + "\n\nREMINDER: your previous answer was in Russian. Answer again, "
                       "in VIETNAMESE (Russian only for the technical terms).")
            d2 = parse_json(raw2)
            if isinstance(d2, dict) and _cyr_ratio(d2) < _cyr_ratio(d):
                d = d2
        log(f"        ({time.time() - t0:.0f} s)")
        if not isinstance(d, dict):
            d = {"title": f"Phần {i + 1}", "points": [raw.strip()[:1500]], "terms": [], "admin": ""}
        d.update(start=ch["start"], end=ch["end"])
        sections.append(d)
        safe_files.write_json(partial, {"input_sha256": signature, "sections": sections})

    notes = "\n\n".join(
        f"## {s.get('title', '')} [{fmt_ts(s['start'])}–{fmt_ts(s['end'])}]\n" +
        "\n".join(f"- {p}" for p in s.get("points", []))
        for s in sections)
    log("      tổng hợp toàn bài...")
    raw = llm(REDUCE_PROMPT.safe_substitute(
        SUBJECT=subject, LANG_RULE=LANG_RULE[args.lang], NOTES=notes))
    r = parse_json(raw)
    if not isinstance(r, dict):
        r = {"overview": raw.strip(), "takeaways": [], "review_questions": []}
    result = {"lang": args.lang, "sections": sections,
              "overview": r.get("overview", ""), "takeaways": r.get("takeaways", []),
              "review_questions": r.get("review_questions", [])}
    result["input_sha256"] = signature
    if source:
        result["source_sha256"] = source
    if cache.exists():
        safe_files.preserve(cache)
    safe_files.write_json(cache, result)
    # Chỉ dọn checkpoint vừa hoàn tất. Lỗi khóa tệp không làm mất kết quả.
    try:
        partial.unlink(missing_ok=True)
    except OSError:
        pass
    return result


# --------------------------------------------------------------------------- #
# 4. Báo cáo Markdown
# --------------------------------------------------------------------------- #

H = {
    "vi": dict(title="Ghi chú bài giảng", src="Nguồn", dur="Thời lượng", model="Model phiên âm",
               overview="Tóm tắt tổng quan", take="Ý chính cần nhớ", admin="Thông báo của giảng viên",
               outline="Nội dung theo thời gian", kw="Từ khóa tự động (theo nguyên dạng)",
               term="Từ khóa", cnt="Số lần", at="Xuất hiện lần đầu", terms="Thuật ngữ và giải thích",
               q="Câu hỏi ôn tập", gloss="Thuật ngữ trong danh sách của bạn", nollm=
               "_Chưa có tóm tắt (chạy với --llm ollama để tạo)._"),
    "ru": dict(title="Конспект лекции", src="Источник", dur="Длительность", model="Модель распознавания",
               overview="Краткое содержание", take="Главное", admin="Объявления преподавателя",
               outline="Содержание по времени", kw="Ключевые слова (автоматически)",
               term="Термин", cnt="Раз", at="Впервые", terms="Термины и пояснения",
               q="Вопросы для повторения", gloss="Термины из вашего списка", nollm=
               "_Краткое содержание не создано (запустите с --llm ollama)._"),
}


def write_report(outdir: Path, stem: str, meta: dict, kws: list[dict], summ: dict | None,
                 gloss: list[dict] | None, lang: str) -> Path:
    h = H[lang]
    L = [f"# {h['title']}: {stem}", "",
         f"- {h['src']}: `{meta.get('audio', stem)}`",
         f"- {h['dur']}: {fmt_ts(meta.get('duration', 0))}",
         f"- {h['model']}: {meta.get('model', '?')}", ""]

    if summ:
        L += [f"## {h['overview']}", "", summ["overview"], ""]
        if summ["takeaways"]:
            L += [f"## {h['take']}", ""] + [f"- {t}" for t in summ["takeaways"]] + [""]
        admin = [(s, s.get("admin", "").strip()) for s in summ["sections"]]
        admin = [(s, a) for s, a in admin if a]
        if admin:
            L += [f"## {h['admin']}", ""] + [
                f"- {a}" if re.match(r"\[\d\d:\d\d:\d\d\]", a) else f"- [{fmt_ts(s['start'])}] {a}"
                for s, a in admin] + [""]
        L += [f"## {h['outline']}", ""]
        for s in summ["sections"]:
            L += [f"### [{fmt_ts(s['start'])} – {fmt_ts(s['end'])}] {s.get('title', '')}", ""]
            L += [f"- {p}" for p in s.get("points", [])] + [""]
    else:
        L += [h["nollm"], ""]

    L += [f"## {h['kw']}", "", f"| {h['term']} | {h['cnt']} | {h['at']} |", "|---|---|---|"]
    L += [f"| {k['term']} | {k['count']} | {fmt_ts(k['first'])} |" for k in kws] + [""]

    if gloss:
        L += [f"## {h['gloss']}", "", f"| {h['term']} | {h['cnt']} | {h['at']} |", "|---|---|---|"]
        L += [f"| {g['term']} | {g['count']} | {fmt_ts(g['first']) if g['first'] is not None else '—'} |"
              for g in gloss] + [""]

    if summ:
        seen, rows = set(), []
        for s in summ["sections"]:
            for t in s.get("terms", []):
                if not isinstance(t, dict):
                    continue
                name = re.sub(r"\s*\(.*?\)\s*", " ", str(t.get("term", ""))).strip()
                key = _term_key(name)
                if name and key not in seen:
                    seen.add(key)
                    rows.append(f"- **{name}** — {t.get('explain', '')}")
        if rows:
            L += [f"## {h['terms']}", ""] + rows + [""]
        if summ["review_questions"]:
            L += [f"## {h['q']}", ""] + [f"{i}. {q}" for i, q in enumerate(summ["review_questions"], 1)] + [""]

    path = outdir / f"{stem}.report.md"
    safe_files.write_text(path, "\n".join(L))
    return path


# --------------------------------------------------------------------------- #
# Chạy chính
# --------------------------------------------------------------------------- #

def choose_llm(args):
    kind = args.llm
    if kind == "claude":
        from claude_optin import Claude
        return Claude(args.llm_model, getattr(args, "claude_data", None))
    if kind == "auto":
        if not ollama_running():
            log("OFFLINE: Ollama chưa sẵn sàng, bỏ qua tóm tắt.")
            return None
        kind = "ollama"
    if kind == "none":
        return None
    return LLM(kind, args.llm_model)


def audio_recorded_at(audio: Path):
    """Thời điểm bắt đầu ghi âm, đọc từ metadata của file (m4a của app ghi âm điện thoại có 'creation_time').
    Trả về datetime có múi giờ, hoặc None nếu file không ghi."""
    try:
        import av
        with av.open(str(audio)) as c:
            raw = c.metadata.get("creation_time") or next(
                (s.metadata.get("creation_time") for s in c.streams if s.metadata.get("creation_time")), None)
    except Exception:
        return None
    if not raw:
        return None
    try:
        from datetime import timezone
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)      # chuẩn MP4: creation_time tính theo UTC
        if dt.year < 2015:                            # giá trị rác (1904/1970) -> coi như không có
            return None
        return dt
    except ValueError:
        return None


def ollama_running() -> bool:
    try:
        offline.request("/api/version", timeout=3).raise_for_status()
        return True
    except Exception:
        return False


def lectures_root(audio: Path) -> Path | None:
    """Thư mục 'lectures' chứa file (nếu có) — để biết file nằm trong thư mục môn nào."""
    for par in audio.resolve().parents:
        if par.name.lower() == "lectures":
            return par
    return None


def subject_folder(audio: Path) -> str:
    """lectures/<môn>/bai.m4a -> '<môn>'; file nằm thẳng trong lectures -> ''."""
    root = lectures_root(audio)
    if not root:
        return ""
    rel = audio.resolve().relative_to(root)
    return rel.parts[0] if len(rel.parts) > 1 else ""


def subject_name(folder: str, data_dir: Path | None) -> str:
    """Tên môn tiếng Nga cho prompt: tra data/subjects.json, không có thì dùng chính tên thư mục."""
    if not folder:
        return ""
    if data_dir:
        f = data_dir / "subjects.json"
        if f.exists():
            try:
                m = json.loads(f.read_text("utf-8"))
                if folder in m:
                    return str(m[folder])
            except Exception:
                pass
    return folder


def process(audio: Path, args) -> None:
    external = args.llm == "claude"
    if external:
        from claude_optin import source_file
        audio = source_file(audio)
    folder = "" if external else subject_folder(audio)
    outdir = Path(args.out) / folder / audio.stem if folder else Path(args.out) / audio.stem
    if folder:                          # file nằm trong thư mục môn: tên môn lấy từ thư mục (ưu tiên hơn --subject)
        root = lectures_root(audio)
        args = argparse.Namespace(**{**vars(args), "subject": subject_name(folder, root.parent if root else None)})
    outdir.mkdir(parents=True, exist_ok=True)
    stem = audio.stem
    log("\n=== Xử lý một bài giảng")

    segs, meta = transcribe(audio, outdir, args)
    if not segs:
        log("Không nhận được lời nói nào trong file audio.")
        return
    if "recorded_at" not in meta:                  # giờ bắt đầu ghi âm (để ghép ảnh chụp bảng)
        rec = audio_recorded_at(audio)
        meta["recorded_at"] = rec.isoformat() if rec else None
        safe_files.write_json(outdir / f"{stem}.meta.json", meta, indent=2)
    root = None if external else lectures_root(audio)
    gl = None if external else load_glossary(root.parent if root else None, folder)
    if gl:
        segs, changes = apply_glossary(segs, gl)
        write_corrections(changes, outdir / f"{stem}.corrections.tsv")
        log(f"      Sửa thuật ngữ theo glossary: {len(changes)} chỗ (xem tệp .corrections.tsv của bài).")
    source = ""
    if not external:
        seg_path = outdir / f"{stem}.segments.jsonl"
        source = summary_source(seg_path, gl)
        segs = with_review(segs, read_jsonl(seg_path), seg_path)
    paras = make_paragraphs(segs)
    write_transcripts(segs, paras, outdir, stem)
    log(f"[2/4] Từ khóa ({len(segs)} đoạn, {sum(len(s['text']) for s in segs)} ký tự)...")
    kws = extract_keywords(segs, args.keywords)
    gloss = count_glossary(segs, read_terms(Path(args.terms))) if args.terms else None

    summ = None
    llm = choose_llm(args)
    if llm and llm.kind == "ollama":
        release_model()
    summary_failed = False
    if llm:
        try:
            summ = summarize(paras, llm, args, outdir / f"{stem}.summary.json", source=source)
        except Exception as e:
            if external:
                raise SystemExit("Claude đã dừng. Giữ kết quả cục bộ, không tự gửi lại.") from None
            log(f"[!] Bước tóm tắt lỗi: {type(e).__name__}\n    Phiên âm + từ khóa vẫn được lưu; chạy lại để làm tiếp.")
            summary_failed = True
    report_exists = (outdir / f"{stem}.report.md").exists()
    if report_exists and llm is None and args.llm == "auto":
        log("      Giữ báo cáo cũ vì chưa có Ollama để tóm tắt lại.")
        return
    if summary_failed and report_exists:
        raise RuntimeError("Không tạo được tóm tắt. Giữ nguyên báo cáo cũ.")
    log("[4/4] Viết báo cáo...")
    rpt = write_report(outdir, stem, meta, kws, summ, gloss, args.lang)
    if summary_failed:
        raise RuntimeError("Báo cáo mới chỉ có phiên âm và từ khóa, thiếu tóm tắt.")
    log("Xong. Báo cáo nằm trong thư mục kết quả của bài.")
    if folder and root:                 # gợi ý từ Whisper nghe sai -> data\glossary\<môn>.goi_y.txt
        try:
            import terms
            terms.suggest(root.parent, folder)
        except Exception as e:
            log(f"(không lập được gợi ý thuật ngữ: {type(e).__name__})")


def main() -> None:
    ap = argparse.ArgumentParser(description="Audio bài giảng (tiếng Nga) -> phiên âm, tóm tắt, từ khóa")
    ap.add_argument("audio", nargs="*", help="file audio/video (mp3, m4a, wav, mp4, ...)")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "data" / "lecture_out"),
                    help="thư mục kết quả (mặc định: data/lecture_out)")
    ap.add_argument("--subject", default="", help='tên môn, vd "Строительная механика"')
    ap.add_argument("--lang", choices=["vi", "ru"], default="vi", help="ngôn ngữ của bản tóm tắt")
    ap.add_argument("--model", default="large-v3",
                    help="Whisper: large-v3 (mặc định, chính xác nhất) | large-v3-turbo (nhanh hơn ~2x, sai nhiều hơn)")
    ap.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    ap.add_argument("--compute-type", default="auto", help="auto | int8 | float16 | ...")
    ap.add_argument("--beam-size", type=int, default=None, help="mặc định: 5 (GPU) / 2 (CPU)")
    ap.add_argument("--normalize", action="store_true", help="khuếch đại audio quá nhỏ trước khi phiên âm")
    ap.add_argument("--no-vad", action="store_true", help="tắt bộ lọc VAD (không cắt khoảng lặng)")
    ap.add_argument("--vad-threshold", type=float, default=0.25,
                    help="ngưỡng VAD, thấp hơn = giữ nhiều lời hơn. Mặc định 0.25")
    ap.add_argument("--no-preemph", action="store_true", help="tắt lọc nhấn cao tần (mặc định bật)")
    ap.add_argument("--strict-conf", action="store_true",
                    help="bỏ các đoạn Whisper kém tự tin (mặc định: giữ lại để không mất chữ)")
    ap.add_argument("--keep-low-conf", action="store_true", help=argparse.SUPPRESS)  # giữ tương thích, nay là mặc định
    ap.add_argument("--batch-size", type=int, default=8,
                    help="phiên âm theo lô (mặc định 8, ít mất chữ hơn). 0 = chế độ tuần tự cũ")
    ap.add_argument("--fine-timestamps", action="store_true",
                    help="mốc giờ chi tiết hơn trong mỗi đoạn 30 giây (thử nghiệm, chưa đo độ chính xác)")
    ap.add_argument("--threads", type=int, default=0, help="số luồng CPU (0 = tự động)")
    ap.add_argument("--model-dir", default=os.environ.get("LECTURE_TOOL_MODEL_DIR"),
                    help="thư mục lưu model Whisper (mặc định: biến LECTURE_TOOL_MODEL_DIR)")
    ap.add_argument("--prompt", default=None,
                    help="câu gợi ý cho Whisper (mặc định: KHÔNG dùng vì dễ bị chép lại; 'default' = gợi ý ngành xây dựng)")
    ap.add_argument("--terms", default=None,
                    help="file .txt danh sách thuật ngữ của bạn (mỗi dòng 1 thuật ngữ tiếng Nga)")
    ap.add_argument("--keywords", type=int, default=30, help="số từ khóa tự động")
    ap.add_argument("--llm", choices=["auto", "none", "ollama", "claude"], default="auto")
    ap.add_argument("--claude-data", choices=["public", "synthetic", "private"],
                    help="private: một bài trong data/lectures, duyệt từng lần gửi")
    ap.add_argument("--llm-model", default=None, help="tên model LLM (mặc định theo từng nhà cung cấp)")
    ap.add_argument("--chunk-min", type=int, default=10, help="mỗi phần tóm tắt dài ~ bao nhiêu phút")
    ap.add_argument("--chunk-chars", type=int, default=12000, help="giới hạn ký tự mỗi phần")
    ap.add_argument("--force", action="store_true", help="làm lại từ đầu, bỏ qua kết quả đã lưu")
    ap.add_argument("--check-gpu", action="store_true", help="kiểm tra Whisper có chạy được trên GPU không")
    args = ap.parse_args()

    if args.claude_data and args.llm != "claude":
        ap.error("--claude-data chỉ dùng cùng --llm claude")
    if args.check_gpu:
        check_gpu(args)
        return
    if not args.audio:
        ap.error("cần ít nhất một file audio (hoặc dùng --check-gpu)")

    exts = {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac", ".wma", ".mp4", ".mkv", ".webm", ".mov"}
    if args.llm == "claude":
        from claude_optin import source_file
        if len(args.audio) != 1 or not args.claude_data or args.terms or args.prompt:
            ap.error("Claude cần đúng một tệp, loại dữ liệu rõ ràng, không dùng prompt hoặc bảng thuật ngữ riêng")
        if args.claude_data == "private":
            from claude_optin import private_summary
            if args.subject or args.force or args.chunk_min <= 0 or not 1 <= args.chunk_chars <= 24000:
                ap.error("Không dùng --subject, --force hoặc kích thước đoạn không hợp lệ với private")
            try:
                source = source_file(args.audio[0], private=True)
                if source.suffix.lower() not in exts:
                    ap.error("Cần đúng một tệp audio hoặc video bài giảng")
                private_summary(source, args, sys.modules[__name__])
            except (KeyboardInterrupt, EOFError, PermissionError):
                raise SystemExit("Đã dừng lượt duyệt. Không gửi thêm. OFFLINE.") from None
            except Exception:
                raise SystemExit("Không hoàn tất. Kiểm tra tệp trong data/lectures, model, khóa và terminal. Không tự gửi lại.") from None
            return
        try:
            source = source_file(args.audio[0])
            if source.suffix.lower() not in exts:
                raise ValueError()
            choose_llm(args)
        except (OSError, ValueError):
            ap.error("Kiểm tra tệp ngoài dự án, terminal tương tác, --llm-model và ANTHROPIC_API_KEY")
        import secrets
        args.out = str(Path(__file__).resolve().parents[1] / "index" / "claude-public" / secrets.token_hex(12))
        process(source, args)
        return
    files: list[Path] = []
    failed = False
    for a in args.audio:
        before = len(files)
        p = Path(a)
        if p.is_dir():                       # cả thư mục (kể cả thư mục con theo môn)
            files += sorted(x for x in p.rglob("*") if x.is_file() and x.suffix.lower() in exts)
        elif any(ch in a for ch in "*?["):   # PowerShell không tự mở rộng ký tự đại diện
            files += sorted(x for x in Path(p.parent).glob(p.name) if x.suffix.lower() in exts)
        elif p.exists():
            files.append(p)
        if len(files) == before:
            failed = True
            log("Không tìm thấy tệp đầu vào.")
    if len(files) > 1:
        log(f"Tìm thấy {len(files)} file — bài nào đã xong sẽ được bỏ qua.")
    with model_session():
        for i, p in enumerate(files, 1):
            if len(files) > 1:
                log(f"\n##### Bài {i}/{len(files)}")
            try:
                process(p, args)
            except KeyboardInterrupt:
                raise
            except Exception as e:               # một bài lỗi không làm dừng cả loạt
                failed = True
                log(f"[!] Lỗi khi xử lý bài {i}/{len(files)}: {type(e).__name__}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
