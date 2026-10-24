import unittest

from stats.report import status_report

ORDERS = [
    {"customer": "ann", "status": "paid", "amount": 30},
    {"customer": "bob", "status": "open", "amount": 12},
    {"customer": "ann", "status": "paid", "amount": 5},
    {"customer": "cy", "status": "open", "amount": 8},
    {"customer": "bob", "status": "paid", "amount": 20},
]


class StatusReportTest(unittest.TestCase):
    def test_counts_each_status(self):
        self.assertEqual(status_report(ORDERS), ["open: 2", "paid: 3"])
