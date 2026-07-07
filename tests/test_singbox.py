import unittest

from gateway.config import default_config, validate_config
from gateway.singbox import normalize_outbound, render_singbox


class SingBoxTests(unittest.TestCase):
    def setUp(self):
        self.cfg = validate_config(default_config("a-secure-password"))

    def test_render_has_smart_routing(self):
        rendered = render_singbox(self.cfg)
        self.assertTrue(rendered["inbounds"][0]["auto_redirect"])
        self.assertEqual(rendered["route"]["final"], "proxy")
        tags = {item["tag"] for item in rendered["route"]["rule_set"]}
        self.assertEqual(tags, {"geosite-cn", "geoip-cn"})
        self.assertEqual(rendered["dns"]["final"], "dns-global")

    def test_tls_is_normalized(self):
        outbound = normalize_outbound({
            "type": "trojan", "tag": "ignored", "name": "Tokyo", "server": "example.com",
            "server_port": 443, "password": "secret", "tls": True, "server_name": "example.com"
        })
        self.assertEqual(outbound["tag"], "proxy")
        self.assertEqual(outbound["tls"]["server_name"], "example.com")
        self.assertNotIn("name", outbound)

    def test_advanced_outbound_fields_are_merged_safely(self):
        proxy = self.cfg["proxy"]
        proxy["advanced"] = {"network_strategy": "prefer_ipv4", "tag": "unsafe", "server": "ignored"}
        outbound = normalize_outbound(proxy)
        self.assertEqual(outbound["network_strategy"], "prefer_ipv4")
        self.assertEqual(outbound["tag"], "proxy")
        self.assertEqual(outbound["server"], "127.0.0.1")

    def test_tun_can_exclude_upstream_proxy_user(self):
        self.cfg["gateway"]["exclude_uid"] = [986]
        rendered = render_singbox(self.cfg)
        self.assertEqual(rendered["inbounds"][0]["exclude_uid"], [986])


if __name__ == "__main__":
    unittest.main()
