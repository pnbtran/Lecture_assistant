"""
exam.py — bộ ôn thi theo môn từ chính bài giảng đã ghi âm (câu hỏi + đáp án + phút thầy nói).

  & $env:RA_PYTHON exam.py динамика             tạo / cập nhật bộ ôn thi môn динамика
  & $env:RA_PYTHON exam.py динамика --per 3     tối đa 3 câu cho mỗi ~10 phút bài giảng (mặc định 2)
  (hoặc bấm đúp on_thi.bat, hoặc nút "Tạo bộ ôn thi" trên web — dùng môn đang chọn)

Hai nguồn câu hỏi:
  1. Tự sinh: mỗi ~10 phút lời giảng -> Qwen đặt câu hỏi kiểu вопрос билета + đáp án ngắn (tiếng Việt, giữ thuật ngữ Nga)
     + CÂU GỐC chép nguyên văn từ bản phiên âm. Code kiểm tra câu gốc có thật trong đoạn đó, rồi gắn đúng phút.
     Câu không dẫn được câu gốc bị bỏ. Đoạn chỉ nói chuyện tổ chức (lịch thi, bài tập) không ra câu hỏi.
  2. Câu hỏi thi THẬT (nếu có): data\\exam\\<môn>.txt, mỗi dòng một câu (vd danh sách вопросы к экзамену thầy phát).
     Mỗi câu được trả lời bằng hỏi đáp có trích dẫn (chỉ trong môn đó) + kiểm tra chéo.

Kết quả: data\\exam\\<môn>_on_thi.html (thẻ lật, mở trên điện thoại được — gửi file qua Telegram/Zalo),
         <môn>_on_thi.tsv (Anki: File → Import, trường 1 = mặt trước, 2 = mặt sau), <môn>_on_thi.md.
Làm tiếp được: kết quả từng đoạn lưu trong data\\exam\\<môn>.cache.json — thêm bài mới chỉ sinh câu cho bài mới.
"""
from __future__ import annotations

import argparse
import hashlib
import html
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
import lecture_dates  # noqa: E402
import lecture_tool as lt  # noqa: E402
import progress  # noqa: E402
import rag  # noqa: E402
import verification  # noqa: E402

PROMPT_VERSION = 2
CARD_PROMPT = """\
You prepare exam review cards for a Vietnamese master's student from a Russian university lecture on "{subject}".
Below is a TRANSCRIPT fragment (automatic speech recognition — it contains recognition errors) of the lecture
"{doc}", {t0}–{t1}.

Write up to {n} exam-style questions about the most important things TAUGHT in this fragment (definitions, formulas,
methods, assumptions, conditions, conclusions, how to solve a type of problem). Skip organisational talk (exam dates,
homework, attendance, jokes). If the fragment has no teachable content, return {{"cards": []}}.
For each card:
- "q_ru": the question in Russian, as it would be written in an exam ticket (вопрос билета);
- "q_vi": the same question in Vietnamese;
- "a_vi": the answer in 2-5 sentences in Vietnamese, using ONLY this fragment; key Russian terms in
  parentheses in CYRILLIC letters, never transliterated; interpret obvious recognition errors silently, do not mention them;
  write a formula (LaTeX between $…$) ONLY if the lecturer states it completely, otherwise describe the result in words;
  in dictated formulas "X на Y" means X divided by Y; never contradict the quote; use the lecturer's own symbols;
- "quote": 8-30 consecutive words copied EXACTLY from the transcript (keep its recognition errors) that support the answer.
Return ONLY JSON: {{"cards": [{{"q_ru": "...", "q_vi": "...", "a_vi": "...", "quote": "..."}}]}}

TRANSCRIPT:
{text}
"""


def log(msg: str = "") -> None:
    print(msg, flush=True)


def windows(chunks: list[dict], max_sec: float = 600, max_chars: int = 5000) -> list[dict]:
    """Ghép các đoạn bài giảng liền nhau của cùng một bài thành cửa sổ ~10 phút."""
    out, cur = [], None
    for c in chunks:
        if cur and (c["doc"] != cur["doc"] or c["end"] - cur["start"] > max_sec or len(cur["text"]) > max_chars):
            out.append(cur)
            cur = None
        if cur is None:
            cur = {"doc": c["doc"], "start": c["start"], "end": c["end"], "text": c["text"], "parts": [c]}
        else:
            cur["end"] = c["end"]
            cur["text"] += " " + c["text"]
            cur["parts"].append(c)
    if cur:
        out.append(cur)
    return out


def quote_time(quote: str, w: dict) -> float:
    for c in w["parts"]:
        if rag.quote_found(quote, [c["text"]]):
            return float(c["start"])
    return float(w["start"])


