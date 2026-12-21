"""
watch.py — tự phiên âm + tóm tắt ghi âm MỚI thả vào data\\lectures\\<môn>\\ (không cần bấm nút).

  Cách 1 (thường dùng): mở web trợ lý bài giảng — ô "Tự xử lý ghi âm mới" (bật sẵn) lo việc này khi web đang mở.
  Cách 2: bấm đúp tu_dong_phien_am.bat — cửa sổ nhỏ chạy nền, mỗi phút nhìn thư mục một lần (không cần mở web).

Một file được coi là "mới" khi chưa có <bài>.report.md trong data\\lecture_out\\<môn>\\<bài>\\ và đã chép xong
(không đổi kích thước trong ≥ 90 giây — tránh xử lý file đang chép dở từ điện thoại). Hai cách trên dùng chung một
khoá (data\\lecture_out\\.auto.lock) nên không bao giờ chạy chồng nhau.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lecture_tool as lt  # noqa: E402

EXTS = {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac", ".wma", ".mp4", ".mkv", ".webm", ".mov"}
LOCK_MAX_AGE = 4 * 3600


def pending(data: Path, settle: float = 90) -> list[Path]:
    lec, out = data / "lectures", data / "lecture_out"
    if not lec.is_dir():
        return []
    res = []
    now = time.time()
    for p in sorted(lec.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in EXTS or p.name.startswith((".", "~")):
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        if st.st_size < 100_000 or now - st.st_mtime < settle:
            continue
        folder = lt.subject_folder(p)
        rpt = (out / folder / p.stem if folder else out / p.stem) / f"{p.stem}.report.md"
        if not rpt.exists():
            res.append(p)
    return res


def lock_path(data: Path) -> Path:
    return data / "lecture_out" / ".auto.lock"


def take_lock(data: Path) -> bool:
    lp = lock_path(data)
    lp.parent.mkdir(parents=True, exist_ok=True)
    try:
        if lp.exists() and time.time() - lp.stat().st_mtime < LOCK_MAX_AGE:
            return False
        lp.write_text(json.dumps({"pid": os.getpid(), "time": time.strftime("%Y-%m-%d %H:%M:%S")}), "utf-8")
        return True
    except OSError:
        return False


def release_lock(data: Path) -> None:
    try:
        lock_path(data).unlink(missing_ok=True)
    except OSError:
        pass


def main() -> None:
    import argparse
    import app                                    # dùng đúng chuỗi xử lý của web (phiên âm -> tóm tắt -> chỉ mục)
    ap = argparse.ArgumentParser(description="Tự phiên âm ghi âm mới trong data\\lectures")
    ap.add_argument("--once", action="store_true", help="xử lý những gì đang có rồi thoát")
    ap.add_argument("--every", type=int, default=60, help="giây giữa hai lần nhìn thư mục")
    a = ap.parse_args()
    data = app.DATA
    print(f"Theo dõi {data / 'lectures'} — thả file ghi âm vào thư mục môn, chép xong ~2 phút sẽ tự xử lý.")
    print("Đóng cửa sổ này để dừng.\n")
    while True:
        new = pending(data)
        if new and take_lock(data):
            try:
                print(time.strftime("%H:%M ") + f"Có {len(new)} ghi âm mới: " + ", ".join(p.name for p in new))
                app.job_lectures("Строительная механика", "vi")
            except Exception as e:
                print(f"[!] Lỗi: {type(e).__name__}: {e}")
            finally:
                release_lock(data)
        if a.once:
            break
        time.sleep(max(15, a.every))


if __name__ == "__main__":
    main()
