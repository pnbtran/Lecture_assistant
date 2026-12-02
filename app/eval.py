"""
eval.py — chấm điểm trợ lý bài giảng trên một bộ câu hỏi CÓ ĐÁP ÁN, để mỗi lần đổi cấu hình
(model, prompt, glossary, cách tìm…) biết ngay là tốt lên hay xấu đi, thay vì đoán bằng cảm giác.

  & $env:RA_PYTHON eval.py init                     tạo data\\eval\\questions.txt (lấy từ lịch sử hỏi) để bạn sửa
  & $env:RA_PYTHON eval.py run                      chạy đủ: tìm + trả lời + kiểm tra chéo
  & $env:RA_PYTHON eval.py run --fast               chỉ chấm phần TÌM (không gọi Qwen trả lời), nhanh
  & $env:RA_PYTHON eval.py run --tag qwen-verify --verify-model qwen3.5:9b
  & $env:RA_PYTHON eval.py compare                  so sánh các lần chạy gần nhất

Định dạng data\\eval\\questions.txt (mỗi câu một khối, cách nhau bằng dòng trống):

  Q: biểu đồ N vẽ theo quy tắc góc nhọn từ biểu đồ Q? đúng hay sai
  MON: стромех                         (tuỳ chọn) chỉ tìm trong môn này
  SOURCE: механика-пр3 00:33:41        đoạn ĐÚNG phải tìm ra: tên bài (một phần tên là đủ) + phút (±2 phút)
  SOURCE: механика-пр3 00:35:00-00:40:00   có thể ghi nhiều SOURCE, hoặc một khoảng thời gian
  MUST: sai | неверно                  câu trả lời phải chứa MỘT trong các cách viết (ngăn bằng |)
  MUST: tù | тупой                     nhiều dòng MUST = phải đạt tất cả
  NOT: nhọn là đúng                    câu trả lời KHÔNG được chứa
  NOTFOUND: yes                        câu hỏi bẫy: tài liệu không có -> trợ lý phải nói "không tìm thấy"

Kết quả: data\\eval\\results\\<ngày-giờ>[-tag].json  +  bảng tóm tắt in ra màn hình.
"""
from __future__ import annotations

import argparse
import json
import re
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
import rag  # noqa: E402

TS_RE = re.compile(r"(\d{1,2}):(\d\d)(?::(\d\d))?")


def log(msg: str = "") -> None:
    print(msg, flush=True)


def eval_dir(data: Path) -> Path:
    return data / "eval"


def _sec(m) -> float:
    a, b, c = m.groups()
    return int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower().replace("ё", "е")).strip()


# --------------------------------------------------------------------------- #
# Đọc / tạo bộ câu hỏi
# --------------------------------------------------------------------------- #

def parse_questions(text: str) -> list[dict]:
    items, cur = [], None
    for raw in text.splitlines() + [""]:
        line = raw.split("#", 1)[0].rstrip() if not raw.lstrip().startswith("Q:") else raw.rstrip()
        if not line.strip():
            if cur and cur.get("q"):
                items.append(cur)
            cur = None
            continue
        m = re.match(r"\s*([A-Z]+)\s*:\s*(.*)$", line)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if key == "Q":
            if cur and cur.get("q"):
                items.append(cur)
            cur = {"q": val, "sources": [], "must": [], "not": [], "mon": None, "notfound": False}
        elif cur is None:
            continue
        elif key == "MON":
            cur["mon"] = val
        elif key == "SOURCE":
            times = [_sec(x) for x in TS_RE.finditer(val)]
            doc = TS_RE.split(val)[0] if times else val
            doc = re.sub(r"\s+", " ", doc).strip().rstrip("-").strip()
            if len(times) >= 2:
                lo, hi = times[0] - 30, times[1] + 30
            elif times:
                lo, hi = times[0] - 120, times[0] + 120
            else:
                lo = hi = None
            cur["sources"].append({"doc": doc, "lo": lo, "hi": hi, "raw": val})
        elif key == "MUST":
            alts = [a.strip() for a in val.split("|") if a.strip()]
            if alts:
                cur["must"].append(alts)
        elif key == "NOT":
            if val:
                cur["not"].append(val)
        elif key == "NOTFOUND":
            cur["notfound"] = val.lower() in ("yes", "y", "1", "true", "có", "co")
    return items


