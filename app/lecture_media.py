"""Ghép tài nguyên theo môn và tên bài. Không chọn tệp đầu tiên trong toàn kho."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

AUDIO_EXT = {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac", ".wma", ".mp4", ".webm"}


def _part(value: str) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= 255
            and not value.endswith((".", " ")) and not Path(value).is_reserved()
            and all(c >= " " and c not in '<>:"/\\|?*' for c in value))


def _local(data: Path, path: Path) -> bool:
    """Không đi qua liên kết giữa thư mục dữ liệu và tệp đích."""
    p = data
    for part in path.relative_to(data).parts:
        if not _part(part):
            return False
        p = p / part
        if p.is_symlink() or p.is_junction():
            return False
    return True


def _audio_files(folder: Path, nested: bool):
    if not folder.is_dir():
        return
    for root, dirs, files in folder.walk(on_error=_raise):
        dirs[:] = [d for d in dirs if nested and _local(folder, root / d)]
        for name in files:
            p = root / name
            if p.suffix.lower() in AUDIO_EXT and _local(root, p) and p.is_file():
                yield p


def _raise(error):
    raise error


def _legacy_subject(data: Path, doc: str) -> str | None:
    """Chỉ suy ra môn cho dữ liệu cũ khi mọi dấu vết cùng trỏ về một môn."""
    subjects = set()
    out = data / "lecture_out"
    if _local(data, out) and out.is_dir():
        # Chỉ so tên với mục có sẵn. Không ghép doc vào đường dẫn để thăm dò.
        target = os.path.normcase(doc)
        meta = os.path.normcase(doc + ".meta.json")
        for entry in out.iterdir():
            name = os.path.normcase(entry.name)
            if not _local(out, entry):
                if name in (target, meta):
                    return None
                continue
            if name == meta and entry.is_file():
                subjects.add("")
            if not entry.is_dir():
                continue
            if name == target:
                subjects.add("")
            for child in entry.iterdir():
                if os.path.normcase(child.name) != target:
                    continue
                if not _local(entry, child):
                    return None
                if child.is_dir():
                    subjects.add(entry.name)
    audio = data / "lectures"
    if _local(data, audio):
        for p in _audio_files(audio, True):
            if os.path.normcase(p.stem) == os.path.normcase(doc):
                subjects.add("" if p.parent == audio else p.relative_to(audio).parts[0])
    return next(iter(subjects)) if len(subjects) == 1 else None


@dataclass(frozen=True)
class Lesson:
    data: Path
    subject: str
    doc: str

    @property
    def output(self) -> Path:
        return self.data / "lecture_out" / self.subject / self.doc

    def sidecar(self, suffix: str) -> Path | None:
        folder = self.output
        if not self.subject and not folder.is_dir():
            folder = self.data / "lecture_out"
        p = folder / (self.doc + suffix)
        return p if _local(self.data, p) and p.is_file() else None

    def audio(self) -> Path | None:
        folder = self.data / "lectures" / self.subject
        try:
            if not _local(self.data, folder):
                return None
            meta = self.sidecar(".meta.json")
            name = None
            if meta:
                row = json.loads(meta.read_text("utf-8"))
                if not isinstance(row, dict):
                    return None
                name = row.get("audio")
                if name is not None and not _part(name):
                    return None
            # Tên đầy đủ trong metadata có ưu tiên. Không đoán đuôi khi tệp đã mất.
            target = os.path.normcase(name or self.doc)
            found = None
            for p in _audio_files(folder, bool(self.subject)):
                if os.path.normcase(p.name if name else p.stem) != target:
                    continue
                if found is not None:
                    return None
                found = p
            return found
        except (OSError, ValueError):
            return None

    def photo(self, rel: str) -> bool:
        if not isinstance(rel, str):
            return False
        parts = rel.replace("\\", "/").split("/")
        prefix = ["boards", self.subject, self.doc] if self.subject else ["boards", self.doc]
        if len(parts) != len(prefix) + 1 or parts[:-1] != prefix or not _part(parts[-1]):
            return False
        p = self.data.joinpath(*parts)
        return (p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
                and _local(self.data, p) and p.is_file())


def scoped(data: Path, subject: str, doc: str) -> Lesson | None:
    """Môn đã biết. Chuỗi rỗng chỉ bài đặt ngay dưới lecture_out."""
    if not _part(doc) or (subject != "" and not _part(subject)):
        return None
    lesson = Lesson(data, subject, doc)
    return lesson if _local(data, lesson.output) else None


def resolve(data: Path, doc: str, subject: str = "", source: str = "") -> Lesson | None:
    """Dùng đường dẫn tương đối trong chỉ mục nếu có. Chuỗi rỗng là môn chưa biết."""
    if not _part(doc) or (subject != "" and not _part(subject)):
        return None
    try:
        if not isinstance(source, str):
            return None
        if source:
            parts = source.replace("\\", "/").split("/")
            if (len(parts) not in (2, 3, 4) or parts[0] != "lecture_out"
                    or (len(parts) >= 3 and parts[-2] != doc)
                    or parts[-1] not in (doc + ".segments.jsonl", doc + ".summary.json", doc + ".boards.json")):
                return None
            indexed = parts[1] if len(parts) == 4 else ""
            if (len(parts) == 4 and not _part(indexed)) or (subject and subject != indexed):
                return None
            subject = indexed
        elif not subject:
            subject = _legacy_subject(data, doc)
            if subject is None:
                return None
        return scoped(data, subject, doc)
    except (OSError, ValueError):
        return None
