"""Tiện ích cho kiểm thử: đường dẫn tới app/, Ollama GIẢ LẬP (không cần mạng/GPU), dữ liệu bài giảng tổng hợp.

Mọi dữ liệu trong tests/ là câu TỔNG HỢP viết cho kiểm thử, không lấy từ bài giảng thật của bạn.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

import rag  # noqa: E402

DIM = 64
WORD = re.compile(r"[0-9A-Za-zА-Яа-яЁёÀ-ÖØ-öø-ɏḀ-ỿ]+")   # các khối không chồng lấn; chỉ dùng cho vector giả


def fake_vec(text: str) -> list[float]:
    """Vector 'túi từ' băm — câu nhiều từ chung thì gần nhau. Đủ để kiểm luồng, không mô phỏng bge-m3."""
    v = [0.0] * DIM
    for w in WORD.findall(text.lower()):
        h = int(hashlib.md5(w[:6].encode("utf-8")).hexdigest(), 16)
        v[h % DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def fake_embed(texts, model=None, cpu=False):
    return [fake_vec(t) for t in texts]


def fake_generate(prompt: str, model=None, json_mode=False, temperature=0.2, max_tokens=1500) -> str:
    if prompt.startswith(rag.REWRITE_PROMPT[:40]):
        q = prompt[len(rag.REWRITE_PROMPT):]
        return json.dumps({"ru": q, "keywords": []}, ensure_ascii=False)
    if "strict fact-checker" in prompt:
        m = re.search(r"SOURCES:\n\n?\[(\d+)\] \([^)]*\) (.+)", prompt)
        words = (m.group(2).split()[:7] if m else [])
        n_claims = len(re.findall(r"^\d+\. \(cites", prompt, re.M))
        return json.dumps({"results": [{"id": i, "verdict": "supported", "quote": " ".join(words), "note": ""}
                                       for i in range(1, n_claims + 1)]}, ensure_ascii=False)
    if "ANSWER (" in prompt:
        if "вязк" in prompt.split("QUESTION:")[-1]:
            return "Tài liệu không có thông tin về điều này."
        return "Собственная частота балки определяется из условия sin = 0 [1]."
    return "{}"


def install_fakes(cleanup):
    from unittest.mock import patch
    for key in ("ollama_embed","ollama_generate","check_ollama","_INDEX_CACHE","_BM25_CACHE"):
        mock = patch.object(rag, key, {} if key.startswith("_") else getattr(rag, key))
        mock.start()
        cleanup(mock.stop)
    rag.ollama_embed = fake_embed
    rag.ollama_generate = fake_generate
    rag.check_ollama = lambda: None
    rag._INDEX_CACHE.clear()
    rag._BM25_CACHE.clear()


LECTURES = {
    ("динамика", "27.11 динамика"): [
        (0, 40, "Консультация будет пятнадцатого, экзамен шестнадцатого января."),
        (150, 200, "Континуальная расчётная схема имеет бесконечное число степеней свободы."),
        (1900, 1960, "Собственная частота балки определяется из условия синус равен нулю, отсюда пи эн."),
        (2400, 2460, "Первая форма собственных колебаний балки это половина синусоиды."),
    ],
    ("стромех", "механика-пр3"): [
        (2000, 2040, "Продольная сила по эпюре поперечных сил строится по правилу тупого угла."),
        (2800, 2840, "Перед построением эпюр шарнир освобождаем, поперечная сила равна нулю."),
    ],
}


def make_data(tmp: Path) -> tuple[Path, Path]:
    data, idx = tmp / "data", tmp / "index"
    for (subj, doc), segs in LECTURES.items():
        d = data / "lecture_out" / subj / doc
        d.mkdir(parents=True)
        with open(d / f"{doc}.segments.jsonl", "w", encoding="utf-8") as f:
            for st, en, text in segs:
                f.write(json.dumps({"start": st, "end": en, "text": text}, ensure_ascii=False) + "\n")
        (d / f"{doc}.meta.json").write_text(json.dumps({"audio": doc + ".m4a", "duration": 5400}), "utf-8")
    idx.mkdir(parents=True)
    return data, idx


def build_index(data: Path, idx: Path) -> None:
    import argparse
    rag.cmd_index(argparse.Namespace(data=str(data), index=str(idx), rebuild=True))


class TempDir:
    def __enter__(self) -> Path:
        self._t = tempfile.TemporaryDirectory()
        return Path(self._t.name)

    def __exit__(self, *a):
        self._t.cleanup()
