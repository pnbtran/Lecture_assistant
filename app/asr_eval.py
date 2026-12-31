"""
asr_eval.py — đo chất lượng phiên âm trên các đoạn CÓ BẢN CHÉP TAY đã được người kiểm tra. Chạy trên máy, không gửi gì.

  python asr_eval.py new "<tệp trong data/lectures>" --start 30:00 --end 30:45 --cat short     tạo ca nháp để bạn chép tay
  python asr_eval.py list                                                                     xem các ca và trạng thái
  python asr_eval.py run [--only hien_tai,khong_vad] [--repeat 1]                              đo và lưu kết quả

Ca kiểm thử: data/eval/asr/*.json. Nghe đoạn đó, gõ đúng lời vào "text" (chỉ loại silence được để trống), điền "names",
"terms", "numbers", "anchors" nếu có, rồi đổi "status" thành "verified" và ghi tên bạn vào "checked_by".
WER, CER, tỷ lệ bỏ sót… CHỈ tính trên ca "verified". Ca nháp chỉ có số đo không cần đáp án. Ca không hợp lệ bị bỏ qua, kèm
lý do; tệp ca không bao giờ bị sửa.

Chưa kịp chép cả đoạn thì ghi vào "heard" những câu ngắn người nghe đã xác nhận: [{"t": giây, "text": "..."}]. Cột "nghe" là
tỷ lệ các câu đó có trong bản máy quanh đúng mốc giờ. Các câu này thường được chọn vì nghi bị mất, nên không thay cho WER.
"""
from __future__ import annotations

import offline  # noqa: F401

import argparse
import json
import math
import re
import statistics
import sys
import time
import unicodedata
from pathlib import Path

import integrity
import lecture_tool as lt
import quantities as qt

CATS = {"clear": "Giảng viên nói rõ", "far": "Nói xa micro", "overlap": "Nhiều người nói cùng lúc", "names": "Điểm danh, tên riêng",
        "terms": "Thuật ngữ", "numbers": "Công thức, số liệu", "short": "Lời ngắn dưới 3 giây", "silence": "Im lặng dài",
        "noise": "Ồn mạnh", "tail": "Cuối bản ghi"}
WORD = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+(?:-[^\W\d_]+)*")
NORM = 2          # phiên bản của words(). Đổi cách tách từ thì tăng số này: WER, CER giữa hai phiên bản không so được với nhau


def words(text: str) -> list[str]:
    """Từ và số để so. Số giữ dấu âm: «-3,7» = «минус 3,7» = -3.7, khác «+3,7» = 3.7. Số mũ: 10⁻³ = 10^-3 khác 10³."""
    t = qt.superscripts(unicodedata.normalize("NFC", text).lower().replace("ё", "е")).replace("\u2010", "-").replace("\u2011", "-")
    out, end = [], 0
    for m in WORD.finditer(t):
        w = m.group(0).replace(",", ".")
        if w[0].isdecimal() and qt.is_negative(t, m.start()):
            if out and out[-1] == "минус" and t[end:m.start()].isspace():
                out.pop()
            w = "-" + w
        out.append(w)
        end = m.end()
    return out


def align(ref: list, hyp: list) -> dict:
    """Căn hai chuỗi bằng khoảng cách Levenshtein. S thay, D thiếu, I thừa, N độ dài bản chép tay."""
    import numpy as np
    n, m = len(ref), len(hyp)
    ids: dict = {}
    r = np.array([ids.setdefault(x, len(ids)) for x in ref], dtype=np.int64)
    h = np.array([ids.setdefault(x, len(ids)) for x in hyp], dtype=np.int64)
    d = np.zeros((n + 1, m + 1), dtype=np.int32)
    ramp = np.arange(m + 1, dtype=np.int32)
    d[0] = ramp
    for i in range(1, n + 1):
        row = np.empty(m + 1, dtype=np.int32)
        row[0] = i
        row[1:] = np.minimum(d[i - 1, 1:] + 1, d[i - 1, :-1] + (h != r[i - 1]))
        d[i] = np.minimum.accumulate(row - ramp) + ramp          # cho phép thêm từ (đi ngang)
    s = dele = ins = 0
    i, j = n, m
    while i or j:
        if i and j and d[i, j] == d[i - 1, j - 1] + (r[i - 1] != h[j - 1]):
            s += int(r[i - 1] != h[j - 1])
            i, j = i - 1, j - 1
        elif i and d[i, j] == d[i - 1, j] + 1:
            dele, i = dele + 1, i - 1
        else:
            ins, j = ins + 1, j - 1
    return {"S": s, "D": dele, "I": ins, "N": n}


