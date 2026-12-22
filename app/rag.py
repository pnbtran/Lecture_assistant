"""
rag.py — trợ lý hỏi đáp trên tài liệu của bạn, trả lời KÈM NGUỒN, chạy hoàn toàn trên máy (Ollama).

  index   : đọc bài giảng đã phiên âm (lecture_out), PDF (papers), bảng/ghi chú (notes) -> chỉ mục
  ask     : hỏi một câu, nhận câu trả lời có trích dẫn [1], [2]... và danh sách nguồn
  chat    : hỏi liên tục nhiều câu
  sources : xem chỉ mục đang có những tài liệu nào

Ví dụ (PowerShell, trong D:\\research_assistant\\lecture_assistant\\app):
  & $env:RA_PYTHON rag.py index
  & $env:RA_PYTHON rag.py ask "Điều kiện biên tự nhiên là gì?"
  & $env:RA_PYTHON rag.py chat

Cách hoạt động: tài liệu được cắt thành đoạn nhỏ có địa chỉ (bài + mốc thời gian, PDF + trang,
bảng + dòng). Câu hỏi được tìm theo 2 cách (nghĩa — model bge-m3 hiểu cả tiếng Việt lẫn tiếng Nga;
và từ khoá — BM25), ghép kết quả, rồi Qwen trả lời CHỈ dựa trên các đoạn tìm được. Mọi trích dẫn
được kiểm tra lại bằng code: số [n] không tồn tại sẽ bị gỡ và cảnh báo.
"""
from __future__ import annotations

import offline

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lecture_tool as lt  # noqa: E402

INDEX_VERSION = 1
EMBED_QUERY_ON_CPU = os.environ.get("RAG_EMBED_CPU", "1") != "0"   # nhúng câu hỏi bằng CPU: không đẩy Qwen khỏi GPU
EMBED_MODEL = os.environ.get("RAG_EMBED_MODEL", "bge-m3")
CHAT_MODEL = os.environ.get("RAG_CHAT_MODEL", "qwen3.5:9b")
# Kiểm tra chéo bằng chính Qwen: không phải đổi model trên GPU 8 GB (nhanh hơn ~30%), và eval 01/12 cho thấy
# Qwen dẫn được câu gốc cho ~70% số câu, Gemma 4B chỉ ~12%. Mọi xác nhận vẫn phải kèm câu gốc có thật trong nguồn.
VERIFY_MODEL = os.environ.get("RAG_VERIFY_MODEL", "qwen3.5:9b")
SECOND_MODEL = os.environ.get("RAG_SECOND_MODEL", "gemma3:4b")      # "ý kiến thứ hai": model khác họ
NUM_CTX = int(os.environ.get("LECTURE_TOOL_NUM_CTX", "8192"))


def log(msg: str = "", end: str = "\n") -> None:
    print(msg, end=end, flush=True)


# --------------------------------------------------------------------------- #
# Đường dẫn
# --------------------------------------------------------------------------- #

def default_data_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data"


def default_index_dir(data: Path) -> Path:
    return data.parent / "index" / "lecture-v2"


# --------------------------------------------------------------------------- #
# Ollama
# --------------------------------------------------------------------------- #

def ollama_embed(texts: list[str], model: str = EMBED_MODEL, cpu: bool = False) -> list[list[float]]:
    """cpu=True: chạy bge-m3 trên CPU (vài câu hỏi thì nhanh) để Qwen vẫn nằm yên trên GPU giữa các bước."""
    body = {"model": model, "input": texts, "keep_alive": "10m"}
    if cpu:
        body["options"] = {"num_gpu": 0}
    r = offline.request("/api/embed", timeout=600, json=body)
    if r.status_code == 404:
        raise RuntimeError(f"Ollama chưa có model '{model}'. Cần model cục bộ đã xác minh.")
    r.raise_for_status()
    return r.json()["embeddings"]


def ollama_generate(prompt: str, model: str = CHAT_MODEL, json_mode: bool = False,
                    temperature: float = 0.2, max_tokens: int = 1500) -> str:
    body = {"model": model, "prompt": prompt, "stream": False, "think": False,
            "options": {"num_ctx": NUM_CTX, "temperature": temperature, "num_predict": max_tokens}}
    if json_mode:
        body["format"] = "json"
    r = offline.request("/api/generate", timeout=900, json=body)
    if r.status_code == 404:
        raise RuntimeError(f"Ollama chưa có model '{model}'. Cần model cục bộ đã xác minh.")
    r.raise_for_status()
    return r.json()["response"]


def has_loop(text: str) -> bool:
    """Model 'kẹt' lặp một cụm từ mãi (vd 'tích phân tích phân …')."""
    w = text.split()
    for n in (1, 2, 3, 4):
        run = 1
        for i in range(n, len(w) - n + 1, n):
            run = run + 1 if w[i:i + n] == w[i - n:i] else 1
            if run >= 8:
                return True
    return False


NOT_COVERED = "Bài giảng đã xử lý chưa nói rõ về bước này."
_EN_WORDS = [(re.compile(r"\bThe lecturer\b"), "Thầy"), (re.compile(r"\bthe lecturer\b"), "thầy"),
             (re.compile(r"\bLecturer\b"), "Thầy"),
             (re.compile(r"\blecturer\b"), "thầy"), (re.compile(r"\bTeacher\b"), "Thầy"),
             (re.compile(r"\bteacher\b"), "thầy")]


def vi_fixups(text: str) -> str:
    """Sửa chữ tiếng Anh lọt vào câu trả lời tiếng Việt (vd 'Lecturer giải thích' -> 'Thầy giải thích')."""
    for rx, rep_ in _EN_WORDS:
        text = rx.sub(rep_, text)
    return text


def drop_contradiction(text: str) -> str:
    """Bỏ câu 'chưa nói rõ' nếu câu trả lời đã có câu giải thích kèm nguồn [n] (tránh tự mâu thuẫn)."""
    if NOT_COVERED[:-1].lower() in text.lower() and CITE_RE.search(text):
        text = re.sub(r"\s*(?:Do đó,\s*|Vì vậy,\s*)?b" + re.escape(NOT_COVERED[1:-1]) + r"\.?", "", text,
                      flags=re.IGNORECASE)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def generate_guarded(prompt: str, max_tokens: int = 1200, **kw) -> str:
    """Sinh câu trả lời; nếu bị lặp vô tận thì sinh lại một lần với nhiệt độ cao hơn, rồi cắt phần lặp."""
    out = ollama_generate(prompt, max_tokens=max_tokens, **kw).strip()
    if not has_loop(out):
        return out
    log("(model bị lặp từ — sinh lại)")
    out = ollama_generate(prompt, max_tokens=max_tokens, temperature=0.6).strip()
    if has_loop(out):
        sents = SENT_SPLIT.split(out)
        keep = []
        for x in sents:
            if has_loop(x):
                break
            keep.append(x)
        out = " ".join(keep).strip() or "(model bị lặp, không tạo được câu trả lời — hỏi lại hoặc hỏi ngắn hơn)"
    return out


def check_ollama() -> None:
    try:
        offline.request("/api/version", timeout=5).raise_for_status()
    except Exception:
        sys.exit("Không kết nối được Ollama. Mở start_assistant.bat (nó tự bật Ollama) rồi thử lại.")


# --------------------------------------------------------------------------- #
# Ngày của tài liệu (đọc từ tên file: 16-10-..., 16.10-..., 2026-10-16_...)
# --------------------------------------------------------------------------- #

def doc_date(name: str):
    from datetime import date
    today = date.today()
    explicit_year = True
    m = re.search(r"(20\d\d)[-._](\d{1,2})[-._](\d{1,2})", name)
    m6 = None if m else re.match(r"(\d{2})(\d{2})(\d{2})(?=[_\-\s]|$)", name)
    if m6 and 20 <= int(m6.group(1)) <= 39:          # v2.14: '261204_динамика' = YYMMDD (máy ghi âm)
        try:
            dt6 = date(2000 + int(m6.group(1)), int(m6.group(2)), int(m6.group(3)))
            if (dt6 - today).days <= 1:
                return dt6
        except ValueError:
            pass
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.match(r"\D{0,3}(\d{1,2})\s?[-._]\s?(\d{1,2})(?:[-._](20\d\d|\d\d))?(?!\d)", name)
        if not m:                                     # '1610 динамика' = 16.10 (4 chữ số liền, đứng đầu tên)
            m = re.match(r"\D{0,3}(\d{2})(\d{2})(?:\s|$|[-_])()", name)
        if not m:
            return None
        d, mo = int(m.group(1)), int(m.group(2))
        if m.group(3):
            y = int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0)
        else:
            y, explicit_year = today.year, False
    try:
        dt = date(y, mo, d)
    except ValueError:
        return None
    if not explicit_year and dt > today:      # năm không ghi và ngày ở tương lai -> năm ngoái
        dt = date(y - 1, mo, d)
    return dt


def fmt_date(dt) -> str:
    return dt.strftime("%d.%m.%Y") if dt else ""


# --------------------------------------------------------------------------- #
# 1. Cắt tài liệu thành đoạn có địa chỉ
# --------------------------------------------------------------------------- #

