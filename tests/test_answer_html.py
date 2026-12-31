"""Câu trả lời trên web: ghi chú kiểm tra chéo chứa [4], ** không được làm vỡ HTML. Cần Node, không cần trình duyệt."""
import json
import re
import shutil
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path

CORE = Path(__file__).resolve().parents[1] / "app/ui/core.js"


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.text, self.titles, self.cites = "", [], []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "span":
            self.titles.append(a.get("title"))
        if a.get("class") == "cite":
            self.cites.append(a["data-n"])

    def handle_data(self, data):
        self.text += data


@unittest.skipUnless(shutil.which("node"), "Cần Node để chạy JavaScript")
class TestAnswerHtml(unittest.TestCase):
    def render(self, answer, note):
        src = CORE.read_text("utf-8")
        start = src.index("const esc=")
        parts = [src[start:src.index("\n", start)], re.search(r"^const VERD=.*?^(?=const |let |function )", src, re.S | re.M).group()]
        for a, b in (("function citation(", "const viDate="), ("const tip=", "function render(")):
            parts.append(src[src.index(a):src.index(b, src.index(a))])
        data = {"answer": answer, "claims": [{"text": answer, "verdict": "partial", "note": note}]}
        js = "\n".join(parts) + f"\nprocess.stdout.write(answerHtml({json.dumps(data)}));"
        out = subprocess.run(["node", "-"], input=js.encode(), capture_output=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr.decode("utf-8", "replace"))
        return Page(out.stdout.decode("utf-8"))

    def test_citation_in_note_stays_in_the_title(self):
        page = self.render("Ma trận khối lượng [4][5].", 'Nguồn [4], [5] thiếu "E", **A**, <b>')
        self.assertEqual(page.text, "Ma trận khối lượng 45.")
        self.assertEqual(page.cites, ["4", "5"])
        self.assertEqual(len(page.titles), 1)
        self.assertTrue(page.titles[0].endswith('Nguồn [4], [5] thiếu "E", **A**, <b>'))

    def test_plain_note_and_bold_answer(self):
        page = self.render("Số **3** [1].", "chỉ đúng một phần")
        self.assertEqual((page.text, page.cites), ("Số 3 1.", ["1"]))


if __name__ == "__main__":
    unittest.main()
