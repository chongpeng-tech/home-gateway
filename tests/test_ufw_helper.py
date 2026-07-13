import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parent.parent / "scripts/home-gateway-ufw.py"
SPEC = importlib.util.spec_from_file_location("ufw_helper", SCRIPT)
helper = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(helper)


class UfwHelperTests(unittest.TestCase):
    def test_inactive_ufw_preserves_rules_and_inventory(self):
        owner = "d" * 32
        previous = helper.desired_rules(
            "eno1", "192.168.50.0/24", 8088,
            tailscale=False, adguard=False, owner=owner,
        )
        argv = ["home-gateway-ufw", "reconcile", "--interface", "eno1",
                "--cidr", "192.168.50.0/24", "--admin-port", "8088"]
        with mock.patch.object(sys, "argv", argv), \
             mock.patch.object(helper.os, "geteuid", return_value=0, create=True), \
             mock.patch.object(helper, "_find_ufw", return_value="/usr/sbin/ufw"), \
             mock.patch.object(helper, "load_state", return_value=(2, owner, previous)), \
             mock.patch.object(helper, "ufw_active", return_value=False), \
             mock.patch.object(helper, "delete_rules") as delete, \
             mock.patch.object(helper, "save_state") as save:
            self.assertEqual(helper.main(), 0)
        delete.assert_not_called()
        save.assert_not_called()

    def test_rules_are_reconstructed_from_validated_fields(self):
        owner = "a" * 32
        rules = helper.desired_rules(
            "eno1", "192.168.50.0/24", 8088,
            tailscale=True, adguard=True, owner=owner,
        )
        self.assertEqual(len(rules), 4)
        self.assertTrue(all(rule[-1].endswith(f"[hg2:{owner}]") for rule in rules))
        self.assertEqual(helper.validate_inputs("eno1", "192.168.50.9/24", 8088),
                         ("eno1", "192.168.50.0/24", 8088))
        for cidr in ("0.0.0.0/0", "100.64.0.0/10", "203.0.113.0/24"):
            with self.subTest(cidr=cidr), self.assertRaises(ValueError):
                helper.validate_inputs("eno1", cidr, 8088)

    def test_state_rejects_arbitrary_ufw_arguments(self):
        owner = "b" * 32
        valid = helper.desired_rules(
            "eno1", "192.168.50.0/24", 8088,
            tailscale=True, adguard=True, owner=owner,
        )
        self.assertEqual(
            helper.validate_state_value({"version": 2, "owner": owner, "rules": valid}),
            (2, owner, valid),
        )
        with self.assertRaises(RuntimeError):
            helper.validate_state_value({"version": 1, "rules": [["allow", "delete", "any"]]})
        with self.assertRaises(RuntimeError):
            helper.validate_state_value({"version": 2, "owner": "c" * 32, "rules": valid})


if __name__ == "__main__":
    unittest.main()
