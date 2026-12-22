"""v2.15 — nhiệm vụ học tập. Câu tiếng Nga dưới đây là câu TỔNG HỢP viết cho kiểm thử (không từ ghi âm thật).
Số P/R/F1 ở đây đo hành vi trên bộ câu tổng hợp này, KHÔNG phải hiệu năng trên bài giảng thật."""
import contextlib
import hashlib
import json
import os
import sqlite3
import unittest
from unittest.mock import patch
from datetime import date

import _helpers
import assignments as A
import lecture_dates as LD

WED = date(2026, 12, 2)          # thứ Tư
FRI = date(2026, 10, 9)          # thứ Sáu, bài ghi âm cũ


class TestDeadlines(unittest.TestCase):
    def dl(self, text, lec=WED, **kw):
        return A.resolve_deadline(text, lec, "динамика", kw.get("schedule"), kw.get("status", "ok"))

    def test_relative_to_lecture_not_today(self):
        self.assertEqual(self.dl("сдать до пятницы").date, date(2026, 12, 4))
        self.assertEqual(self.dl("сдать до пятницы", FRI).date, date(2026, 10, 16))     # пятница -> tuần sau
        self.assertEqual(self.dl("до следующей пятницы").date, date(2026, 12, 11))
        self.assertEqual(self.dl("сегодня до конца пары").date, WED)
        self.assertEqual(self.dl("принесите завтра").date, date(2026, 12, 3))
        self.assertEqual(self.dl("через неделю").date, date(2026, 12, 9))
        self.assertEqual(self.dl("через две недели").date, date(2026, 12, 16))
        self.assertEqual(self.dl("через 3 дня").date, date(2026, 12, 5))
        d = self.dl("на следующей неделе")
        self.assertEqual((d.date, d.end, d.precision), (date(2026, 12, 7), date(2026, 12, 13), "week"))
        self.assertEqual(self.dl("экзамен 16 января").date, date(2027, 1, 16))          # sang năm sau
        self.assertEqual(self.dl("сдать 18.12").date, date(2026, 12, 18))

    def test_next_class_needs_schedule(self):
        d = self.dl("к следующему занятию")
        self.assertIsNone(d.date)
        self.assertIn("schedule.json", d.basis)
        d = self.dl("к следующему занятию", schedule={"динамика": {"weekdays": [4]}})
        self.assertEqual(d.date, date(2026, 12, 4))
        d = self.dl("к следующему занятию", schedule={"динамика": {"dates": ["2026-12-02", "2026-12-09"]}})
        self.assertEqual(d.date, date(2026, 12, 9))

    def test_unknown_or_conflicting_lecture_date(self):
        d = self.dl("до пятницы", lec=None)
        self.assertIsNone(d.date)
        self.assertEqual(d.raw, "до пятницы")
        self.assertIn("chưa biết", d.basis)
        d = self.dl("до пятницы", lec=None, status="conflict")
        self.assertIn("mâu thuẫn", d.basis)

    def test_spoken_ordinal_dates(self):
        self.assertEqual(self.dl("сдать до двадцать пятого декабря").date, date(2026, 12, 25))
        self.assertEqual(self.dl("экзамен первого февраля").date, date(2027, 2, 1))
        self.assertIsNone(self.dl("консультация будет пятнадцатого").date)      # không có tháng -> không đoán

    def test_one_sentence_two_events_not_mixed(self):
        d = A.detect([{"start": 0, "end": 5, "text": "Консультация будет пятнадцатого, экзамен шестнадцатого января."}],
                     date(2026, 11, 27))
        by = {x.category: x for x in d}
        self.assertIsNone(by["consultation"].deadline.date)                 # ngày 16/1 là của экзамен
        self.assertEqual(by["exam"].deadline.date, date(2027, 1, 16))

    def test_exercise_number_not_date(self):
        self.assertIsNone(self.dl("решить задание 3.7").date)
        self.assertEqual(self.dl("до конца семестра").date, None)


