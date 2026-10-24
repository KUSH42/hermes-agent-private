import unittest

from versions import compare


class CompareTest(unittest.TestCase):
    def test_numeric_parts(self):
        self.assertEqual(compare("1.10.0", "1.9.0"), 1)
        self.assertEqual(compare("10.0", "9.1"), 1)

    def test_prerelease_before_release(self):
        self.assertEqual(compare("1.0.0-rc1", "1.0.0"), -1)

    def test_build_metadata_ignored(self):
        self.assertEqual(compare("1.2.0+build.5", "1.2.0"), 0)

    def test_v_prefix(self):
        self.assertEqual(compare("v1.2", "v1.3"), -1)