def _sim(a: str, b: str) -> float:
    import difflib
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def window_id(w: dict, per: int) -> str:
    return hashlib.sha1(f"{PROMPT_VERSION}|{per}|{w['doc']}|{w['text']}".encode("utf-8")).hexdigest()[:16]


def gen_cards(subject: str, chunks: list[dict], per: int, cache: dict, cache_p: Path, keep: list[dict] = ()) -> list[dict]:
    """keep = thẻ người học đang có: giữ nguyên hết, câu mới trùng ý với chúng thì bỏ."""
    ws = windows(chunks)
    cards = []
    t0 = time.time()
    n_new = 0
    for i, w in enumerate(ws, 1):
        progress.report("cards", i, len(ws))
        if len(w["text"]) < 600:
            continue
        key = window_id(w, per)
        if key not in cache:
            n_new += 1
            log(f"[{i}/{len(ws)}] {lt.fmt_ts(w['start'])}–{lt.fmt_ts(w['end'])}")
            prompt = CARD_PROMPT.format(subject=subject, doc=w["doc"], t0=lt.fmt_ts(w["start"]),
                                        t1=lt.fmt_ts(w["end"]), n=per, text=w["text"][:6000])
            try:
                d = lt.parse_json(rag.ollama_generate(prompt, json_mode=True, temperature=0.2, max_tokens=1500))
            except SystemExit:
                raise
            except Exception as e:
                log(f"    lỗi: {type(e).__name__}")
                continue
            got = []
            for c in (d.get("cards") if isinstance(d, dict) else None) or []:
                if not isinstance(c, dict) or not c.get("q_ru") or not c.get("a_vi"):
                    continue
                q = str(c.get("quote") or "")
                if not rag.quote_found(q, [w["text"]]):
                    continue                               # không dẫn được câu gốc -> bỏ
                got.append({"q_ru": str(c["q_ru"]).strip(), "q_vi": str(c.get("q_vi") or "").strip(),
                            "a_vi": str(c["a_vi"]).strip(), "quote": q.strip(), "doc": w["doc"],
                            "t": quote_time(q, w)})
            cache[key] = got
            if n_new % 3 == 0:
                _save(cache_p, cache)
            el = time.time() - t0
            log(f"    {len(got)} thẻ" + (f" · còn ~{int(el / n_new * (len(ws) - i) / 60) + 1} phút" if n_new >= 2 else ""))
        cards += cache[key]
    _save(cache_p, cache)
    # bỏ câu trùng (cùng ý hỏi ở hai bài / hai đoạn)
    uniq = list(keep)
    for c in cards:
        if any(_sim(c["q_ru"], u["q_ru"]) > 0.85 for u in uniq):
            continue
        at = next((i for i, u in enumerate(uniq) if keep and u["t"] > c["t"]), len(uniq))     # chen theo giờ, thẻ cũ giữ thứ tự
        uniq.insert(at, c)
    return uniq


def ticket_cards(subject_folder: str, questions: list[str], idx: Path, cache: dict, cache_p: Path) -> list[dict]:
    out = []
    for i, q in enumerate(questions, 1):
        key = "T|" + hashlib.sha1(q.encode("utf-8")).hexdigest()[:16]
        if key not in cache:
            log(f"[câu thi {i}/{len(questions)}]")
            try:
                res = rag.answer(idx, q, k=8, lang="vi", subject=subject_folder, check=True)
            except SystemExit:
                raise
            except Exception as e:
                log(f"    lỗi: {type(e).__name__}")
                continue
            used = set(res.get("used") or [])
            srcs = [rag.cite_label(h) for n, h in enumerate(res.get("hits", []), 1) if n in used]
            cl = res.get("claims") or []
            ok = sum(c.get("verdict") == "supported" for c in cl)
            cache[key] = {"q_ru": q, "q_vi": "", "a_vi": res.get("answer", ""), "quote": "",
                          "sources": srcs, "check": f"{ok}/{len(cl)} câu có nguồn xác nhận" if cl else "", "ticket": True}
            _save(cache_p, cache)
        out.append(cache[key])
    return out


def _save(p: Path, obj) -> None:
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), "utf-8")
    tmp.replace(p)


def card_src(c: dict) -> str:
    if c.get("ticket"):
        return "; ".join(c.get("sources") or []) + (f" · {c['check']}" if c.get("check") else "")
    return f"{c['doc']} · {lt.fmt_ts(c['t'])}"


