import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from gateway.subscription import SubscriptionError, SubscriptionImporter, validate_subscription_url


class SubscriptionValidationTests(unittest.TestCase):
    def test_accepts_and_normalizes_https(self):
        value = validate_subscription_url("  HTTPS://机场.example/api/sub?token=abc  ")
        self.assertEqual(value, "https://xn--mes358a.example/api/sub?token=abc")

    def test_rejects_unsafe_or_ambiguous_urls(self):
        invalid = [
            "", "http://example.com/sub", "https://localhost/sub", "https://user:pass@example.com/sub",
            "https://example.com/sub#token", "https://example.com/a|https://other.example/b",
            "https://127.0.0.1/sub", "https://192.168.50.10/sub", "https://[::1]/sub",
            "https://127.1/sub", "https://2130706433/sub", "https://0x7f.0.0.1/sub",
        ]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_subscription_url(value)

    def test_private_queue_returns_only_sanitized_result(self):
        with tempfile.TemporaryDirectory() as directory:
            queue = Path(directory)
            importer = SubscriptionImporter(directory, timeout=2)

            def helper():
                request = queue / "request.json"
                deadline = time.monotonic() + 1
                while not request.exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
                data = json.loads(request.read_text(encoding="utf-8"))
                request.unlink()
                (queue / "result.json").write_text(json.dumps({
                    "id": data["id"], "ok": True, "message": "订阅已更新", "updated_at": 5,
                }), encoding="utf-8")

            thread = threading.Thread(target=helper)
            thread.start()
            result = importer.import_url("https://airport.example/sub?token=secret")
            thread.join(timeout=2)
            self.assertEqual(result, {"message": "订阅已更新", "updated_at": 5})
            self.assertNotIn("secret", json.dumps(result))

    def test_helper_failure_is_reported_without_url(self):
        with tempfile.TemporaryDirectory() as directory:
            queue = Path(directory)
            importer = SubscriptionImporter(directory, timeout=2)

            def helper():
                request = queue / "request.json"
                while not request.exists():
                    time.sleep(0.01)
                data = json.loads(request.read_text(encoding="utf-8"))
                request.unlink()
                (queue / "result.json").write_text(json.dumps({
                    "id": data["id"], "ok": False, "message": "订阅读取失败",
                }), encoding="utf-8")

            thread = threading.Thread(target=helper)
            thread.start()
            with self.assertRaisesRegex(SubscriptionError, "订阅读取失败"):
                importer.import_url("https://airport.example/sub?token=secret")
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
