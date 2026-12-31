"""Ngày và quy tắc thư mục phải chạy độc lập với bộ tìm kiếm."""
import ast
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import _helpers
import lecture_dates as dates


class DocumentRules(unittest.TestCase):
    def test_resolve_without_rag(self):
        with patch.dict(sys.modules, {"rag": None}):
            info = dates.resolve("201204_динамика", {})
            self.assertEqual(info["date"], date(2020, 12, 4))
            self.assertEqual(info["basis"], "filename")
            self.assertFalse(info["year_inferred"])

    def test_table_without_rag(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules, {"rag": None}):
            data = Path(root)
            doc = "2020-10-16_Лекция"
            for subject in ("А", "Б", "BENCH", "Test_demo", "_old", ".tmp"):
                folder = data / "lecture_out" / subject / doc
                folder.mkdir(parents=True)
                (folder / (doc + ".meta.json")).write_text(
                    '{"recorded_at":"2020-10-17T08:00:00"}', encoding="utf-8")
            (data / dates.FILE).write_text(json.dumps({"А/" + doc: "2020-10-18"}), encoding="utf-8")
            rows = {r["subject"]: r for r in dates.table(data)}
            self.assertEqual(set(rows), {"А", "Б"})
            self.assertEqual(rows["А"]["date"], "2020-10-18")
            self.assertEqual(rows["А"]["basis"], "declared")
            self.assertEqual(rows["Б"]["status"], "conflict")
            self.assertIsNone(rows["Б"]["date"])

    def test_no_reverse_dependency(self):
        folder = Path(dates.__file__).parent
        for name in ("lecture_dates", "document_rules"):
            tree = ast.parse((folder / (name + ".py")).read_bytes())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    self.assertNotIn("rag", [alias.name for alias in node.names], name)
                elif isinstance(node, ast.ImportFrom):
                    self.assertNotEqual(node.module, "rag", name)

    def test_duplicate_names_use_the_source_folder(self):
        rows = [dict(doc="Lesson", dir="lecture_out/" + s + "/Lesson", status="ok", date=day)
                for s, day in (("A", "2020-10-14"), ("B", "2020-10-15"))]
        with patch.dict(sys.modules, {"rag": None}):
            book = dates.DateBook(rows)
            self.assertEqual(book.info("Lesson")["status"], "conflict")
            self.assertEqual(book.info("Lesson", "lecture_out/B/Lesson/x")["date"], "2020-10-15")

    def test_legacy_rag_names(self):
        import rag
        self.assertEqual(rag.doc_date("2024-02-29_балка"), date(2024, 2, 29))
        self.assertIsNone(rag.doc_date("2023-02-29_балка"))
        self.assertIsNone(rag.doc_date("Задание_3.7.pdf"))
        self.assertTrue(rag.SKIP_DIR.match("test_лекция"))
        self.assertFalse(rag.SKIP_DIR.match("Теория"))

    def test_explicit_date_takes_priority(self):
        with patch.dict(sys.modules, {"rag": None}):
            info = dates.resolve("2020-12-04_балка", {}, filename_date=date(2020, 12, 5))
            self.assertEqual(info["date"], date(2020, 12, 5))

    def test_inferred_year_follows_recording(self):
        with patch.dict(sys.modules, {"rag": None}):
            info = dates.resolve("16.10 динамика", {"recorded_at": "2019-10-16T09:00:00"})
            self.assertEqual(info["date"], date(2019, 10, 16))
            self.assertEqual(info["basis"], "filename+recorded")
