"""Ghi tệp dẫn xuất bằng tệp tạm cùng thư mục, không chạm bản đang dùng nếu ghi lỗi."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def write_text(path: Path, text: str) -> None:
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp",
                            delete=True, delete_on_close=False) as stream:
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
        stream.close()  # Windows cần đóng handle trước khi thay tệp
        os.replace(stream.name, path)


def write_json(path: Path, obj, *, indent=1) -> None:
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=indent))


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def preserve(path: Path) -> None:
    """Giữ nguyên từng byte của bản tóm tắt cũ. Không ghi đè bản sao đã có."""
    raw = path.read_bytes()
    backup = path.with_name(path.name + ".bak-" + hashlib.sha256(raw).hexdigest()[:16])
    try:
        with backup.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        if backup.read_bytes() != raw:
            raise ValueError("Bản sao không khớp. Giữ nguyên tóm tắt cũ.") from None