def chunks_from_lecture(seg_path: Path, max_chars: int = 900, max_sec: float = 120,
                        data: Path | None = None, subject: str = "") -> list[dict]:
    """Cửa sổ ~1-2 phút lời giảng; đoạn sau gối lên đoạn trước 1 câu để không cắt đứt ý.
    Thuật ngữ được sửa theo data\\glossary\\<môn>.txt trước khi đưa vào chỉ mục."""
    stem = seg_path.name[: -len(".segments.jsonl")]
    segs = lt.load_segments(seg_path, data, subject)
    out, cur = [], []
    for s in segs:
        if cur and (sum(len(x["text"]) for x in cur) + len(s["text"]) > max_chars
                    or s["end"] - cur[0]["start"] > max_sec):
            out.append(cur)
            # gối 1 câu sang đoạn sau (chỉ khi đoạn trước có >1 câu, tránh 2 đoạn trùng mốc thời gian)
            cur = cur[-1:] if len(cur) > 1 and len(cur[-1]["text"]) < max_chars // 3 else []
        cur.append(s)
    if cur:
        out.append(cur)
    res = []
    for g in out:
        res.append({"kind": "lecture", "doc": stem, "start": g[0]["start"], "end": g[-1]["end"],
                    "text": " ".join(x["text"] for x in g)})
    return res


def chunks_from_summary(sum_path: Path) -> list[dict]:
    """Bản tóm tắt (do Qwen viết) — đánh dấu riêng vì có thể sai, chỉ dùng như 'bản đồ'."""
    stem = sum_path.name[: -len(".summary.json")]
    try:
        d = json.loads(sum_path.read_text("utf-8"))
    except Exception:
        return []
    res = []
    for s in d.get("sections", []):
        pts = "\n".join(f"- {p}" for p in s.get("points", []))
        res.append({"kind": "summary", "doc": stem, "start": s.get("start"), "end": s.get("end"),
                    "text": f"{s.get('title', '')}\n{pts}"})
    for s in d.get("sections", []):
        if str(s.get("admin") or "").strip():
            res.append({"kind": "summary", "doc": stem, "start": s.get("start"), "end": s.get("end"),
                        "text": "Thông báo của giảng viên: " + str(s["admin"])})
    return res


def chunks_from_boards(path: Path) -> list[dict]:
    """<bài>.boards.json (do boards.py tạo): ảnh chụp bảng đã gắn mốc thời gian. Chỉ ảnh đã đọc được chữ
    (boards.py --ocr) mới vào chỉ mục; ảnh chưa đọc vẫn hiện cạnh đoạn bài giảng cùng thời điểm trên web."""
    try:
        d = json.loads(path.read_text("utf-8"))
    except Exception:
        return []
    stem = d.get("lecture") or path.name[: -len(".boards.json")]
    res = []
    for ph in d.get("photos", []):
        txt = str(ph.get("text") or "").strip()
        if len(txt) < 15 or ph.get("t") is None:
            continue
        res.append({"kind": "board", "doc": stem, "start": float(ph["t"]), "end": float(ph["t"]),
                    "image": ph.get("file", ""), "text": "Chữ trên bảng (máy đọc từ ảnh, có thể sai): " + txt})
    return res


def _split_text(text: str, max_chars: int = 1200) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    out, cur = [], ""
    for p in paras:
        while len(p) > max_chars:                        # đoạn quá dài: cắt theo câu
            cut = p.rfind(". ", 0, max_chars)
            cut = cut + 1 if cut > max_chars // 2 else max_chars
            if cur:
                out.append(cur)
                cur = ""
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if len(cur) + len(p) + 1 > max_chars and cur:
            out.append(cur)
            cur = p
        else:
            cur = (cur + "\n" + p).strip()
    if cur:
        out.append(cur)
    return out


MAX_BYTES = 50 * 1024**2
MAX_PAGES = 500
MAX_CELLS = 250_000


def checked_source(data, key):
    relative = Path(key)
    if relative.anchor or ".." in relative.parts or ":" in str(key):
        raise ValueError("Đường dẫn ngoài phạm vi")
    path = (data / relative).resolve()
    path.relative_to(data.resolve())
    return path


def validate_document(path):
    ext = path.suffix.lower()
    if ext not in {".txt", ".md", ".csv", ".pdf", ".xlsx"}:
        raise ValueError("Định dạng chưa duyệt")
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("Tài liệu vượt 50 MiB")
    with path.open("rb") as stream:
        prefix = stream.read(1024)
    if ext == ".pdf":
        if not prefix.startswith(b"%PDF-"):
            raise ValueError("Sai định dạng PDF")
    elif ext == ".xlsx":
        import zipfile
        with zipfile.ZipFile(path) as archive:
            files = archive.infolist()
            if (len(files) > 10000 or sum(f.file_size for f in files) > 200 * 1024**2
                    or "xl/workbook.xml" not in archive.namelist()
                    or any(f.filename.lower().endswith(".bin") or "externallinks/" in f.filename.lower()
                           for f in files)):
                raise ValueError("Workbook không an toàn")
    elif b"\x00" in prefix or prefix.startswith((b"PK\x03\x04", b"%PDF-")):
        raise ValueError("Không phải tệp văn bản")


def pdf_pages(path):
    from pypdf import PdfReader
    validate_document(path)
    reader = PdfReader(str(path))
    if reader.is_encrypted or len(reader.pages) > MAX_PAGES:
        raise ValueError("PDF mã hóa hoặc vượt giới hạn")
    return reader.pages


def chunks_from_pdf(path: Path) -> tuple[list[dict], int]:
    pages = pdf_pages(path)
    res, empty = [], 0
    for i, page in enumerate(pages, 1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        text = re.sub(r"-\n(\w)", r"\1", text)           # nối từ bị ngắt dòng bằng gạch nối
        if len(text.strip()) < 40:
            empty += 1
            continue
        for part in _split_text(text):
            res.append({"kind": "pdf", "doc": path.name, "page": i, "text": part})
    return res, empty


def chunks_from_table(path: Path) -> list[dict]:
    """Mỗi dòng của bảng -> 1 đoạn 'Tiêu đề cột: giá trị; ...' kèm tên sheet + số dòng."""
    validate_document(path)
    cells = 0
    rows: list[tuple[str, int, list]] = []
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True, keep_links=False)
        try:
            for ws in wb.worksheets:
                if (ws.max_row or 0) * (ws.max_column or 0) > MAX_CELLS:
                    raise ValueError("Bảng quá lớn")
                for r_i, row in enumerate(ws.iter_rows(values_only=True), 1):
                    cells += max(1, len(row))
                    if cells > MAX_CELLS:
                        raise ValueError("Bảng quá lớn")
                    rows.append((ws.title, r_i, list(row)))
        finally:
            wb.close()
    else:
        import csv
        with open(path, encoding="utf-8-sig", newline="") as f:
            sample = f.read(4096)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except Exception:
                dialect = csv.excel
            for r_i, row in enumerate(csv.reader(f, dialect), 1):
                cells += max(1, len(row))
                if cells > MAX_CELLS:
                    raise ValueError("Bảng quá lớn")
                rows.append(("csv", r_i, row))
    res, header, cur_sheet = [], None, None
    for sheet, r_i, row in rows:
        vals = ["" if v is None else str(v).strip() for v in row]
        if not any(vals):
            continue
        if sheet != cur_sheet:
            cur_sheet, header = sheet, None
        if header is None:                                # dòng không trống đầu tiên = tiêu đề
            header = [v or f"cột {j + 1}" for j, v in enumerate(vals)]
            continue
        parts = [f"{header[j] if j < len(header) else f'cột {j + 1}'}: {v}" for j, v in enumerate(vals) if v]
        text = "; ".join(parts)
        if len(text) > 2500:
            text = text[:2500] + "…"
        res.append({"kind": "table", "doc": path.name, "sheet": sheet, "row": r_i, "text": text})
    return res


def chunks_from_note(path: Path) -> list[dict]:
    validate_document(path)
    text = path.read_text("utf-8", errors="replace")
    return [{"kind": "note", "doc": path.name, "part": i, "text": t}
            for i, t in enumerate(_split_text(text), 1)]


SKIP_DIR = re.compile(r"^(bench|test_.*|_.*|\..*)$", re.IGNORECASE)


def subject_of(file_key: str) -> str:
    """Môn = thư mục con cấp 1: lecture_out/<môn>/<bài>/..., papers/<môn>/x.pdf, notes/<môn>/x.xlsx."""
    parts = Path(file_key.replace("\\", "/")).parts
    if not parts:
        return ""
    if parts[0] == "lecture_out":
        return parts[1] if len(parts) >= 4 else ""
    return parts[1] if len(parts) >= 3 else ""


def discover(data: Path) -> list[tuple[Path, str]]:
    """Liệt kê mọi tài liệu cần đưa vào chỉ mục: (đường dẫn, loại)."""
    found: list[tuple[Path, str]] = []
    lo = data / "lecture_out"
    if lo.is_dir():
        for p in sorted(lo.rglob("*.segments.jsonl")):
            if any(SKIP_DIR.match(x) for x in p.relative_to(lo).parts[:-1]):
                continue                     # bỏ thư mục thử nghiệm: bench, test_A, _cu...
            if p.with_name(p.name.replace(".segments.jsonl", ".meta.json")).exists():
                found.append((p, "lecture"))
                sp = p.with_name(p.name.replace(".segments.jsonl", ".summary.json"))
                if sp.exists():
                    found.append((sp, "summary"))
                bp = p.with_name(p.name.replace(".segments.jsonl", ".boards.json"))
                if bp.exists():
                    found.append((bp, "board"))
    for sub in ("papers", "notes"):
        d = data / sub
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*")):
            ext = p.suffix.lower()
            if not p.is_file() or p.name.startswith(("~$", ".")):
                continue
            if any(SKIP_DIR.match(x) for x in p.relative_to(d).parts[:-1]):
                continue
            if ext == ".pdf":
                found.append((p, "pdf"))
            elif ext in (".xlsx", ".csv"):
                found.append((p, "table"))
            elif ext in (".md", ".txt"):
                found.append((p, "note"))
    return found


