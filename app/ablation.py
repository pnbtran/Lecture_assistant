"""
ablation.py — `eval.py ablate`: so nhiều cấu hình TÌM KIẾM trên CÙNG truy vấn (v2.14).

Mỗi câu hỏi chỉ dịch + nhúng một lần (gọi Ollama cục bộ), rồi mọi cấu hình xếp hạng trên đúng các truy vấn đó —
so sánh công bằng, không bị dao động của bước dịch. Chỉ chấm phần tìm (Recall@k, MRR, độ trễ xếp hạng).

  & $env:RA_PYTHON eval.py ablate --set data\\eval\\questions_v2.txt --split dev --configs baseline,rrf_k20,dense_only
  & $env:RA_PYTHON eval.py ablate --split test --configs baseline,<cấu hình đã chọn>

Kết quả: data\\eval\\results\\<giờ>-ablate.json (riêng tư, không đưa vào Git). Không đổi cấu hình mặc định.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path


def add_parser(sub) -> None:
    import retrieval
    p = sub.add_parser("ablate", help="(v2.14) so các cấu hình tìm kiếm trên cùng truy vấn")
    p.add_argument("--set")
    p.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    p.add_argument("--category")
    p.add_argument("--configs", default="baseline,rrf_k20,rrf_norm,no_phrase,dense_only,bm25_only,no_summary,"
                                        "no_expand,parent90,dedup,combined",
                   help="tên cấu hình, ngăn bằng dấu phẩy. Có: " + ", ".join(retrieval.PRESETS))
    p.add_argument("-k", type=int, default=8)
    p.add_argument("--tag", default="")


def run_ablation(items: list[dict], idx: Path, configs: list, k: int, prepare=None, log=print) -> dict:
    """prepare(question) -> (queries, qv). Trả {tên cấu hình: {'rows': [...], 'metrics': {...}}}."""
    import eval as ev
    import metrics
    import rag
    loaded = rag.load_index_cached(idx)
    if not loaded:
        raise SystemExit("Chưa có chỉ mục.")
    prepare = prepare or (lambda q: rag.prepare_query(q))
    import retrieval
    out = {c.name: {"rows": []} for c in configs}
    for n, it in enumerate(items, 1):
        log(f"[{n}/{len(items)}] {it['id']}")
        t0 = time.time()
        try:
            queries, qv = prepare(it["q"])
        except Exception as e:
            for c in configs:
                out[c.name]["rows"].append({"id": it["id"], "error": type(e).__name__})
            continue
        t_prep = time.time() - t0
        for c in configs:
            t1 = time.time()
            filters = retrieval.Filters(subject=it["mon"])
            hits = rag.search_prepared(idx, loaded, it["q"], queries, qv, k=k, filters=filters, cfg=c)
            res = {"hits": hits, "queries": queries, "seconds": round(t_prep + time.time() - t1, 3)}
            r = ev.score_one(it, res)
            ev.enrich(r, it, res, k)
            r["rank_seconds"] = round(time.time() - t1, 4)
            out[c.name]["rows"].append(r)
    for name, d in out.items():
        d["metrics"] = metrics.aggregate(d["rows"])
        rs = [r.get("rank_seconds") for r in d["rows"] if r.get("rank_seconds") is not None]
        d["metrics"]["rank_p95"] = metrics.percentile(rs, 95)
    base = configs[0].name
    for name, d in out.items():
        if name == base:
            continue
        d["vs_" + base] = {}
        ids = [r["id"] for r in out[base]["rows"] if "error" not in r]
        a = {r["id"]: r for r in out[base]["rows"]}
        b = {r["id"]: r for r in d["rows"]}
        for key in ("recall@1", "recall@3", "recall@5", "mrr"):
            d["vs_" + base][key] = metrics.paired_bootstrap([a[i].get(key) for i in ids], [b[i].get(key) for i in ids])
    return out


def cmd_ablate(args) -> None:
    import eval as ev
    import evalset
    import rag
    import retrieval
    import runinfo
    data, idx = Path(args.data), Path(args.index)
    d = ev.eval_dir(data)
    qf = Path(args.set) if args.set else d / "questions.txt"
    if not qf.is_file():
        sys.exit("Chưa có bộ câu hỏi.")
    raw = qf.read_text("utf-8-sig")
    items = evalset.select(evalset.parse(raw), args.split, False, args.category)
    items = [x for x in items if x["sources"]]          # chỉ câu có SOURCE mới chấm được phần tìm
    if not items:
        sys.exit("Không có câu hỏi (đã duyệt, có SOURCE) nào trong tập đã chọn.")
    names = [n.strip() for n in args.configs.split(",") if n.strip()]
    bad = [n for n in names if n not in retrieval.PRESETS]
    if bad:
        sys.exit(f"Không có cấu hình: {', '.join(bad)}. Có: {', '.join(retrieval.PRESETS)}")
    if names[0] != "baseline":
        names.insert(0, "baseline")
    configs = [retrieval.PRESETS[n] for n in dict.fromkeys(names)]
    rag.check_ollama()
    with runinfo.ResourceMonitor() as mon:
        out = run_ablation(items, idx, configs, args.k, log=ev.log)
    ev.log(f"\n{len(items)} câu (split={args.split}). Chênh lệch so với baseline, [CI 95 %]; chứa 0 = chưa rõ.")
    ev.log("cấu hình".ljust(12) + "R@1".rjust(7) + "R@3".rjust(7) + "R@5".rjust(7) + "MRR".rjust(7)
           + "  xếp hạng P95 (s)   ΔMRR [CI]")
    for name, r in out.items():
        m = r["metrics"]
        vs = (r.get("vs_baseline") or {}).get("mrr")
        f = lambda x: f"{x:.3f}" if isinstance(x, (int, float)) else "  -  "   # noqa: E731
        line = name[:11].ljust(12) + "".join(f(m.get(x)).rjust(7) for x in ("recall@1", "recall@3", "recall@5", "mrr"))
        line += f"  {f(m.get('rank_p95')).rjust(8)}"
        if vs:
            line += f"          {vs['delta']:+.3f} [{vs['ci_low']:+.3f}, {vs['ci_high']:+.3f}]"
        ev.log(line)
    (d / "results").mkdir(parents=True, exist_ok=True)
    name = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns()}-ablate" + \
        (f"-{re.sub(r'[^A-Za-z0-9_.-]+', '_', args.tag)}" if args.tag else "")
    cfg = runinfo.snapshot(data, idx, qf, raw)
    cfg["resources"] = mon.result()
    cfg["presets"] = {c.name: c.to_dict() for c in configs}
    with (d / "results" / f"{name}.json").open("x", encoding="utf8") as fh:
        json.dump({"schema": 2, "kind": "ablation", "meta": {"time": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "split": args.split, "k": args.k, "n": len(items)}, "run_config": cfg, "results": out},
                  fh, ensure_ascii=False, indent=1)
    ev.log("Đã lưu kết quả cục bộ. Cấu hình mặc định KHÔNG đổi; xem tiêu chí ở docs\\EVALUATION_PLAN.md §5.")