def with_warnings(cards: list[dict], chunks: list[dict]) -> list[dict]:
    """Bản sao của thẻ tự sinh kèm cảnh báo số liệu (không ghi vào cache, không bỏ hay sửa thẻ nào)."""
    by_doc: dict[str, list[dict]] = {}
    for c in chunks:
        by_doc.setdefault(c["doc"], []).append(c)
    out = []
    for c in cards:
        near = " ".join(x["text"] for x in by_doc.get(c["doc"], []) if x["end"] >= c["t"] - 60 and x["start"] <= c["t"] + 180)
        out.append(c | {"warn": verification.quantity_warning(verification.check_quantities(c["a_vi"], c["quote"], near))})
    return out


def write_outputs(ed: Path, subj: str, cards: list[dict]) -> Path:
    if not subj or Path(subj).name != subj or subj in (".", "..") or ":" in subj:
        raise ValueError("Tên môn không hợp lệ")
    e = html.escape
    md = [f"# Ôn thi — {subj} ({len(cards)} câu, {time.strftime('%d.%m.%Y')})\n"]
    tsv = []
    for i, c in enumerate(cards, 1):
        md.append(f"## {i}. {c['q_ru']}\n" + (f"_{c['q_vi']}_\n" if c.get("q_vi") else "")
                  + f"\n{c['a_vi']}\n\n> Nguồn: {card_src(c)}" + (f" — «{c['quote']}»" if c.get("quote") else "")
                  + "".join(f"\n>\n> ⚠ {w}" for w in c.get("warn", [])) + "\n")
        front = e(c["q_ru"]) + (f"<br><i>{e(c['q_vi'])}</i>" if c.get("q_vi") else "")
        back = e(c["a_vi"]).replace("\n", "<br>") + f"<br><small>{e(card_src(c))}</small>" \
            + "".join(f"<br><small>⚠ {e(w)}</small>" for w in c.get("warn", []))
        def cell(value):
            value = " ".join(value.split())
            return "'" + value if value.startswith(("=", "+", "-", "@")) else value
        tsv.append("\t".join(map(cell, (front, back, subj))))
    (ed / f"{subj}_on_thi.md").write_text("\n".join(md), "utf-8")
    (ed / f"{subj}_on_thi.tsv").write_text("\n".join(tsv) + "\n", "utf-8")
    data = json.dumps([{"q": c["q_ru"], "qv": c.get("q_vi", ""), "a": c["a_vi"], "s": card_src(c),
                        "quote": c.get("quote", ""), "w": c.get("warn", []), "ticket": bool(c.get("ticket"))} for c in cards],
                      ensure_ascii=False).replace("</", "<\\/")
    page = f"""<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ôn thi — {e(subj)}</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<style>body{{font:17px/1.55 system-ui,sans-serif;margin:0;background:#f7f6f3;color:#1f1e1c}}.top{{padding:12px 16px;background:#fff;border-bottom:1px solid #e4e1da;position:sticky;top:0}}
.card{{background:#fff;margin:16px;padding:18px;border-radius:14px;border:1px solid #e4e1da;min-height:180px}}.q{{font-weight:600;font-size:19px}}.qv{{color:#666;font-style:italic;margin-top:6px}}
.a{{margin-top:14px;white-space:pre-wrap}}.s{{color:#777;font-size:13px;margin-top:10px}}.quote{{color:#25603a;font-size:13px;margin-top:6px}}.w{{color:#8a5a00;font-size:13px;margin-top:6px}}
.bar{{display:flex;gap:8px;margin:0 16px 24px}}button{{font:inherit;flex:1;padding:12px;border-radius:10px;border:1px solid #ccc;background:#fff}}
button.y{{background:#1f1e1c;color:#fff}}.hint{{color:#999;text-align:center;margin-top:30px}}label{{font-size:14px}}</style></head><body>
<div class="top"><b>Ôn thi — {e(subj)}</b> · <span id="cnt"></span> · <label><input type="checkbox" id="only" checked> chỉ câu chưa nhớ</label>
<label><input type="checkbox" id="tk"> chỉ câu thi thật</label></div>
<div class="card" id="c"></div><div class="bar"><button id="no">Chưa nhớ</button><button class="y" id="yes">Đã nhớ</button></div>
<script>
const D={data};const S=Object.create(null);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c]));
let deck=[],i=0,shown=false;
function build(){{deck=D.filter(x=>(!document.getElementById("only").checked||!(S[x.q]>=2))&&(!document.getElementById("tk").checked||x.ticket));
 for(let k=deck.length-1;k>0;k--){{const j=Math.floor(Math.random()*(k+1));[deck[k],deck[j]]=[deck[j],deck[k]]}}i=0;shown=false;draw()}}
function draw(){{const c=document.getElementById("c");document.getElementById("cnt").textContent=`${{D.filter(x=>S[x.q]>=2).length}}/${{D.length}} đã nhớ`;
 if(!deck.length){{c.innerHTML='<div class="hint">Đã nhớ hết. Bỏ tick “chỉ câu chưa nhớ” để ôn lại.</div>';return}}
 const x=deck[i%deck.length];c.innerHTML=`<div class="q">${{esc(x.q)}}</div>`+(x.qv?`<div class="qv">${{esc(x.qv)}}</div>`:"")+
  (shown?`<div class="a">${{esc(x.a)}}</div><div class="s">${{esc(x.s)}}</div>`+(x.quote?`<div class="quote">«${{esc(x.quote)}}»</div>`:"")+(x.w||[]).map(w=>`<div class="w">⚠ ${{esc(w)}}</div>`).join(""):`<div class="hint">Chạm để xem đáp án</div>`);
}}
function mark(ok){{if(!deck.length)return;const x=deck[i%deck.length];S[x.q]=ok?(S[x.q]||0)+1:0;
 if(ok&&S[x.q]>=2&&document.getElementById("only").checked)deck.splice(i%deck.length,1);else i++;shown=false;draw()}}
document.getElementById("c").onclick=()=>{{shown=!shown;draw()}};document.getElementById("yes").onclick=()=>mark(true);
document.getElementById("no").onclick=()=>mark(false);document.getElementById("only").onchange=build;document.getElementById("tk").onchange=build;
addEventListener("load",build);
</script></body></html>"""
    hp = ed / f"{subj}_on_thi.html"
    hp.write_text(page, "utf-8")
    return hp