def parse_isolated(path: Path, kind: str):
    """Bound parser lifetime. No document content or filename in command-line args."""
    import subprocess
    if kind == "note":
        return chunks_from_note(path)
    worker = Path(__file__).with_name("document_worker.py")
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(worker)],
            input=json.dumps([str(path.absolute()), kind]).encode(),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120, check=True)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Không thể xử lý tài liệu trong giới hạn an toàn") from None
    return json.loads(result.stdout)


def make_chunks_for(path: Path, kind: str, data: Path | None = None, subject: str = "") -> tuple[list[dict], str]:
    if kind == "lecture":
        return chunks_from_lecture(path, data=data, subject=subject), ""
    if kind == "board":
        return chunks_from_boards(path), ""
    if kind == "summary":
        return chunks_from_summary(path), ""
    if kind == "pdf":
        ch, empty = parse_isolated(path, "pdf")
        warn = (f"{empty} trang không có chữ (có thể là bản scan, cần OCR)" if empty else "")
        return ch, warn
    if kind == "table":
        return parse_isolated(path, "table"), ""
    return parse_isolated(path, "note"), ""


# --------------------------------------------------------------------------- #
# 2. Chỉ mục (lưu dạng file thường: chunks.jsonl + emb.npy + manifest.json)
# --------------------------------------------------------------------------- #

def file_sig(p: Path) -> str:
    digest = hashlib.sha256()
    with p.open("rb") as stream:
        for block in iter(lambda: stream.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


INDEX_FILES = ("emb.npy", "chunks.jsonl", "manifest.json")
INDEX_COMMIT = "index.commit"


def _finish_index_commit(idx: Path) -> None:
    """Thay 3 file chỉ mục bằng bản mới. Nếu lần trước bị ngắt (mất điện, máy ngủ) GIỮA lúc thay thì làm nốt;
    nếu bị ngắt khi CHƯA ghi xong file tạm (chưa có index.commit) thì bỏ file tạm, giữ chỉ mục cũ."""
    marker = idx / INDEX_COMMIT
    if marker.exists():
        for name in INDEX_FILES:
            tmp = idx / (name + ".tmp")
            if tmp.exists():
                os.replace(tmp, idx / name)
        marker.unlink(missing_ok=True)
    else:
        for name in INDEX_FILES:
            (idx / (name + ".tmp")).unlink(missing_ok=True)


def load_index(idx: Path):
    import numpy as np
    if (idx / INDEX_COMMIT).exists():
        try:
            _finish_index_commit(idx)
        except OSError:
            pass
    man_p, ch_p, emb_p = idx / "manifest.json", idx / "chunks.jsonl", idx / "emb.npy"
    if not (man_p.exists() and ch_p.exists() and emb_p.exists()):
        return None
    man = json.loads(man_p.read_text("utf-8"))
    if man.get("project") != "lecture" or man.get("version") != INDEX_VERSION:
        return None
    chunks = lt.read_jsonl(ch_p)
    if any(c.get("src") == "thesis" or c.get("thesis_data") for c in chunks):
        raise PermissionError("Chỉ mục khác dự án")
    emb = np.load(emb_p, allow_pickle=False)
    if len(chunks) != len(emb):
        return None
    return man, chunks, emb


def cmd_index(args) -> None:
    import numpy as np
    data, idx = Path(args.data), Path(args.index)
    idx.mkdir(parents=True, exist_ok=True)
    previous = idx / "manifest.json"
    if previous.exists() and json.loads(previous.read_text("utf-8")).get("project") != "lecture":
        raise PermissionError("Không ghi đè chỉ mục cũ hoặc khác dự án")
    check_ollama()
    old = None if args.rebuild else load_index(idx)
    if old and old[0].get("embed_model") not in (None, EMBED_MODEL):
        log(f"Model nhúng đổi ({old[0].get('embed_model')} -> {EMBED_MODEL}): làm lại toàn bộ chỉ mục.")
        old = None
    old_files = old[0]["files"] if old else {}
    old_by_file: dict[str, list[int]] = {}
    if old:
        for i, c in enumerate(old[1]):
            old_by_file.setdefault(c["file"], []).append(i)

    found = discover(data)
    if not found:
        sys.exit(f"Không tìm thấy tài liệu nào trong {data} (lecture_out, papers, notes).")
    chunks, embs, files, todo = [], [], {}, []
    for p, kind in found:
        key = str(p.relative_to(data))
        checked_source(data, key)
        if kind in {"note", "table", "pdf"} and p.stat().st_size > MAX_BYTES:
            raise ValueError("Tài liệu vượt 50 MiB")
        sig = file_sig(p)
        if kind == "lecture":                    # sửa glossary của môn -> bài giảng của môn đó được làm lại
            gl = lt.load_glossary(data, subject_of(key))
            if gl:
                sig += "|g" + hashlib.sha1(gl.sig.encode()).hexdigest()[:8]
        files[key] = {"sig": sig, "kind": kind}
        if old and old_files.get(key, {}).get("sig") == sig:          # không đổi (kể cả file 0 đoạn)
            for i in old_by_file.get(key, []):
                chunks.append(old[1][i])
                embs.append(old[2][i])
        else:
            todo.append((p, kind, key))

    log(f"Tài liệu: {len(found)}  |  giữ nguyên: {len(found) - len(todo)}  |  cần xử lý: {len(todo)}")
    warn_duplicates(data, [p for p, k in found if k == "lecture"])
    for n, (p, kind, key) in enumerate(todo, 1):
        new, warn = make_chunks_for(p, kind, data, subject_of(key))
        log(f"  [{n}/{len(todo)}] {key}  ->  {len(new)} đoạn" + (f"   (!) {warn}" if warn else ""))
        if not new:
            continue
        vecs = []
        for b in range(0, len(new), 16):
            batch = new[b:b + 16]
            vecs += ollama_embed([passage_text(c) for c in batch])
            log(f"\r        embed {min(b + 16, len(new))}/{len(new)}", end="")
        log("")
        if len(new) != len(vecs):
            raise ValueError("Thiếu embedding, giữ nguyên chỉ mục")
        for c, v in zip(new, vecs):
            c["file"] = key
            c["id"] = hashlib.sha1(f"{key}|{c['text'][:200]}|{len(chunks)}".encode()).hexdigest()[:12]
            chunks.append(c)
            embs.append(np.asarray(v, dtype=np.float32))

    if not chunks:
        sys.exit("Không có đoạn văn bản nào để đưa vào chỉ mục.")
    E = np.vstack(embs).astype(np.float32)
    E /= np.linalg.norm(E, axis=1, keepdims=True) + 1e-9
    # Ghi ra file tạm rồi mới thay (os.replace): mất điện / máy ngủ giữa chừng không làm hỏng chỉ mục cũ.
    # manifest.json thay CUỐI CÙNG: web chỉ đọc lại chỉ mục khi manifest đổi, lúc đó 2 file kia đã xong.
    tmp_e, tmp_c, tmp_m = idx / "emb.npy.tmp", idx / "chunks.jsonl.tmp", idx / "manifest.json.tmp"
    with open(tmp_e, "wb") as f:
        np.save(f, E)
    with open(tmp_c, "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    tmp_m.write_text(json.dumps(
        {"project": "lecture", "version": INDEX_VERSION, "embed_model": EMBED_MODEL, "data": str(data), "files": files,
         "built_at": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False, indent=1), "utf-8")
    (idx / INDEX_COMMIT).write_text("1", "utf-8")       # cả 3 file tạm đã ghi xong -> được phép thay
    _finish_index_commit(idx)
    kinds = Counter(c["kind"] for c in chunks)
    log(f"Xong: {len(chunks)} đoạn ({', '.join(f'{k}: {v}' for k, v in kinds.items())}) -> {idx}")


def warn_duplicates(data: Path, seg_files: list[Path]) -> None:
    """Báo các bài trùng nhau (vd. '09.10 лк Динамика' và '09.10 лк Динамика (1)'): cùng nội dung đầu bài."""
    seen: dict[str, Path] = {}
    for p in seg_files:
        try:
            first = " ".join(x["text"] for x in lt.read_jsonl(p)[:6])
        except Exception:
            continue
        if len(first) < 80:
            continue
        key = hashlib.sha1(first.encode("utf-8")).hexdigest()
        if key in seen:
            log(f"  (!) Hai bài có vẻ TRÙNG NHAU: «{seen[key].parent.name}» và «{p.parent.name}». "
                f"Xoá bớt một bản (cả audio lẫn thư mục kết quả) để nguồn không bị lặp.")
        else:
            seen[key] = p


def passage_text(c: dict) -> str:
    """Văn bản đem đi embed: thêm tên tài liệu để câu hỏi kiểu 'bài 7 nói gì' cũng tìm được."""
    return f"{c['doc']}\n{c['text']}"


# --------------------------------------------------------------------------- #
# 3. Tìm kiếm: nghĩa (bge-m3) + từ khoá (BM25), ghép bằng Reciprocal Rank Fusion
# --------------------------------------------------------------------------- #

TOKEN_RE = re.compile(r"\d{1,4}(?:\.\d{1,4}){1,4}(?!\d)|[A-Za-zÀ-ɏḀ-ỿ0-9]+|[А-Яа-яЁё]+")   # giới hạn độ dài số mục (phòng xa theo cảnh báo CodeQL #6)
TOKENIZER_VERSION = 2          # 2: giữ số mục kiểu "3.7" làm một từ khoá


def _norm_tok(w: str) -> str:
    w = w.lower().replace("ё", "е")
    if re.match(r"[а-я]", w):
        try:
            p = lt._morph().parse(w)
            if p:
                return p[0].normal_form.replace("ё", "е")
        except Exception:
            pass
        return w[:6] if len(w) > 6 else w            # dự phòng: cắt gốc thô
    return w


def tokenize(text: str) -> list[str]:
    return [_norm_tok(w) for w in TOKEN_RE.findall(text) if len(w) > 1 or w.isdigit()]


PAIR_STOP = {"для", "как", "что", "это", "при", "или", "его", "так", "все", "весь", "этот", "который", "такой",
             "быть", "мочь", "свой", "она", "они", "оно", "наш", "ваш", "тот", "там", "тут", "где", "когда"}


def query_pairs(queries: list[str]) -> set:
    """Cặp từ liền nhau trong các câu hỏi tiếng Nga (sau khi dịch) — dùng để ưu tiên đoạn khớp đúng cụm."""
    out = set()
    for q in queries:
        toks = [t for t in tokenize(q) if re.match(r"[а-я]", t)]
        for a, b in zip(toks, toks[1:]):
            if len(a) >= 3 and len(b) >= 3 and a not in PAIR_STOP and b not in PAIR_STOP and a != b:
                out.add((a, b))
    return out


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = [len(d) for d in docs]
        self.avg = sum(self.len) / max(len(docs), 1)
        df = Counter()
        for d in self.tf:
            df.update(d.keys())
        n = len(docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
        # cặp từ liền nhau (cho phép xen 1 từ) để khớp CỤM thuật ngữ: «матрица масс» khác «матрица жёсткости»
        self.pairs = [set(zip(d, d[1:])) | set(zip(d, d[2:])) for d in docs]

    def phrase_scores(self, q_pairs: set) -> list[float]:
        """Điểm cho đoạn chứa đúng cụm từ của câu hỏi; cụm càng hiếm trong chỉ mục càng nặng ký."""
        n = len(self.pairs)
        w = {}
        for pr in q_pairs:
            df = sum(1 for ps in self.pairs if pr in ps)
            if df:
                w[pr] = math.log(1 + (n - df + 0.5) / (df + 0.5))
        if not w:
            return [0.0] * n
        return [sum(v for pr, v in w.items() if pr in ps) for ps in self.pairs]

    def scores(self, q: list[str]) -> list[float]:
        out = []
        for tf, ln in zip(self.tf, self.len):
            s = 0.0
            for t in q:
                f = tf.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * ln / self.avg))
            out.append(s)
        return out


