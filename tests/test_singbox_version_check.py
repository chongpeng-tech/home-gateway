import unittest

from scripts.singbox_version_check import parse_supported_version


class SingBoxVersionCheckTests(unittest.TestCase):
    def test_accepts_only_audited_minor_series(self):
        self.assertEqual(parse_supported_version("sing-box version 1.12.9"), (1, 12, 9))
        self.assertEqual(parse_supported_version("sing-box version 1.13.14"), (1, 13, 14))
        for output in ("sing-box 1.11.15", "sing-box 1.14.0", "sing-box 2.0.0", "unknown"):
            with self.subTest(output=output), self.assertRaises(ValueError):
                parse_supported_version(output)


if __name__ == "__main__":
    unittest.main()
