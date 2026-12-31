"""
assignments.py — phát hiện, phân loại và theo dõi YÊU CẦU CỦA GIẢNG VIÊN từ bản phiên âm tiếng Nga (v2.15).

  & $env:RA_PYTHON assignments.py scan                 quét mọi bài đã phiên âm (luật, không gọi model, vài giây)
  & $env:RA_PYTHON assignments.py scan --subject динамика
  & $env:RA_PYTHON assignments.py list [--subject X] [--status pending|confirmed|rejected|edited] [--open]
  & $env:RA_PYTHON assignments.py dates                bảng ngày bài giảng + mâu thuẫn tên file / metadata
  & $env:RA_PYTHON assignments.py export --md FILE     xuất Markdown (file mới trong data\\assignments\\exports nếu không ghi FILE)
  & $env:RA_PYTHON assignments.py export --ics FILE    xuất lịch ICS cục bộ (chỉ nhiệm vụ đã xác nhận có hạn cụ thể)
  & $env:RA_PYTHON assignments.py eval                 Precision / Recall / F1 trên các bài bạn đã duyệt xong

Nguyên tắc (không thương lượng):
  * Không tạo hạn giả: hạn chỉ được quy đổi từ NGÀY BÀI GIẢNG (lecture_dates.py), không bao giờ từ "hôm nay";
    "к следующему занятию" chỉ thành ngày khi có data\\schedule.json; ngày bài mâu thuẫn -> không quy đổi.
  * Suy luận không thành yêu cầu chính thức: mọi phát hiện có evidence_status + confidence và ở trạng thái `pending`
    cho tới khi BẠN xác nhận. Không tự đánh dấu hoàn thành, không gửi email, không tạo sự kiện lịch bên ngoài.
  * Không ghi đè nhiệm vụ bạn đã xác nhận / sửa / từ chối: lần quét sau chỉ ghi thêm sự kiện vào lịch sử.
  * Dữ liệu: data\\assignments\\assignments.db (SQLite, riêng tư, không đưa vào Git); sao lưu trước mỗi lần ghi.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import re
import sqlite3
import sys
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))

from assignment_rules import (
    CATEGORY_VI, OBLIGATION_VI, R, Deadline, Detection, classify_unit, detect, merge_adjacent,
    norm, ord_day, resolve_deadline,
)

DETECTOR_VERSION = "rules-1"
SCHEMA_VERSION = 1

# --------------------------------------------------------------------------- #
# 4. Mô tả tiếng Việt (mẫu cố định; LLM cục bộ là tuỳ chọn)
# --------------------------------------------------------------------------- #

def describe_vi(d: Detection) -> tuple[str, str]:
    """(tiêu đề, mô tả). Mẫu từ loại + tham chiếu + hạn; câu gốc tiếng Nga luôn kèm bên cạnh để bạn tự đối chiếu."""
    ref = "" if d.ref in ("консультация", "экзамен", "зачет") else d.ref
    title = CATEGORY_VI[d.category] + (f": {ref}" if ref else "")
    bits = [f"{CATEGORY_VI[d.category]} ({OBLIGATION_VI[d.obligation]})"]
    if d.ref:
        bits.append(f"liên quan «{d.ref}»")
    if d.deadline.date:
        when = d.deadline.date.strftime("%d.%m.%Y")
        if d.deadline.precision == "week" and d.deadline.end:
            when = f"tuần {d.deadline.date.strftime('%d.%m')}–{d.deadline.end.strftime('%d.%m.%Y')}"
        bits.append(f"hạn: {when} (từ «{d.deadline.raw}»)")
    elif d.deadline.raw:
        bits.append(f"hạn gốc «{d.deadline.raw}» — {d.deadline.basis}")
    if d.added:
        bits.append("có vẻ là yêu cầu bổ sung")
    return title, "; ".join(bits) + ". Mô tả tự động theo luật — đối chiếu câu gốc."


DESCRIBE_PROMPT = """\
Translate this Russian lecturer instruction into ONE short Vietnamese sentence describing what the student must do.
Do not add any deadline, number or detail that is not in the Russian text. Return ONLY JSON: {{"vi": "..."}}
RUSSIAN: {quote}
"""


def describe_llm(quote: str, generate=None) -> str | None:
    """Mô tả bằng model CỤC BỘ (Ollama 127.0.0.1) — tuỳ chọn `--llm`. Lỗi -> None (giữ mẫu cố định)."""
    import lecture_tool as lt
    import rag
    generate = generate or (lambda p: rag.ollama_generate(p, json_mode=True, temperature=0.0, max_tokens=200))
    try:
        d = lt.parse_json(generate(DESCRIBE_PROMPT.format(quote=quote[:1200])))
        v = str(d.get("vi") or "").strip() if isinstance(d, dict) else ""
        return v[:400] or None
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# 5. Kho SQLite
# --------------------------------------------------------------------------- #

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS tasks(
  id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE, origin TEXT NOT NULL,
  subject TEXT, lecture_id TEXT, lecture_date TEXT, lecture_date_basis TEXT,
  title TEXT, description_vi TEXT, description_source TEXT, quote_ru TEXT, context_ru TEXT,
  ts_start REAL, ts_end REAL, source_doc TEXT, speaker_role TEXT,
  category TEXT, obligation TEXT, ref TEXT,
  deadline_raw TEXT, deadline_date TEXT, deadline_end TEXT, deadline_precision TEXT, deadline_basis TEXT,
  evidence_status TEXT, confidence REAL, flags TEXT,
  user_status TEXT NOT NULL DEFAULT 'pending', completion TEXT NOT NULL DEFAULT 'open',
  detector_version TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, time TEXT, kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS links(a TEXT, b TEXT, relation TEXT, detail TEXT, created_at TEXT, UNIQUE(a, b, relation));
CREATE TABLE IF NOT EXISTS reviewed_lectures(lecture_id TEXT PRIMARY KEY, reviewed_at TEXT);
CREATE INDEX IF NOT EXISTS ix_tasks_subject ON tasks(subject);
CREATE INDEX IF NOT EXISTS ix_events_task ON events(task_id);
"""
USER_LOCKED = ("confirmed", "edited", "rejected")
EDITABLE = {"title", "description_vi", "deadline_date", "obligation", "category", "subject"}
STATUSES = ("pending", "confirmed", "rejected", "edited")


