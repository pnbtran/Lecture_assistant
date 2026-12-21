"""
terms.py — gợi ý thuật ngữ Whisper nghe sai, để bạn duyệt nhanh vào glossary.

  & $env:RA_PYTHON terms.py suggest                 mọi môn
  & $env:RA_PYTHON terms.py suggest динамика        một môn
  & $env:RA_PYTHON terms.py accept динамика         chuyển các dòng bạn đã đánh dấu "+" vào glossary của môn

Cách làm (không cần model, vài giây):
  1. Đọc mọi bản phiên âm của môn (đã sửa theo glossary hiện có).
  2. Tìm từ tiếng Nga KHÔNG có trong từ điển (pymorphy3), dài ≥ 5 chữ, gặp ≥ 2 lần (hoặc trong bài mới nhất).
  3. Tìm từ ĐÚNG gần giống nhất trong: glossary của môn, thuật ngữ của trợ lý luận văn (nếu có), và các từ có trong
     từ điển xuất hiện nhiều trong chính môn đó. Giống ≥ 75% -> gợi ý "sai => đúng".
Kết quả: data\\glossary\\<môn>.goi_y.txt — mỗi dòng bắt đầu bằng "?". Đổi "?" thành "+" ở dòng ĐÚNG
(có thể sửa vế phải), rồi chạy `terms.py accept <môn>` (hoặc tự chép dòng sang <môn>.txt, bỏ dấu "+").
Dòng đổi thành "-" = bỏ qua vĩnh viễn (không gợi ý lại).
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lecture_tool as lt  # noqa: E402

WORD = re.compile(r"[А-Яа-яЁё]+(?:-[А-Яа-яЁё]+)*")


def log(msg: str = "") -> None:
    print(msg, flush=True)


def data_dir() -> Path:
    import rag
    return rag.default_data_dir()


def subjects(data: Path) -> list[str]:
    lo = data / "lecture_out"
    return sorted(p.name for p in lo.iterdir() if p.is_dir() and p.name not in ("bench",)) if lo.is_dir() else []


def seg_files(data: Path, subj: str) -> list[Path]:
    return sorted((data / "lecture_out" / subj).rglob("*.segments.jsonl"), key=lambda p: p.stat().st_mtime)


def thesis_terms() -> set[str]:
    """Thuật ngữ tiếng Nga của trợ lý luận văn (out\\study.json) — nguồn từ ĐÚNG chính tả, đã qua kiểm tra."""
    p = Path(__file__).resolve().parents[2] / "thesis_assistant" / "out" / "study.json"
    out = set()
    try:
        for v in json.loads(p.read_text("utf-8")).get("vocab", []):
            out.update(w.lower() for w in WORD.findall(str(v.get("ru", ""))) if len(w) >= 4)
    except Exception:
        pass
    return out


def ignored(data: Path, subj: str) -> set[str]:
    p = data / "glossary" / f"{subj}.goi_y.txt"
    out = set()
    if p.exists():
        for line in p.read_text("utf-8-sig").splitlines():
            m = re.match(r"^\s*-\s*([А-Яа-яЁё]+)", line)
            if m:
                out.add(m.group(1).lower())
    return out


def suggest(data: Path, subj: str, min_count: int = 2, top: int = 80) -> Path | None:
    files = seg_files(data, subj)
    if not files:
        return None
    morph = lt._morph()
    known_cache: dict[str, bool] = {}

    def known(w: str) -> bool:
        if w not in known_cache:
            try:
                known_cache[w] = bool(morph.word_is_known(w))
            except Exception:
                known_cache[w] = True
        return known_cache[w]

    gl = lt.load_glossary(data, subj)
    cnt: Counter = Counter()
    caps: Counter = Counter()
    where: dict[str, tuple] = {}
    in_last: set[str] = set()
    known_freq: Counter = Counter()
    for k, f in enumerate(files):
        segs = lt.load_segments(f, data, subj)
        for s in segs:
            for m in WORD.finditer(s["text"]):
                w = m.group(0).lower().replace("ё", "е")
                if "-" in w:                       # как-нибудь, вибро-: chỉ xét phần lạ dài
                    parts = [x for x in w.split("-") if len(x) >= 5 and not known(x)]
                    if not parts or known(w):
                        continue
                    w = parts[0]
                if len(w) < 5:
                    continue
                if known(w):
                    known_freq[w] += 1
                    continue
                if m.group(0)[:1].isupper() and m.start() > 0 and s["text"][:m.start()].rstrip()[-1:] not in ".!?":
                    caps[w] += 1
                if w in gl.forms:
                    continue
                cnt[w] += 1
                if k == len(files) - 1:
                    in_last.add(w)
                if w not in where:
                    a, b = max(0, m.start() - 40), m.end() + 40
                    where[w] = (f.name.replace(".segments.jsonl", ""), lt.fmt_ts(s["start"]), s["text"][a:b].strip())
    skip = ignored(data, subj)
    pool = set(gl.forms) | thesis_terms() | {w for w, c in known_freq.items() if c >= 3}
    by_len: dict[int, list[str]] = defaultdict(list)
    for w in pool:
        by_len[len(w)].append(w)
    rows = []
    for w, c in cnt.most_common():
        if w in skip or (c < min_count and w not in in_last):
            continue
        cands = [x for n in range(len(w) - 2, len(w) + 3) for x in by_len.get(n, ())]
        best = [x for x in difflib.get_close_matches(w, cands, n=2, cutoff=0.75) if x != w]
        rows.append((w, best[0] if best else "", c, caps[w] >= 0.6 * c))
        if len(rows) >= top:
            break
    out = data / "glossary" / f"{subj}.goi_y.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    keep = []                       # giữ các dòng bạn đã đánh dấu + / - từ lần trước
    if out.exists():
        keep = [ln for ln in out.read_text("utf-8-sig").splitlines() if re.match(r"^\s*[+-]", ln)]
    marked = {re.match(r"^\s*[+-]\s*([А-Яа-яЁё]+)", ln).group(1).lower() for ln in keep
              if re.match(r"^\s*[+-]\s*([А-Яа-яЁё]+)", ln)}
    lines = [f"# Gợi ý sửa thuật ngữ cho môn {subj} — {len(files)} bài. Đổi '?' thành '+' ở dòng ĐÚNG (sửa vế phải nếu cần),",
             "# '-' = bỏ qua luôn. Rồi chạy:  terms.py accept " + subj + "   (hoặc chép dòng sang " + subj + ".txt).",
             "# Dòng không có vế phải: từ lạ chưa đoán được — tự điền từ đúng nếu biết.", ""]
    lines += keep
    for w, best, c, name in rows:
        if w in marked:
            continue
        doc, ts, ctx = where[w]
        right = f" => {best}" if best else " => "
        hint = " · tên riêng? nếu đúng thì thêm dạng chuẩn vào glossary, đánh '-' ở đây" if name and not best else ""
        lines.append(f"? {w}{right}    # {c} lần{hint} · {doc} {ts} «{ctx}»")
    out.write_text("\n".join(lines) + "\n", "utf-8")
    n_sug = sum(1 for r in rows if r[1])
    log(f"{subj}: {len(rows)} từ lạ, {n_sug} có gợi ý -> {out}")
    return out


def accept(data: Path, subj: str) -> None:
    sp = data / "glossary" / f"{subj}.goi_y.txt"
    if not sp.exists():
        sys.exit(f"Chưa có {sp}. Chạy trước:  terms.py suggest {subj}")
    lines = sp.read_text("utf-8-sig").splitlines()
    take, rest = [], []
    for ln in lines:
        m = re.match(r"^\s*\+\s*([А-Яа-яЁёA-Za-z*\- ]+?)\s*=>\s*([^#]+?)\s*(?:#.*)?$", ln)
        if m and m.group(2).strip():
            take.append(f"{m.group(1).strip()} => {m.group(2).strip()}")
        else:
            rest.append(ln)
    if not take:
        log("Không có dòng nào bắt đầu bằng '+' (và có vế phải) để chuyển.")
        return
    gp = data / "glossary" / f"{subj}.txt"
    old = gp.read_text("utf-8-sig") if gp.exists() else f"# Sửa thuật ngữ cho môn {subj}\n"
    have = set(re.findall(r"^\s*([^#\n=]+?)\s*=>", old, re.M))
    new = [t for t in take if t.split("=>")[0].strip() not in have]
    add = "\n# --- từ gợi ý (terms.py accept) ---\n" + "\n".join(new) + "\n" if new else ""
    gp.write_text(old.rstrip("\n") + "\n" + add, "utf-8")
    sp.write_text("\n".join(rest) + "\n", "utf-8")
    log(f"Đã thêm {len(new)} dòng vào {gp}. Bấm 'Cập nhật chỉ mục' trên web để áp dụng cho các bài của môn.")


def main() -> None:
    ap = argparse.ArgumentParser(description="Gợi ý thuật ngữ Whisper nghe sai -> glossary")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("suggest")
    p.add_argument("subject", nargs="?", default=None)
    p.add_argument("--min", type=int, default=2, help="chỉ từ gặp ≥ N lần (bài mới nhất: mọi từ)")
    p = sub.add_parser("accept")
    p.add_argument("subject")
    a = ap.parse_args()
    data = data_dir()
    if a.cmd == "suggest":
        for s in ([a.subject] if a.subject else subjects(data)):
            suggest(data, s, a.min)
    else:
        accept(data, a.subject)


if __name__ == "__main__":
    main()