def cmd_init(args) -> None:
    data = Path(args.data)
    d = eval_dir(data)
    d.mkdir(parents=True, exist_ok=True)
    qf = d / "questions.txt"
    if qf.exists() and not args.force:
        sys.exit(f"Đã có {qf}. Sửa trực tiếp file đó (hoặc chạy lại với --force để ghi đè).")
    hist = lt.read_jsonl(Path(args.index) / "history.jsonl")
    seen, blocks = set(), []
    for h in hist:
        q = str(h.get("question", "")).strip()
        if not q or _norm(q) in seen:
            continue
        seen.add(_norm(q))
        src = (h.get("sources") or [""])[0]
        src = src.replace(" · ", " ").replace("(bản tóm tắt tự động)", "").strip()
        blocks.append(f"Q: {q}\nSOURCE: {src}    # <- KIỂM TRA: có đúng là đoạn trả lời câu này không?\n"
                      f"MUST: ???    # <- ghi ý bắt buộc phải có, vd: sai | неверно\n")
    head = ("# Bộ câu hỏi chấm điểm. Đọc hướng dẫn ở đầu file app\\eval.py.\n"
            "# Sửa các dòng có ??? rồi chạy: eval.py run --fast  (chỉ chấm phần tìm), eval.py run (chấm đủ).\n"
            "# Dòng MUST có ??? sẽ bị bỏ qua khi chấm.\n\n")
    qf.write_text(head + "\n".join(blocks), "utf-8")
    log(f"Đã tạo {qf} với {len(blocks)} câu từ lịch sử hỏi. Mở file, sửa SOURCE / MUST, thêm câu mới.")


# --------------------------------------------------------------------------- #
# Chấm
# --------------------------------------------------------------------------- #

def source_match(hit: dict, src: dict) -> bool:
    if _norm(src["doc"]) not in _norm(hit.get("doc", "")):
        return False
    if src["lo"] is None or hit.get("start") is None:
        return True
    st, en = float(hit["start"]), float(hit.get("end") or hit["start"])
    return en >= src["lo"] and st <= src["hi"]


def score_one(item: dict, res: dict) -> dict:
    hits = res.get("hits", [])
    out = {"q": item["q"], "seconds": res.get("seconds"), "timings": res.get("timings", {})}
    if item["sources"]:
        ranks = [i for i, h in enumerate(hits, 1) if any(source_match(h, s) for s in item["sources"])]
        out["found"] = bool(ranks)
        out["rank"] = ranks[0] if ranks else None
        out["mrr"] = 1.0 / ranks[0] if ranks else 0.0
        used = set(res.get("used") or [])
        out["cited_right"] = bool(set(ranks) & used) if "answer" in res and used else None
    ans = _norm(res.get("answer", ""))
    if "answer" in res:
        must = [alts for alts in item["must"] if not any("???" in a for a in alts)]
        if must:
            ok = [any(_norm(a) in ans for a in alts) for alts in must]
            out["must"] = sum(ok) / len(ok)
            out["must_missing"] = [" | ".join(alts) for alts, k in zip(must, ok) if not k]
        if item["not"]:
            out["not_hit"] = [x for x in item["not"] if _norm(x) in ans]
        if item["notfound"]:
            out["notfound_ok"] = bool(rag.NOT_FOUND_RE.search(res.get("answer", "")))
        claims = res.get("claims") or []
        if claims:
            n = len(claims)
            v = [c["verdict"] for c in claims]
            out["claims"] = n
            out["supported"] = v.count("supported") / n
            out["flagged"] = sum(x in ("unsupported", "no_citation", "off_topic") for x in v) / n
            out["unverified"] = v.count("unverified") / n
        out["answer"] = res.get("answer", "")[:600]
    out["top"] = [rag.cite_label(h) for h in hits[:5]]
    return out


