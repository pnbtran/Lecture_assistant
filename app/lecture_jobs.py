"""Quy trình xử lý bài giảng dùng chung cho web và watcher độc lập."""
from __future__ import annotations

import argparse
import json
import os
from collections.abc import Callable
from pathlib import Path

EXTS = {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac", ".wma", ".mp4", ".mkv", ".webm", ".mov"}


def read_settings(path: Path) -> dict:
    try:
        return {"auto_process": True, **json.loads(path.read_text("utf-8"))}
    except Exception:
        return {"auto_process": True}


def build_index(data: Path, index: Path) -> None:
    import boards
    import rag

    boards.run(data)
    rag.cmd_index(argparse.Namespace(data=str(data), index=str(index), rebuild=False))


def run(data: Path, subject: str, lang: str, pending: list[Path] | None = None, *,
        settings: Callable[[], dict] | None = None,
        reindex: Callable[[], None] | None = None,
        on_transcribed: Callable[[], None] | None = None) -> None:
    """pending=None quét toàn bộ. Bên gọi giữ khóa trong suốt quá trình."""
    import assignments
    import lecture_tool as lt
    import progress
    import rag

    lec = data / "lectures"
    # Watcher đã lọc tệp chưa chép xong. Không quét lại cả kho khi có một bài mới.
    candidates = lec.rglob("*") if pending is None else pending
    files = sorted(p for p in candidates if p.is_relative_to(lec) and p.is_file() and p.suffix.lower() in EXTS)
    a = argparse.Namespace(
        out=str(data / "lecture_out"), subject=subject, lang=lang, model="large-v3", device="auto",
        compute_type="auto", beam_size=None, threads=0, model_dir=os.environ.get("LECTURE_TOOL_MODEL_DIR"),
        prompt=None, terms=None, keywords=30, llm="ollama", llm_model=None, chunk_min=10, chunk_chars=12000,
        force=False, batch_size=8, normalize=False, no_vad=False, vad_threshold=0.25, no_preemph=False,
        strict_conf=False)
    failed = False
    for i, p in enumerate(files, 1):
        progress.report("lesson", i, len(files))
        try:
            rag.checked_source(data, p.relative_to(data))
            lt.process(p, a)
        except Exception as e:
            failed = True
            print(f"[!] Lỗi với bài {i}: {type(e).__name__}")
    lt._MODEL_CACHE.clear()          # trả VRAM cho Ollama
    if on_transcribed is not None:
        on_transcribed()
    config = settings() if settings is not None else read_settings(data / "settings.json")
    if config.get("assignments_auto", True):         # v2.15: quét yêu cầu của giảng viên (luật, vài giây)
        try:
            assignments.scan(data)
        except Exception as e:
            failed = True
            print(f"[!] Quét nhiệm vụ lỗi: {type(e).__name__}")
    if reindex is None:
        build_index(data, rag.default_index_dir(data))
    else:
        reindex()
    if failed:
        raise RuntimeError("Một phần công việc chưa hoàn tất. Các bài đã xong vẫn được giữ.")
