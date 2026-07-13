import copy
import unittest

from scripts.ownership_state import validate_state_value


def valid_state():
    return {
        "version": 1,
        "created": {
            "home_gateway_user": True,
            "home_gateway_group": True,
            "home_gateway_singbox_group": True,
        },
        "memberships": {
            "home-gateway:home-gateway-singbox": False,
            "home-gateway:systemd-journal": False,
            "sing-box:home-gateway": False,
            "sing-box:home-gateway-singbox": False,
        },
        "paths": {
            "/etc/sing-box": {"uid": 0, "gid": 0, "mode": 0o755},
            "/var/lib/sing-box": None,
            "/etc/sing-box/config.json": {"uid": 986, "gid": 986, "mode": 0o600},
        },
    }


class OwnershipStateTests(unittest.TestCase):
    def test_accepts_only_the_fixed_schema(self):
        value = valid_state()
        self.assertEqual(validate_state_value(value), value)

        unexpected = copy.deepcopy(value)
        unexpected["paths"]["/tmp/admin"] = {"uid": 0, "gid": 0, "mode": 0o600}
        with self.assertRaises(RuntimeError):
            validate_state_value(unexpected)

        command = copy.deepcopy(value)
        command["memberships"]["root:sudo"] = True
        with self.assertRaises(RuntimeError):
            validate_state_value(command)

    def test_rejects_boolean_ids_and_out_of_range_modes(self):
        for field, invalid in (("uid", True), ("gid", -1), ("mode", 0o10000)):
            value = valid_state()
            value["paths"]["/etc/sing-box"][field] = invalid
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                validate_state_value(value)


if __name__ == "__main__":
    unittest.main()
