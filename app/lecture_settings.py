"""Đọc cài đặt cho web và watcher. Chỉ web ghi, tuần tự trong một tiến trình."""
import json
import threading
from pathlib import Path

import safe_files

_LOCK = threading.Lock()


def _load(path: Path) -> dict:
    try:
        values = json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        values = {}
    if not isinstance(values, dict):
        raise ValueError("Cài đặt không hợp lệ")
    return {"auto_process": True, **values}


def read_settings(path: Path) -> dict:
    try:
        return _load(path)
    except (OSError, ValueError, RecursionError):
        return {"auto_process": True}


def update(path: Path, **changes) -> None:
    with _LOCK:
        values = _load(path)
        values.update(changes)
        safe_files.write_json(path, values)
