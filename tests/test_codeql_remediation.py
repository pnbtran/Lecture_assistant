"""Kiểm thử hồi quy cho đợt sửa cảnh báo CodeQL (22/12/2026).

HIGH   app/claude_web.py:113  py/weak-sensitive-data-hashing — SHA-256 của ANTHROPIC_API_KEY
MEDIUM app/retrieval.py:137   py/overly-large-range        — dải À-ỹ trùm Cyrillic/Hy Lạp/Ả Rập…
MEDIUM tests/_helpers.py:22   py/overly-large-range

Chỉ dùng khóa giả và dữ liệu tổng hợp; không gọi mạng.
"""
import ast
import copy
import dataclasses
import json
import os
import pickle
import re
import unicodedata
import unittest
from pathlib import Path
from unittest.mock import patch

import _helpers  # noqa: F401  (đặt sys.path)
import claude_web as web
import retrieval

APP = Path(__file__).resolve().parent.parent / "app"
FAKE_KEY = "key-only-in-header"


# --------------------------------------------------------------------------- #
# HIGH — ràng buộc khóa API
# --------------------------------------------------------------------------- #

class TestKeyBinding(unittest.TestCase):
    def test_matches_constant_time_and_types(self):
        b = web.KeyBinding("sk-test-AAAA")
        self.assertTrue(b.matches("sk-test-AAAA"))
        for other in ("sk-test-AAAB", "", None, 123, b"sk-test-AAAA", ["sk-test-AAAA"]):
            self.assertFalse(b.matches(other), other)

    def test_forget_is_final(self):
        b = web.KeyBinding("sk-test-AAAA")
        b.forget()
        self.assertFalse(b.matches("sk-test-AAAA"))

    def test_missing_key_refused(self):
        for bad in (None, "", 0):
            with self.assertRaises(PermissionError):
                web.KeyBinding(bad)

    def test_never_rendered_or_serialized(self):
        secret = "sk-test-SECRET-123"
        b = web.KeyBinding(secret)
        for text in (repr(b), str(b), f"{b}"):
            self.assertNotIn(secret, text)
        for dump in (lambda: pickle.dumps(b), lambda: copy.deepcopy(b), lambda: copy.copy(b), lambda: json.dumps(b)):
            with self.assertRaises(TypeError):
                dump()
        self.assertFalse(hasattr(b, "__dict__"))                 # __slots__: không có thuộc tính lạ
        r = web.Review("s", Path("x"), Path("y"), "claude-test", "vi", ["a"], credential=b)
        self.assertNotIn(secret, repr(r))
        with self.assertRaises(TypeError):                       # asdict sao chép sâu -> từ chối, không lộ khóa
            dataclasses.asdict(r)

    def test_same_helper(self):
        self.assertTrue(web._same("123456", "123456"))
        for a, b in (("123456", "123457"), ("123456", 123456), (None, None), ("123456", None)):
            self.assertFalse(web._same(a, b))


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


try:
    import test_claude_web as base            # cần Python ≥ 3.11 (enterContext), như bộ kiểm thử gốc
    _BASE = base.Web
except Exception:                             # pragma: no cover
    _BASE = None