def summarize(rows: list[dict]) -> dict:
    def avg(key):
        vals = [r[key] for r in rows if isinstance(r.get(key), (int, float)) and not isinstance(r.get(key), bool)]
        return round(sum(vals) / len(vals), 3) if vals else None

    def rate(key):
        vals = [r[key] for r in rows if isinstance(r.get(key), bool)]
        return round(sum(vals) / len(vals), 3) if vals else None

    return {"n": len(rows), "found@k": rate("found"), "mrr": avg("mrr"), "cited_right": rate("cited_right"),
            "must": avg("must"), "notfound_ok": rate("notfound_ok"),
            "not_violations": sum(len(r.get("not_hit", [])) for r in rows),
            "supported": avg("supported"), "flagged": avg("flagged"), "unverified": avg("unverified"),
            "seconds": avg("seconds")}


LABELS = [("found@k", "tìm ra đoạn đúng"), ("mrr", "đoạn đúng xếp cao (MRR)"), ("cited_right", "trích đúng đoạn"),
          ("must", "đủ ý bắt buộc"), ("notfound_ok", "câu bẫy: nói 'không có'"), ("not_violations", "số lần nói điều cấm"),
          ("supported", "câu được xác nhận"), ("flagged", "câu bị gắn ⚠"), ("unverified", "câu không dẫn được câu gốc"),
          ("seconds", "giây / câu")]


def print_summary(summ: dict, prev: dict | None = None, title: str = "") -> None:
    log(f"\n=== {title}  ({summ['n']} câu)")
    for key, label in LABELS:
        v = summ.get(key)
        if v is None:
            continue
        line = f"  {label:32s} {v:>7}"
        if prev and prev.get(key) is not None and isinstance(v, (int, float)):
            d = v - prev[key]
            better = d < 0 if key in ("flagged", "unverified", "seconds", "not_violations") else d > 0
            if abs(d) > 1e-9:
                line += f"   ({'+' if d > 0 else ''}{round(d, 3)} {'tốt hơn' if better else 'KÉM hơn'})"
        log(line)


def load_results(d: Path) -> list[tuple[Path, dict]]:
    out = []
    for p in sorted((d / "results").glob("*.json")):
        try:
            out.append((p, json.loads(p.read_text("utf-8"))))
        except Exception:
            pass
    return out


