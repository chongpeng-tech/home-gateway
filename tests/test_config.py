import tempfile
import unittest
import json
from pathlib import Path

from gateway.config import ConfigStore, default_config, public_config, validate_config
from gateway.catalog import DIRECT_DOMAINS, PROXY_DOMAINS


class ConfigTests(unittest.TestCase):
    def test_defaults_validate(self):
        cfg = validate_config(default_config("a-secure-password"))
        self.assertEqual(cfg["proxy"]["tag"], "proxy")
        self.assertIn("bilibili.com", cfg["routing"]["direct_domains"])
        self.assertGreaterEqual(len(cfg["routing"]["direct_domains"]), 80)
        self.assertGreaterEqual(len(cfg["routing"]["proxy_domains"]), 70)
        self.assertEqual(set(cfg["routing"]["direct_domains"]), set(DIRECT_DOMAINS))
        self.assertEqual(set(cfg["routing"]["proxy_domains"]), set(PROXY_DOMAINS))

    def test_invalid_domain_rejected(self):
        cfg = default_config("a-secure-password")
        cfg["routing"]["proxy_domains"] = ["https://example.com/path"]
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_conflicting_domain_rejected(self):
        cfg = default_config("a-secure-password")
        cfg["routing"]["proxy_domains"].append("bilibili.com")
        with self.assertRaisesRegex(ValueError, "层级冲突"):
            validate_config(cfg)

    def test_proxy_server_must_not_be_url(self):
        cfg = default_config("a-secure-password")
        cfg["proxy"]["server"] = "https://proxy.example.com/path"
        with self.assertRaisesRegex(ValueError, "服务器地址"):
            validate_config(cfg)

    def test_proxy_server_must_be_real_host_syntax(self):
        cfg = default_config("a-secure-password")
        cfg["proxy"]["server"] = "<script>.example"
        with self.assertRaisesRegex(ValueError, "有效域名或 IP"):
            validate_config(cfg)

    def test_invalid_uuid_and_protected_advanced_keys_rejected(self):
        cfg = default_config("a-secure-password")
        cfg["proxy"].update(type="vless", uuid="not-a-uuid")
        with self.assertRaisesRegex(ValueError, "有效 UUID"):
            validate_config(cfg)
        cfg = default_config("a-secure-password")
        cfg["proxy"]["advanced"] = {"server": "evil.example"}
        with self.assertRaisesRegex(ValueError, "不能覆盖"):
            validate_config(cfg)

    def test_non_finite_advanced_value_rejected(self):
        cfg = default_config("a-secure-password")
        cfg["proxy"]["advanced"] = {"value": float("nan")}
        with self.assertRaisesRegex(ValueError, "非有限"):
            validate_config(cfg)

    def test_parent_child_routing_conflict_rejected(self):
        cfg = default_config("a-secure-password")
        cfg["routing"]["direct_domains"].append("mail.google.com")
        with self.assertRaisesRegex(ValueError, "层级冲突"):
            validate_config(cfg)

    def test_store_and_public_view(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ConfigStore(str(Path(directory) / "config.json"), "a-secure-password")
            loaded = store.load()
            self.assertIn("admin", loaded)
            self.assertNotIn("admin", public_config(loaded))

    def test_store_load_uses_isolated_memory_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            store = ConfigStore(str(path), "a-secure-password")
            first = store.load()
            first["gateway"]["mixed_port"] = 9999
            self.assertNotEqual(store.load()["gateway"]["mixed_port"], 9999)
            on_disk = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(store.load(), on_disk)

    def test_excluded_uid_is_bounded_and_normalized(self):
        cfg = default_config("a-secure-password")
        cfg["gateway"]["exclude_uid"] = [1001, 1001, 986]
        self.assertEqual(validate_config(cfg)["gateway"]["exclude_uid"], [986, 1001])
        cfg["gateway"]["exclude_uid"] = [-1]
        with self.assertRaisesRegex(ValueError, "无效 UID"):
            validate_config(cfg)


if __name__ == "__main__":
    unittest.main()
