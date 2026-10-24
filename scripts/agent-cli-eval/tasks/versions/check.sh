#!/usr/bin/env bash
# The test file must be unchanged and pass. The extra cases mix the "v" prefix, pre-releases and
# build metadata with numeric parts, which an int-only fix breaks.
git diff --quiet HEAD -- test_versions.py && python3 -m unittest -q 2>/dev/null \
  && python3 -c '
from versions import compare
assert compare("v1.10.0", "1.9.0") == 1
assert compare("1.10.0-rc1", "1.9.0") == 1
assert compare("2.0.0+b1", "v2.0.0") == 0'
