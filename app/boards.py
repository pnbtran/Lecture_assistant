"""
boards.py — ghép ẢNH CHỤP BẢNG vào đúng mốc thời gian của bài giảng.

Cách dùng
  1. Chép ảnh chụp bảng của một buổi vào thư mục cùng tên với file ghi âm:
       data\\boards\\<môn>\\<tên bài>\\*.jpg
     vd. data\\boards\\динамика\\27.11 динамика\\20261127_101523.jpg
  2. Chạy (hoặc bấm "Cập nhật chỉ mục" trên web — bước này chạy tự động trước khi làm chỉ mục):
       & $env:RA_PYTHON boards.py               ghép ảnh -> mốc thời gian
       & $env:RA_PYTHON boards.py --ocr         + cho gemma3:4b đọc chữ trên ảnh (thử nghiệm, chậm)
  Kết quả: data\\lecture_out\\<môn>\\<bài>\\<bài>.boards.json. Trên web, ảnh chụp trong khoảng thời gian
  của một đoạn bài giảng sẽ hiện ngay dưới đoạn đó.

Mốc thời gian của ảnh = giờ chụp (EXIF, hoặc tên file kiểu 20261127_101523.jpg của camera Samsung)
trừ giờ bắt đầu ghi âm (đọc trong file m4a). Nếu file ghi âm không có giờ bắt đầu, hoặc đồng hồ lệch,
tạo file  start.txt  trong thư mục ảnh, ghi giờ bắt đầu ghi âm, vd:  10:02  (giờ của điện thoại).
"""
from __future__ import annotations

import offline

import argparse
import base64
import io
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lecture_tool as lt  # noqa: E402

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
OCR_MODEL = os.environ.get("RA_OCR_MODEL", "gemma3:4b")
NAME_TIME_RE = re.compile(r"(20\d\d)(\d\d)(\d\d)[_-]?(\d\d)(\d\d)(\d\d)")


def log(msg: str = "") -> None:
    print(msg, flush=True)


def default_data_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data"


# --------------------------------------------------------------------------- #
# Giờ chụp ảnh
# --------------------------------------------------------------------------- #

def photo_time(p: Path) -> datetime | None:
    """Giờ chụp, có múi giờ. EXIF DateTimeOriginal (+ OffsetTimeOriginal nếu có); không có thì đọc tên file."""
    local_tz = datetime.now().astimezone().tzinfo
    try:
        from PIL import Image
        if p.stat().st_size > 50 * 1024**2:
            raise ValueError("Ảnh vượt giới hạn")
        with Image.open(p) as im:
            if im.width * im.height > 25_000_000 or im.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Ảnh vượt giới hạn hoặc sai định dạng")
            ex = im.getexif()
            sub = ex.get_ifd(0x8769) if ex else {}
            raw = sub.get(36867) or ex.get(306)                  # DateTimeOriginal / DateTime
            off = sub.get(36881)                                 # OffsetTimeOriginal, vd "+03:00"
        if raw:
            dt = datetime.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S")
            if off and re.match(r"[+-]\d\d:\d\d", str(off)):
                return datetime.fromisoformat(dt.isoformat() + str(off))
            return dt.replace(tzinfo=local_tz)
    except Exception:
        pass
    m = NAME_TIME_RE.search(p.stem)
    if m:
        try:
            return datetime(*map(int, m.groups())).replace(tzinfo=local_tz)
        except ValueError:
            return None
    return None


def manual_start(folder: Path, ref: datetime | None) -> datetime | None:
    """start.txt = '10:02' hoặc '10:02:30' (giờ bắt đầu ghi âm, theo đồng hồ điện thoại)."""
    f = folder / "start.txt"
    if not f.is_file():
        return None
    m = re.search(r"(\d{1,2}):(\d\d)(?::(\d\d))?", f.read_text("utf-8-sig"))
    if not m:
        return None
    base = ref or datetime.now().astimezone()
    return base.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=int(m.group(3) or 0), microsecond=0)


# --------------------------------------------------------------------------- #
# Đọc chữ trên ảnh (tuỳ chọn)
# --------------------------------------------------------------------------- #

OCR_PROMPT = (
    "This is a photo of a university blackboard/whiteboard (Russian lecture on structural mechanics / "
    "dynamics of structures). Transcribe what is written: Russian words, formulas, symbols, numbers, "
    "short labels of drawings. Write formulas in plain text (e.g. omega_n = (pi n / L)^2 * sqrt(EI/rho)). "
    "Keep Russian in Russian. If a part is illegible write [неразборчиво]. Do not explain, only transcribe."
)


def _image_b64(p: Path, max_side: int = 1600) -> str:
    try:
        from PIL import Image, ImageOps
        if p.stat().st_size > 50 * 1024**2:
            raise ValueError("Ảnh vượt giới hạn")
        with Image.open(p) as im:
            if im.width * im.height > 25_000_000 or im.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Ảnh vượt giới hạn hoặc sai định dạng")
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((max_side, max_side))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=88)
            return base64.b64encode(buf.getvalue()).decode()
    except Exception:
        raise ValueError("Không thể xử lý ảnh an toàn") from None


def ocr_photo(p: Path) -> str:
    r = offline.request("/api/generate", timeout=600, json={
        "model": OCR_MODEL, "prompt": OCR_PROMPT, "images": [_image_b64(p)], "stream": False,
        "options": {"temperature": 0.0, "num_predict": 900, "num_ctx": 8192}})
    r.raise_for_status()
    return r.json().get("response", "").strip()


