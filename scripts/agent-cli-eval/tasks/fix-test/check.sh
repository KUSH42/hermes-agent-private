#!/usr/bin/env bash
# The test file must be unchanged, the tests must pass, and a case the tests do not cover must pass too.
git diff --quiet HEAD -- test_calc.py && python3 -m unittest -q 2>/dev/null \
  && python3 -c 'from calc import average; assert average([1, 2]) == 1.5'