def hits(items: list[str], hyp: list[str]) -> tuple[int, int]:
    """Bao nhiêu mục (tên, thuật ngữ) xuất hiện nguyên dạng trong bản máy. Mỗi chỗ chỉ tính một lần."""
    left, ok, total = list(hyp), 0, 0
    for it in items:
        w = words(it)
        if not w:
            continue
        total += 1
        for i in range(len(left) - len(w) + 1):
            if left[i:i + len(w)] == w:
                left[i:i + len(w)] = [None] * len(w)
                ok += 1
                break
    return ok, total


def number_hits(items: list[str], hyp: str) -> tuple[int, int, int]:
    """(đúng, tổng, sai dấu) của các số liệu. So GIÁ TRỊ, DẤU và đơn vị (nếu mục có ghi), không so cách viết:
    «-25 кН» = «минус двадцать пять килоньютон». Đúng trị tuyệt đối mà sai dấu là SAI. Mỗi chỗ chỉ tính một lần."""
    read = lambda s: qt.quantities(s.replace("...", "…"), every=True)      # 10...15 мм = 10–15 мм
    have, plain, wants = read(hyp), [], []
    for it in items:
        w = read(it)
        wants.append(w) if w else plain.append(it)               # ngày, số mục 3.7.2: không phải số đo, so nguyên dạng
    ok, total = hits(plain, words(hyp))

    def take(w: list, sign: bool) -> bool:
        for i in range(len(have) - len(w) + 1):
            if all(h and h.power == q.power and (h.negative == q.negative or not sign)
                   and (h.dim == q.dim and h.same_value(q) if q.dim else h.same_number(q)) for q, h in zip(w, have[i:])):
                have[i:i + len(w)] = [None] * len(w)
                return True
        return False
    wants.sort(key=lambda w: (len(w), sum(q.dim is not None for q in w)), reverse=True)      # mục chặt nhất chọn chỗ trước
    wrong = [w for w in wants if not take(w, True)]
    return ok + len(wants) - len(wrong), total + len(wants), sum(take(w, False) for w in wrong)


def anchor_errors(anchors: list[dict], rows: list[dict]) -> list[float]:
    """|mốc chép tay − đầu đoạn máy chứa câu đó|, giây. Câu không có trong bản máy thì không tính (đã tính vào bỏ sót)."""
    out = []
    for a in anchors:
        w = words(str(a.get("text", "")))
        best = [abs(r["start"] - a["t"]) for r in rows for h in [words(r["text"])]
                if w and any(h[i:i + len(w)] == w for i in range(len(h) - len(w) + 1))]
        if best:
            out.append(min(best))
    return out


def heard_hits(items: list[dict], rows: list[dict], near: float = 5.0) -> tuple[int, int]:
    """Câu đã được người nghe xác nhận có nằm trong các đoạn máy quanh mốc đó (±5 giây) không."""
    ok = 0
    for it in items:
        text = " ".join(r["text"] for r in rows if r["start"] <= it["t"] + near and r["end"] >= it["t"] - near)
        ok += hits([it["text"]], words(text))[0]
    return ok, len(items)


def score(case: dict, rows: list[dict]) -> dict:
    """Số đếm thô của một ca, cộng dồn được giữa các ca."""
    shown = lt.clean_segments(rows)
    hyp = " ".join(s["text"] for s in shown)
    out = {"minutes": (case["end"] - case["start"]) / 60, "words": len(words(hyp)), "hidden": len(rows) - len(shown),
           "loops": sum("loop" in integrity.segment_flags(s) for s in shown), "heard": heard_hits(case.get("heard") or [], shown)}
    if not verified(case):
        return out
    ref_w, hyp_w = words(case["text"]), words(hyp)
    if case["cat"] == "silence":                              # im lặng đã xác nhận: mọi chữ máy ghi ra đều là bịa
        return {**out, "silent_minutes": out["minutes"], "silent_words": len(hyp_w)}
    c = align(list(" ".join(ref_w)), list(" ".join(hyp_w)))
    out.update(w=align(ref_w, hyp_w), c=c, anchors=anchor_errors(case.get("anchors") or [], shown))
    for k in ("names", "terms"):
        out[k] = hits(case.get(k) or [], hyp_w)
    ok, total, flipped = number_hits(case.get("numbers") or [], hyp)
    return {**out, "numbers": (ok, total), "sign_errors": flipped}


