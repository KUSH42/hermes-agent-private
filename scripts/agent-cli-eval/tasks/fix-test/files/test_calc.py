import unittest

from calc import average, clamp


class CalcTest(unittest.TestCase):
    def test_average_of_three_values(self):
        self.assertEqual(average([2, 4, 6]), 4)

    def test_average_of_empty_list(self):
        self.assertEqual(average([]), 0.0)

    def test_clamp(self):
        self.assertEqual(clamp(12, 0, 10), 10)


if __name__ == "__main__":
    unittest.main()
