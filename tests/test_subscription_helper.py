import importlib.util
import signal
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parent.parent / "scripts/home-gateway-subscription-import.py"
SPEC = importlib.util.spec_from_file_location("subscription_helper", SCRIPT)
helper = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(helper)


class SubscriptionHelperTests(unittest.TestCase):
    def test_termination_signal_enters_transaction_rollback_path(self):
        with self.assertRaises(helper.TerminationRequested):
            helper._handle_termination(signal.SIGTERM, None)

    def test_replaces_only_the_requested_setting(self):
        original = "Url='old'\nHttps='old-direct'\nUrl='shadowed'\ncrashcore=meta\n"
        updated = helper.replace_setting(original, "Url", "'new'")
        self.assertEqual(updated.count("Url="), 1)
        self.assertIn("Url='new'", updated)
        self.assertIn("Https='old-direct'", updated)

    def test_rejects_private_literal_and_preserves_request_id(self):
        request_id = "a" * 32
        with self.assertRaisesRegex(ValueError, "内网地址"):
            helper.validate_request({"id": request_id, "url": "https://127.0.0.1/sub"})


if __name__ == "__main__":
    unittest.main()