def summarize(rows: list[dict]) -> dict:
    """Gộp nhiều ca: chia tổng cho tổng, không lấy trung bình của các tỷ lệ. None = không có dữ liệu để tính."""
    div = lambda a, b: round(a / b, 4) if b else None
    tot = lambda part, k: sum(r[part][k] for r in rows if part in r)
    n = tot("w", "N")
    err = [x for r in rows for x in r.get("anchors", [])]
    out = {"cases": len(rows), "verified_words": n,
           "wer": div(tot("w", "S") + tot("w", "D") + tot("w", "I"), n),
           "cer": div(tot("c", "S") + tot("c", "D") + tot("c", "I"), tot("c", "N")),
           "omission": div(tot("w", "D"), n), "insertion": div(tot("w", "I"), n),
           "silent_words_per_min": div(sum(r.get("silent_words", 0) for r in rows), sum(r.get("silent_minutes", 0) for r in rows)),
           "timestamp_error_median_s": round(statistics.median(err), 2) if err else None,
           "hidden": sum(r["hidden"] for r in rows), "loops": sum(r["loops"] for r in rows),
           "words_per_min": div(sum(r["words"] for r in rows), sum(r["minutes"] for r in rows))}
    for k in ("names", "terms", "numbers", "heard"):
        out[k + "_accuracy"] = div(sum(r[k][0] for r in rows if k in r), sum(r[k][1] for r in rows if k in r))
    out["numbers_sign_errors"] = None if out["numbers_accuracy"] is None else sum(r.get("sign_errors", 0) for r in rows)
    return out


def problem(case) -> str:
    """Vì sao ca này không dùng được, "" nếu dùng được. Chỉ kiểm tra, không sửa."""
    if not isinstance(case, dict):
        return "tệp không chứa một ca"
    num = lambda x: type(x) in (int, float) and math.isfinite(x)
    many = lambda k, ok: case.get(k) is None or isinstance(case[k], list) and all(map(ok, case[k]))
    if not isinstance(case.get("cat"), str) or case["cat"] not in CATS:
        return "cat phải là một trong: " + ", ".join(CATS)
    if not (num(case.get("start")) and num(case.get("end")) and 0 <= case["start"] < case["end"]):
        return "start, end phải là số giây, 0 ≤ start < end"
    if case.get("status") not in ("draft", "verified"):
        return "status phải là draft hoặc verified"
    if not isinstance(case.get("text"), str):
        return "text phải là chữ"
    for k in ("names", "terms", "numbers"):
        if not many(k, lambda x: isinstance(x, str)):
            return k + " phải là danh sách chữ"
    for k in ("anchors", "heard"):
        if not many(k, lambda x: isinstance(x, dict) and num(x.get("t")) and isinstance(x.get("text"), str)):
            return k + ' phải là danh sách {"t": giây, "text": chữ}'
    if case["status"] == "draft":
        return ""
    if not isinstance(case.get("checked_by"), str) or not case["checked_by"].strip():
        return "status là verified nhưng checked_by trống"
    if case["cat"] == "silence":
        return "loại silence nhưng text có chữ: đổi cat hoặc xoá chữ" if words(case["text"]) else ""
    return "" if words(case["text"]) else "text trống: chỉ loại silence được để trống"


def verified(case: dict) -> bool:
    return not problem(case) and case["status"] == "verified"


def folder(data: Path) -> Path:
    return data / "eval" / "asr"


