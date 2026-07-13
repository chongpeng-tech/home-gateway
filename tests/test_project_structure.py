import re
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from gateway.server import STATIC_FILES


ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"


class _AssetParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.assets = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        attribute = "src" if tag == "script" else "href" if tag in {"link", "use"} else None
        value = values.get(attribute) if attribute else None
        if value and value.startswith("/"):
            path = urlsplit(value).path.lstrip("/")
            if path:
                self.assets.add(path)


class ProjectStructureTests(unittest.TestCase):
    def test_html_assets_are_declared_and_present(self):
        parser = _AssetParser()
        parser.feed((STATIC / "index.html").read_text(encoding="utf-8"))
        missing_manifest = parser.assets - STATIC_FILES
        missing_files = {name for name in STATIC_FILES if not (STATIC / name).is_file()}
        self.assertEqual(missing_manifest, set(), f"HTML 资源未加入 STATIC_FILES: {missing_manifest}")
        self.assertEqual(missing_files, set(), f"STATIC_FILES 指向不存在文件: {missing_files}")

    def test_styles_and_scripts_use_cache_versions(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        local_assets = re.findall(r'(?:src|href)="(/[^"#]+\.(?:js|css))(?:\?([^"#]+))?"', html)
        missing = [path for path, version in local_assets if not version]
        self.assertEqual(missing, [], f"JS/CSS 缺少缓存版本: {missing}")

    def test_maintenance_entry_points_exist(self):
        expected = [
            "AGENTS.md", "docs/ARCHITECTURE.md", "docs/DEVELOPMENT.md", "docs/DEPLOYMENT.md",
            "docs/REFERENCE.md", "docs/PROJECT_STUDY_GUIDE.md",
            "docs/INSTALLATION.md", "docs/NETWORKING.md",
            "docs/CONFIGURATION.md", "docs/API_REFERENCE.md", "docs/OPERATIONS.md",
            "docs/TROUBLESHOOTING.md", "docs/PRIVACY_SECURITY_MODEL.md", "docs/FAQ.md",
            "docs/OPEN_SOURCE_RELEASE.md", "tools/project_check.py", "tools/make_release.py",
            ".env.example", "LICENSE", "NOTICE.md", "QUICKSTART.md", "CHANGELOG.md",
            "CODE_OF_CONDUCT.md", "DISCLAIMER.md", "SUPPORT.md", "ROADMAP.md",
        ]
        self.assertEqual([name for name in expected if not (ROOT / name).is_file()], [])
        self.assertEqual(list((ROOT / "tools").glob("_deploy*")), [], "临时部署脚本不能留在仓库")

    def test_local_runtime_state_is_ignored(self):
        patterns = {
            line.strip()
            for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        }
        self.assertIn(".local/", patterns, "本地状态和生成的节点配置必须整体忽略")

    def test_frontend_clears_and_invalidates_sensitive_state(self):
        script = (STATIC / "app.js").read_text(encoding="utf-8")
        required_guards = [
            'const REDACTED_SECRET = "__REDACTED__";',
            "function clearSensitiveState()",
            "function resetRevealControls()",
            "sessionGeneration += 1;",
            "nodeRequestSequence += 1;",
            "networkRequestSequence += 1;",
            "if (!sameProxyIdentity() && required.has(key) && redactedProxySecrets.has(key) && !typed)",
        ]
        self.assertEqual([guard for guard in required_guards if guard not in script], [])
        self.assertNotIn('$("proxyPassword").value = p.password', script)
        self.assertNotRegex((STATIC / "index.html").read_text(encoding="utf-8"), r"192\.168\.\d+\.\d+")

    def test_public_qa_uses_sanitized_environment_examples(self):
        geometric = (ROOT / "qa/GEOMETRIC_MOTION_AUDIT.md").read_text(encoding="utf-8")
        networking = (ROOT / "qa/NETWORK_INTEGRATION_AUDIT.md").read_text(encoding="utf-8")
        soak = (ROOT / "qa/runtime_soak_300.py").read_text(encoding="utf-8")
        frontend = (ROOT / "qa/run_frontend_300.mjs").read_text(encoding="utf-8")
        self.assertIn("<LAN_IP>", geometric)
        self.assertIn("<TAILSCALE_IP>", geometric)
        self.assertNotRegex(geometric, r"/var/backups/home-gateway/[a-z0-9_-]+")
        self.assertIn("example-gateway", networking)
        self.assertIn('default="192.0.2.15"', soak)
        self.assertIn('default="100.64.0.1"', soak)
        self.assertIn('ip: "100.64.0.1"', frontend)
        self.assertIn('lan_route: "192.0.2.0/24"', frontend)

    def test_install_and_uninstall_are_reversible_and_supply_chain_checked(self):
        installer = (ROOT / "scripts/install.sh").read_text(encoding="utf-8")
        integrations = (ROOT / "scripts/install-integrations.sh").read_text(encoding="utf-8")
        uninstaller = (ROOT / "scripts/uninstall.sh").read_text(encoding="utf-8")
        entrypoint = (ROOT / "install.sh").read_text(encoding="utf-8")
        web_unit = (ROOT / "systemd/home-gateway.service").read_text(encoding="utf-8")
        subscription_unit = (ROOT / "systemd/home-gateway-subscription.service").read_text(encoding="utf-8")

        self.assertIn("sysctl-before-install.env", installer)
        self.assertIn("SAGERNET_FINGERPRINT=", installer)
        self.assertIn("pub_count != 1", installer)
        self.assertIn("--export \"${SAGERNET_FINGERPRINT}\"", installer)
        self.assertIn("Pin-Priority: -1", installer)
        self.assertIn("ownership-before-install.json", installer)
        self.assertIn("/usr/bin/flock -n 9", installer)
        cleanup_start = installer.index("cleanup_env_temp() {")
        cleanup_end = installer.index("\n}\ntrap 'cleanup_env_temp", cleanup_start)
        self.assertIn("return 0", installer[cleanup_start:cleanup_end])
        self.assertIn("ADGUARD_SHA256=", integrations)
        self.assertIn("SAFE_EXISTING_BINARY", integrations)
        self.assertIn("ADGUARD_BINARY_BACKUP", integrations)
        self.assertIn("tarfile.open", integrations)
        self.assertIn("member.isfile()", integrations)
        self.assertIn('path.name == "AdGuardHome"', integrations)
        self.assertNotIn("extractall(", integrations)
        legacy_migration_start = integrations.index(
            'if [[ ! -s "${ADGUARD_CONFIG}" && -s "${LEGACY_ADGUARD_CONFIG}" ]]'
        )
        legacy_migration_end = integrations.index(
            '\n  if [[ ( -e /opt/AdGuardHome/data || -L /opt/AdGuardHome/data )',
            legacy_migration_start,
        )
        legacy_migration = integrations[legacy_migration_start:legacy_migration_end]
        self.assertNotIn("runuser -u adguardhome -- install", legacy_migration)
        self.assertIn('getattr(os, "O_NOFOLLOW", 0)', legacy_migration)
        self.assertIn("os.O_EXCL", legacy_migration)
        self.assertIn("existing.st_size != 0", legacy_migration)
        self.assertIn("os.unlink(destination)", legacy_migration)
        self.assertIn("before.st_nlink != 1", legacy_migration)
        self.assertIn("before.st_size <= limit", legacy_migration)
        self.assertIn("before.st_ctime_ns", legacy_migration)
        self.assertIn("os.fchown(destination_fd, owner, group)", legacy_migration)
        self.assertIn("os.fchmod(destination_fd, 0o600)", legacy_migration)
        self.assertIn("installed.st_nlink != 1", legacy_migration)
        legacy_data_start = integrations.index(
            'if [[ ( -e /opt/AdGuardHome/data || -L /opt/AdGuardHome/data )',
            legacy_migration_start,
        )
        legacy_data_end = integrations.index("\n  fi\nfi\n\nconfigure_managed_adguard", legacy_data_start)
        legacy_data_migration = integrations[legacy_data_start:legacy_data_end]
        self.assertNotIn("runuser -u adguardhome -- cp", legacy_data_migration)
        self.assertNotIn("cp -a", legacy_data_migration)
        self.assertIn("ADGUARD_DATA_MIGRATION_STARTED=1", legacy_data_migration)
        self.assertIn('write_state(state_path, f"PENDING {staging}\\n".encode("ascii"))', legacy_data_migration)
        self.assertIn("os.replace(ready_path, state_path)", legacy_data_migration)
        self.assertIn('getattr(os, "O_NOFOLLOW", 0)', legacy_data_migration)
        self.assertIn('getattr(os, "O_DIRECTORY", 0)', legacy_data_migration)
        self.assertIn("metadata.st_nlink != 1", legacy_data_migration)
        self.assertIn("metadata.st_dev != filesystem", legacy_data_migration)
        self.assertIn("metadata.st_mode & 0o022", legacy_data_migration)
        self.assertIn("entry_limit = 100_000", legacy_data_migration)
        self.assertIn("size_limit = 1024 * 1024 * 1024", legacy_data_migration)
        self.assertIn("depth_limit = 32", legacy_data_migration)
        self.assertIn('renameat2(parent_fd, staging.encode("ascii"), parent_fd, b"data", 1)', legacy_data_migration)
        self.assertIn("os.fchown(child_destination, owner, group)", legacy_data_migration)
        self.assertIn("os.fchmod(child_destination, 0o600)", legacy_data_migration)
        self.assertIn("cleanup_adguard_data_migration", integrations)
        self.assertIn('remove_directory(parent_fd, "data", expected_identity)', integrations)
        self.assertIn("home_gateway_ready=0", integrations)
        self.assertIn("for _ in $(seq 1 30)", integrations)
        self.assertIn("--connect-timeout 1 --max-time 2", integrations)
        self.assertIn("telemetry_ready=0", integrations)
        self.assertIn("telemetry_stable=$((telemetry_stable + 1))", integrations)
        self.assertIn("abs(int(time.time()) - updated_at) > 15", integrations)
        self.assertIn("--noproxy '*'", integrations)
        self.assertIn("nft delete table inet home_gateway_telemetry", uninstaller)
        self.assertIn("Home Gateway via Tailscale", uninstaller)
        self.assertIn("restore_sysctl net.ipv4.ip_forward", uninstaller)
        self.assertIn("--purge", uninstaller)
        self.assertIn("ownership-before-install.json", uninstaller)
        self.assertIn("has_nested_mount", uninstaller)
        self.assertIn("IPAddressDeny=any", web_unit)
        self.assertIn("TimeoutStartSec=180s", subscription_unit)
        self.assertNotIn("bootstrap_from_github", entrypoint)
        self.assertNotIn("releases/latest", entrypoint)

    def test_integration_installer_embedded_python_is_valid(self):
        integrations = (ROOT / "scripts/install-integrations.sh").read_text(encoding="utf-8")
        blocks = re.findall(r"<<'PY'\n(.*?)\nPY", integrations, flags=re.DOTALL)
        self.assertGreaterEqual(len(blocks), 1)
        for index, block in enumerate(blocks, 1):
            compile(block, f"install-integrations-heredoc-{index}", "exec")

    def test_existing_wifi_upgrade_is_gated_transactional_and_reversible(self):
        installer = (ROOT / "scripts/install.sh").read_text(encoding="utf-8")
        uninstaller = (ROOT / "scripts/uninstall.sh").read_text(encoding="utf-8")
        helper = (ROOT / "scripts/home-gateway-wifi.py").read_text(encoding="utf-8")
        web_unit = (ROOT / "systemd/home-gateway.service").read_text(encoding="utf-8")
        status_unit = (ROOT / "systemd/home-gateway-wifi-status.service").read_text(encoding="utf-8")

        required_configs = [
            "/etc/home-gateway-wifi.env",
            "WIFI_HOSTAPD_CONFIG=${WIFI_CONFIG_DIR}/hostapd.conf",
            "WIFI_DNSMASQ_CONFIG=${WIFI_CONFIG_DIR}/dnsmasq.conf",
        ]
        self.assertTrue(all(path in installer for path in required_configs))
        self.assertIn("WIFI_EXISTING_COUNT", installer)
        self.assertIn("WIFI_UPGRADE=0", installer)
        self.assertNotIn("WIFI_MAC=", installer)
        self.assertNotIn("WIFI_SSID=", installer)
        self.assertNotIn("WIFI_PASSPHRASE=", installer)
        self.assertIn("dnsmasq-base", installer)

        units = [
            "home-gateway-wifi-network.service",
            "home-gateway-wifi-ap.service",
            "home-gateway-wifi-dhcp.service",
            "home-gateway-wifi-status.service",
            "home-gateway-wifi-status.timer",
        ]
        self.assertTrue(all(installer.count(unit) >= 3 for unit in units))
        self.assertTrue(all(unit in uninstaller for unit in units))
        self.assertLess(
            installer.index("systemctl start home-gateway-wifi-network.service"),
            installer.index("systemctl start home-gateway-wifi-ap.service"),
        )
        self.assertLess(
            installer.index("systemctl start home-gateway-wifi-ap.service"),
            installer.index("systemctl start home-gateway-wifi-dhcp.service"),
        )
        self.assertLess(
            installer.index("systemctl start home-gateway-wifi-dhcp.service"),
            installer.index("systemctl start home-gateway-wifi-status.timer"),
        )
        self.assertLess(
            uninstaller.index("stop_unit home-gateway-wifi-status.timer"),
            uninstaller.index("stop_unit home-gateway-wifi-network.service"),
        )
        self.assertIn("if [[ ${PURGE} -eq 1 ]]; then", uninstaller)
        self.assertIn("/var/lib/home-gateway-wifi", uninstaller)
        self.assertIn("# Managed by Home Gateway", helper.splitlines()[:3])

        self.assertIn("WIFI_MODE_STATUS_DIR=/var/lib/home-gateway-status", installer)
        self.assertIn('WIFI_MODE_MARKER_PATH=${WIFI_MODE_STATUS_DIR}/wifi-mode.json', installer)
        self.assertIn('  "${WIFI_MODE_STATUS_DIR}"', installer)
        self.assertIn("validate_wifi_mode_status_dir adopt", installer)
        self.assertIn(
            'install -d -o home-gateway -g home-gateway -m 0750 "${WIFI_MODE_STATUS_DIR}"',
            installer,
        )
        self.assertIn("validate_wifi_mode_status_dir installed", installer)
        self.assertIn('stat.S_IMODE(before.st_mode) != 0o640', installer)
        self.assertIn("before.st_size > 128", installer)
        self.assertIn(r'[A-Za-z0-9_.-]{1,15}', installer)
        self.assertIn('set(payload) != {"interface", "mode", "version"}', installer)
        self.assertIn('json.dumps(payload, separators=(",", ":"), sort_keys=True)', installer)

        self.assertIn("remove_wifi_mode_marker()", uninstaller)
        self.assertIn("follow_symlinks=False", uninstaller)
        self.assertIn("before.st_nlink != 1", uninstaller)
        self.assertIn('stat.S_IMODE(directory.st_mode) != 0o750', uninstaller)
        self.assertIn('stat.S_IMODE(before.st_mode) != 0o640', uninstaller)
        self.assertIn("os.unlink(marker_name, dir_fd=directory_fd)", uninstaller)
        self.assertIn('rmdir -- "${WIFI_MODE_STATUS_DIR}"', uninstaller)

        self.assertIn("ReadWritePaths=/var/lib/home-gateway-status", web_unit.splitlines())
        self.assertIn("ReadOnlyPaths=/var/lib/home-gateway-status", status_unit.splitlines())
        self.assertIn("InaccessiblePaths=/etc/sing-box /var/lib/home-gateway", status_unit.splitlines())
        self.assertNotIn("home-gateway-singbox", status_unit)


if __name__ == "__main__":
    unittest.main()