# (câu, có phải yêu cầu không)
CORPUS = [
    ("К следующему занятию нужно решить задачи 3.5 и 3.6.", True),
    ("Сдать расчетно-графическую работу номер два до пятницы.", True),
    ("Домашнее задание: задача четыре, на следующей неделе проверю.", True),
    ("Обязательно приходите на консультацию.", True),
    ("Экзамен будет 16 января в 10 часов.", True),
    ("Консультация будет 15 января.", True),
    ("Нужно исправить ошибки в расчете, которые я отметил в контрольной.", True),
    ("Расчет нужно выполнить в Лире или SCAD.", True),
    ("Пояснительную записку нужно оформить по ГОСТу, формат А4.", True),
    ("Через две недели защита курсовой работы, нужно подготовиться.", True),
    ("РГР сдавать не нужно, ее отменили.", True),                     # yêu cầu bị huỷ: vẫn là thông báo cần lưu
    ("Можно дополнительно сделать реферат, по желанию.", True),
    ("Отчет по лабораторной пришлите до понедельника.", True),
    ("Кто не сдаст РГР, не получит допуск к экзамену.", True),
    ("Доделайте задание дома и принесите в среду.", True),
    ("А нужно сдавать до пятницы?", False),                          # câu hỏi của sinh viên
    ("Когда будет экзамен?", False),
    ("Можно ли сдать позже?", False),
    ("Сейчас давайте решим эту задачу у доски.", False),             # việc làm trong lớp
    ("Запишите: момент в опоре равен нулю.", False),
    ("Например, если нужно сдать работу до пятницы, то вы получите балл.", False),   # ví dụ
    ("Допустим, нам нужно найти реакции опор.", False),
    ("Сила равна массе умноженной на ускорение.", False),
    ("Здесь нужно найти момент в опоре.", False),
    ("Теперь рассмотрим балку на двух опорах.", False),
    ("Частота собственных колебаний зависит от жесткости.", False),
    ("Давайте посмотрим, что получилось в этой задаче.", False),
    ("Матрица масс диагональная, если массы сосредоточены.", False),
    ("Эпюра моментов строится со стороны растянутого волокна.", False),
    ("Пусть балка имеет длину эль.", False),
    ("Нам надо решить это уравнение относительно омеги.", False),        # giảng giải, ngôi 'chúng ta'
    ("Здесь обязательно учитываем собственный вес балки.", False),
    ("Теперь надо сделать подстановку в формулу.", False),
    ("Эту задачу вам нужно решить самостоятельно к пятнице.", True),
    ("Отчет можно сдать не обязательно в печатном виде.", True),
]


def is_task(text):
    c = A.classify_unit(text)
    return bool(c) and "skip" not in c


class TestDetection(unittest.TestCase):
    def test_corpus_precision_recall(self):
        tp = sum(is_task(t) and y for t, y in CORPUS)
        fp = sum(is_task(t) and not y for t, y in CORPUS)
        fn = sum((not is_task(t)) and y for t, y in CORPUS)
        r = A.prf(tp, fp, fn)
        print(f"\n[tổng hợp] {len(CORPUS)} câu: TP={tp} FP={fp} FN={fn} "
              f"P={r['precision']:.2f} R={r['recall']:.2f} F1={r['f1']:.2f}")
        wrong = [t for t, y in CORPUS if is_task(t) != y]
        self.assertGreaterEqual(r["precision"], 0.9, wrong)
        self.assertGreaterEqual(r["recall"], 0.85, wrong)

    def test_types_and_obligation(self):
        c = A.classify_unit
        self.assertEqual(c("РГР сдавать не нужно, ее отменили.")["obligation"], "cancelled")
        self.assertEqual(c("Контрольной на следующей неделе не будет.")["obligation"], "cancelled")
        self.assertEqual(c("Реферат сдавать не обязательно, по желанию.")["obligation"], "optional")
        self.assertEqual(c("Можно дополнительно сделать реферат, по желанию.")["obligation"], "optional")
        self.assertEqual(c("К следующему занятию нужно решить задачи 3.5.")["obligation"], "mandatory")
        self.assertEqual(c("Экзамен будет 16 января.")["category"], "exam")
        self.assertEqual(c("Консультация будет 15 января.")["category"], "consultation")
        self.assertEqual(c("Нужно исправить ошибки в контрольной.")["category"], "correction")
        self.assertEqual(c("Расчет нужно выполнить в Лире или SCAD.")["category"], "software")
        self.assertEqual(c("Пояснительную записку нужно оформить по ГОСТу.")["category"], "format")
        self.assertEqual(c("Кто не сдаст РГР, не получит допуск к экзамену.")["category"], "grading")
        self.assertEqual(c("А нужно сдавать до пятницы?")["skip"], "question")
        self.assertEqual(c("Сейчас давайте решим эту задачу у доски.")["skip"], "in_class")

    def test_in_class_vs_homework(self):
        self.assertFalse(is_task("Сейчас решаем задачу три."))
        self.assertTrue(is_task("Сейчас не успеем, доделайте задачу дома к следующему занятию."))

    def test_detect_uses_following_sentence_for_deadline(self):
        segs = [{"start": 100, "end": 105, "text": "Нужно сдать расчетно-графическую работу."},
                {"start": 106, "end": 110, "text": "Срок до пятницы."}]
        d = A.detect(segs, WED, "стромех")
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0].deadline.date, date(2026, 12, 4))
        self.assertIn("câu liền sau", d[0].deadline.basis)
        self.assertEqual(d[0].ref, "ргр")

    def test_past_reference_no_new_deadline(self):
        d = A.detect([{"start": 0, "end": 5, "text": "На прошлой неделе я говорил, что нужно сдать до пятницы."}],
                     WED)
        self.assertTrue(d)
        self.assertIsNone(d[0].deadline.date)
        self.assertIn("past_reference", d[0].flags)


