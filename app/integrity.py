"""
integrity.py — kiểm bản phiên âm có đủ không: đoạn bị ẩn, đoạn quá thưa chữ, lặp, khoảng trống còn âm thanh, đầu/cuối tệp.

  python integrity.py            đo âm lượng cho các bài chưa đo (chỉ CPU) và in số đoạn cần kiểm tra

Chỉ ĐỌC .segments.jsonl. Số đo âm lượng ghi vào tệp riêng <bài>.levels.json. Mọi cờ là GỢI Ý nghe lại, không phải
xác suất và không phải kết luận: "có âm thanh" gồm cả tiếng ồn, giấy, sinh viên nói chuyện.
Căn cứ các ngưỡng: docs/TRANSCRIPTION_AUDIT.md, mục Hiệu chỉnh.
"""
from __future__ import annotations

import json
import os
import re
import sys
import zlib
from pathlib import Path

SR = 16000
SPARSE_CPS, SPARSE_MIN = 3.0, 10.0       # ít hơn 3 ký tự/giây trong đoạn dài từ 10 s
WIDE = 60.0                              # Whisper chỉ nghe tối đa 30 s lời mỗi đoạn: dài hơn nghĩa là VAD đã cắt bớt
LOOP, LOGPROB, NO_SPEECH = 2.4, -1.0, 0.6   # ngưỡng mặc định của Whisper; chế độ theo lô không tự áp dụng
GAP, ACTIVE = 10.0, 0.5
ABOVE_DB = 15.0                          # khung "có âm thanh": trên nền ồn (phân vị 10%) của chính bài

LABEL = {
    "hidden": "Máy nhận ra có tiếng nhưng chỉ ra câu rác hoặc câu lặp nên đã ẩn",
    "trimmed": "Máy chèn câu rác vào đoạn này, đã cắt câu đó và giữ phần còn lại",
    "sparse": "Rất ít chữ so với thời lượng, có thể mất lời",
    "wide": "Đoạn trải dài, phần giữa đã bị bộ lọc lời nói cắt bỏ",
    "loop": "Chữ lặp bất thường, có thể là ảo giác",
    "low_conf": "Máy kém tự tin",
    "numbers": "Có số liệu trong đoạn không chắc chắn",
    "gap": "Khoảng trống không có chữ",
    "head": "Đầu bản ghi không có chữ",
    "tail": "Cuối bản ghi không có chữ",
}


def compression(text: str) -> float:
    b = text.encode("utf-8")
    return len(b) / len(zlib.compress(b)) if b else 0.0


def _num(s: dict, key: str) -> float | None:
    v = s.get(key)
    return float(v) if type(v) in (int, float) and v == v else None


def segment_flags(s: dict) -> list[str]:
    """Cờ của một đoạn. Bản phiên âm cũ không có avg_logprob/no_speech_prob: chỉ dùng được các cờ tính từ chữ."""
    dur, text, out = float(s["end"]) - float(s["start"]), s["text"].strip(), []
    if dur >= SPARSE_MIN and len(text) / dur < SPARSE_CPS:
        out.append("sparse")
    if dur > WIDE:
        out.append("wide")
    if max(compression(text), _num(s, "compression_ratio") or 0) > LOOP:
        out.append("loop")
    lp, ns = _num(s, "avg_logprob"), _num(s, "no_speech_prob")
    if (lp is not None and lp < LOGPROB) or (ns is not None and ns > NO_SPEECH):
        out.append("low_conf")
    if re.search(r"\d", text) and ("loop" in out or "low_conf" in out):
        out.append("numbers")
    return out


def activity(wav) -> str:
    """Mỗi giây một chữ số hex 0..a = số khung 0,1 s (trong 10) có âm thanh dải tiếng nói 200–3800 Hz trên nền ồn."""
    import numpy as np
    n = len(wav) // 1600
    if not n:
        return ""
    db = np.empty(n, dtype="float32")
    band = slice(20, 381)                                   # bước tần số 10 Hz
    for i in range(0, n, 6000):                             # từng 10 phút để không tốn RAM
        x = np.asarray(wav[i * 1600:min(n, i + 6000) * 1600], dtype="float32").reshape(-1, 1600)
        p = (np.abs(np.fft.rfft(x, axis=1)[:, band]) ** 2).sum(axis=1) / 1600 ** 2
        db[i:i + len(x)] = 10 * np.log10(p + 1e-12)
    on = db > np.percentile(db, 10) + ABOVE_DB
    on = np.pad(on, (0, -n % 10)).reshape(-1, 10).sum(axis=1)
    return "".join("%x" % v for v in on)


def ratio(act: str, start: float, end: float) -> float | None:
    part = act[int(start):max(int(end), int(start) + 1)]
    return round(sum(int(c, 16) for c in part) / (10 * len(part)), 2) if part else None


