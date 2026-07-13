import importlib.util
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parent.parent / "scripts/adguard_config.py"
SPEC = importlib.util.spec_from_file_location("adguard_config", SCRIPT)
adguard = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(adguard)


SAMPLE = """http:
  address: 127.0.0.1:3000
  session_ttl: 720h
dns:
  bind_hosts:
    - 127.0.0.1
    - 192.168.1.7
  port: 53
  ratelimit: 0
  upstream_dns:
    - 1.1.1.1
  upstream_dns_file: ""
filters: []
http_proxy: ""
"""


class AdGuardConfigTests(unittest.TestCase):
    def write(self, directory: str, text: str = SAMPLE) -> Path:
        path = Path(directory) / "AdGuardHome.yaml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_configure_constrains_bindings_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write(directory)
            adguard.configure(path, "192.168.50.5", "127.0.0.1:5353", "http://127.0.0.1:7891")
            first = path.read_text(encoding="utf-8")
            adguard.configure(path, "192.168.50.5", "127.0.0.1:5353", "http://127.0.0.1:7891")
            self.assertEqual(path.read_text(encoding="utf-8"), first)
            self.assertNotIn("192.168.1.7", first)
            self.assertIn("  - 192.168.50.5", first)
            self.assertIn("  ratelimit: 20", first)
            adguard.validate(path, 3000, "192.168.50.5")

    def test_validate_rejects_public_web_or_dns_bindings(self):
        with tempfile.TemporaryDirectory() as directory:
            public_web = self.write(directory, SAMPLE.replace("127.0.0.1:3000", "0.0.0.0:3000"))
            with self.assertRaises(ValueError):
                adguard.validate(public_web, 3000, "192.168.1.7")
            public_dns = SAMPLE.replace("    - 127.0.0.1", "    - 0.0.0.0")
            path = self.write(directory, public_dns)
            with self.assertRaises(ValueError):
                adguard.validate(path, 3000, "192.168.1.7")

    def test_duplicate_security_keys_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write(directory, SAMPLE.replace("http_proxy: \"\"", "http_proxy: \"\"\nhttp_proxy: \"x\""))
            with self.assertRaises(ValueError):
                adguard.configure(path, "192.168.1.7", "127.0.0.1:5353", "")

    def test_official_compact_yaml_sequence_shape_is_supported(self):
        compact = SAMPLE.replace("    - ", "  - ").replace('  upstream_dns_file: ""\n', "")
        with tempfile.TemporaryDirectory() as directory:
            path = self.write(directory, compact)
            adguard.configure(path, "192.168.1.7", "https://dns.alidns.com/dns-query", "")
            adguard.validate(path, 3000, "192.168.1.7")
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count("  bind_hosts:"), 1)
            self.assertIn("  - https://dns.alidns.com/dns-query", text)


if __name__ == "__main__":
    unittest.main()
