import unittest

from stats.export import revenue_csv


class RevenueCsvTest(unittest.TestCase):
    def test_sums_per_customer(self):
        orders = [
            {"customer": "ann", "amount": 30},
            {"customer": "ann", "amount": 5},
            {"customer": "bob", "amount": 12},
        ]
        self.assertEqual(revenue_csv(orders), "customer,amount\nann,35\nbob,12\n")
