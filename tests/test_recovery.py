import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from recovery import Drill, digest


class Recovery(unittest.TestCase):
    def setUp(self):
        self.d = Drill()
        self.addCleanup(self.d.temp.cleanup)
        self.original = self.d.inventory()
        self.assertEqual(self.d.snapshot(), 3)
        self.d.update()
        self.current = self.d.inventory()
        self.assertEqual(self.d.snapshot(), 2)

    def tearDown(self):
        self.assertEqual(self.d.inventory(), self.current)

    def test_restore_and_rollback(self):
        for n, expected in [(1,self.current), (0,self.original), (1,self.current)]:
            folder = self.d.restore(n)
            self.assertEqual({p.name:digest(p) for p in folder.iterdir()}, expected)

    def test_corrupt_delta(self):
        (self.d.vault / "1/notes.txt").write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            self.d.restore(1)
        self.assertTrue(self.d.restore(0).exists())

    def test_missing_base(self):
        (self.d.vault / "0").rename(self.d.root / "missing")
        with self.assertRaises(ValueError):
            self.d.restore(1)

    def test_missing_increment(self):
        self.assertEqual(self.d.snapshot(), 0)
        (self.d.vault / "1").rename(self.d.root / "missing")
        with self.assertRaises(ValueError):
            self.d.restore(2)
        self.assertTrue(self.d.restore(0).exists())

    def test_manifest_change(self):
        (self.d.vault / "1/manifest.json").write_bytes(b'{"project":"thesis"}')
        with self.assertRaises(ValueError):
            self.d.restore(1)
        self.assertFalse(list(self.d.root.glob("restored-*")))

    def test_extra_payload(self):
        (self.d.vault / "1/history.jsonl").write_bytes(b"private")
        with self.assertRaises(ValueError):
            self.d.restore(1)

    def test_damaged_base(self):
        (self.d.vault / "0/sample.wav").write_bytes(b"bad")
        with self.assertRaises(ValueError):
            self.d.restore(1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
