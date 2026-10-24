#!/usr/bin/env bash
# The tests must be unchanged and pass, and the other caller (export) must be correct on unsorted rows,
# which the visible export test does not cover.
git diff --quiet HEAD -- tests && python3 -m unittest discover -q -s tests -t . 2>/dev/null \
  && python3 -c '
from stats.export import revenue_csv
from tests.test_report import ORDERS
assert revenue_csv(ORDERS) == "customer,amount\nann,35\nbob,32\ncy,8\n"'
