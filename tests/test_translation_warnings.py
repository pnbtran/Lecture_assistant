"""Cảnh báo bản dịch: bỏ báo nhầm số nhỏ viết bằng chữ, giữ mọi cảnh báo còn lại."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import evidence


class TestTranslationWarnings(unittest.TestCase):
    def quiet(self, src, vi):
        self.assertEqual(evidence.translation_warnings(src, vi), [])

    def warns(self, src, vi):
        self.assertTrue(evidence.translation_warnings(src, vi), (src, vi))

    def test_small_number_words_are_quiet(self):
        self.quiet("Будет две задачи. Первая задача общая, рама с двумя степенями свободы.",
                   "Sẽ có hai bài tập. Bài tập đầu tiên là chung, khung có hai bậc tự do.")

    def test_digits_in_the_source_still_warn(self):
        self.warns("Задача 2. Всего 4 варианта.", "Bài toán 2. Có 5 phương án.")
        self.warns("Рама имеет 2 опоры.", "Khung có 3 gối.")
        self.quiet("Есть две схемы, задача 2.", "Có hai sơ đồ, bài toán 2.")

    def test_units_signs_powers_and_larger_words_still_warn(self):
        self.warns("Длина пять метров.", "Chiều dài 6 m.")
        self.warns("Момент −5.", "Mô men 5.")
        self.warns("Нагрузка 10^4 Н.", "Tải trọng 10^3 N.")
        self.warns("Угол тридцать.", "Góc 40.")
        self.warns("Масса $M_1=2$.", "Khối lượng $M_1=3$.")


if __name__ == "__main__":
    unittest.main()