if _BASE is not None:
    class WebRemediation(_BASE):
        """Luồng web thật (handler + TLS giả) như test_claude_web, chỉ chạy các ca test_rem_*."""

        def binding(self):
            return self.review.current.credential

        def test_rem_binding_kept_as_reference_not_hash(self):
            r = self.prepare()
            b = self.binding()
            self.assertIsInstance(b, web.KeyBinding)
            import hashlib
            digest = hashlib.sha256(FAKE_KEY.encode()).hexdigest()
            dump = repr(self.review.current) + repr(vars(self.review.current))
            self.assertNotIn(digest, dump)
            self.assertNotIn(FAKE_KEY, dump)
            self.assertTrue(b.matches(FAKE_KEY))
            self.assertEqual(self.post("cancel", dict(ticket=r["ticket"]))[0], 200)
            self.assertFalse(b.matches(FAKE_KEY))                  # huỷ -> ràng buộc bị xoá

        def test_rem_key_removed_or_rotated_before_confirm(self):
            for env in ("", "rotated-key"):
                r = self.prepare()
                with patch.dict(os.environ, ANTHROPIC_API_KEY=env):
                    self.assertEqual(self.post("confirm", self.approval(r))[0], 403)
                self.assertIsNone(self.review.current)
            self.https.assert_not_called()

        def test_rem_one_attempt_then_replay_refused(self):
            r = self.prepare()
            b = self.binding()
            wrong = "000000" if r["code"] != "000000" else "111111"
            self.assertEqual(self.post("confirm", self.approval(r) | dict(code=wrong))[0], 403)
            self.assertFalse(b.matches(FAKE_KEY))                  # ràng buộc dùng một lần
            self.assertEqual(self.post("confirm", self.approval(r))[0], 409)   # mã đúng nhưng vé đã tiêu
            self.https.assert_not_called()

        def test_rem_code_type_confusion(self):
            for bad in (None, 123456, ["123456"], {"c": 1}, "", " " * 6):
                r = self.prepare()
                payload = self.approval(r) | dict(code=bad if bad != 123456 else int(r["code"]))
                self.assertEqual(self.post("confirm", payload)[0], 403, bad)
                self.assertIsNone(self.review.current)
            self.https.assert_not_called()

        def test_rem_code_format_and_rotation(self):
            r = self.prepare()
            codes = []
            for _ in range(3):
                self.assertRegex(r["code"], r"^\d{6}$")
                self.assertTrue(0 < r["ttl"] <= 120)
                codes.append(r["code"])
                status, r = self.post("confirm", self.approval(r))
                self.assertEqual(status, 200, r)
            self.assertNotEqual(codes[0], codes[1])
            self.assertNotEqual(codes[1], codes[2])

        def test_rem_expiry_forgets_binding(self):
            r = self.prepare()
            b = self.binding()
            self.review.expire(r["ticket"])
            self.assertIsNone(self.review.current)
            self.assertFalse(b.matches(FAKE_KEY))
            self.assertEqual(self.post("confirm", self.approval(r))[0], 409)
            self.https.assert_not_called()

        def test_rem_key_not_leaked_on_transport_error(self):
            r = self.prepare()
            self.conn.request.side_effect = RuntimeError("boom " + FAKE_KEY)
            status, out = self.post("confirm", self.approval(r))     # post() đã kiểm khóa không có trong phản hồi
            self.assertEqual(status, 502)
            self.assertNotIn(FAKE_KEY, json.dumps(out))
            self.assertNotIn(FAKE_KEY, self.log.read_text())

    for _name in dir(_BASE):                  # không chạy lại các ca của lớp gốc
        if _name.startswith("test_") and not _name.startswith("test_rem_"):
            setattr(WebRemediation, _name, None)
del _BASE                                     # không để bộ nạp unittest thu lại lớp gốc lần nữa


# --------------------------------------------------------------------------- #
# MEDIUM — dải ký tự Unicode
# --------------------------------------------------------------------------- #

OLD_WORD = re.compile(r"[А-Яа-яЁёA-Za-zÀ-ỹ0-9]{3,}")     # bản v2.14 (để so: chỉ khác ở chữ ngoài Nga/Latin)

CORPUS = [
    "Собственная частота балки определяется из условия синус равен нулю; ёмкость, йод, ЭПЮРА.",
    "Tần số riêng của dầm được xác định từ điều kiện sin bằng không; lực cắt, mô men, ĐƯỜNG ẢNH HƯỞNG.",
    "The natural frequency of the beam follows from the boundary condition; shear force diagram 2026.",
    "Bài tập 3.7: nộp trước thứ Sáu — РГР №2, задание 3.5, Lira SCAD, Mathcad, Ñandú, Ægir, façade, naïve.",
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
        for text in CORPUS:
            old = {w.lower() for w in OLD_WORD.findall(text)}
            self.assertEqual(retrieval._wordset(text), old, text)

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
        a = OLD_WORD.findall(CORPUS[0] + " " + CORPUS[1])
        b = retrieval._WORD.findall(unicodedata.normalize("NFC", CORPUS[0] + " " + CORPUS[1]))
        self.assertEqual(a, b)

    def test_helper_tokenizer(self):
        self.assertEqual(_helpers.WORD.findall("Đường эпюра beam × α"), ["Đường", "эпюра", "beam"])


if __name__ == "__main__":
    unittest.main()