def levels_path(seg_path: Path) -> Path:
    return seg_path.with_name(seg_path.name[:-len(".segments.jsonl")] + ".levels.json")


def write_json(path: Path, obj) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, path)


def save_levels(seg_path: Path, duration: float, act: str) -> None:
    write_json(levels_path(seg_path), {"version": 1, "duration": round(duration, 1), "active": act})


def load_levels(seg_path: Path) -> str:
    try:
        act = json.loads(levels_path(seg_path).read_text("utf-8"))["active"]
        return act if isinstance(act, str) and re.fullmatch(r"[0-9a]*", act) else ""
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def key(s: dict) -> tuple[float, float]:
    return round(float(s["start"]), 2), round(float(s["end"]), 2)


def gaps(raw: list[dict], duration: float | None) -> list[dict]:
    """Mọi khoảng từ GAP giây trở lên không thuộc đoạn nào, kể cả đầu và cuối tệp."""
    out, prev = [], 0.0
    for s in sorted(raw, key=key):
        a, b = key(s)
        if a - prev >= GAP:
            out.append({"start": prev, "end": a, "kind": "gap" if prev else "head"})
        prev = max(prev, b)
    if duration and duration - prev >= GAP:
        out.append({"start": prev, "end": round(float(duration), 2), "kind": "tail" if raw else "gap"})
    return out


def holes(raw: list[dict], shown: list[dict], duration: float | None, act: str = "") -> list[dict]:
    """Chỗ người đọc KHÔNG thấy chữ nhưng nên nghe lại. active=None: chưa đo. Khoảng trống đo được là yên thì bỏ qua."""
    seen, out = {key(s) for s in shown}, []
    for s in raw:
        if key(s) not in seen and s["text"].strip():
            a, b = key(s)
            out.append({"start": a, "end": b, "kind": "hidden", "raw": s["text"].strip()[:300]})
    out += gaps(raw, duration)
    for h in out:
        h["active"] = ratio(act, h["start"], h["end"]) if act else None
    def needs_review(h):
        if h["kind"] == "hidden" or h["active"] is None or h["active"] >= ACTIVE:
            return True
        # Một đoạn nói ngắn ở đầu/cuối dễ bị che bởi nhiều giây yên lặng.
        if h["kind"] in ("head", "tail"):
            step = int(GAP)
            start, end = int(h["start"]), int(h["end"])
            end = min(end, len(act))
            if end - start >= step:
                if (ratio(act, end - step, end) or 0) >= ACTIVE:
                    return True
                return any((ratio(act, t, t + step) or 0) >= ACTIVE for t in range(start, end - step, step))
        return False

    return sorted(filter(needs_review, out), key=lambda h: h["start"])


def report(raw: list[dict], shown: list[dict], duration: float | None, act: str = "") -> dict:
    """Số liệu tổng, không có nội dung lời giảng."""
    flags: dict[str, list[float]] = {}
    for s in shown:
        for f in segment_flags(s):
            flags.setdefault(f, []).append(s["end"] - s["start"])
    for h in holes(raw, shown, duration, act):
        flags.setdefault(h["kind"], []).append(h["end"] - h["start"])
    return {"duration": duration, "segments": len(raw), "measured": bool(act),
            "flags": {f: {"count": len(v), "seconds": round(sum(v))} for f, v in sorted(flags.items())}}


def main() -> None:
    import argparse
    import offline  # noqa: F401
    import lecture_tool as lt
    import rag
    import transcript
    import lecture_media
    argparse.ArgumentParser(description="Đo âm lượng và đếm đoạn cần kiểm tra. Không gọi model, không sửa bản gốc.").parse_args()
    data = rag.default_data_dir()
    for i, (k, p) in enumerate(transcript._files(data).items(), 1):
        act = load_levels(p)
        audio = None
        if not act:
            lesson = lecture_media.resolve(data, transcript._stem(p), transcript._subject(k),
                                           p.relative_to(data).as_posix())
            audio = lesson.audio() if lesson else None
        if audio:
            from faster_whisper import decode_audio
            wav = decode_audio(str(audio), sampling_rate=SR)
            act = activity(wav)
            save_levels(p, len(wav) / SR, act)
        raw = lt.read_jsonl(p)
        r = report(raw, lt.clean_segments(raw), transcript._meta(p).get("duration"), act)
        print(f"Bài {i}: {round((r['duration'] or 0) / 60)} phút, {r['segments']} đoạn" + ("" if act else ", chưa đo âm lượng"))
        for f, v in r["flags"].items():
            print(f"   {LABEL[f]}: {v['count']} chỗ, {v['seconds']} s")


if __name__ == "__main__":
    for _st in (sys.stdout, sys.stderr):
        _st.reconfigure(encoding="utf-8", errors="replace")
    main()
