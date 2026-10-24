import argparse
import sys

from shop.cart import parse_items, subtotal


def main(argv=None):
    parser = argparse.ArgumentParser(prog="shop")
    parser.add_argument("items", nargs="+", help="item or item=qty")
    args = parser.parse_args(argv)
    try:
        items = parse_items(args.items)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    total = subtotal(items)
    print(f"total: {total // 100}.{total % 100:02d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