_BM25_CACHE: dict[str, BM25] = {}


def get_bm25(idx: Path, chunks: list[dict]) -> BM25:
    # Khoá gồm cả danh sách id đoạn: chỉ mục được làm lại từ nơi khác (vd rag.py index trong PowerShell
    # khi web đang mở) thì BM25 cũ tự bị bỏ, không còn lệch số đoạn -> lỗi "operands could not be broadcast".
    key = str(idx) + "|" + hashlib.sha1("|".join(str(c.get("id")) for c in chunks).encode()).hexdigest()
    if key not in _BM25_CACHE:
        for k in [k for k in _BM25_CACHE if k.startswith(str(idx) + "|")]:
            del _BM25_CACHE[k]
        cache = idx / "bm25_tokens.json"
        toks = None
        if cache.exists():
            try:
                d = json.loads(cache.read_text("utf-8"))
                if d.get("n") == len(chunks) and d.get("v") == TOKENIZER_VERSION \
                        and d.get("ids") == [c.get("id") for c in chunks]:
                    toks = d["toks"]
            except Exception:
                toks = None
        if toks is None:
            toks = [tokenize(passage_text(c)) for c in chunks]
            cache.write_text(json.dumps({"n": len(chunks), "v": TOKENIZER_VERSION, "ids": [c.get("id") for c in chunks],
                                        "toks": toks}, ensure_ascii=False), "utf-8")
        _BM25_CACHE[key] = BM25(toks)
    return _BM25_CACHE[key]


REWRITE_PROMPT = """\
Convert the user's question into search queries for a database of RUSSIAN university lectures on
structural mechanics / civil engineering (transcripts), research papers and notes.
Return ONLY JSON: {"ru": "the question translated into natural Russian, using standard Russian technical terms",
"keywords": ["2-6 Russian terms that are EXPLICITLY in the question or are its direct translation"]}
Do NOT add related topics, theories or terms that the question does not mention.
Question: """


def _mostly_cyrillic(q: str) -> bool:
    cyr = len(re.findall(r"[А-Яа-яЁё]", q))
    lat = len(re.findall(r"[A-Za-zÀ-ɏḀ-ỿ]", q))
    return cyr >= 0.8 * max(cyr + lat, 1)


def expand_query(q: str, use_llm: bool = True) -> list[str]:
    queries = [q]
    if not use_llm or _mostly_cyrillic(q):          # câu hỏi đã bằng tiếng Nga: khỏi gọi Qwen dịch (đỡ ~3-5 s)
        return queries
    try:
        d = lt.parse_json(ollama_generate(REWRITE_PROMPT + q, json_mode=True, max_tokens=300))
        if isinstance(d, dict):
            if d.get("ru"):
                queries.append(str(d["ru"]))
            kws = d.get("keywords") or []
            if kws:
                queries.append(" ".join(str(k) for k in kws))
    except Exception as e:
        log(f"(không dịch được câu hỏi sang tiếng Nga: {e} — tìm bằng câu gốc)")
    return queries


_INDEX_CACHE: dict[str, tuple] = {}


def load_index_cached(idx: Path):
    """Đọc chỉ mục một lần rồi giữ trong bộ nhớ (đọc lại khi manifest.json thay đổi)."""
    man_p = idx / "manifest.json"
    try:
        sig = file_sig(man_p)
    except OSError:
        return None
    hit = _INDEX_CACHE.get(str(idx))
    if hit and hit[0] == sig:
        return hit[1]
    loaded = load_index(idx)
    if loaded:
        _INDEX_CACHE[str(idx)] = (sig, loaded)
    return loaded


def prepare_query(question: str, use_llm_rewrite: bool = True, timings: dict | None = None):
    """Dịch/mở rộng truy vấn + nhúng (gọi Ollama). Tách riêng để `eval.py ablate` so nhiều cấu hình trên CÙNG truy vấn."""
    import numpy as np
    timings = {} if timings is None else timings
    t = time.time()
    queries = expand_query(question, use_llm_rewrite)
    timings["rewrite"] = round(time.time() - t, 1)
    t = time.time()
    qv = np.asarray(ollama_embed(queries, cpu=EMBED_QUERY_ON_CPU), dtype=np.float32)
    timings["embed"] = round(time.time() - t, 1)
    qv /= np.linalg.norm(qv, axis=1, keepdims=True) + 1e-9
    return queries, qv


def search_prepared(idx: Path, loaded, question: str, queries: list[str], qv, k: int = 8, filters=None,
                    cfg=None, understanding: dict | None = None) -> list[dict]:
    """Xếp hạng (thuần, không gọi model trừ reranker cục bộ nếu bật). cfg=None -> cấu hình đang chọn (mặc định baseline)."""
    import numpy as np
    import retrieval
    cfg = cfg or retrieval.active_config()
    filters = filters or retrieval.Filters()
    man, chunks, E = loaded
    if cfg.auto_filter and understanding:
        sf = understanding.get("suggested_filters") or {}
        from datetime import date as _d
        if filters.subject is None and sf.get("subject"):
            filters.subject = sf["subject"]
        if not (filters.date_from or filters.date_to) and sf.get("date_from"):
            filters.date_from, filters.date_to = _d.fromisoformat(sf["date_from"]), _d.fromisoformat(sf["date_to"])
    allowed = retrieval.metadata_mask(chunks, filters, subject_of, doc_date)
    if not allowed.any():
        return []
    dense = E @ qv.T                                         # (n_chunks, n_queries)
    bm = get_bm25(idx, chunks)
    bm_lists = [np.asarray(bm.scores(tokenize(qq))) for qq in queries]
    qp = query_pairs(queries)
    phrase = np.asarray(bm.phrase_scores(qp)) if qp else None   # khớp đúng cụm thuật ngữ
    reranker = None
    if cfg.rerank:
        import rerank
        reranker, why = rerank.load(cfg.rerank)
        if reranker is None:
            log(f"(reranker tắt: {why})")
    return retrieval.rank(chunks, dense, bm_lists, phrase, allowed, k, cfg, subject_of, reranker=reranker,
                          query=queries[1] if len(queries) > 1 else queries[0])


def search(idx: Path, question: str, k: int = 8, kinds: set[str] | None = None,
           doc_filter: str | None = None, use_llm_rewrite: bool = True,
           subject: str | None = None, timings: dict | None = None,
           exclude_files: set[str] | None = None, thesis: bool = False,
           date_from=None, date_to=None, cfg=None, info: dict | None = None) -> tuple[list[dict], list[str]]:
    """Tìm k đoạn. Thuật toán mặc định = v2.12 (xem retrieval.py). date_from/date_to: datetime.date (v2.14).
    info (tuỳ chọn) nhận thêm 'understanding' (ý định, thực thể) và 'retrieval' (tên cấu hình)."""
    import query_understanding as qu
    import retrieval
    if thesis:
        raise PermissionError("Chưa cấp quyền tìm liên dự án")
    timings = {} if timings is None else timings
    loaded = load_index_cached(idx)
    if not loaded:
        sys.exit(f"Chưa có chỉ mục ở {idx}. Chạy trước: rag.py index")
    cfg = cfg or retrieval.active_config()
    filters = retrieval.Filters(subject=subject, kinds=set(kinds) if kinds else None, doc=doc_filter,
                                date_from=date_from, date_to=date_to, exclude_files=set(exclude_files or ()))
    subjects = sorted({subject_of(c.get("file", "")) for c in loaded[1]} - {""})
    understanding = qu.understand(question, subjects)
    if info is not None:
        info["understanding"], info["retrieval"] = understanding, cfg.name
    if not retrieval.metadata_mask(loaded[1], filters, subject_of, doc_date).any():
        return [], [question]
    queries, qv = prepare_query(question, use_llm_rewrite, timings)
    return search_prepared(idx, loaded, question, queries, qv, k, filters, cfg, understanding), queries