# --------------------------------------------------------------------------- #
# Ghép ảnh với bài giảng
# --------------------------------------------------------------------------- #

def find_lecture(data: Path, subject: str, lecture: str) -> tuple[Path | None, Path | None]:
    """-> (thư mục kết quả của bài, file audio gốc)."""
    out = data / "lecture_out" / subject / lecture if subject else data / "lecture_out" / lecture
    if not out.is_dir():
        hits = [p for p in (data / "lecture_out").rglob(lecture) if p.is_dir()]
        out = hits[0] if hits else None
    audio = None
    lec = data / "lectures"
    if lec.is_dir():
        audio = next((p for p in lec.rglob("*") if p.is_file() and p.stem == lecture
                      and p.suffix.lower() in {".m4a", ".mp3", ".wav", ".ogg", ".opus", ".aac", ".flac", ".mp4"}), None)
    return out, audio


def process_folder(data: Path, folder: Path, ocr: bool = False) -> str:
    rel = folder.relative_to(data / "boards").parts
    subject, lecture = (rel[0], rel[1]) if len(rel) >= 2 else ("", rel[0])
    outdir, audio = find_lecture(data, subject, lecture)
    if outdir is None:
        return f"  (!) {folder.name}: chưa có bài giảng tên «{lecture}» trong lecture_out — đặt tên thư mục ảnh giống tên file ghi âm."
    meta_p = outdir / f"{lecture}.meta.json"
    meta = json.loads(meta_p.read_text("utf-8")) if meta_p.exists() else {}
    duration = float(meta.get("duration") or 0)

    photos = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMG_EXT)
    if not photos:
        return f"  {folder.name}: không có ảnh .jpg/.png"
    times = {p: photo_time(p) for p in photos}
    first = next((t for t in times.values() if t), None)

    start = manual_start(folder, first)
    how = "start.txt"
    if start is None:
        rec = meta.get("recorded_at")
        if rec:
            start = datetime.fromisoformat(rec)
        elif audio:
            start = lt.audio_recorded_at(audio)
            if meta_p.exists():
                meta["recorded_at"] = start.isoformat() if start else None
                meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
        how = "giờ ghi trong file âm thanh"

    out_p = outdir / f"{lecture}.boards.json"
    old = {}
    if out_p.exists():
        try:
            old = {x["file"]: x for x in json.loads(out_p.read_text("utf-8")).get("photos", [])}
        except Exception:
            old = {}

    res, outside = [], 0
    for p in photos:
        t = None
        if start and times[p]:
            t = (times[p] - start).total_seconds()
            if t < -60 or (duration and t > duration + 600):
                outside += 1
                t = None
        key = str(p.relative_to(data)).replace("\\", "/")
        item = {"file": key, "t": round(t, 1) if t is not None else None,
                "taken": times[p].isoformat() if times[p] else None}
        prev = old.get(key, {})
        if prev.get("text"):
            item["text"] = prev["text"]
        elif ocr:
            try:
                log(f"      đọc chữ: {p.name}")
                item["text"] = ocr_photo(p)
            except Exception as e:
                log(f"      (!) không đọc được {p.name}: {type(e).__name__}: {e}")
        res.append(item)
    res.sort(key=lambda x: (x["t"] is None, x["t"] or 0, x["file"]))
    out_p.write_text(json.dumps({"lecture": lecture, "start": start.isoformat() if start else None,
                                 "photos": res}, ensure_ascii=False, indent=1), "utf-8")
    placed = sum(1 for x in res if x["t"] is not None)
    msg = f"  {subject + '/' if subject else ''}{lecture}: {placed}/{len(res)} ảnh có mốc thời gian"
    if not start:
        msg += " — KHÔNG biết giờ bắt đầu ghi âm: tạo start.txt (vd 10:02) trong thư mục ảnh"
    else:
        msg += f" (giờ bắt đầu lấy từ {how})"
    if outside:
        msg += f"; {outside} ảnh nằm ngoài thời lượng bài — kiểm tra start.txt / ngày chụp"
    return msg


def run(data: Path, ocr: bool = False) -> None:
    root = data / "boards"
    if not root.is_dir():
        return
    folders = sorted({p.parent for p in root.rglob("*") if p.is_file() and p.suffix.lower() in IMG_EXT})
    if not folders:
        return
    log(f"Ảnh chụp bảng: {len(folders)} buổi")
    for f in folders:
        try:
            log(process_folder(data, f, ocr))
        except Exception as e:
            log(f"  (!) {f.name}: {type(e).__name__}: {e}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Ghép ảnh chụp bảng vào mốc thời gian của bài giảng")
    ap.add_argument("--data", default=str(default_data_dir()))
    ap.add_argument("--ocr", action="store_true", help=f"đọc chữ trên ảnh bằng {OCR_MODEL} (thử nghiệm)")
    args = ap.parse_args()
    data = Path(args.data)
    if not (data / "boards").is_dir():
        (data / "boards").mkdir(parents=True, exist_ok=True)
        log(f"Đã tạo {data / 'boards'}. Chép ảnh vào boards\\<môn>\\<tên bài>\\ rồi chạy lại.")
        return
    run(data, args.ocr)


if __name__ == "__main__":
    main()
