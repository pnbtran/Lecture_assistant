"""Synthetic-only, offline recovery drill. Never points at project data."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile
from time import perf_counter
import uuid

# Fixed, flat names. Manifest data never determines a path.
FILES = ("sample.wav", "notes.txt", "glossary.txt", "correction.txt")


def digest(path):
    if path.is_symlink() or path.is_junction() or not path.is_file():
        raise ValueError("Missing or linked object")
    return sha256(path.read_bytes()).hexdigest()


class Drill:
    def __init__(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lecture-drill-")
        self.root = Path(self.temp.name)
        self.src = self.root / "lecture"
        self.src.mkdir()
        self.vault = self.root / "vault"
        self.vault.mkdir()
        self.receipts = []  # Independent of backup storage, only valid in this drill.
        (self.src / "sample.wav").write_bytes(b"synthetic-audio-placeholder")
        (self.src / "notes.txt").write_text("lecture v1", encoding="utf8")
        (self.src / "glossary.txt").write_text("beam", encoding="utf8")
        (self.src / "history.jsonl").write_text("excluded", encoding="utf8")
        (self.root / "thesis").mkdir()
        (self.root / "thesis" / "notes.txt").write_text("other-project", encoding="utf8")

    def inventory(self):
        return {n: digest(self.src / n) for n in FILES if (self.src / n).exists()}

    def verify(self, number):
        if not 0 <= number < len(self.receipts):
            raise ValueError("Unknown recovery point")
        objects = {}
        for i in range(number + 1):
            folder = self.vault / str(i)
            if folder.is_symlink() or folder.is_junction():
                raise ValueError("Linked snapshot")
            path = folder / "manifest.json"
            if digest(path) != self.receipts[i]:
                raise ValueError("Invalid receipt")
            meta = json.loads(path.read_bytes())
            if (meta["project"] != "lecture" or meta["schema"] != 1 or meta["id"] != i
                    or meta["parent"] != (self.receipts[i-1] if i else None)
                    or not set(meta["files"]).issubset(FILES)):
                raise ValueError("Invalid chain")
            if set(p.name for p in folder.iterdir()) != set(meta["delta"]) | {"manifest.json"}:
                raise ValueError("Unexpected or missing file")
            for n in meta["delta"]:
                if n not in FILES:
                    raise ValueError("Out of scope")
                objects[n] = folder / n
            objects = {n: objects[n] for n in meta["files"]}
            if {n: digest(p) for n, p in objects.items()} != meta["files"]:
                raise ValueError("Integrity check failed")
        return objects

    def snapshot(self):
        i = len(self.receipts)
        previous = self.verify(i-1) if i else {}
        files = self.inventory()
        if not files:
            raise ValueError("No source")
        delta = [n for n in files if n not in previous or digest(previous[n]) != files[n]]
        folder = self.vault / str(i)
        folder.mkdir()
        for n in delta:
            shutil.copyfile(self.src / n, folder / n)
            if digest(folder / n) != files[n]:
                raise ValueError("Copy mismatch")
        if self.inventory() != files:
            raise ValueError("Source changed")
        meta = dict(id=i, project="lecture", schema=1, files=files, delta=delta,
                    parent=self.receipts[-1] if i else None)
        path = folder / "manifest.json"
        payload = json.dumps(meta, sort_keys=True).encode()
        path.write_bytes(payload)
        self.receipts.append(sha256(payload).hexdigest())
        self.verify(i)
        return len(delta)

    def restore(self, number):
        objects = self.verify(number)
        stage = self.root / ("staging-" + uuid.uuid4().hex)
        stage.mkdir()
        expected = json.loads((self.vault / str(number) / "manifest.json").read_bytes())["files"]
        for name, source in objects.items():
            shutil.copyfile(source, stage / name)
            if digest(stage / name) != expected[name]:
                raise ValueError("Restore mismatch")
        target = self.root / ("restored-" + uuid.uuid4().hex)
        stage.rename(target)
        return target

    def update(self):
        (self.src / "notes.txt").write_text("lecture v2", encoding="utf8")
        (self.src / "correction.txt").write_text("synthetic edit", encoding="utf8")


def run():
    drill = Drill()
    try:
        first = drill.inventory()
        full = drill.snapshot()
        drill.update()
        latest = drill.inventory()
        delta = drill.snapshot()
        started = perf_counter()
        restored = drill.restore(1)
        elapsed = perf_counter() - started
        rollback = drill.restore(0)
        for folder, expected in ((restored, latest), (rollback, first)):
            if {p.name: digest(p) for p in folder.iterdir()} != expected:
                raise ValueError("Wrong point")
        if drill.inventory() != latest:
            raise ValueError("Source mismatch")
        print(json.dumps(dict(full=full, delta=delta, restored=len(latest), rollback=len(first),
                              restore_ms=round(elapsed*1000, 2), source_unchanged=True)))
    finally:
        drill.temp.cleanup()


if __name__ == "__main__":
    run()