# --------------------------------------------------------------------------- #
# 4. Trả lời có trích dẫn + kiểm tra trích dẫn
# --------------------------------------------------------------------------- #

def cite_label(c: dict, with_date: bool = False) -> str:
    if c.get("src") == "thesis":
        return "Tài liệu luận văn: " + cite_label({**c, "src": None})
    k = c["kind"]
    if with_date:
        dt = doc_date(c["doc"]) if k in ("lecture", "summary", "board") else None   # tên PDF '3.7' không phải ngày
        base = cite_label(c)
        return base + (f"; ngày {fmt_date(dt)}" if dt else "")
    if k == "lecture":
        return f"{c['doc']} · {lt.fmt_ts(c['start'])}"
    if k == "summary":
        st = lt.fmt_ts(c["start"]) if c.get("start") is not None else ""
        return f"{c['doc']} · {st} (bản tóm tắt tự động)"
    if k == "board":
        return f"{c['doc']} · ảnh bảng {lt.fmt_ts(c['start'])}"
    if k == "pdf":
        return f"{c['doc']} · tr. {c['page']}"
    if k == "table":
        return f"{c['doc']} · {c['sheet']}, dòng {c['row']}"
    return f"{c['doc']} · phần {c.get('part', 1)}"


ANSWER_PROMPT = """\
You are a research assistant for a Vietnamese master's student of civil engineering at a Russian university.
Today is {today}. Answer the QUESTION using ONLY the numbered SOURCES below. Each source header shows
its document and, if known, the date of the lecture — use dates to interpret words like "next", "last", "recent". Lecture sources are automatic speech-recognition
transcripts in Russian and may contain recognition errors; interpret obvious errors sensibly
(e.g. "функционал огранжа" = "функционал Лагранжа"), but never invent facts that are not supported by the sources.

Rules:
- Answer in {lang}. Keep key Russian technical terms in Russian with a {lang} gloss in parentheses at first use.
- Every sentence that uses a source must contain its number in square brackets BEFORE the final period,
  e.g. "Mô men tại bản lề bằng không [2]." or "... [1][3]."
- Sources may describe DIFFERENT events (e.g. a test written during one class vs. a test announced for the
  next class, or different lectures). Never merge them into one story: say which lecture/date each fact is from,
  and only include what actually answers the question.
- Only use numbers that exist in SOURCES.
- For yes/no or true/false questions, start with the verdict and cite the sources that justify it in that
  same sentence, e.g. "Sai: lực dọc được xác định theo quy tắc góc tù [2][3]."
- Plain text only: no Markdown (**bold**) and no LaTeX ($...$); write symbols directly, e.g. N, Q, M, EA.
- If the sources do not contain the answer, say so clearly in one sentence and do not guess.
- Sources marked "(bản tóm tắt tự động)" are machine summaries: prefer the original lecture/paper sources.
- Do not add facts from a source that is about a different topic than the question.
- Do NOT open with a general definition or background from your own knowledge: every sentence must be
  backed by a cited source, except one short concluding sentence.
- Be concise: 3-10 sentences, or a short list if the question asks for steps/conditions.

SOURCES:
{sources}

QUESTION: {question}

ANSWER ({lang}, with [n] citations):"""


def build_sources(hits: list[dict], max_chars: int = 1900) -> str:
    out = []
    for i, c in enumerate(hits, 1):
        t = c["text"].strip()
        if len(t) > max_chars:
            t = t[:max_chars] + "…"
        out.append(f"[{i}] ({cite_label(c, with_date=True)})\n{t}")
    return "\n\n".join(out)


CITE_RE = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")


def check_citations(answer: str, n: int) -> tuple[str, list[int], list[int]]:
    """Gỡ trích dẫn không tồn tại; trả về (câu trả lời đã sửa, các số hợp lệ đã dùng, các số bị gỡ)."""
    used, bad = [], []

    def fix(m):
        nums = [int(x) for x in re.split(r"\s*[,;]\s*", m.group(1))]
        if 0 in nums:                    # vd khoảng [0, 1] trong công thức — không phải trích dẫn
            return m.group(0)
        ok = [x for x in nums if 1 <= x <= n]
        bad.extend(x for x in nums if not 1 <= x <= n)
        for x in ok:
            if x not in used:
                used.append(x)
        return "".join(f"[{x}]" for x in ok)

    fixed = CITE_RE.sub(fix, answer)
    return fixed, used, bad


# --------------------------------------------------------------------------- #
# 5. Kiểm tra chéo: model thứ hai (khác họ) đối chiếu từng câu với đúng nguồn nó trích
# --------------------------------------------------------------------------- #

VERIFY_PROMPT = """\
You are a strict fact-checker. You get a QUESTION, numbered SOURCES and numbered CLAIMS (an answer split into
sentences, possibly in Vietnamese). For each claim decide whether the sources IT CITES support it.
Sources are Russian lecture transcripts from speech recognition (they contain recognition errors), research
papers, photos of the blackboard read by a machine, or table rows. Your own knowledge does NOT count as support.

Verdicts:
- "supported": the cited sources clearly state or directly imply the claim.
- "partial": part of the claim is supported, but some detail (number, condition, name, direction) is not.
- "unsupported": the cited sources do not say this, say the opposite, or are about another topic.
- "off_topic": the sources support it, but it is about a DIFFERENT event/situation than the QUESTION asks.
Watch for reversed meaning: "obtuse" (тупой, tù) vs "acute" (острый, nhọn), "equals zero" vs "is maximal",
"tension" vs "compression". If the claim reverses the source, the verdict is "unsupported".

For "supported" and "partial" you MUST give "quote": 5-25 consecutive words copied EXACTLY from one cited
source, in its original language, character by character (keep its recognition errors). Never translate or
paraphrase the quote. If you cannot find such words, the verdict is "unsupported" and "quote" is "".

QUESTION the answer was written for: {question}

SOURCES:
{sources}

Return ONLY JSON: {{"results": [{{"id": 1, "verdict": "supported|partial|unsupported|off_topic", "quote": "...", "note": "max 12 words, written in Vietnamese (tiếng Việt)"}}]}}

CLAIMS:
{claims}
"""

SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+|\n+")
CITE_AFTER_PUNCT = re.compile(r"([.!?…])\s*((?:\[\d+(?:\s*[,;]\s*\d+)*\]\s*)+)")


def normalize_citations(ans: str) -> str:
    """'… câu. [1][3] Câu sau' -> '… câu [1][3]. Câu sau' (trích dẫn thuộc về câu đứng TRƯỚC nó)."""
    def mv(m):
        cites = re.sub(r"\s+", "", m.group(2))
        return f" {cites}{m.group(1)} "
    return re.sub(r"[ \t]{2,}", " ", CITE_AFTER_PUNCT.sub(mv, ans)).strip()
NOT_FOUND_RE = re.compile(r"((không|chưa) (tìm thấy|có thông tin|đề cập|nêu|nói|cung cấp)|không chứa|"
                          r"нет (информации|сведений)|не содерж|не найден|не упомина)",
                          re.IGNORECASE)


CONCLUSION_RE = re.compile(r"\s*(do đó|vì vậy|vì thế|tóm lại|như vậy|nói cách khác|kết luận|"
                           r"таким образом|итак|следовательно|в итоге)\b", re.IGNORECASE)


TASKLINE_RE = re.compile(r"\s*(yêu cầu|đề yêu cầu|bước này yêu cầu)\s*:", re.IGNORECASE)


def split_claims(ans: str) -> list[dict]:
    """Tách câu trả lời thành các câu; mỗi câu kèm số nguồn nó trích."""
    out = []
    for part in SENT_SPLIT.split(ans):
        t = part.strip()
        if len(re.sub(CITE_RE, "", t).strip(" -*•.:")) < 8:
            continue
        cites = []
        for m in CITE_RE.finditer(t):
            for x in re.split(r"\s*[,;]\s*", m.group(1)):
                if x.isdigit() and int(x) not in cites:
                    cites.append(int(x))
        out.append({"text": t, "cites": cites})
    return out


_VI_ONLY = re.compile(r"[ăâđêôơưĂÂĐÊÔƠƯàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]")


def _qtoks(text: str) -> list[str]:
    # v2.14: gồm cả chữ tiếng Việt có dấu (trước đây 'Thông' bị cắt thành 'Th','ng' -> câu trích tiếng Việt
    # bị đổi nghĩa vẫn lọt qua). Tiếng Nga không đổi.
    return [w.lower().replace("ё", "е") for w in re.findall(r"[А-Яа-яЁёA-Za-zÀ-ɏḀ-ỿ]+|\d+", text)]


