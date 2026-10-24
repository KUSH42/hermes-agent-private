from shop.catalog import PRICES


def parse_items(args):
    """Turn ["apple=3", "pear"] into [("apple", 3), ("pear", 1)]."""
    items = []
    for arg in args:
        sku, _, qty = arg.partition("=")
        if sku not in PRICES:
            raise ValueError(f"unknown item: {sku}")
        items.append((sku, int(qty or 1)))
    return items


def subtotal(items):
    return sum(PRICES[sku] * qty for sku, qty in items)