def db_path(data: Path) -> Path:
    return data / "assignments" / "assignments.db"


def now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def connect(data: Path) -> sqlite3.Connection:
    p = db_path(data)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p), timeout=30)
    try:                                  # lỗi khi khởi tạo -> đóng kết nối trước khi ném lỗi (không để khoá tệp)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        # Kiểm tra trước DDL: một phiên bản cũ không được tạo bảng trong DB mới hơn.
        cur = None
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone():
            cur = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            if cur is not None and int(cur[0]) > SCHEMA_VERSION:
                raise RuntimeError("assignments.db do phiên bản mới hơn tạo — không ghi để tránh hỏng dữ liệu")
        con.executescript(SCHEMA)
        if cur is None:
            con.execute("INSERT INTO meta VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))
            con.commit()
    except BaseException:
        con.close()
        raise
    return con


def backup(data: Path, keep: int = 10) -> Path | None:
    """Sao lưu nhất quán (sqlite backup API) trước khi ghi; giữ `keep` bản gần nhất."""
    src = db_path(data)
    if not src.exists():
        return None
    bdir = src.parent / "backups"
    bdir.mkdir(exist_ok=True)
    dst = bdir / f"assignments-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.db"
    # `with sqlite3.connect(...)` chỉ quản lý giao dịch, KHÔNG đóng kết nối -> trên Windows tệp bị khoá (WinError 32).
    # Đóng tường minh cả hai kết nối, kể cả khi lỗi (backup chỉ đọc nguồn).
    with contextlib.closing(sqlite3.connect(str(src))) as source, \
            contextlib.closing(sqlite3.connect(str(dst))) as target:
        source.backup(target)
        ok = target.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    if not ok:                            # mọi kết nối đã đóng ở đây
        raise RuntimeError("bản sao lưu assignments.db không toàn vẹn — dừng, không ghi")
    olds = sorted(bdir.glob("assignments-*.db"))
    for p in olds[:-keep]:
        try:
            p.unlink()
        except OSError:
            pass
    return dst


def event(con, task_id: str, kind: str, detail: dict | None = None) -> None:
    con.execute("INSERT INTO events(task_id, time, kind, detail) VALUES(?,?,?,?)",
                (task_id, now(), kind, json.dumps(detail or {}, ensure_ascii=False)))


def fingerprint(subject: str, lecture_id: str, start: float, quote: str) -> str:
    return hashlib.sha1(f"{subject}|{lecture_id}|{int(start // 30)}|{norm(quote)[:120]}".encode("utf-8")).hexdigest()


def _row(d: Detection, subject: str, lecture_id: str, ld: dict, source_doc: str, desc: tuple, desc_src: str) -> dict:
    return {"subject": subject, "lecture_id": lecture_id,
            "lecture_date": ld["date"].isoformat() if ld.get("date") else None,
            "lecture_date_basis": ld.get("basis") or ld.get("status"),
            "title": desc[0], "description_vi": desc[1], "description_source": desc_src,
            "quote_ru": d.quote, "context_ru": d.context, "ts_start": d.start, "ts_end": d.end,
            "source_doc": source_doc, "speaker_role": d.speaker_role, "category": d.category,
            "obligation": d.obligation, "ref": d.ref, "deadline_raw": d.deadline.raw,
            "deadline_date": d.deadline.date.isoformat() if d.deadline.date else None,
            "deadline_end": d.deadline.end.isoformat() if d.deadline.end else None,
            "deadline_precision": d.deadline.precision, "deadline_basis": d.deadline.basis,
            "evidence_status": d.evidence, "confidence": d.confidence, "flags": json.dumps(d.flags),
            "detector_version": DETECTOR_VERSION}


DETECTOR_FIELDS = ("lecture_date", "lecture_date_basis", "title", "description_vi", "description_source", "quote_ru",
                   "context_ru", "ts_end", "category", "obligation", "ref", "deadline_raw", "deadline_date",
                   "deadline_end", "deadline_precision", "deadline_basis", "evidence_status", "confidence", "flags",
                   "detector_version")


def upsert(con, row: dict, fp: str) -> tuple[str, str]:
    """Trả (task_id, 'new'|'updated'|'unchanged'|'locked'). Không bao giờ sửa nhiệm vụ bạn đã xác nhận/sửa/từ chối."""
    cur = con.execute("SELECT * FROM tasks WHERE fingerprint=?", (fp,)).fetchone()
    if cur is None:
        tid = uuid.uuid4().hex[:12]
        cols = ["id", "fingerprint", "origin", "created_at", "updated_at", *row.keys()]
        vals = [tid, fp, "detector", now(), now(), *row.values()]
        con.execute(f"INSERT INTO tasks({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals)
        event(con, tid, "detected", {"category": row["category"], "deadline_raw": row["deadline_raw"]})
        return tid, "new"
    changed = {k: row[k] for k in DETECTOR_FIELDS if str(cur[k]) != str(row[k])}
    if not changed:
        return cur["id"], "unchanged"
    if cur["user_status"] in USER_LOCKED:
        event(con, cur["id"], "new_evidence_not_applied", {k: row[k] for k in changed if k in
                                                           ("deadline_date", "deadline_raw", "obligation", "category")})
        return cur["id"], "locked"
    con.execute(f"UPDATE tasks SET {', '.join(f'{k}=?' for k in changed)}, updated_at=? WHERE id=?",
                [*changed.values(), now(), cur["id"]])
    event(con, cur["id"], "detector_update", {k: [cur[k], v] for k, v in changed.items()
                                              if k in ("deadline_date", "obligation", "category", "lecture_date")})
    return cur["id"], "updated"


# --------------------------------------------------------------------------- #
# 6. Trùng lặp / đổi hạn / huỷ / bổ sung giữa các buổi
# --------------------------------------------------------------------------- #

def link(con, a: str, b: str, relation: str, detail: dict) -> bool:
    try:
        con.execute("INSERT INTO links(a, b, relation, detail, created_at) VALUES(?,?,?,?,?)",
                    (a, b, relation, json.dumps(detail, ensure_ascii=False), now()))
    except sqlite3.IntegrityError:
        return False
    event(con, b, "linked", {"relation": relation, "other": a})
    return True


def detect_conflicts(con, subject: str | None = None) -> int:
    """Nhiệm vụ cùng môn, cùng tham chiếu (vd «ргр 2», «курсовая») ở các thời điểm khác nhau:
    duplicate (cùng hạn) · deadline_changed · cancelled (câu sau có phủ định) · supplemented (câu sau có 'ещё/также')."""
    q = "SELECT * FROM tasks WHERE ref != '' AND user_status != 'rejected'" + (" AND subject=?" if subject else "")
    rows = [dict(r) for r in con.execute(q, (subject,) if subject else ())]
    rows.sort(key=lambda r: (r["subject"] or "", r["ref"], r["lecture_date"] or "", r["lecture_id"] or "",
                             r["ts_start"] or 0))
    n = 0
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if b["subject"] != a["subject"] or b["ref"] != a["ref"]:
                break
            if b["obligation"] == "cancelled" and a["obligation"] != "cancelled":
                n += link(con, a["id"], b["id"], "cancelled", {"ref": a["ref"]})
            elif a["deadline_date"] and b["deadline_date"] and a["deadline_date"] != b["deadline_date"]:
                n += link(con, a["id"], b["id"], "deadline_changed",
                          {"ref": a["ref"], "from": a["deadline_date"], "to": b["deadline_date"]})
            elif "added" in json.loads(b["flags"] or "[]"):
                n += link(con, a["id"], b["id"], "supplemented", {"ref": a["ref"]})
            elif a["category"] == b["category"]:
                n += link(con, a["id"], b["id"], "duplicate", {"ref": a["ref"]})
    return n


# --------------------------------------------------------------------------- #
# 7. Quét bài giảng
# --------------------------------------------------------------------------- #

def lectures(data: Path, subject: str | None = None, only_doc: str | None = None) -> list[dict]:
    lo = data / "lecture_out"
    out = []
    if not lo.is_dir():
        return out
    for seg in sorted(lo.rglob("*.segments.jsonl")):
        rel = seg.relative_to(lo).parts
        if rel and rel[0].lower() in ("bench",) or any(p.startswith((".", "_")) for p in rel):
            continue
        subj = rel[0] if len(rel) > 2 else ""
        doc = seg.name[:-len(".segments.jsonl")]
        meta_p = seg.with_name(f"{doc}.meta.json")
        if not meta_p.exists():                       # chưa phiên âm xong
            continue
        if subject is not None and subj != subject:
            continue
        if only_doc and doc != only_doc:
            continue
        out.append({"doc": doc, "subject": subj, "seg": seg, "meta": meta_p,
                    "source_doc": "/".join(("lecture_out",) + rel)})
    return out


def scan(data: Path, subject: str | None = None, only_doc: str | None = None, use_llm: bool = False,
         log=print, generate=None) -> dict:
    import lecture_dates
    import lecture_tool as lt
    declared = lecture_dates.load_json(data / "lecture_dates.json")
    schedule = lecture_dates.load_json(data / "schedule.json")
    items = lectures(data, subject, only_doc)
    stats = {"lectures": len(items), "new": 0, "updated": 0, "locked": 0, "unchanged": 0, "links": 0,
             "date_conflicts": []}
    if not items:
        return stats
    backup(data)
    con = connect(data)
    try:
        for it in items:
            ld = lecture_dates.resolve(it["doc"], lecture_dates.load_json(it["meta"]),
                                       lecture_dates.declared_for(declared, it["subject"], it["doc"]))
            if ld["status"] == "conflict":
                stats["date_conflicts"].append(it["doc"])
            segs = lt.load_segments(it["seg"], data, it["subject"])
            dets = detect(segs, ld["date"], it["subject"], schedule, ld["status"])
            for d in dets:
                title, desc = describe_vi(d)
                src = "template"
                if use_llm:
                    v = describe_llm(d.quote, generate)
                    if v:
                        desc, src = v + " (mô tả do model cục bộ dịch — đối chiếu câu gốc)", "llm_local"
                row = _row(d, it["subject"], it["doc"], ld, it["source_doc"], (title, desc), src)
                _, how = upsert(con, row, fingerprint(it["subject"], it["doc"], d.start, d.quote))
                stats[how] += 1
            con.commit()
        stats["links"] = detect_conflicts(con, subject)
        con.commit()
    finally:
        con.close()
    log(f"Nhiệm vụ: {stats['lectures']} bài · mới {stats['new']} · cập nhật {stats['updated']} · "
        f"giữ nguyên (bạn đã duyệt) {stats['locked']} · liên kết {stats['links']}"
        + (f" · {len(stats['date_conflicts'])} bài có ngày mâu thuẫn" if stats["date_conflicts"] else ""))
    return stats


# --------------------------------------------------------------------------- #
# 8. Thao tác của người dùng
# --------------------------------------------------------------------------- #

def list_tasks(data: Path, subject: str | None = None, status: str | None = None, completion: str | None = None,
               due: str | None = None, today: date | None = None) -> list[dict]:
    if not db_path(data).exists():
        return []
    con = connect(data)
    try:
        q, args = "SELECT * FROM tasks WHERE 1=1", []
        if subject is not None:
            q += " AND subject=?"
            args.append(subject)
        if status in STATUSES:
            q += " AND user_status=?"
            args.append(status)
        if completion in ("open", "done"):
            q += " AND completion=?"
            args.append(completion)
        rows = [dict(r) for r in con.execute(q + " ORDER BY COALESCE(deadline_date,'9999'), lecture_date, ts_start",
                                             args)]
        links_ = [dict(r) for r in con.execute("SELECT * FROM links")]
    finally:
        con.close()
    today = today or date.today()          # CHỈ dùng để lọc 'quá hạn / 7 ngày tới' khi hiển thị, không để tạo hạn
    if due == "overdue":
        rows = [r for r in rows if r["deadline_date"] and r["deadline_date"] < today.isoformat()
                and r["completion"] == "open"]
    elif due == "week":
        lim = (today + timedelta(days=7)).isoformat()
        rows = [r for r in rows if r["deadline_date"] and today.isoformat() <= r["deadline_date"] <= lim]
    elif due == "none":
        rows = [r for r in rows if not r["deadline_date"]]
    for r in rows:
        r["links"] = [{"other": l["b"] if l["a"] == r["id"] else l["a"], "relation": l["relation"],
                       "detail": json.loads(l["detail"] or "{}"), "role": "earlier" if l["a"] == r["id"] else "later"}
                      for l in links_ if r["id"] in (l["a"], l["b"])]
        r["flags"] = json.loads(r["flags"] or "[]")
    return rows


def history(data: Path, task_id: str) -> list[dict]:
    con = connect(data)
    try:
        return [dict(r) for r in con.execute("SELECT time, kind, detail FROM events WHERE task_id=? ORDER BY id",
                                             (task_id,))]
    finally:
        con.close()


def update(data: Path, task_id: str, action: str, fields: dict | None = None) -> dict:
    """action: confirm | reject | edit | done | reopen | reset. Mọi thay đổi ghi vào lịch sử."""
    if action not in ("confirm", "reject", "edit", "done", "reopen", "reset"):
        raise ValueError("Thao tác không hợp lệ")
    backup(data)
    con = connect(data)
    try:
        cur = con.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if cur is None:
            raise KeyError("Không có nhiệm vụ này")
        sets: dict = {}
        if action == "confirm":
            sets["user_status"] = "confirmed" if cur["user_status"] != "edited" else "edited"
        elif action == "reject":
            sets["user_status"] = "rejected"
        elif action == "reset":
            sets["user_status"] = "pending"
        elif action == "done":
            sets["completion"] = "done"             # chỉ khi BẠN bấm
        elif action == "reopen":
            sets["completion"] = "open"
        elif action == "edit":
            f = {k: v for k, v in (fields or {}).items() if k in EDITABLE}
            if not f:
                raise ValueError("Không có trường nào để sửa")
            for k in ("deadline_date", "obligation", "category"):      # sai kiểu -> 400, không phải 500
                if k in f and f[k] is not None and not isinstance(f[k], str):
                    raise ValueError("Giá trị không hợp lệ")
            if "deadline_date" in f and f["deadline_date"]:
                f["deadline_date"] = date.fromisoformat(str(f["deadline_date"])[:10]).isoformat()
                f["deadline_precision"], f["deadline_basis"] = "day", "bạn nhập"
            if "obligation" in f and f["obligation"] not in OBLIGATION_VI:
                raise ValueError("Mức bắt buộc không hợp lệ")
            if "category" in f and f["category"] not in CATEGORY_VI:
                raise ValueError("Loại không hợp lệ")
            for k in ("title", "description_vi", "subject"):
                if k in f:
                    f[k] = str(f[k])[:2000]
            sets.update(f)
            sets["user_status"] = "edited"
        old = {k: cur[k] for k in sets if k in cur.keys()}
        con.execute(f"UPDATE tasks SET {', '.join(f'{k}=?' for k in sets)}, updated_at=? WHERE id=?",
                    [*sets.values(), now(), task_id])
        event(con, task_id, "user_" + action, {"from": old, "to": sets})
        con.commit()
        return dict(con.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())
    finally:
        con.close()


def add_manual(data: Path, subject: str, lecture_id: str, title: str, description_vi: str = "",
               quote_ru: str = "", ts_start: float | None = None, deadline_date: str | None = None) -> str:
    """Nhiệm vụ BỊ SÓT (bạn tự thêm) — dùng để tính Recall."""
    if not title.strip():
        raise ValueError("Cần tiêu đề")
    if deadline_date is not None and not isinstance(deadline_date, str):
        raise ValueError("Hạn không hợp lệ")
    dd = date.fromisoformat(deadline_date[:10]).isoformat() if deadline_date else None
    backup(data)
    con = connect(data)
    try:
        tid = uuid.uuid4().hex[:12]
        con.execute("""INSERT INTO tasks(id, fingerprint, origin, subject, lecture_id, title, description_vi,
                       quote_ru, ts_start, ts_end, category, obligation, deadline_date, deadline_precision,
                       deadline_basis, evidence_status, confidence, user_status, completion, created_at, updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (tid, "manual-" + tid, "manual", subject, lecture_id, title[:300], description_vi[:2000],
                     quote_ru[:2000], ts_start, ts_start, "instruction", "unknown", dd, "day" if dd else "none",
                     "bạn nhập" if dd else "", "user", 1.0, "confirmed", "open", now(), now()))
        event(con, tid, "user_add", {"lecture_id": lecture_id})
        con.commit()
        return tid
    finally:
        con.close()


def mark_reviewed(data: Path, lecture_id: str, reviewed: bool = True) -> None:
    con = connect(data)
    try:
        if reviewed:
            con.execute("INSERT OR REPLACE INTO reviewed_lectures VALUES(?,?)", (lecture_id, now()))
        else:
            con.execute("DELETE FROM reviewed_lectures WHERE lecture_id=?", (lecture_id,))
        con.commit()
    finally:
        con.close()


# --------------------------------------------------------------------------- #
# 9. Xuất (cục bộ) và đánh giá
# --------------------------------------------------------------------------- #

def export_md(rows: list[dict]) -> str:
    L = ["# Nhiệm vụ học tập", "", f"Xuất lúc {now()}. Chỉ các mục chưa bị từ chối. "
         "Hạn ghi “chưa quy đổi” nghĩa là chưa đủ căn cứ để đổi ra ngày.", ""]
    for subj in sorted({r["subject"] or "(chung)" for r in rows}):
        L += [f"## {subj}", ""]
        for r in [x for x in rows if (x["subject"] or "(chung)") == subj and x["user_status"] != "rejected"]:
            box = "x" if r["completion"] == "done" else " "
            dl = r["deadline_date"] or f"chưa quy đổi (“{r['deadline_raw']}”)" if r["deadline_raw"] else \
                (r["deadline_date"] or "không nêu hạn")
            st = {"pending": "chưa xác nhận", "confirmed": "đã xác nhận", "edited": "đã sửa"}.get(r["user_status"], "")
            L.append(f"- [{box}] **{r['title']}** — hạn: {dl} — {OBLIGATION_VI.get(r['obligation'], '')} — {st}")
            if r["lecture_id"]:
                ts = f" {int((r['ts_start'] or 0) // 3600):02d}:{int((r['ts_start'] or 0) % 3600 // 60):02d}:" \
                     f"{int((r['ts_start'] or 0) % 60):02d}" if r["ts_start"] is not None else ""
                L.append(f"  - Nguồn: {r['lecture_id']}{ts} (ngày bài {r['lecture_date'] or '?'})")
            if r["quote_ru"]:
                L.append(f"  - Câu gốc: «{r['quote_ru'][:400]}»")
        L.append("")
    return "\n".join(L)


def _ics_text(s: str) -> str:
    s = re.sub(r"[\r\n]+", " ", s or "")
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")[:900]


def export_ics(rows: list[dict], include_pending: bool = False) -> str:
    """Sự kiện cả ngày cho nhiệm vụ có HẠN CỤ THỂ, đã xác nhận/sửa (mặc định). Chỉ tạo file — không đồng bộ đi đâu."""
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//lecture-assistant//assignments//VI", "CALSCALE:GREGORIAN"]
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    for r in rows:
        ok = r["user_status"] in ("confirmed", "edited") or (include_pending and r["user_status"] == "pending")
        if not ok or not r["deadline_date"] or r["deadline_precision"] != "day" or r["completion"] == "done":
            continue
        d = date.fromisoformat(r["deadline_date"])
        prefix = "" if r["user_status"] != "pending" else "[chưa xác nhận] "
        L += ["BEGIN:VEVENT", f"UID:{r['id']}@lecture-assistant.local", f"DTSTAMP:{stamp}",
              f"DTSTART;VALUE=DATE:{d.strftime('%Y%m%d')}",
              f"DTEND;VALUE=DATE:{(d + timedelta(days=1)).strftime('%Y%m%d')}",
              f"SUMMARY:{_ics_text(prefix + (r['subject'] or '') + ': ' + (r['title'] or ''))}",
              f"DESCRIPTION:{_ics_text((r['description_vi'] or '') + ' | ' + (r['quote_ru'] or ''))}", "END:VEVENT"]
    L.append("END:VCALENDAR")
    return "\r\n".join(L) + "\r\n"


def evaluate_db(data: Path) -> dict:
    """P/R/F1 trên các bài bạn đã đánh dấu 'đã duyệt xong': TP = phát hiện bạn xác nhận/sửa, FP = phát hiện bạn
    từ chối, FN = nhiệm vụ bạn tự thêm (bị sót). Phát hiện còn 'pending' trong bài đã duyệt bị báo riêng."""
    con = connect(data)
    try:
        rev = {r[0] for r in con.execute("SELECT lecture_id FROM reviewed_lectures")}
        rows = [dict(r) for r in con.execute("SELECT origin, user_status, lecture_id, category FROM tasks")]
    finally:
        con.close()
    rows = [r for r in rows if r["lecture_id"] in rev]
    tp = sum(r["origin"] == "detector" and r["user_status"] in ("confirmed", "edited") for r in rows)
    fp = sum(r["origin"] == "detector" and r["user_status"] == "rejected" for r in rows)
    fn = sum(r["origin"] == "manual" for r in rows)
    pend = sum(r["origin"] == "detector" and r["user_status"] == "pending" for r in rows)
    return {"lectures_reviewed": len(rev), "tp": tp, "fp": fp, "fn": fn, "pending_in_reviewed": pend, **prf(tp, fp, fn)}


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"precision": p, "recall": r, "f1": f}


def evaluate_gold(dets_by_lecture: dict, gold: list[dict], tol: float = 30.0) -> dict:
    """So phát hiện với nhãn chuẩn [{lecture_id, ts, is_task}] — khớp theo bài + thời điểm (±tol giây)."""
    tp = fp = fn = 0
    for lec, dets in dets_by_lecture.items():
        g = [x for x in gold if x["lecture_id"] == lec and x.get("is_task", True)]
        used = set()
        for d in dets:
            hit = next((i for i, x in enumerate(g) if i not in used and d.start - tol <= x["ts"] <= d.end + tol), None)
            if hit is None:
                fp += 1
            else:
                used.add(hit)
                tp += 1
        fn += len(g) - len(used)
    return {"tp": tp, "fp": fp, "fn": fn, **prf(tp, fp, fn)}


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def _exports_dir(data: Path) -> Path:
    d = data / "assignments" / "exports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_new(path: Path, text: str) -> None:
    with open(path, "x", encoding="utf-8", newline="") as f:      # không ghi đè file có sẵn
        f.write(text)


def main() -> None:
    import rag
    ap = argparse.ArgumentParser(description="Nhiệm vụ học tập từ bài giảng (luật, cục bộ)")
    ap.add_argument("--data", default=str(rag.default_data_dir()))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scan")
    p.add_argument("--subject")
    p.add_argument("--doc")
    p.add_argument("--llm", action="store_true", help="mô tả tiếng Việt bằng model cục bộ (Ollama 127.0.0.1)")
    p = sub.add_parser("list")
    p.add_argument("--subject")
    p.add_argument("--status", choices=STATUSES)
    p.add_argument("--open", action="store_true")
    sub.add_parser("dates")
    p = sub.add_parser("export")
    p.add_argument("--md", nargs="?", const="")
    p.add_argument("--ics", nargs="?", const="")
    p.add_argument("--include-pending", action="store_true")
    sub.add_parser("eval")
    a = ap.parse_args()
    data = Path(a.data)
    if a.cmd == "scan":
        if a.llm:
            rag.check_ollama()
        scan(data, a.subject, a.doc, a.llm)
    elif a.cmd == "list":
        for r in list_tasks(data, a.subject, a.status, "open" if a.open else None):
            print(f"[{r['user_status']:9s}] {r['subject']:12s} {r['deadline_date'] or '—':10s} {r['title']}"
                  f"  ({r['lecture_id']} {int(r['ts_start'] or 0) // 60} phút)")
    elif a.cmd == "dates":
        import lecture_dates
        for r in lecture_dates.table(data):
            print(f"{r['status']:8s} {r['date'] or '—':10s} {r['basis'] or '':18s} {r['subject']:12s} {r['doc']}"
                  + (f"   tên file {r['candidates'].get('filename')} ≠ metadata {r['candidates'].get('recorded')}"
                     if r["status"] == "conflict" else ""))
    elif a.cmd == "export":
        rows = list_tasks(data)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        if a.md is not None:
            p = Path(a.md) if a.md else _exports_dir(data) / f"nhiem_vu-{stamp}.md"
            _write_new(p, export_md(rows))
            print(f"Đã ghi {p.name}")
        if a.ics is not None:
            p = Path(a.ics) if a.ics else _exports_dir(data) / f"nhiem_vu-{stamp}.ics"
            _write_new(p, export_ics(rows, a.include_pending))
            print(f"Đã ghi {p.name}")
    elif a.cmd == "eval":
        r = evaluate_db(data)
        print(json.dumps(r, ensure_ascii=False, indent=1))
        if not r["lectures_reviewed"]:
            print("Chưa có bài nào được đánh dấu 'đã duyệt xong' trên tab Nhiệm vụ học tập -> chưa tính được.")


if __name__ == "__main__":
    main()