def quote_found(quote: str, texts: list[str]) -> bool:
    """Câu trích mà model kiểm tra đưa ra có THẬT SỰ nằm trong nguồn không (cho phép lệch vài từ).
    Đây là chốt chặn bằng code: model nhỏ hay 'gật đầu' cho qua, nhưng không bịa được câu có trong nguồn."""
    import difflib
    q = _qtoks(quote)
    if len(q) < 3:
        return False
    vi_quote = bool(_VI_ONLY.search(quote))
    for t in texts:
        st = _qtoks(t)
        if not st:
            continue
        sset = set(st)
        # từ (≥ 4 chữ) của câu trích mà nguồn KHÔNG có: tối đa 1 (lỗi nhận dạng); 2+ = câu đã bị sửa.
        # 1 từ lệch chỉ được nhận nếu là lỗi chính tả, không phải từ trái nghĩa ('увеличивается' thay 'уменьшается')
        missing = [w for w in q if w not in sset and len(w) >= 4]
        if len(missing) > (1 if len(q) >= 8 else 0):
            continue
        if missing:
            w = missing[0]
            near = max((difflib.SequenceMatcher(None, w, x).ratio() for x in sset if abs(len(x) - len(w)) <= 3),
                       default=0.0)
            if near < 0.8 or any(w.startswith(a_) and any(x.startswith(b_) for x in sset)
                                 for a0, b0 in _ANTONYMS for a_, b_ in ((a0, b0), (b0, a0))):
                continue
        cov = sum(1 for w in q if w in sset) / len(q)
        run = difflib.SequenceMatcher(None, q, st, autojunk=False).find_longest_match(0, len(q), 0, len(st)).size
        if vi_quote:                     # v2.14: nguồn tiếng Việt do máy/người viết (không có lỗi nhận dạng):
            if run >= max(3, math.ceil(0.9 * len(q))):     # từ tiếng Việt là âm tiết ngắn -> đòi gần nguyên văn
                return True
            continue
        if (cov >= 0.8 and run >= min(5, len(q))) or (cov >= 0.95 and run >= 3):
            return True
    return False


_ANTONYMS = [("increas", "decreas"), ("увелич", "уменьш"), ("больш", "меньш"), ("выш", "ниж"), ("upper", "lower"),
             ("higher", "lower"), ("tensi", "compress"), ("растяж", "сжат"), ("шарнир", "защемл"), ("острый", "тупой"),
             ("остр", "туп"), ("stable", "unstable"), ("устойчив", "неустойчив"), ("возраст", "убыва"),
             ("положит", "отрицат"), ("maxim", "minim"), ("максим", "миним"), ("верн", "неверн")]


def verify(claims: list[dict], hits: list[dict], model: str | None = None, question: str = "",
           batch: int = 4) -> list[dict]:
    """Gắn verdict + câu trích gốc cho từng câu. Câu không trích nguồn -> 'no_citation' (kiểm bằng code).
    Gửi theo lô nhỏ; phần đầu prompt (câu hỏi + nguồn) giống hệt nhau giữa các lô nên Ollama dùng lại bộ đệm."""
    model = model or VERIFY_MODEL
    to_check = [c for c in claims if c["cites"]]
    for i, c in enumerate(claims):
        if not c["cites"]:
            if NOT_FOUND_RE.search(c["text"]):
                c["verdict"] = "not_found"
            elif TASKLINE_RE.match(c["text"]):
                c["verdict"] = "task"                # câu nhắc lại yêu cầu của đề (lấy từ chính đề)
            elif i == len(claims) - 1 and i > 0 and CONCLUSION_RE.match(c["text"]):
                c["verdict"] = "conclusion"          # câu kết luận cuối: prompt cho phép không trích nguồn
            else:
                c["verdict"] = "no_citation"
    if not to_check:
        return claims
    used = sorted({n for c in to_check for n in c["cites"] if 1 <= n <= len(hits)})
    src = "\n\n".join(f"[{n}] ({cite_label(hits[n - 1], with_date=True)}) {hits[n - 1]['text'][:1900]}" for n in used)
    for b0 in range(0, len(to_check), batch):
        part = to_check[b0:b0 + batch]
        cl = "\n".join(f"{i}. (cites {', '.join(f'[{n}]' for n in c['cites'])}) {re.sub(CITE_RE, '', c['text']).strip()}"
                       for i, c in enumerate(part, 1))
        try:
            raw = ollama_generate(VERIFY_PROMPT.format(sources=src, claims=cl, question=question), model=model,
                                  json_mode=True, temperature=0.0, max_tokens=250 * len(part) + 100)
            d = lt.parse_json(raw)
            res = d.get("results", []) if isinstance(d, dict) else (d if isinstance(d, list) else [])
            by_id = {int(r.get("id", 0)): r for r in res if isinstance(r, dict) and str(r.get("id", "")).isdigit()}
        except Exception as e:
            log(f"(không chạy được bước kiểm tra chéo: {type(e).__name__}: {e})")
            by_id = {}
        for i, c in enumerate(part, 1):
            r = by_id.get(i)
            v = str(r.get("verdict", "")).lower() if r else ""
            c["verdict"] = v if v in ("supported", "partial", "unsupported", "off_topic") else "unchecked"
            c["note"] = str(r.get("note", "")) if r else ""
            c["quote"] = str(r.get("quote", "") or "").strip() if r else ""
            if c["verdict"] in ("supported", "partial"):
                texts = [hits[n - 1]["text"] for n in c["cites"] if 1 <= n <= len(hits)]
                if not quote_found(c["quote"], texts):
                    c["verdict"] = "unverified"
                    c["note"] = "không tìm thấy câu gốc trong nguồn để đối chiếu"
                    c["quote"] = ""
    return claims


def verify_answer(res: dict, question: str, strict: bool = False, model: str | None = None) -> dict:
    """Bước kiểm tra chéo, tách riêng để web hiện câu trả lời trước rồi tô màu sau."""
    hits = res.get("hits") or []
    if not hits:
        return res
    t1 = time.time()
    fixed = res.get("raw_answer", res.get("answer", ""))
    claims = verify(split_claims(fixed), hits, model=model, question=question)
    import verification                                # v2.14: 5 trạng thái; code chỉ HẠ bậc, không nâng
    lookup = None
    loaded = load_index_cached(Path(res["index_dir"])) if res.get("index_dir") else None
    if loaded:
        lookup = verification.make_lecture_lookup(loaded[1], quote_found)
    res["status_counts"] = verification.annotate(claims, hits, lookup)
    res["claims"] = claims
    res["verify_seconds"] = round(time.time() - t1, 1)
    res.setdefault("timings", {})["verify"] = res["verify_seconds"]
    if strict:                                         # bỏ hẳn các câu nguồn không đỡ
        keep = [c["text"] + (" (?)" if c["verdict"] in ("partial", "unverified") else "")
                for c in claims if c["verdict"] not in ("unsupported", "no_citation", "off_topic")]
        res["dropped"] = sum(c["verdict"] in ("unsupported", "no_citation", "off_topic") for c in claims)
        res["answer"] = " ".join(keep) if keep else "Không có câu nào trong câu trả lời được nguồn xác nhận."
    else:
        out = fixed
        for c in claims:
            if c["verdict"] in ("unsupported", "no_citation", "off_topic"):
                out = out.replace(c["text"], c["text"] + " ⚠ ", 1)
            elif c["verdict"] in ("partial", "unverified"):
                out = out.replace(c["text"], c["text"] + " (?)", 1)
        res["answer"] = re.sub(r"[ \t]{2,}", " ", out).strip()
    return res


def answer(idx: Path, question: str, k: int = 8, lang: str = "vi", kinds: set[str] | None = None,
           doc_filter: str | None = None, show_context: bool = False, rewrite: bool = True,
           check: bool = True, strict: bool = False, second: bool = False, subject: str | None = None,
           verify_model: str | None = None, thesis: bool = False, date_from=None, date_to=None) -> dict:
    t0 = time.time()
    timings: dict = {}
    info: dict = {}
    hits, queries = search(idx, question, k=k, kinds=kinds, doc_filter=doc_filter, use_llm_rewrite=rewrite,
                           subject=subject, timings=timings, thesis=thesis, date_from=date_from, date_to=date_to,
                           info=info)
    if not hits:
        return {"answer": "Không tìm thấy đoạn tài liệu nào phù hợp.", "sources": [], "hits": [], "queries": queries,
                "timings": timings, "seconds": round(time.time() - t0, 1), **info}
    lang_name = {"vi": "Vietnamese", "ru": "Russian"}[lang]
    from datetime import date
    prompt = ANSWER_PROMPT.format(lang=lang_name, sources=build_sources(hits), question=question,
                                  today=fmt_date(date.today()))
    t = time.time()
    raw = generate_guarded(prompt, max_tokens=1200)
    timings["answer"] = round(time.time() - t, 1)
    fixed, used, bad = check_citations(normalize_citations(vi_fixups(raw)), len(hits))
    res = {"answer": fixed, "raw_answer": fixed, "used": used, "bad": bad, "hits": hits, "queries": queries,
           "timings": timings, "index_dir": str(idx), **info}
    if check:
        verify_answer(res, question, strict=strict, model=verify_model)
    if second:                                             # ý kiến thứ hai: model khác trả lời độc lập
        t = time.time()
        raw2 = ollama_generate(prompt, model=SECOND_MODEL, max_tokens=900).strip()
        res["second"], _, _ = check_citations(raw2, len(hits))
        timings["second"] = round(time.time() - t, 1)
    res["seconds"] = round(time.time() - t0, 1)
    if show_context:
        res["prompt"] = prompt
    return res


VERDICT_VI = {"supported": "✓ có nguồn xác nhận", "partial": "(?) chỉ đúng một phần",
              "unverified": "(?) không dẫn được câu gốc",
              "unsupported": "⚠ nguồn KHÔNG nói điều này", "no_citation": "⚠ không trích nguồn",
              "off_topic": "⚠ đúng nguồn nhưng nói về việc khác với câu hỏi",
              "not_found": "ℹ báo không tìm thấy", "unchecked": "· chưa kiểm được",
              "conclusion": "· câu kết luận (không cần nguồn riêng)", "task": "· nội dung của đề"}