def run(subject_folder: str, per: int = 2, data: Path | None = None, idx: Path | None = None) -> Path:
    if not subject_folder or Path(subject_folder).name != subject_folder or subject_folder in (".", "..") or ":" in subject_folder:
        raise ValueError("Tên môn không hợp lệ")
    data = data or rag.default_data_dir()
    idx = idx or rag.default_index_dir(data)
    loaded = rag.load_index_cached(idx)
    if not loaded:
        raise SystemExit("Chưa có chỉ mục — bấm “Cập nhật chỉ mục” trước.")
    _, chunks, _ = loaded
    names = rag.excluded_names(data)                     # có hiệu lực ngay cả khi chưa dựng lại chỉ mục
    lec = [c for c in chunks if c["kind"] == "lecture" and rag.subject_of(c.get("file", "")) == subject_folder
           and not (names and rag.matched_exclusion(names, c.get("file", "")))]
    if not lec:
        subs = sorted({rag.subject_of(c.get("file", "")) for c in chunks if c["kind"] == "lecture"} - {""})
        raise SystemExit(f"Không có bài giảng nào của môn '{subject_folder}'. Các môn có: {', '.join(subs)}")
    dates = lecture_dates.book(data)
    lec.sort(key=lambda c: (str(dates.date(c["doc"], c.get("file", "")) or ""), c["doc"], c["start"]))
    rag.check_ollama()
    ed = data / "exam"
    ed.mkdir(parents=True, exist_ok=True)
    cache_p = ed / f"{subject_folder}.cache.json"
    try:
        cache = json.loads(cache_p.read_text("utf-8")) if cache_p.exists() else {}
    except Exception:
        cache = {}
    subj_ru = lt.subject_name(subject_folder, data)
    log(f"{len({c['doc'] for c in lec})} bài, {len(lec)} đoạn lời giảng")
    qf = ed / f"{subject_folder}.txt"
    tickets = []
    if qf.exists():
        qs = [x.strip(" \t-•0123456789.)") for x in qf.read_text("utf-8-sig").splitlines()]
        qs = [x for x in qs if len(x) > 8 and not x.startswith("#")]
        log(f"Câu hỏi thi thật: {len(qs)}")
        tickets = ticket_cards(subject_folder, qs, idx, cache, cache_p)
    cards = gen_cards(subj_ru, lec, per, cache, cache_p)
    hp = write_outputs(ed, subject_folder, tickets + with_warnings(cards, lec))
    log(f"\nXong: {len(tickets)} câu thi thật + {len(cards)} câu tự sinh. "
        "Mở data\\exam: tệp .html để học, .tsv cho Anki, .md để đọc.")
    return hp


def main() -> None:
    ap = argparse.ArgumentParser(description="Bộ ôn thi theo môn từ bài giảng đã ghi âm")
    ap.add_argument("subject", help="tên thư mục môn trong data\\lectures (vd динамика)")
    ap.add_argument("--per", type=int, default=2, help="số câu tối đa cho mỗi ~10 phút bài giảng")
    a = ap.parse_args()
    run(a.subject, a.per)


if __name__ == "__main__":
    main()
