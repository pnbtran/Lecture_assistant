"""Bài cùng tên, chỉ dùng dữ liệu tổng hợp trong thư mục tạm."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import unquote

import _helpers
import app
import boards
import integrity


class LectureMediaTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(app, "DATA", self.data))
        self.enterContext(patch.object(app, "_BOARDS", {}))

    def put(self, name, obj=None):
        p = self.data / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj), encoding="utf-8")
        return p

    def lesson(self, subject, doc="Lesson", audio=True, board=True):
        key = f"{subject}/{doc}/{doc}"
        self.put(f"lecture_out/{key}.segments.jsonl")
        self.put(f"lecture_out/{key}.meta.json", {"audio": doc + ".wav"})
        if audio:
            self.put(f"lectures/{subject}/{doc}.wav")
        if board:
            image = f"boards/{subject}/{doc}/1.jpg"
            self.put(image)
            self.put(f"lecture_out/{key}.boards.json",
                     {"lecture": doc, "photos": [{"file": image, "t": 5}]})
        return key

    def hit(self, subject, doc="Lesson", **extra):
        row = dict(subject=subject, doc=doc, kind="lecture", text="demo", start=1, end=10)
        return app.source_payload({**row, **extra}, 1)

    def check_links(self, subject, doc="Lesson"):
        row = self.hit(subject, doc)
        self.assertEqual(unquote(row["audio"]), f"/media/lectures/{subject}/{doc}.wav")
        self.assertEqual(unquote(row["images"][0]["url"]), f"/media/data/boards/{subject}/{doc}/1.jpg")

    def test_same_title_and_warm_cache(self):
        for s in "AB":
            self.lesson(s)
        for s in "ABA":
            self.check_links(s)

    def test_reverse_order_unicode_literal_brackets(self):
        doc = "Лекция [1]"
        for s in ("Б", "А"):
            self.lesson(s, doc)
        for s in ("Б", "А", "Б"):
            self.check_links(s, doc)

    def test_missing_media_stays_missing(self):
        self.lesson("A")
        key = self.lesson("B", audio=False, board=False)
        row = self.hit("B")
        self.assertNotIn("audio", row)
        self.assertFalse(row.get("images"))
        self.assertEqual(row["text"], "demo")
        self.assertIsNone(app.lesson_audio(key))

    def test_unknown_subject_must_be_unique(self):
        self.lesson("A")
        self.assertIn("audio", self.hit(""))
        self.lesson("B", audio=False, board=False)
        row = self.hit("")
        self.assertNotIn("audio", row)
        self.assertFalse(row.get("images"))

    def test_use_index_path_and_reject_conflict(self):
        for s in "AB":
            self.lesson(s)
        path = "lecture_out/B/Lesson/Lesson.summary.json"
        row = self.hit("", kind="summary", file=path)
        self.assertEqual(row["audio"], "/media/lectures/B/Lesson.wav")
        self.assertNotIn("audio", self.hit("A", file=path))

    def test_board_cannot_reference_other_subject(self):
        for s in "AB":
            self.lesson(s)
        self.assertFalse(self.hit("B", kind="board", image="boards/A/Lesson/1.jpg").get("images"))
        self.assertTrue(self.hit("B", kind="board", image="boards/B/Lesson/1.jpg").get("images"))

    def test_missing_output_never_writes_other_subject(self):
        self.lesson("A")
        before = (self.data / "lecture_out/A/Lesson/Lesson.boards.json").read_bytes()
        folder = self.put("boards/B/Lesson/photo.jpg").parent
        boards.process_folder(self.data, folder)
        self.assertEqual((self.data / "lecture_out/A/Lesson/Lesson.boards.json").read_bytes(), before)

    def test_board_lookup_uses_same_subject(self):
        self.lesson("A")
        self.lesson("B")
        out, audio = boards.find_lecture(self.data, "B", "Lesson")
        self.assertEqual(out, self.data / "lecture_out/B/Lesson")
        self.assertEqual(audio, self.data / "lectures/B/Lesson.wav")

    def test_ambiguous_extension_requires_metadata(self):
        self.put("lectures/A/x.wav")
        self.put("lectures/A/x.mp3")
        self.assertIsNone(app.audio_for("x"))
        self.put("lecture_out/A/x/x.meta.json", {"audio": "x.mp3"})
        self.assertEqual(self.hit("A", "x")["audio"], "/media/lectures/A/x.mp3")

    def test_bad_metadata_does_not_redirect(self):
        self.lesson("A")
        key = self.lesson("B", audio=False)
        self.put("lecture_out/" + key + ".meta.json", {"audio": "../A/Lesson.wav"})
        self.assertIsNone(app.lesson_audio(key))
        self.assertNotIn("audio", self.hit("B"))

    def test_direct_legacy_layout(self):
        self.put("lectures/rec.wav")
        self.put("lecture_out/old.meta.json", {"audio": "rec.wav"})
        self.assertEqual(self.hit("", "old")["audio"], "/media/lectures/rec.wav")

    def test_time_filter_and_refresh(self):
        key = self.lesson("A")
        self.check_links("A")
        self.put("lecture_out/" + key + ".boards.json",
                 {"photos": [{"file": "boards/A/Lesson/1.jpg", "t": 800}]})
        self.assertFalse(self.hit("A").get("images"))

    def test_task_links_use_subject_and_source(self):
        self.lesson("A")
        key = self.lesson("B")
        rows = [dict(subject="B", lecture_id="Lesson", ts_start=0,
                     source_doc="lecture_out/" + key + ".segments.jsonl")]
        handler = Mock()
        handler._json.side_effect = lambda obj: obj
        with patch.object(app.assignments, "list_tasks", return_value=rows):
            result = app.H._assign_get(handler, "/api/assignments", {})
        self.assertEqual(result["tasks"][0]["audio"], "/media/lectures/B/Lesson.wav")

    def test_levels_do_not_decode_another_lesson(self):
        self.lesson("A")
        self.lesson("B", audio=False)
        fake = Mock()
        fake.decode_audio.return_value = [0] * 16000
        with (patch.object(sys, "argv", ["integrity.py"]),
              patch.dict(sys.modules, faster_whisper=fake),
              patch.object(app.rag, "default_data_dir", return_value=self.data),
              patch.object(app.lt, "read_jsonl", return_value=[]),
              patch.object(integrity, "activity", return_value="1"),
              patch.object(integrity, "save_levels") as save,
              patch("builtins.print")):
            integrity.main()
        fake.decode_audio.assert_called_once_with(str(self.data / "lectures/A/Lesson.wav"), sampling_rate=16000)
        save.assert_called_once()
        self.assertEqual(save.call_args.args[0].relative_to(self.data).parts[1], "A")

    def test_reject_invalid_path_components(self):
        self.lesson("A")
        for bad in ("..", "../A", "/A", "A\\B", "A:", "*", "A.", "A ", "\x00", "x" * 512):
            with self.subTest(bad=bad):
                self.assertNotIn("audio", self.hit(bad))
        self.assertNotIn("audio", self.hit("A", file="lecture_out/A/Other/Other.segments.jsonl"))

    def test_photo_from_stale_manifest_is_not_exposed(self):
        self.lesson("A")
        key = self.lesson("B")
        self.put("lecture_out/" + key + ".boards.json",
                 {"photos": [{"file": "boards/A/Lesson/1.jpg", "t": 5}, None, {"t": "5"}]})
        self.assertFalse(self.hit("B").get("images"))

    def test_duplicate_audio_within_subject(self):
        self.lesson("A")
        self.put("lectures/A/nested/Lesson.wav")
        self.assertNotIn("audio", self.hit("A"))

    def test_legacy_nested_output_without_audio_is_ambiguous(self):
        self.put("lectures/A/Лекция [1].wav")
        self.put("lecture_out/B/Лекция [1]/Лекция [1].segments.jsonl")
        self.assertIsNone(app.audio_for("Лекция [1]"))

    def test_legacy_root_metadata_conflicts_with_subject(self):
        self.lesson("A")
        self.put("lecture_out/Lesson.meta.json", {"audio": "Lesson.wav"})
        self.assertIsNone(app.audio_for("Lesson"))

    def test_legacy_no_path_probe_for_missing_name(self):
        self.lesson("A")
        original = Path.stat

        def checked(path, *args, **kwargs):
            if path.name in {"Missing", "Missing.meta.json"}:
                self.fail("Không được dựng đường dẫn từ tên chưa đối chiếu")
            return original(path, *args, **kwargs)

        with patch.object(Path, "stat", checked):
            self.assertIsNone(app.audio_for("Missing"))

    def test_legacy_rejects_linked_match_before_access(self):
        self.lesson("A")
        suspect = self.put("lecture_out/B/Lesson/other").parent
        original = Path.is_junction
        is_dir = Path.is_dir

        def guard(path):
            if path == suspect:
                self.fail("Không được truy cập thư mục liên kết")
            return is_dir(path)

        with (patch.object(Path, "is_junction", lambda p: p == suspect or original(p)),
              patch.object(Path, "is_dir", guard)):
            self.assertIsNone(app.audio_for("Lesson"))