def print_answer(res: dict, verbose: bool = False) -> None:
    log("")
    log(res["answer"])
    claims = res.get("claims")
    if claims:
        cnt = Counter(c["verdict"] for c in claims)
        ok = cnt.get("supported", 0)
        log(f"\nKiểm tra chéo ({VERIFY_MODEL}): {ok}/{len(claims)} câu được nguồn xác nhận"
            + (f", {cnt['partial']} đúng một phần" if cnt.get("partial") else "")
            + (f", {cnt['unverified']} không dẫn được câu gốc" if cnt.get("unverified") else "")
            + (f", {cnt.get('unsupported', 0) + cnt.get('no_citation', 0) + cnt.get('off_topic', 0)} câu ⚠"
               if cnt.get("unsupported") or cnt.get("no_citation") or cnt.get("off_topic") else ""))
        for i, c in enumerate(claims, 1):
            if c["verdict"] not in ("supported", "not_found", "conclusion", "task") or verbose:
                short = re.sub(r"\s+([.,;:!?])", r"\1", re.sub(CITE_RE, "", c["text"])).strip()
                short = short[:110] + ("…" if len(short) > 110 else "")
                note = f" — {c['note']}" if c.get("note") else ""
                log(f"  {VERDICT_VI.get(c['verdict'], c['verdict'])}: «{short}»{note}")
            if verbose and c.get("quote"):
                log(f"       nguồn ghi: «{c['quote']}»")
    hits, used = res.get("hits", []), res.get("used", [])
    if hits:
        log("\nNguồn:")
        for i in used:
            c = hits[i - 1]
            snippet = re.sub(r"\s+", " ", c["text"])[:160]
            log(f"  [{i}] {cite_label(c)}")
            log(f"       «{snippet}…»")
        if not used:
            log("  (!) Câu trả lời KHÔNG trích dẫn nguồn nào — đừng tin nếu chưa tự kiểm tra.")
            log("      Các đoạn tìm được gần nhất:")
            for i, c in enumerate(hits[:3], 1):
                log(f"  [{i}] {cite_label(c)}")
        if res.get("bad"):
            log(f"  (!) Đã gỡ trích dẫn không tồn tại: {sorted(set(res['bad']))}")
        unused = [i for i in range(1, len(hits) + 1) if i not in used]
        if verbose and unused:
            log("  Các đoạn tìm được nhưng không dùng: " + "; ".join(f"[{i}] {cite_label(hits[i - 1])}" for i in unused))
    if res.get("second"):
        log(f"\nÝ kiến thứ hai ({SECOND_MODEL}, trả lời độc lập trên cùng nguồn):\n{res['second']}")
    if verbose:
        log(f"\n(tìm với: {res.get('queries')}; tổng {res.get('seconds')} s; từng bước: {res.get('timings')})")


# --------------------------------------------------------------------------- #
# 6. Phân tích đề / bài giải: tách từng bước -> tìm trong BÀI GIẢNG cách thầy dạy bước đó
# --------------------------------------------------------------------------- #

TASK_HEAD_RE = re.compile(r"^[ \t]*(\d{1,2}(?:\.\d{1,2})+)\.?[ \t]+([А-ЯЁA-Z][^\n]{3,150})$", re.M)
TASK_KINDS = {"lecture", "summary", "board"}

EXTRACT_PROMPT = """\
Below is a university assignment or a student's calculation report in Russian (civil engineering).
List the separate tasks/steps the student must perform, in order (at most 10).
Return ONLY JSON: {"items": [{"title": "short Russian title of the step", "text": "what exactly must be done/computed, in Russian, 1-3 sentences"}]}

DOCUMENT:
"""

TASK_PROMPT = """\
You help a Vietnamese master's student find, in their RUSSIAN lecture recordings, how to do ONE step of a
calculation. Today is {today}.

STEP (from the student's file «{doc}»):
{step}

SOURCES are automatic transcripts of the lectures (speech recognition, with errors), machine summaries and
photos of the blackboard; each header shows the lecture and its date.

Write in Vietnamese, plain text (no Markdown, no LaTeX):
1. One short sentence (at most 25 words) starting with "Yêu cầu:" — what this step computes, naming the
   quantities only. Do NOT copy formulas, matrices or numbers into it (the student reads the original step text).
2. 2-6 sentences: how the lecturer explained this kind of step (method, formulas, conditions, order of
   actions, warnings). EVERY such sentence must end with [n] citations and say which lecture/date it is from.
   The lecturer did not solve this student's assignment: never say the lecture computed these numbers.
3. ONLY if you wrote no sentence in part 2 (the SOURCES do not explain this step at all), write instead:
   "Bài giảng đã xử lý chưa nói rõ về bước này." Never write it after sentences that explain the step.
Call the lecturer "thầy" in Vietnamese; never use English words such as "Lecturer" or "teacher".
   Never add sentences from your own knowledge or general advice (no "thường được dạy…", no "nên xem lại…").
Keep key Russian terms in Russian CYRILLIC letters (never transliterate to Latin, e.g. write «формы
собственных колебаний», not "formy sobstvennyh kolebanii") with a Vietnamese gloss in parentheses at first use.
Only use [n] that exist.

SOURCES:
{sources}

ANSWER (Vietnamese):"""