def seg_file(data, subj, doc, segs, meta):
    d = data / "lecture_out" / subj / doc
    d.mkdir(parents=True, exist_ok=True)
    with open(d / f"{doc}.segments.jsonl", "w", encoding="utf-8") as f:
        for s in segs:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    (d / f"{doc}.meta.json").write_text(json.dumps(meta), "utf-8")


class TestLectureDates(unittest.TestCase):
    def test_sources_and_conflict(self):
        r = LD.resolve("27.11 динамика", {"recorded_at": "2026-11-27T12:00:00+00:00"}, {})
        self.assertEqual((r["date"], r["status"]), (date(2026, 11, 27), "ok"))
        r = LD.resolve("11.11 мех", {"recorded_at": "2026-11-13T09:00:00+00:00"}, {})
        self.assertEqual((r["date"], r["status"]), (None, "conflict"))
        r = LD.resolve("11.11 мех", {"recorded_at": "2026-11-13T09:00:00+00:00"}, {"11.11 мех": "2026-11-11"})
        self.assertEqual((r["date"], r["basis"]), (date(2026, 11, 11), "declared"))
        r = LD.resolve("дианчесое", {"recorded_at": "2026-09-11T12:00:00+00:00"}, {})
        self.assertEqual((r["date"], r["basis"]), (date(2026, 9, 11), "recorded"))
        r = LD.resolve("дианчесое", {}, {})
        self.assertEqual(r["status"], "unknown")