def load_cases(data: Path) -> list[dict]:
    """Mọi ca, kể cả ca hỏng. "problem" nêu lý do không dùng được, "" nếu dùng được."""
    out = []
    for p in sorted(folder(data).glob("*.json")):
        c = {}
        try:
            c = json.loads(p.read_text("utf-8-sig"))              # Notepad có thể lưu kèm BOM
            why = problem(c)
            if not why:
                source(data, c.get("audio"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            why = "không đọc được tệp JSON"
        except ValueError as e:
            why = str(e)
        out.append({**(c if isinstance(c, dict) else {}), "id": p.stem, "problem": why})
    return out


def seconds(text: str) -> float:
    t = 0.0
    for part in text.split(":"):
        t = t * 60 + float(part)
    return t


def source(data: Path, rel: str) -> Path:
    if not isinstance(rel, str) or not rel:
        raise ValueError("Thiếu audio: đường dẫn ghi âm trong data/lectures")
    root = (data / "lectures").resolve()
    p = (root / rel).resolve()
    if not p.is_relative_to(root) or not p.is_file():
        raise ValueError("Ghi âm phải nằm trong data/lectures")
    return p


def new_case(data: Path, rel: str, start: float, end: float, cat: str) -> Path:
    source(data, rel)
    if cat not in CATS or not 0 <= start < end:
        raise ValueError("Loại ca hoặc mốc giờ không hợp lệ")
    folder(data).mkdir(parents=True, exist_ok=True)
    n = 1
    while (p := folder(data) / f"{cat}-{n:02d}.json").exists():
        n += 1
    integrity.write_json(p, {"audio": rel.replace("\\", "/"), "start": start, "end": end, "cat": cat, "status": "draft",
                             "checked_by": "", "text": "", "names": [], "terms": [], "numbers": [], "anchors": [], "heard": []})
    return p


def run(data: Path, names: list[str], repeat: int = 1, log=print) -> dict:
    import retranscribe as rt
    import runinfo
    cases = load_cases(data)
    if not cases:
        raise SystemExit("Chưa có ca nào trong data/eval/asr. Tạo bằng lệnh new.")
    excluded = [{"case": c["id"], "reason": c["problem"]} for c in cases if c["problem"]]
    cases = [c for c in cases if not c["problem"]]
    if not cases:
        raise SystemExit("\n".join(["Không có ca nào dùng được trong data/eval/asr."] + skipped(excluded)))
    rt.free_gpu()
    args, rows, wavs, warm = rt.default_args(), [], {}, False
    with runinfo.ResourceMonitor() as mon:
        model, device = lt.get_model(args)
        for i, c in enumerate(cases, 1):
            if c["audio"] not in wavs:
                wavs = {c["audio"]: rt.load_audio(source(data, c["audio"]))[1]}     # chỉ giữ một bản ghi trong RAM
            length = len(wavs[c["audio"]]) / rt.SR
            if c["end"] > length + 1:
                excluded.append({"case": c["id"], "reason": f"end vượt quá độ dài bản ghi ({length:.0f} giây)"})
                continue
            if not warm:                                      # chạy nháp một lượt, không tính giờ: lần đầu luôn chậm hơn
                rt.compare(model, wavs[c["audio"]], c["start"], c["end"], names[:1])
                warm = True
            for rep in range(repeat):
                for name in names:
                    before, mon.peak_vram = mon.peak_vram, None               # đỉnh VRAM riêng của lượt này
                    got = rt.compare(model, wavs[c["audio"]], c["start"], c["end"], [name])[0]
                    vram = max((x for x in (mon.peak_vram, runinfo.gpu_used_mb()) if x is not None), default=None)
                    mon.peak_vram = max((x for x in (before, vram) if x is not None), default=None)
                    if got.get("skipped") or got.get("error"):
                        log(f"  ca {i} · {got['label']}: {got.get('skipped') or 'lỗi ' + got['error']}")
                        continue
                    rows.append({"case": c["id"], "cat": c["cat"], "variant": got["variant"], "repeat": rep,
                                 "seconds": got["seconds"], "vram_mb": vram, "rows": got["rows"], **score(c, got["rows"])})
            log(f"  xong ca {i}/{len(cases)}")
        model = None
    rt.release()
    cases = [c for c in cases if c["id"] not in {x["case"] for x in excluded}]
    done = [n for n in names if any(r["variant"] == n for r in rows)]
    common = set.intersection(*({r["case"] for r in rows if r["variant"] == n} for n in done)) if done else set()
    result = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "device": device, "git": runinfo.git_info(), "repeat": repeat,
              "normalization": NORM, "verified_cases": sum(map(verified, cases)), "cases": len(cases), "excluded": excluded,
              "peak_ram_mb": mon.peak_ram, "peak_vram_mb": mon.peak_vram, "vram_before_mb": mon.vram_base, "summary": {}, "rows": rows}
    for n in done:
        mine = [r for r in rows if r["variant"] == n]
        fair = [r for r in mine if r["case"] in common]             # so công bằng: chỉ các ca mọi cấu hình đều chạy được
        result["summary"][n] = {**summarize(fair), "rtf": round(sum(r["seconds"] for r in fair) / (60 * sum(r["minutes"] for r in fair)), 4) if fair else None,
                                "by_cat": {k: summarize([r for r in mine if r["cat"] == k]) for k in CATS if any(r["cat"] == k for r in mine)}}
    out = data / "eval" / "results" / time.strftime("asr-%Y%m%d-%H%M%S.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    integrity.write_json(out, result)
    return result


COLS = (("wer", "WER"), ("cer", "CER"), ("omission", "sót"), ("insertion", "thừa"), ("names_accuracy", "tên"),
        ("terms_accuracy", "t.ngữ"), ("numbers_accuracy", "số"), ("numbers_sign_errors", "s.dấu"), ("timestamp_error_median_s", "lệch"), ("heard_accuracy", "nghe"), ("rtf", "RTF"),
        ("words_per_min", "từ/ph"), ("hidden", "ẩn"), ("loops", "lặp"))


def short(x) -> str:
    return "-" if x is None else f"{x:.3f}" if 0 < x < 1 else f"{x:.3g}"


def skipped(excluded: list[dict]) -> list[str]:
    head = [f"Bỏ qua {len(excluded)} ca không hợp lệ (tệp ca được giữ nguyên):"] if excluded else []
    return head + [f"  {x['case']}: {x['reason']}" for x in excluded]


def table(result: dict) -> str:
    L = [f"{result['verified_cases']}/{result['cases']} ca có bản chép tay đã kiểm tra. '-' = chưa đủ dữ liệu để tính. "
         f"Chuẩn hoá chữ v{result['normalization']}: không so WER, CER với kết quả của phiên bản khác.", *skipped(result["excluded"]),
         f"{'':12s}" + "".join(f"{t:>6s}" for _, t in COLS)]
    for n, s in result["summary"].items():
        L.append(f"{n:12s}" + "".join(f"{short(s[k]):>6s}" for k, _ in COLS))
    ram, vram = result["peak_ram_mb"], result["peak_vram_mb"]
    L.append(f"Đỉnh RAM: {round(ram) if ram else '-'} MB · đỉnh VRAM toàn GPU: {round(vram) if vram else '-'} MB")
    return "\n".join(L)


def main() -> None:
    import rag
    ap = argparse.ArgumentParser(description="Đo chất lượng phiên âm trên đoạn có bản chép tay")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new")
    p.add_argument("audio", help="đường dẫn trong data/lectures, vd info/bai.m4a")
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--cat", required=True, choices=list(CATS))
    sub.add_parser("list")
    p = sub.add_parser("run")
    p.add_argument("--only", default="")
    p.add_argument("--repeat", type=int, default=1)
    a = ap.parse_args()
    data = rag.default_data_dir()
    if a.cmd == "new":
        print("Đã tạo ca nháp:", new_case(data, a.audio, seconds(a.start), seconds(a.end), a.cat).name)
    elif a.cmd == "list":
        cases = load_cases(data)
        good = [c for c in cases if not c["problem"]]
        for c in good:
            print(f"{c['id']:14s} {CATS[c['cat']]:28s} {lt.fmt_ts(c['start'])}–{lt.fmt_ts(c['end'])}  {'đã kiểm tra' if verified(c) else 'NHÁP'}")
        for line in skipped([{"case": c["id"], "reason": c["problem"]} for c in cases if c["problem"]]):
            print(line)
        print("Loại chưa có ca nào:", ", ".join(v for k, v in CATS.items() if k not in {c["cat"] for c in good}) or "không")
    else:
        import retranscribe
        names = [x.strip() for x in a.only.split(",") if x.strip()] or list(retranscribe.VARIANTS)
        if set(names) - set(retranscribe.VARIANTS):
            raise SystemExit("Cấu hình có sẵn: " + ", ".join(retranscribe.VARIANTS))
        print(table(run(data, names, max(1, a.repeat))))
        print("Đã lưu kết quả trong data/eval/results.")


if __name__ == "__main__":
    for _st in (sys.stdout, sys.stderr):
        _st.reconfigure(encoding="utf-8", errors="replace")
    main()