def read_doc_text(path: Path) -> str:
    validate_document(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        return "\n".join((pg.extract_text() or "") for pg in pdf_pages(path))
    if ext in (".xlsx", ".csv"):
        return "\n".join(c["text"] for c in chunks_from_table(path))
    return path.read_text("utf-8", errors="replace")


# Công thức Word -> PDF hay ra chữ lạ: chữ toán nghiêng (𝑰, 𝑫) sửa bằng NFKC; chỉ số dưới/trên của font Cambria Math
# thường thành ký tự Oriya (ଵଶଷସ = 1234, ି = −).
_SUBSCRIPT_FIX = str.maketrans({"ଵ": "1", "ଶ": "2", "ଷ": "3", "ସ": "4", "ି": "-", "௜": "i", "௝": "j",
                                "ඨ": "√", "൮": "(", "൲": ")", "ቂ": "[", "ቃ": "]", "෍": "Σ", "න": "∫"})


def _clean_step_text(t: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKC", t).translate(_SUBSCRIPT_FIX)
    t = "\n".join(x for x in t.splitlines() if not re.match(r"\s*(Рисунок|Таблица)\s", x))
    return re.sub(r"[ \t]*\n[ \t]*\n+", "\n", re.sub(r"[ \t]{2,}", " ", t)).strip()


def task_sections(text: str, max_chars: int = 1500) -> list[dict]:
    """Tách theo đề mục đánh số (3.1, 3.2 …). Không có đề mục -> nhờ Qwen liệt kê các bước."""
    heads = list(TASK_HEAD_RE.finditer(text))
    out = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        body = _clean_step_text(text[m.end():end])
        out.append({"id": m.group(1), "title": m.group(2).strip().rstrip("."), "text": body[:max_chars]})
    if out:
        return out
    try:
        d = lt.parse_json(ollama_generate(EXTRACT_PROMPT + text[:7000], json_mode=True, max_tokens=1200))
        items = d.get("items", []) if isinstance(d, dict) else []
    except Exception as e:
        log(f"(không tách được các bước của đề: {e})")
        items = []
    return [{"id": str(i), "title": str(x.get("title", "")).strip(), "text": str(x.get("text", "")).strip()}
            for i, x in enumerate(items, 1) if isinstance(x, dict) and (x.get("title") or x.get("text"))] or \
        [{"id": "1", "title": "Toàn bộ đề", "text": _clean_step_text(text)[:max_chars]}]


def find_doc_file(idx: Path, name: str) -> tuple[str, str] | None:
    """Tên (một phần) của file đề -> (khoá file trong chỉ mục, tên tài liệu)."""
    loaded = load_index_cached(idx)
    if not loaded:
        return None
    files = loaded[0].get("files", {})
    cands = [(k, v) for k, v in files.items() if v.get("kind") in ("pdf", "note", "table")
             and name.lower() in Path(k.replace("\\", "/")).name.lower()]
    if not cands:
        return None
    k = sorted(cands, key=lambda kv: len(kv[0]))[0][0]
    return k, Path(k.replace("\\", "/")).name


def analyze_task(idx: Path, data: Path, name: str, subject: str | None = None, k: int = 6,
                 check: bool = False, include_docs: bool = False, progress=log,
                 keep_unsupported: bool = False) -> dict:
    t0 = time.time()
    found = find_doc_file(idx, name)
    if not found:
        raise RuntimeError(f"Không thấy file nào tên chứa «{name}» trong chỉ mục (papers/notes). "
                           "Chép file vào data\\papers\\<môn>\\ rồi cập nhật chỉ mục.")
    key, docname = found
    if subject is None:
        subject = subject_of(key) or None
    secs = task_sections(parse_isolated(checked_source(data, key), "text"))
    progress(f"«{docname}»: {len(secs)} bước" + (f", tìm trong môn {subject}" if subject else ""))
    from datetime import date
    kinds = None if include_docs else TASK_KINDS
    out = []
    for n, sec in enumerate(secs, 1):
        progress(f"  [{n}/{len(secs)}] {sec['id']} {sec['title']}")
        step = f"{sec['id']} {sec['title']}\n{sec['text']}".strip()
        query = f"{sec['title']}. {sec['text'][:500]}"
        h1, _ = search(idx, sec["title"], k=k, kinds=kinds, subject=subject, use_llm_rewrite=False,
                       exclude_files={key})
        h2, _ = search(idx, query, k=k, kinds=kinds, subject=subject, use_llm_rewrite=False,
                       exclude_files={key})
        hits, seen = [], set()                     # xen kẽ kết quả tìm theo tên bước và theo nội dung bước
        for pair in zip(h1 + [None] * len(h2), h2 + [None] * len(h1)):
            for h in pair:
                if h and (h.get("file"), h.get("start"), h["text"][:80]) not in seen and len(hits) < k:
                    seen.add((h.get("file"), h.get("start"), h["text"][:80]))
                    hits.append(h)
        item = {**sec, "hits": hits, "answer": "", "used": [], "claims": []}
        if not hits:
            item["answer"] = "Không tìm thấy đoạn bài giảng nào gần với bước này."
            out.append(item)
            continue
        prompt = TASK_PROMPT.format(today=fmt_date(date.today()), doc=docname, step=step[:1800],
                                    sources=build_sources(hits, max_chars=1500))
        raw = generate_guarded(prompt, max_tokens=700)
        fixed, used, bad = check_citations(normalize_citations(drop_contradiction(vi_fixups(raw))), len(hits))
        item.update(answer=fixed, raw_answer=fixed, used=used)
        if check:                                 # chỉ giữ câu có nguồn đỡ; câu bị gỡ được đếm và báo
            verify_answer(item, sec["title"], strict=not keep_unsupported)
            item["answer"] = drop_contradiction(item["answer"])
            if not CITE_RE.search(item["answer"]) and NOT_COVERED[:-1].lower() not in item["answer"].lower():
                item["answer"] = (item["answer"] + " " + NOT_COVERED).strip()
            if item.get("dropped"):
                item["answer"] += f" [đã bỏ {item['dropped']} câu nguồn không xác nhận]"
        out.append(item)
    res = {"doc": docname, "file": key, "subject": subject or "", "sections": out,
           "seconds": round(time.time() - t0, 1), "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    save_task_report(idx, res)
    return res


def save_task_report(idx: Path, res: dict) -> Path:
    d = idx / "tasks"
    d.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^\w.-]+", "_", Path(res["doc"]).stem)
    L = [f"# Phân tích: {res['doc']}", "", f"Môn: {res.get('subject') or '(tất cả)'} · {res['time']} · {res['seconds']} s", ""]
    for s in res["sections"]:
        L += [f"## {s['id']} {s['title']}", "", s["answer"], ""]
        for n in s.get("used", []):
            L.append(f"- [{n}] {cite_label(s['hits'][n - 1], with_date=True)}")
        L.append("")
    p = d / f"{stem}.md"
    p.write_text("\n".join(L), "utf-8")
    return p


def cmd_task(args) -> None:
    check_ollama()
    res = analyze_task(Path(args.index), Path(args.data), args.name, subject=args.mon, k=args.k,
                       check=not args.no_check, include_docs=args.docs, keep_unsupported=args.all)
    for s in res["sections"]:
        log(f"\n=== {s['id']} {s['title']}")
        log(s["answer"])
        if args.all and any(c["verdict"] in ("unsupported", "no_citation", "off_topic") for c in s.get("claims", [])):
            log("   (câu có ⚠ = nguồn không xác nhận, đừng tin)")
        for n in s.get("used", []):
            log(f"   [{n}] {cite_label(s['hits'][n - 1], with_date=True)}")
    log(f"\n(tổng {res['seconds']} s) Đã lưu: {Path(args.index) / 'tasks'}")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def cmd_ask(args) -> None:
    check_ollama()
    kinds = set(args.only.split(",")) if args.only else None
    res = answer(Path(args.index), args.question, k=args.k, lang=args.lang, kinds=kinds,
                 doc_filter=args.doc, rewrite=not args.no_rewrite, check=not args.no_check,
                 strict=args.strict, second=args.second, subject=args.mon, verify_model=args.verify_model)
    print_answer(res, args.verbose)
    if args.save:
        log_path = Path(args.index) / "lecture_history.jsonl"
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "question": args.question,
                                "answer": res["answer"],
                                "checks": [{"text": c["text"], "verdict": c["verdict"], "note": c.get("note", "")}
                                           for c in res.get("claims", [])],
                                "sources": [cite_label(res["hits"][i - 1]) for i in res.get("used", [])]},
                               ensure_ascii=False) + "\n")


def cmd_chat(args) -> None:
    check_ollama()
    kinds = set(args.only.split(",")) if args.only else None
    log("Hỏi đáp trên tài liệu của bạn. Gõ câu hỏi rồi Enter; gõ 'q' để thoát.")
    log("Mẹo: thêm  @tên  để chỉ tìm trong một tài liệu, vd: @лек7 điều kiện biên tự nhiên là gì?")
    while True:
        try:
            q = input("\n? ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if q.lower() in ("q", "quit", "exit", "thoat", "thoát"):
            break
        if not q:
            continue
        doc = args.doc
        m = re.match(r"@(\S+)\s+(.*)", q)
        if m:
            doc, q = m.group(1), m.group(2)
        try:
            res = answer(Path(args.index), q, k=args.k, lang=args.lang, kinds=kinds, doc_filter=doc,
                         rewrite=not args.no_rewrite, check=not args.no_check, strict=args.strict,
                         second=args.second, subject=args.mon, verify_model=args.verify_model)
            print_answer(res, args.verbose)
        except Exception as e:
            log(f"[!] Lỗi: {type(e).__name__}: {e}")


def cmd_sources(args) -> None:
    loaded = load_index(Path(args.index))
    if not loaded:
        sys.exit("Chưa có chỉ mục. Chạy: rag.py index")
    man, chunks, _ = loaded
    cnt = Counter((subject_of(c.get("file", "")) or "(chung)", c["kind"], c["doc"]) for c in chunks)
    log(f"Chỉ mục tạo lúc {man.get('built_at')} — {len(chunks)} đoạn, model nhúng {man.get('embed_model')}")
    cur = None
    for (subj, kind, doc), n in sorted(cnt.items()):
        if subj != cur:
            log(f"\n[{subj}]")
            cur = subj
        log(f"  {kind:8s} {n:5d}  {doc}")


def main() -> None:
    data = default_data_dir()
    ap = argparse.ArgumentParser(description="Hỏi đáp có trích dẫn trên bài giảng, PDF và ghi chú của bạn")
    ap.add_argument("--data", default=str(data), help=f"thư mục dữ liệu (mặc định {data})")
    ap.add_argument("--index", default=None, help="thư mục chỉ mục (mặc định <data>\\..\\index)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("index", help="tạo/cập nhật chỉ mục (chỉ xử lý tài liệu mới hoặc đã đổi)")
    p.add_argument("--rebuild", action="store_true", help="làm lại toàn bộ chỉ mục")

    for name in ("ask", "chat"):
        p = sub.add_parser(name, help="hỏi một câu" if name == "ask" else "hỏi liên tục")
        if name == "ask":
            p.add_argument("question")
            p.add_argument("--save", action="store_true", help="lưu câu hỏi + trả lời vào index\\lecture_history.jsonl")
        p.add_argument("-k", type=int, default=8, help="số đoạn tài liệu đưa cho model (mặc định 8)")
        p.add_argument("--lang", choices=["vi", "ru"], default="vi")
        p.add_argument("--only", default=None, help="chỉ tìm trong loại: lecture,summary,pdf,table,note")
        p.add_argument("--doc", default=None, help="chỉ tìm trong tài liệu có tên chứa chuỗi này, vd лек7")
        p.add_argument("--mon", default=None, help="chỉ tìm trong một môn (tên thư mục môn), vd стромех")
        p.add_argument("--no-rewrite", action="store_true", help="không dịch câu hỏi sang tiếng Nga trước khi tìm")
        p.add_argument("-v", "--verbose", action="store_true", help="in thêm chi tiết tìm kiếm")
        p.add_argument("--no-check", action="store_true", help="bỏ bước kiểm tra chéo (nhanh hơn ~5-15 s)")
        p.add_argument("--strict", action="store_true", help="tự bỏ các câu mà nguồn không xác nhận")
        p.add_argument("--verify-model", default=None,
                       help=f"model kiểm tra chéo (mặc định {VERIFY_MODEL}; vd gemma3:4b để so sánh)")
        p.add_argument("--second", action="store_true",
                       help=f"thêm ý kiến thứ hai: {SECOND_MODEL} trả lời độc lập để so sánh")

    sub.add_parser("sources", help="xem chỉ mục đang có tài liệu nào")
    p = sub.add_parser("task", help="phân tích đề/bài giải: mỗi bước -> thầy dạy ở đâu, dạy thế nào")
    p.add_argument("name", help="tên (một phần) của file đề trong papers/notes, vd Задание_3.7")
    p.add_argument("--mon", default=None, help="môn để tìm bài giảng (mặc định: môn của file đề)")
    p.add_argument("-k", type=int, default=6)
    p.add_argument("--no-check", action="store_true", help="bỏ kiểm tra chéo (nhanh hơn, nhưng không lọc câu bịa)")
    p.add_argument("--docs", action="store_true", help="tìm cả trong PDF/ghi chú khác, không chỉ bài giảng")
    p.add_argument("--all", action="store_true", help="giữ cả câu nguồn không xác nhận (tô ⚠) thay vì bỏ đi")
    args = ap.parse_args()
    if args.index is None:
        args.index = str(default_index_dir(Path(args.data)))
    {"index": cmd_index, "ask": cmd_ask, "chat": cmd_chat, "sources": cmd_sources, "task": cmd_task}[args.cmd](args)


if __name__ == "__main__":
    main()
