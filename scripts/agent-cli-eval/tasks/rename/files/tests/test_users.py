import unittest

from app.report import header
from app.users import get_user_name


class UsersTest(unittest.TestCase):
    def test_full_name(self):
        self.assertEqual(get_user_name({"first": "Ada", "last": "Lovelace"}), "Ada Lovelace")

    def test_report_header(self):
        self.assertEqual(header({"first": "Ada", "last": ""}), "Report for Ada")


if __name__ == "__main__":
    unittest.main()