def cmd_run(args) -> None:
    data, idx = Path(args.data), Path(args.index)
    d = eval_dir(data)
    qf = d / "questions.txt"
    if not qf.exists():
        sys.exit(f"Chưa có {qf}. Chạy trước: eval.py init")
    items = parse_questions(qf.read_text("utf-8-sig"))
    if args.only:
        items = [x for x in items if args.only.lower() in x["q"].lower()]
    if not items:
        sys.exit("Không có câu hỏi nào trong questions.txt.")
    rag.check_ollama()
    rows = []
    for i, it in enumerate(items, 1):
        log(f"[{i}/{len(items)}] {it['q'][:90]}")
        t0 = time.time()
        try:
            if args.fast:
                hits, queries = rag.search(idx, it["q"], k=args.k, subject=it["mon"])
                res = {"hits": hits, "queries": queries, "seconds": round(time.time() - t0, 1)}
            else:
                res = rag.answer(idx, it["q"], k=args.k, subject=it["mon"], check=not args.no_check,
                                 verify_model=args.verify_model)
        except SystemExit as e:
            sys.exit(str(e))
        except Exception as e:
            log(f"    lỗi: {type(e).__name__}: {e}")
            rows.append({"q": it["q"], "error": str(e)})
            continue
        r = score_one(it, res)
        rows.append(r)
        bits = []
        if "found" in r:
            bits.append(f"đoạn đúng: {'hạng ' + str(r['rank']) if r['found'] else 'KHÔNG tìm ra'}")
        if "must" in r:
            bits.append(f"ý bắt buộc {r['must']:.0%}" + (f" (thiếu: {'; '.join(r['must_missing'])})" if r["must_missing"] else ""))
        if r.get("not_hit"):
            bits.append(f"nói điều cấm: {r['not_hit']}")
        if "notfound_ok" in r:
            bits.append("câu bẫy: " + ("đúng, báo không có" if r["notfound_ok"] else "SAI, vẫn trả lời"))
        if "supported" in r:
            bits.append(f"xác nhận {r['supported']:.0%}, ⚠ {r['flagged']:.0%}")
        bits.append(f"{r['seconds']} s")
        log("    " + " · ".join(bits))

    summ = summarize([r for r in rows if "error" not in r])
    meta = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "tag": args.tag, "mode": "fast" if args.fast else "full",
            "chat_model": rag.CHAT_MODEL, "verify_model": args.verify_model or rag.VERIFY_MODEL,
            "embed_model": rag.EMBED_MODEL, "k": args.k}
    prev = [r for _, r in load_results(d) if r.get("meta", {}).get("mode") == meta["mode"]]
    (d / "results").mkdir(parents=True, exist_ok=True)
    name = time.strftime("%Y%m%d-%H%M%S") + ("-fast" if args.fast else "") + \
        (f"-{re.sub(r'[^A-Za-z0-9_.-]+', '_', args.tag)}" if args.tag else "")
    out_p = d / "results" / f"{name}.json"
    out_p.write_text(json.dumps({"meta": meta, "summary": summ, "rows": rows}, ensure_ascii=False, indent=1), "utf-8")
    print_summary(summ, prev[-1]["summary"] if prev else None,
                  f"Kết quả {name} ({meta['mode']})" + (f" so với lần trước {prev[-1]['meta']['time']}" if prev else ""))
    log(f"\nĐã lưu: {out_p}")


def cmd_compare(args) -> None:
    res = load_results(eval_dir(Path(args.data)))
    if not res:
        sys.exit("Chưa có lần chạy nào. Chạy: eval.py run")
    keys = [k for k, _ in LABELS]
    log("lần chạy".ljust(28) + "chế độ ".ljust(7) + "".join(k[:10].rjust(11) for k in keys))
    for p, r in res[-args.last:]:
        s = r.get("summary", {})
        log(p.stem[:27].ljust(28) + r.get("meta", {}).get("mode", "")[:6].ljust(7)
            + "".join(str(s.get(k, "") if s.get(k) is not None else "-").rjust(11) for k in keys))


def main() -> None:
    data = rag.default_data_dir()
    ap = argparse.ArgumentParser(description="Chấm điểm trợ lý bài giảng trên bộ câu hỏi có đáp án")
    ap.add_argument("--data", default=str(data))
    ap.add_argument("--index", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", help="tạo data\\eval\\questions.txt từ lịch sử hỏi")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("run", help="chạy bộ câu hỏi và chấm điểm")
    p.add_argument("--fast", action="store_true", help="chỉ chấm phần tìm kiếm (không trả lời)")
    p.add_argument("--no-check", action="store_true", help="không chạy kiểm tra chéo")
    p.add_argument("--verify-model", default=None, help="model kiểm tra chéo muốn thử")
    p.add_argument("--tag", default="", help="nhãn cho lần chạy, vd qwen-verify")
    p.add_argument("--only", default=None, help="chỉ chạy câu có chứa chuỗi này")
    p.add_argument("-k", type=int, default=8)
    p = sub.add_parser("compare", help="bảng so sánh các lần chạy")
    p.add_argument("--last", type=int, default=10)
    args = ap.parse_args()
    if args.index is None:
        args.index = str(rag.default_index_dir(Path(args.data)))
    {"init": cmd_init, "run": cmd_run, "compare": cmd_compare}[args.cmd](args)


if __name__ == "__main__":
    main()
