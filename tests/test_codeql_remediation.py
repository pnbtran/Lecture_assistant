"""Kiểm thử hồi quy cho đợt sửa cảnh báo CodeQL (22/12/2026).

HIGH   app/claude_web.py:113  py/weak-sensitive-data-hashing — SHA-256 của ANTHROPIC_API_KEY (mô-đun web đã gỡ)
MEDIUM app/retrieval.py:137   py/overly-large-range        — dải À-ỹ trùm Cyrillic/Hy Lạp/Ả Rập…
MEDIUM tests/_helpers.py:22   py/overly-large-range

Chỉ dùng khóa giả và dữ liệu tổng hợp; không gọi mạng.
"""
import ast
import os
import re
import unicodedata
import unittest
from pathlib import Path
from unittest.mock import patch

import _helpers  # noqa: F401  (đặt sys.path)
import lecture_tool as lt
import claude_optin as api
import retrieval

APP = Path(__file__).resolve().parent.parent / "app"
FAKE_KEY = "key-only-in-header"


class TestNoKeyHashingStatic(unittest.TestCase):
    """Không còn đường nào đưa khóa API vào hàm băm (trong mọi module ứng dụng)."""

    HASHES = {"sha1", "sha224", "sha256", "sha384", "sha512", "md5", "blake2b", "blake2s", "new", "pbkdf2_hmac"}

    def test_no_api_key_into_hashlib(self):
        offenders = []
        for p in APP.glob("*.py"):
            tree = ast.parse(p.read_text("utf-8"))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and isinstance(node.func.value, ast.Name) and node.func.value.id == "hashlib"
                        and node.func.attr in self.HASHES):
                    src = " ".join(ast.unparse(a) for a in node.args)
                    if "API_KEY" in src or re.match(r"\(?key\b", src):
                        offenders.append(f"{p.name}:{node.lineno}: {src}")
        self.assertEqual(offenders, [])


class TestOptinKeyHelpers(unittest.TestCase):
    """claude_optin.valid_key / same_secret — luồng dòng lệnh."""

    def test_valid_key(self):
        self.assertTrue(api.valid_key("sk-ant-api03-ABC_def-123"))
        for bad in (None, "", 123, b"sk-ant", ["k"], "khóa-ключ", "sk ant", "sk\tant", "sk\r\nX-Evil: 1",
                    "sk\x00", "x" * 513):
            self.assertFalse(api.valid_key(bad), repr(bad))

    def test_same_secret(self):
        self.assertTrue(api.same_secret("sk-A", "sk-A"))
        for a, b in (("sk-A", "sk-B"), ("sk-A", ""), ("", ""), (None, None), ("sk-A", None), ("1", 1),
                     ("sk-A", b"sk-A")):
            self.assertFalse(api.same_secret(a, b), (a, b))
        # ký tự ngoài ASCII / surrogate lẻ: không ném lỗi (compare_digest với str chỉ nhận ASCII)
        self.assertTrue(api.same_secret("khóa-ключ", "khóa-ключ"))
        self.assertFalse(api.same_secret("khóa-ключ", "khoa-kljuch"))
        self.assertFalse(api.same_secret("\ud800x", "\ud801x"))
        self.assertTrue(api.same_secret("\ud800x", "\ud800x"))


