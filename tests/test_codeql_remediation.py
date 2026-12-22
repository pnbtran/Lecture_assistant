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
import lecture_tool as lt
import claude_optin as api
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


class TestOptinKeyHelpers(unittest.TestCase):
    """claude_optin.valid_key / same_secret — dùng chung cho luồng dòng lệnh và luồng web."""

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
    """Không còn phép so ==/!= nào giữa khóa API và một giá trị khác trong hai module Claude."""

    def test_static(self):
        offenders = []
        for name in ("claude_optin.py", "claude_web.py"):
            tree = ast.parse((APP / name).read_text("utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Compare) and any(isinstance(op, (ast.Eq, ast.NotEq)) for op in node.ops):
                    parts = [ast.unparse(x) for x in [node.left, *node.comparators]]
                    if any("API_KEY" in x or x in ("key", "r.credential", "self._key") for x in parts):
                        offenders.append(f"{name}:{node.lineno}: {ast.unparse(node)}")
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

        # ---- rà soát vòng đời KeyBinding (22/12) ----
        def track(self):
            created = []

            class Tracking(web.KeyBinding):
                def __init__(self, key):
                    super().__init__(key)
                    created.append(self)
            self.enterContext(patch.object(web, "KeyBinding", Tracking))
            return created

        def prep(self):
            """Như prepare() gốc nhưng không đòi 'chưa từng gọi HTTPS' (dùng sau một lượt đã gửi)."""
            status, review = self.post("prepare", self.start)
            self.assertEqual(status, 200, review)
            return review

        def assert_released(self, created):
            cur = self.review.current.credential if self.review.current else None
            held = [b for b in created if b is not cur and b._key is not None]
            self.assertEqual(held, [], "còn giữ tham chiếu khóa của lượt đã kết thúc")

        def test_rem_released_on_every_outcome(self):
            created = self.track()
            r = self.prep()                                       # huỷ
            self.post("cancel", dict(ticket=r["ticket"]))
            self.assert_released(created)
            r = self.prep()                                       # che chữ không tìm thấy
            self.assertEqual(self.post("redact", dict(ticket=r["ticket"], phrase="KHÔNG-CÓ"))[0], 400)
            self.assert_released(created)
            r = self.prep()                                       # che chữ thành công -> lượt mới
            status, r = self.post("redact", dict(ticket=r["ticket"], phrase="Beam"))
            self.assertEqual(status, 200)
            self.assert_released(created)
            self.assertIsNotNone(self.review.current.credential._key)
            self.assertEqual(self.post("confirm", self.approval(r) | dict(code="x"))[0], 403)   # sai mã
            self.assert_released(created)
            r = self.prep()                                       # hết hạn (bộ hẹn giờ)
            self.review.expire(r["ticket"])
            self.assert_released(created)
            r = self.prep()                                       # lỗi khi gửi
            self.conn.request.side_effect = OSError("boom")
            self.assertEqual(self.post("confirm", self.approval(r))[0], 502)
            self.assert_released(created)
            self.conn.request.side_effect = None
            r = self.prep()                                       # ngoại lệ bất ngờ trong handle
            with patch.object(web.api, "private_payload", side_effect=RuntimeError("x")):
                self.assertEqual(self.post("confirm", self.approval(r))[0], 400)
            self.assert_released(created)
            r = self.prep()                                       # thành công trọn vẹn (3 lượt)
            for _ in range(3):
                status, r = self.post("confirm", self.approval(r))
                self.assertEqual(status, 200, r)
            self.assertEqual(r["state"], "done")
            self.assertIsNone(self.review.current)
            self.assertTrue(all(b._key is None for b in created))

        def test_rem_sent_key_is_checked_key(self):
            self.parts.pop()
            r = self.prep()
            self.assertEqual(self.post("confirm", self.approval(r))[0], 200)
            self.assertEqual(self.conn.request.call_args.kwargs["headers"]["x-api-key"], FAKE_KEY)
            # khóa đổi NGAY SAU khi đã so khớp (lúc ghi 'approved') -> không gửi
            r = self.prep()
            real = api.record

            def record(task, scope, status, **kw):
                real(task, scope, status, **kw)
                if status == "approved":
                    os.environ["ANTHROPIC_API_KEY"] = "rotated-after-check"
            calls = self.conn.request.call_count
            with patch.object(web.api, "record", side_effect=record):
                self.assertEqual(self.post("confirm", self.approval(r))[0], 403)
            self.assertEqual(self.conn.request.call_count, calls)
            self.assertIn('"invalidated"', self.log.read_text())

        def test_rem_invalid_keys_refused_before_work(self):
            for bad in ("khóa-ключ", "sk ant", "sk\r\nX-Evil: 1", "x" * 600):
                with patch.dict(os.environ, ANTHROPIC_API_KEY=bad):
                    self.assertFalse(self.post("files", {})[1]["configured"])
                    self.assertEqual(self.post("prepare", self.start)[0], 400)
            self.asr.assert_not_called()
            self.https.assert_not_called()

        def test_rem_key_not_in_any_file(self):
            """v2.15.3: sau một lượt gửi đủ + một phản hồi chứa khóa (502), khóa không nằm trong tệp nào
            (nhật ký, kết quả, tệp tạm của dự án lẫn thư mục tạm hệ thống)."""
            import tempfile as _tf
            tmp = Path(_tf.gettempdir())
            before = {p for p in tmp.rglob("*") if p.is_file()} if tmp.is_dir() else set()
            r = self.prepare()
            while r.get("state") == "review":
                status, r = self.post("confirm", self.approval(r))
                self.assertEqual(status, 200, r)
            self.response.read.side_effect = [json.dumps({"content": [{"type": "text", "text": "echo " + FAKE_KEY}]}).encode()]
            status, out = self.post("confirm", self.approval(self.prep()))
            self.assertEqual(status, 502, out)
            self.assertNotIn(FAKE_KEY, json.dumps(out))
            needle = FAKE_KEY.encode()
            files = [p for p in self.root.rglob("*") if p.is_file()]
            files += [p for p in (tmp.rglob("*") if tmp.is_dir() else []) if p.is_file() and p not in before]
            self.assertTrue(any(p.name == "summary.txt" for p in files))
            for p in files:
                try:
                    blob = p.read_bytes()
                except OSError:
                    continue
                self.assertNotIn(needle, blob, p.name)
                self.assertNotIn(FAKE_KEY.encode("utf-16-le"), blob, p.name)

        def test_rem_concurrent_confirms(self):
            import threading
            self.parts.pop()
            r = self.prepare()
            gate = threading.Event()

            def slow(*a, **k):
                gate.wait(2)
            self.conn.request.side_effect = slow
            out = []
            ts = [threading.Thread(target=lambda: out.append(self.post("confirm", self.approval(r))[0]))
                  for _ in range(4)]
            for t in ts:
                t.start()
            import time as _t
            _t.sleep(0.3)
            gate.set()
            for t in ts:
                t.join(5)
            self.assertEqual(sorted(out), [200, 409, 409, 409])
            self.conn.request.assert_called_once()

    for _name in dir(_BASE):                  # không chạy lại các ca của lớp gốc
        if _name.startswith("test_") and not _name.startswith("test_rem_"):
            setattr(WebRemediation, _name, None)
del _BASE                                     # không để bộ nạp unittest thu lại lớp gốc lần nữa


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
