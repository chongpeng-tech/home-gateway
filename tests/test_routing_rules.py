import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parent.parent / "scripts/routing_rules.py"
SPEC = importlib.util.spec_from_file_location("routing_rules", SCRIPT)
routing = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(routing)


class RoutingRuleOwnershipTests(unittest.TestCase):
    def test_marked_project_rules_and_unrelated_rules_are_accepted(self):
        payload = """*filter
:HG-SINGBOX-IN - [0:0]
:HG-SINGBOX-FWD - [0:0]
-A ufw-before-input -m comment --comment \"home-gateway-routing-v1\" -j HG-SINGBOX-IN
-A HG-SINGBOX-IN -s 192.168.50.0/24 -m comment --comment \"home-gateway-routing-v1\" -j ACCEPT
-A INPUT -m comment --comment \"someone-else\" -j ACCEPT
COMMIT
"""
        routing.validate_iptables_save(payload)

    def test_unmarked_chain_rule_or_jump_is_rejected(self):
        for line in (
            "-A HG-SINGBOX-IN -j ACCEPT",
            "-A ufw-before-forward -j HG-SINGBOX-FWD",
            "-A HG-SINGBOX-FWD -m comment --comment other -j ACCEPT",
        ):
            with self.subTest(line=line), self.assertRaises(ValueError):
                routing.validate_iptables_save(f"*filter\n{line}\nCOMMIT\n")


if __name__ == "__main__":
    unittest.main()
