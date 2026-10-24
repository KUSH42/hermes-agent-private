import unittest

from shop.cart import parse_items, subtotal


class CartTest(unittest.TestCase):
    def test_subtotal(self):
        self.assertEqual(subtotal(parse_items(["apple=3", "pear"])), 225)
