"""
runinfo.py — ảnh chụp cấu hình của một lần chạy (để so sánh được giữa các phiên bản) + đo RAM/VRAM.

Ghi lại: model (chat/verify/embed/second), phiên bản prompt (hash nội dung), cấu hình truy xuất, phiên bản glossary,
phiên bản bộ câu hỏi, phiên bản chỉ mục, git commit (+ có sửa chưa commit hay không), Python/hệ điều hành.
Chỉ đọc; không gửi gì ra ngoài máy (Ollama ở 127.0.0.1).
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _h(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def prompt_versions() -> dict:
    import rag
    out = {}
    for name in ("ANSWER_PROMPT", "VERIFY_PROMPT", "REWRITE_PROMPT", "TASK_PROMPT", "EXTRACT_PROMPT"):
        v = getattr(rag, name, None)
        if isinstance(v, str):
            out[name] = _h(v)
    return out


def glossary_version(data: Path) -> str | None:
    g = data / "glossary"
    if not g.is_dir():
        return None
    parts = []
    for p in sorted(g.glob("*.txt")):
        if p.name.endswith(".goi_y.txt"):
            continue
        try:
            parts.append(p.name + "\n" + p.read_text("utf-8-sig"))
        except OSError:
            continue
    return _h("\n\n".join(parts)) if parts else None


def index_version(idx: Path) -> dict:
    try:
        man = json.loads((idx / "manifest.json").read_text("utf-8"))
    except Exception:
        return {}
    files = man.get("files", {})
    sig = _h(json.dumps({k: v.get("sig") for k, v in sorted(files.items())}, ensure_ascii=False))
    return {"built_at": man.get("built_at"), "embed_model": man.get("embed_model"), "files": len(files), "files_sig": sig}


def git_info(root: Path = ROOT) -> dict:
    git = shutil.which("git")
    if not git:
        return {}
    try:
        head = subprocess.run([git, "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True,
                              timeout=10).stdout.strip()
        branch = subprocess.run([git, "rev-parse", "--abbrev-ref", "HEAD"], cwd=root, capture_output=True, text=True,
                                timeout=10).stdout.strip()
        dirty = subprocess.run([git, "status", "--porcelain", "--untracked-files=no"], cwd=root, capture_output=True,
                               text=True, timeout=20).stdout.strip()
        return {"commit": head or None, "branch": branch or None, "dirty_files": len(dirty.splitlines()) if dirty else 0}
    except Exception:
        return {}


def ollama_info() -> dict:
    """Giữ trường tương thích, không truy vấn model đang nạp."""
    # Không truy vấn dịch vụ phụ khi ghi thông tin lần chạy.
    return {}


def retrieval_config() -> dict:
    try:
        import retrieval
        return retrieval.active_config().to_dict()
    except Exception:
        return {"fusion": "rrf", "rrf_k": 60, "depth": 60, "w_dense": 1.0, "w_bm25": 1.0, "w_phrase": 2.0,
                "summary_weight": 0.6, "max_summary": 2, "append_next_top": 4}


def snapshot(data: Path, idx: Path, dataset_path: Path | None = None, dataset_text: str | None = None,
             extra: dict | None = None) -> dict:
    import rag
    info = {
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "models": {"chat": rag.CHAT_MODEL, "verify": rag.VERIFY_MODEL, "embed": rag.EMBED_MODEL,
                   "second": rag.SECOND_MODEL, "num_ctx": rag.NUM_CTX, "embed_query_on_cpu": rag.EMBED_QUERY_ON_CPU},
        "prompts": prompt_versions(),
        "retrieval": retrieval_config(),
        "glossary_version": glossary_version(data),
        "index": index_version(idx),
        "git": git_info(),
        "ollama": ollama_info(),
        "python": sys.version.split()[0], "platform": platform.platform(),
    }
    if dataset_path is not None:
        info["dataset"] = {"path": str(dataset_path.name),
                           "version": _h(dataset_text) if dataset_text is not None else None}
    if extra:
        info.update(extra)
    return info


# --------------------------------------------------------------------------- #
# Đo tài nguyên (RAM của tiến trình Python này; VRAM toàn GPU qua nvidia-smi nếu có)
# --------------------------------------------------------------------------- #

def process_rss_mb() -> tuple[float | None, float | None]:
    """(RSS hiện tại, đỉnh RSS) của tiến trình này, MB. Không tính RAM của tiến trình Ollama."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
            c = PMC()
            c.cb = ctypes.sizeof(PMC)
            k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
            k32.GetCurrentProcess.restype = wintypes.HANDLE      # không khai báo thì handle 64-bit bị cắt còn 32 bit
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            if psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
                return c.WorkingSetSize / 2**20, c.PeakWorkingSetSize / 2**20
            return None, None
        cur = peak = None
        with open("/proc/self/status", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    cur = int(line.split()[1]) / 1024
                elif line.startswith("VmHWM:"):
                    peak = int(line.split()[1]) / 1024
        return cur, peak
    except Exception:
        return None, None


def gpu_used_mb() -> float | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5).stdout.strip().splitlines()
        return float(out[0]) if out else None
    except Exception:
        return None


class ResourceMonitor:
    """Lấy mẫu RAM (tiến trình này) và VRAM (toàn GPU) trong lúc chạy; `with ResourceMonitor() as m: ...`."""

    def __init__(self, every: float = 1.0, gpu_every: float = 3.0):
        self.every, self.gpu_every = every, gpu_every
        self.peak_ram = None
        self.peak_vram = None
        self.vram_base = None
        self._stop = threading.Event()
        self._t = None

    def _loop(self):
        last_gpu = 0.0
        while not self._stop.is_set():
            cur, peak = process_rss_mb()
            for v in (cur, peak):
                if v is not None:
                    self.peak_ram = max(self.peak_ram or 0, v)
            if time.time() - last_gpu >= self.gpu_every:
                last_gpu = time.time()
                g = gpu_used_mb()
                if g is not None:
                    self.peak_vram = max(self.peak_vram or 0, g)
            self._stop.wait(self.every)

    def __enter__(self):
        self.vram_base = gpu_used_mb()
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        if self._t:
            self._t.join(timeout=5)
        return False

    def result(self) -> dict:
        return {"peak_ram_mb": round(self.peak_ram, 1) if self.peak_ram else None,
                "peak_ram_scope": "tiến trình Python (không gồm Ollama)",
                "peak_vram_mb": round(self.peak_vram, 1) if self.peak_vram else None,
                "vram_before_mb": self.vram_base,
                "peak_vram_scope": "toàn GPU (nvidia-smi), gồm mọi chương trình đang dùng GPU"
                if self.peak_vram is not None else "không đo được (không thấy nvidia-smi)"}
