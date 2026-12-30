"""PDF từ «Microsoft Print to PDF»: glyph chỉ số thiếu mã Unicode. Dùng PDF tự tạo, không dùng tài liệu thật."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import pdf_text
import rag

CAMBRIA = {0x0003: " ", 0x0372: "0", 0x0373: "1", 0x0D4C: "=", 0x072F: "\U0001D440", 0x07DC: "\U0001D6FF"}


def make_pdf(path, runs, cmap):
    """runs: [(các mã glyph, x, y, cỡ chữ)]"""
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject as N, NumberObject
    w = PdfWriter()
    page = w.add_blank_page(width=600, height=800)
    uni = DecodedStreamObject()
    pairs = "\n".join(f"<{c:04X}> <{s.encode('utf-16-be').hex().upper()}>" for c, s in cmap.items())
    uni.set_data(("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n1 begincodespacerange\n<0000> <FFFF>\n"
                  f"endcodespacerange\n{len(cmap)} beginbfchar\n{pairs}\nendbfchar\nendcmap\nend\nend").encode())
    kid = DictionaryObject({N("/Type"): N("/Font"), N("/Subtype"): N("/CIDFontType2"), N("/BaseFont"): N("/CIDFont+F3"),
                            N("/DW"): NumberObject(500)})
    font = DictionaryObject({N("/Type"): N("/Font"), N("/Subtype"): N("/Type0"), N("/BaseFont"): N("/CIDFont+F3"),
                             N("/Encoding"): N("/Identity-H"), N("/ToUnicode"): w._add_object(uni),
                             N("/DescendantFonts"): ArrayObject([w._add_object(kid)])})
    body = DecodedStreamObject()
    body.set_data("\n".join(f"BT /F3 {size} Tf 1 0 0 1 {x} {y} Tm <{''.join(f'{c:04X}' for c in codes)}> Tj ET"
                            for codes, x, y, size in runs).encode())
    page[N("/Resources")] = DictionaryObject({N("/Font"): DictionaryObject({N("/F3"): w._add_object(font)})})
    page[N("/Contents")] = w._add_object(body)
    w.write(str(path))


class TestPdfText(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.path = Path(t.name) / "a.pdf"

    def read(self, runs, cmap=CAMBRIA):
        make_pdf(self.path, runs, cmap)
        return "".join(rag.read_doc_text(self.path).split())

    def test_subscript_and_power_share_one_glyph(self):
        four = 0x0B38
        self.assertEqual(self.read([([0x072F], 50, 700, 14), ([four], 62, 697, 10)]), "\U0001D440₄")
        self.assertEqual(self.read([([0x0373, 0x0372], 50, 700, 14), ([four], 66, 705, 10)]), "10⁴")

    def test_negative_power_and_letter_indices(self):
        self.assertEqual(self.read([([0x0373, 0x0372], 50, 700, 14), ([0x0B3F], 66, 705, 10), ([0x0B37], 72, 705, 10)]),
                         "10⁻³")
        self.assertEqual(self.read([([0x07DC], 50, 700, 14), ([0x0BDC, 0x0BDD], 62, 697, 10)]), "\U0001D6FFᵢⱼ")

    def test_unknown_position_never_joins_the_number(self):
        self.assertEqual(self.read([([0x0373, 0x0372], 50, 700, 14), ([0x0B38], 66, 700, 10)]), "10_4")

    def test_large_brackets(self):
        self.assertEqual(self.read([([0x0D6E, 0x0373, 0x0D72], 50, 700, 14)]), "(1)")

    def test_other_fonts_are_untouched(self):
        # Chữ Oriya thật có mã Unicode, và font khác không phải Cambria Math
        self.assertEqual(self.read([([0x0B38], 50, 700, 14)], {**CAMBRIA, 0x0B38: "ସ"}), "ସ")
        self.assertEqual(self.read([([0x0373, 0x0B38], 50, 700, 14)], {0x0373: "ж"}), "жସ")

    def test_task_text_keeps_the_power(self):
        self.assertIn("10^(4)", rag._clean_step_text("P = 10⁴ Н, M₁"))
        self.assertIn("M1", rag._clean_step_text("P = 10⁴ Н, M₁"))

    def test_index_rereads_pdf_when_reader_changes(self):
        import argparse
        import json
        import numpy as np
        root = self.path.parent
        (root / "data/papers/m").mkdir(parents=True)
        make_pdf(root / "data/papers/m/a.pdf", [([0x0373] * 50, 50, 700, 14)], CAMBRIA)
        args = argparse.Namespace(data=str(root / "data"), index=str(root / "index"), rebuild=False)
        with patch.object(rag, "check_ollama"), \
                patch.object(rag, "ollama_embed", side_effect=lambda x, *a, **k: list(np.ones((len(x), 4), "float32"))) as embed:
            rag.cmd_index(args)
            first = embed.call_count
            rag.cmd_index(args)
            self.assertEqual(embed.call_count, first)
            with patch.object(pdf_text, "VERSION", pdf_text.VERSION + 1):
                rag.cmd_index(args)
            self.assertGreater(embed.call_count, first)
        files = json.loads((root / "index/manifest.json").read_text("utf-8"))["files"]
        self.assertTrue(next(iter(files.values()))["sig"].endswith(f"|p{pdf_text.VERSION + 1}"))


if __name__ == "__main__":
    unittest.main()