class TestStore(unittest.TestCase):
    def make(self, tmp):
        data = tmp / "data"
        seg_file(data, "стромех", "261202_мех", [
            {"start": 60, "end": 66, "text": "Нужно сдать РГР 2 до пятницы."},
            {"start": 300, "end": 306, "text": "Сейчас давайте решим задачу у доски."},
            {"start": 900, "end": 906, "text": "А можно сдать позже?"}],
            {"recorded_at": "2026-12-02T09:00:00+00:00"})
        seg_file(data, "стромех", "261204_мех", [
            {"start": 30, "end": 36, "text": "РГР 2 нужно сдать до среды, срок переносится."}],
            {"recorded_at": "2026-12-04T09:00:00+00:00"})
        seg_file(data, "стромех", "261209_мех", [
            {"start": 30, "end": 36, "text": "РГР 2 сдавать не нужно, ее отменили."}],
            {"recorded_at": "2026-12-09T09:00:00+00:00"})
        return data

    def test_scan_conflicts_locking_export(self):
        with _helpers.TempDir() as tmp:
            data = self.make(tmp)
            st = A.scan(data, log=lambda *_: None)
            self.assertEqual(st["new"], 3)
            rows = A.list_tasks(data)
            self.assertTrue(all(r["user_status"] == "pending" and r["completion"] == "open" for r in rows))
            first = next(r for r in rows if r["lecture_id"] == "261202_мех")
            self.assertEqual(first["deadline_date"], "2026-12-04")
            self.assertEqual(first["ref"], "ргр 2")
            rels = {l["relation"] for r in rows for l in r["links"]}
            self.assertIn("deadline_changed", rels)
            self.assertIn("cancelled", rels)
            # bạn xác nhận + sửa; quét lại với ngày bài khác -> KHÔNG ghi đè
            A.update(data, first["id"], "edit", {"title": "РГР 2 — của tôi"})
            (data / "lecture_dates.json").write_text(json.dumps({"261202_мех": "2026-12-03"}), "utf-8")
            st2 = A.scan(data, log=lambda *_: None)
            self.assertEqual(st2["locked"], 1)
            again = next(r for r in A.list_tasks(data) if r["id"] == first["id"])
            self.assertEqual((again["title"], again["deadline_date"], again["user_status"]),
                             ("РГР 2 — của tôi", "2026-12-04", "edited"))
            kinds = [h["kind"] for h in A.history(data, first["id"])]
            self.assertIn("new_evidence_not_applied", kinds)
            self.assertEqual(st2["new"], 0)
            # quét lại không tạo trùng, không tự đánh dấu hoàn thành
            self.assertEqual(len(A.list_tasks(data)), 3)
            self.assertTrue(all(r["completion"] == "open" for r in A.list_tasks(data)))
            # ICS: chỉ mục đã xác nhận/sửa có hạn cụ thể
            ics = A.export_ics(A.list_tasks(data))
            self.assertEqual(ics.count("BEGIN:VEVENT"), 1)
            self.assertIn("DTSTART;VALUE=DATE:20261204", ics)
            self.assertEqual(A.export_ics(A.list_tasks(data), include_pending=True).count("BEGIN:VEVENT"), 2)
            md = A.export_md(A.list_tasks(data))
            self.assertIn("РГР 2 — của tôi", md)
            self.assertIn("Câu gốc", md)
            # sao lưu trước khi ghi + toàn vẹn
            bk = list((data / "assignments" / "backups").glob("*.db"))
            self.assertTrue(bk)
            with contextlib.closing(sqlite3.connect(str(bk[-1]))) as chk:      # đóng tường minh (Windows khoá tệp)
                self.assertEqual(chk.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_user_actions_and_eval(self):
        with _helpers.TempDir() as tmp:
            data = self.make(tmp)
            A.scan(data, log=lambda *_: None)
            rows = {r["lecture_id"]: r for r in A.list_tasks(data)}
            A.update(data, rows["261202_мех"]["id"], "confirm")
            A.update(data, rows["261204_мех"]["id"], "reject")
            A.add_manual(data, "стромех", "261202_мех", "Mục bị sót", ts_start=500)
            self.assertEqual(A.evaluate_db(data)["lectures_reviewed"], 0)
            A.mark_reviewed(data, "261202_мех")
            A.mark_reviewed(data, "261204_мех")
            r = A.evaluate_db(data)
            self.assertEqual((r["tp"], r["fp"], r["fn"]), (1, 1, 1))
            self.assertAlmostEqual(r["precision"], 0.5)
            A.update(data, rows["261202_мех"]["id"], "done")
            self.assertEqual(A.list_tasks(data, completion="done")[0]["id"], rows["261202_мех"]["id"])
            with self.assertRaises(ValueError):
                A.update(data, rows["261202_мех"]["id"], "drop_table")
            with self.assertRaises(ValueError):
                A.update(data, rows["261202_мех"]["id"], "edit", {"deadline_date": "ngày mai"})
            with self.assertRaises(ValueError):
                A.update(data, rows["261202_мех"]["id"], "edit", {"user_status": "confirmed"})   # trường cấm
            with self.assertRaises(KeyError):
                A.update(data, "0" * 12, "confirm")

    def test_gold_evaluation(self):
        dets = {"L1": A.detect([{"start": 10, "end": 15, "text": "Нужно сдать РГР до пятницы."},
                                {"start": 200, "end": 205, "text": "Запишите формулу."}], WED)}
        gold = [{"lecture_id": "L1", "ts": 12}, {"lecture_id": "L1", "ts": 800}]
        r = A.evaluate_gold(dets, gold)
        self.assertEqual((r["tp"], r["fp"], r["fn"]), (1, 0, 1))

    def test_refuses_newer_schema(self):
        with _helpers.TempDir() as tmp:
            data = tmp / "data"
            con = A.connect(data)
            con.execute("UPDATE meta SET value='99' WHERE key='schema_version'")
            con.commit()
            con.close()
            with self.assertRaises(RuntimeError):
                A.connect(data)

    def test_no_today_in_detector(self):
        import inspect
        src = inspect.getsource(A.resolve_deadline) + inspect.getsource(A.detect) + inspect.getsource(A.scan)
        self.assertNotIn("today()", src)
        self.assertNotIn("datetime.now", src)


class _Tracked(sqlite3.Connection):
    """Kết nối thật, ghi lại để kiểm tra đã đóng; có thể giả lỗi backup / integrity_check."""
    fail_backup = False
    fake_integrity = None

    def backup(self, *a, **k):
        if _Tracked.fail_backup:
            raise sqlite3.OperationalError("giả lập lỗi backup")
        return super().backup(*a, **k)

    def execute(self, sql, *a, **k):
        if _Tracked.fake_integrity is not None and sql.strip().upper() == "PRAGMA INTEGRITY_CHECK":
            class _Cur:
                def fetchone(_self):
                    return (_Tracked.fake_integrity,)
            return _Cur()
        return super().execute(sql, *a, **k)


def is_closed(con) -> bool:
    try:
        con.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return True
    return False


class TestSqliteResources(unittest.TestCase):
    """v2.15.3: mọi kết nối SQLite phải đóng TƯỜNG MINH (Windows khoá tệp còn mở: WinError 32)."""

    def setUp(self):
        self.tmp = self.enterContext(_helpers.TempDir())
        self.data = self.tmp / "Тест dữ liệu"            # đường dẫn có chữ Nga, tiếng Việt và khoảng trắng
        A.connect(self.data).close()
        self.opened = []
        real = sqlite3.connect

        def tracking(*a, **k):
            k.setdefault("factory", _Tracked)
            con = real(*a, **k)
            self.opened.append(con)
            return con
        self.enterContext(patch.object(A.sqlite3, "connect", tracking))
        _Tracked.fail_backup, _Tracked.fake_integrity = False, None
        self.addCleanup(setattr, _Tracked, "fail_backup", False)
        self.addCleanup(setattr, _Tracked, "fake_integrity", None)

    def backups(self):
        return sorted((self.data / "assignments" / "backups").glob("assignments-*.db"))

    def assert_all_closed(self):
        self.assertTrue(self.opened)
        self.assertEqual([c for c in self.opened if not is_closed(c)], [])

    def test_backup_closes_and_file_is_free(self):
        dst = A.backup(self.data)
        self.assert_all_closed()
        with contextlib.closing(sqlite3.connect(str(dst))) as chk:           # mở lại được, toàn vẹn
            self.assertEqual(chk.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertIsNotNone(chk.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone())
        moved = dst.with_name("renamed.db")                                  # đổi tên + xoá NGAY (Windows: WinError 32 nếu còn mở)
        os.replace(dst, moved)
        moved.unlink()
        self.assertFalse(moved.exists())

    def test_source_not_modified(self):
        src = A.db_path(self.data)
        before = (hashlib.sha256(src.read_bytes()).hexdigest(), src.stat().st_mtime_ns)
        A.backup(self.data)
        self.assertEqual((hashlib.sha256(src.read_bytes()).hexdigest(), src.stat().st_mtime_ns), before)
        self.assertEqual(sorted(p.name for p in src.parent.iterdir() if p.is_file()), ["assignments.db"])

    def test_closed_when_backup_fails(self):
        _Tracked.fail_backup = True
        with self.assertRaises(sqlite3.OperationalError):
            A.backup(self.data)
        self.assert_all_closed()
        for p in self.backups():                                             # bản dở dang xoá được ngay
            p.unlink()

    def test_closed_when_integrity_check_fails(self):
        A.backup(self.data)
        n = len(self.backups())
        self.opened.clear()
        _Tracked.fake_integrity = "*** in database main ***"
        with self.assertRaises(RuntimeError):
            A.backup(self.data)
        self.assert_all_closed()
        self.assertEqual(len(self.backups()), n + 1)                         # không xoay vòng khi bản sao hỏng
        for p in self.backups():
            p.unlink()

    def test_rotation_keeps_ten(self):
        for _ in range(13):
            A.backup(self.data)
        self.assertEqual(len(self.backups()), 10)
        self.assert_all_closed()

    def test_connect_closes_on_init_failure(self):
        con = A.connect(self.data)
        con.execute("UPDATE meta SET value='99' WHERE key='schema_version'")
        con.commit()
        con.close()
        self.opened.clear()
        with self.assertRaises(RuntimeError):
            A.connect(self.data)
        self.assert_all_closed()
        bad = self.tmp / "hong"                                              # tệp không phải SQLite
        (bad / "assignments").mkdir(parents=True)
        A.db_path(bad).write_bytes(b"not a database" * 100)
        self.opened.clear()
        with self.assertRaises(sqlite3.DatabaseError):
            A.connect(bad)
        self.assert_all_closed()
        A.db_path(bad).unlink()                                              # không còn bị khoá

    def test_store_operations_leave_no_open_connections(self):
        seg_file(self.data, "стромех", "261202_мех", [{"start": 60, "end": 66, "text": "Нужно сдать РГР 2 до пятницы."}],
                 {"recorded_at": "2026-12-02T09:00:00+00:00"})
        A.scan(self.data, log=lambda *_: None)
        tid = A.list_tasks(self.data)[0]["id"]
        A.update(self.data, tid, "confirm")
        A.history(self.data, tid)
        A.add_manual(self.data, "стромех", "261202_мех", "Mục bị sót")
        A.mark_reviewed(self.data, "261202_мех")
        A.evaluate_db(self.data)
        with self.assertRaises(KeyError):
            A.update(self.data, "0" * 12, "confirm")
        self.assert_all_closed()
        os.replace(A.db_path(self.data), self.tmp / "moved.db")              # CSDL chính cũng không bị khoá


if __name__ == "__main__":
    unittest.main()