class TestNoPlainKeyCompare(unittest.TestCase):
    """Không còn phép so ==/!= nào giữa khóa API và một giá trị khác trong module Claude."""

    def test_static(self):
        offenders = []
        for name in ("claude_optin.py",):
            tree = ast.parse((APP / name).read_text("utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Compare) and any(isinstance(op, (ast.Eq, ast.NotEq)) for op in node.ops):
                    parts = [ast.unparse(x) for x in [node.left, *node.comparators]]
                    if any("API_KEY" in x or x in ("key", "r.credential", "self._key") for x in parts):
                        offenders.append(f"{name}:{node.lineno}: {ast.unparse(node)}")
        self.assertEqual(offenders, [])


try:
    import test_claude_private as _priv
    import test_claude_optin as _pub
    _BASES = (_priv.Private, _pub.TestClaude)
except Exception:                             # pragma: no cover
    _BASES = None

if _BASES is not None:
    class CliPrivateRemediation(_BASES[0]):
        """Luồng dòng lệnh tóm tắt bài riêng tư (lecture_tool --llm claude --claude-data private)."""

        def test_rem_key_rotated_after_approval(self):
            def rotate(message, deadline):
                answer = self.confirm(message, deadline)
                os.environ["ANTHROPIC_API_KEY"] = "rotated-key"
                return answer
            self.review.side_effect = rotate
            with self.assertRaises(SystemExit):
                self.run_cli()
            self.https.assert_not_called()
            self.assertIn('"invalidated"', self.log.read_text())

        def test_rem_key_removed_after_approval(self):
            def remove(message, deadline):
                answer = self.confirm(message, deadline)
                os.environ.pop("ANTHROPIC_API_KEY", None)
                return answer
            self.review.side_effect = remove
            with self.assertRaises(SystemExit):
                self.run_cli()
            self.https.assert_not_called()

        def test_rem_bad_key_refused_before_transcription(self):
            for bad in ("khóa-ключ", "", "sk ant", "sk\r\nX: 1"):
                with patch.dict(os.environ, ANTHROPIC_API_KEY=bad), self.assertRaises(SystemExit):
                    self.run_cli()
            self.transcribe.assert_not_called()
            self.https.assert_not_called()

    class CliPublicRemediation(_BASES[1]):
        """Luồng dòng lệnh dữ liệu công khai/giả lập (Claude.__call__)."""

        def test_rem_key_rotated_after_consent(self):
            client = lt.choose_llm(self.args)

            def approve(msg):
                os.environ["ANTHROPIC_API_KEY"] = "rotated-key"
                return re.search(r"GUI [a-f0-9]+", msg)[0]
            self.approve.side_effect = approve
            with self.assertRaises(PermissionError):
                client("sample")
            self.send.assert_not_called()
            self.assertIn('"invalidated"', (self.tmp / "audit.jsonl").read_text())

        def test_rem_bad_key_refused(self):
            for bad in ("khóa-ключ", "sk ant", "sk\r\nX: 1"):
                with patch.dict(os.environ, ANTHROPIC_API_KEY=bad), self.assertRaises((ValueError, SystemExit)):
                    lt.choose_llm(self.args)
            self.send.assert_not_called()

        def test_rem_sends_checked_key(self):
            client = lt.choose_llm(self.args)
            self.assertEqual(client("sample"), "OK")
            self.assertEqual(self.send.call_args.args[1], "test-only-token")

    for _cls, _base in ((CliPrivateRemediation, _BASES[0]), (CliPublicRemediation, _BASES[1])):
        for _name in dir(_base):
            if _name.startswith("test_") and not _name.startswith("test_rem_"):
                setattr(_cls, _name, None)
    del _cls, _base, _name                    # biến vòng lặp trỏ tới lớp gốc -> bộ nạp sẽ chạy lại nếu còn giữ
del _BASES


# --------------------------------------------------------------------------- #
# MEDIUM — dải ký tự Unicode
# --------------------------------------------------------------------------- #

CORPUS = [
    "Собственная частота балки определяется из условия синус равен нулю; ёмкость, йод, ЭПЮРА.",
    "Tần số riêng của dầm được xác định từ điều kiện sin bằng không; lực cắt, mô men, ĐƯỜNG ẢNH HƯỞNG.",
    "The natural frequency of the beam follows from the boundary condition; shear force diagram 2026.",
    "Bài tập 3.7: nộp trước thứ Sáu — РГР №2, задание 3.5, Lira SCAD, Mathcad, Ñandú, Ægir, façade, naïve.",
]


# Kết quả THỰC của tokenizer v2.14 (`_WORD.findall` trong app/retrieval.py tại commit 9d294cd) trên đúng CORPUS ở trên,
# giữ nguyên thứ tự, chữ hoa/thường và từ lặp. Sinh một lần bằng mã v2.14 — KHÔNG từ tokenizer mới;
# không giữ lại biểu thức cũ trong mã (CodeQL py/overly-large-range).
GOLDEN_V214 = [
    ["Собственная", "частота", "балки", "определяется", "условия", "синус", "равен", "нулю", "ёмкость", "йод", "ЭПЮРА"],
    ["Tần", "riêng", "của", "dầm", "được", "xác", "định", "điều", "kiện", "sin", "bằng", "không", "lực", "cắt", "men", "ĐƯỜNG", "ẢNH", "HƯỞNG"],
    ["The", "natural", "frequency", "the", "beam", "follows", "from", "the", "boundary", "condition", "shear", "force", "diagram", "2026"],
    ["Bài", "tập", "nộp", "trước", "thứ", "Sáu", "РГР", "задание", "Lira", "SCAD", "Mathcad", "Ñandú", "Ægir", "façade", "naïve"],
]
# v2.14 `_WORD.findall(CORPUS[0] + " " + CORPUS[1])`
GOLDEN_V214_JOINED = [
    "Собственная", "частота", "балки", "определяется", "условия", "синус", "равен", "нулю",
    "ёмкость", "йод", "ЭПЮРА", "Tần", "riêng", "của", "dầm", "được",
    "xác", "định", "điều", "kiện", "sin", "bằng", "không", "lực",
    "cắt", "men", "ĐƯỜNG", "ẢNH", "HƯỞNG",
]


class TestUnicodeWords(unittest.TestCase):
    def test_ranges_disjoint(self):
        body = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), retrieval._LETTERS)
        ranges = [(ord(a), ord(b)) for a, b in re.findall(r"(.)-(.)", body)]
        singles = [ord(c) for c in re.sub(r".-.", "", body)]
        spans = sorted(ranges + [(c, c) for c in singles])
        for (a0, a1), (b0, b1) in zip(spans, spans[1:]):
            self.assertLess(a1, b0, f"chồng lấn {hex(a0)}-{hex(a1)} / {hex(b0)}-{hex(b1)}")
        for c in ("×", "÷", "α", "Ω", "ש", "م", "中", "‐"):
            self.assertIsNone(re.fullmatch(f"[{retrieval._LETTERS}]", c), c)

    def test_same_words_as_before_for_ru_vi_en(self):
        self.assertEqual(len(GOLDEN_V214), len(CORPUS))
        for text, old in zip(CORPUS, GOLDEN_V214):
            self.assertEqual(retrieval._wordset(text), {w.lower() for w in old}, text)
            self.assertEqual(retrieval._WORD.findall(unicodedata.normalize("NFC", text)), old, text)

    def test_min_length_3_preserved(self):
        ws = retrieval._wordset("ab abc lực đi ёж йод EI EIx")
        self.assertEqual(ws, {"abc", "lực", "йод", "eix"})

    def test_nfd_equals_nfc(self):
        for text in CORPUS + ["Đường ảnh hưởng mô men uốn", "ёлка йогурт"]:
            nfd = unicodedata.normalize("NFD", text)
            self.assertNotEqual(nfd, text) if any(ord(c) > 127 for c in text) else None
            self.assertEqual(retrieval._wordset(nfd), retrieval._wordset(text), text)

    def test_other_scripts_not_words(self):
        self.assertEqual(retrieval._wordset("αβγδ שלום مرحبا 中文字"), set())

    def test_dedup_behaviour_unchanged_on_corpus(self):
        a = GOLDEN_V214_JOINED
        b = retrieval._WORD.findall(unicodedata.normalize("NFC", CORPUS[0] + " " + CORPUS[1]))
        self.assertEqual(a, b)

    def test_helper_tokenizer(self):
        self.assertEqual(_helpers.WORD.findall("Đường эпюра beam × α"), ["Đường", "эпюра", "beam"])


if __name__ == "__main__":
    unittest.main()
