import tempfile
import tarfile
import re
import unittest
import zipfile
from pathlib import Path

from tools import make_release


ROOT = Path(__file__).resolve().parents[1]


class ReleasePackagingTests(unittest.TestCase):
    def test_release_entrypoints_and_docs_exist(self):
        expected = [
            "install.sh",
            "uninstall.sh",
            "QUICKSTART.md",
            "LICENSE",
            "NOTICE.md",
            "CHANGELOG.md",
            "CODE_OF_CONDUCT.md",
            "DISCLAIMER.md",
            "SUPPORT.md",
            "ROADMAP.md",
            "SECURITY.md",
            "CONTRIBUTING.md",
            "docs/REFERENCE.md",
            "docs/PROJECT_STUDY_GUIDE.md",
            "docs/INSTALLATION.md",
            "docs/NETWORKING.md",
            "docs/CONFIGURATION.md",
            "docs/API_REFERENCE.md",
            "docs/OPERATIONS.md",
            "docs/TROUBLESHOOTING.md",
            "docs/PRIVACY_SECURITY_MODEL.md",
            "docs/FAQ.md",
            "docs/OPEN_SOURCE_RELEASE.md",
            ".github/workflows/ci.yml",
            ".github/dependabot.yml",
            ".github/pull_request_template.md",
            ".github/ISSUE_TEMPLATE/bug_report.yml",
            ".github/ISSUE_TEMPLATE/feature_request.yml",
            ".github/ISSUE_TEMPLATE/question.yml",
            ".github/ISSUE_TEMPLATE/config.yml",
        ]
        missing = [name for name in expected if not (ROOT / name).is_file()]
        self.assertEqual(missing, [])

    def test_release_file_set_is_clean(self):
        files = make_release.iter_release_files(include_untracked=True)
        self.assertGreater(len(files), 20)
        problems = make_release.validate(files)
        self.assertEqual(problems, [])
        rels = {path.relative_to(ROOT).as_posix() for path in files}
        self.assertIn("install.sh", rels)
        self.assertIn("scripts/install.sh", rels)
        wifi_payload = {
            "scripts/home-gateway-wifi.py",
            "systemd/home-gateway-wifi-network.service",
            "systemd/home-gateway-wifi-ap.service",
            "systemd/home-gateway-wifi-dhcp.service",
            "systemd/home-gateway-wifi-status.service",
            "systemd/home-gateway-wifi-status.timer",
        }
        self.assertTrue(wifi_payload <= rels)
        self.assertNotIn(".env", rels)
        self.assertFalse(any(name.startswith(("enhanced/", "qa/", "tests/", "upstream/")) for name in rels))
        self.assertFalse(any(name.startswith("third_party/magicui/source/") for name in rels))
        self.assertFalse(any("/__pycache__/" in f"/{name}/" for name in rels))

    def test_release_is_allowlisted_and_normalizes_text_bytes(self):
        self.assertTrue(make_release.is_allowed(ROOT / "scripts" / "home-gateway-ufw.py"))
        self.assertFalse(make_release.is_allowed(ROOT / "private-notes.txt"))
        self.assertFalse(make_release.is_allowed(ROOT / "docs" / "nested" / "private.md"))
        self.assertFalse(make_release.is_allowed(ROOT / "gateway" / "nested" / "private.py"))
        self.assertNotIn(b"\r", make_release.release_bytes(ROOT / "static" / "icons.svg"))

    def test_local_runtime_state_is_never_releasable(self):
        self.assertTrue(make_release.is_excluded(ROOT / ".local" / "state.json"))
        self.assertNotIn(ROOT / ".local" / "state.json", make_release.iter_release_files(include_untracked=True))

    def test_release_secret_patterns_cover_current_credential_formats(self):
        suspicious = [
            "github_" + "pat_" + "A" * 30,
            "tskey-" + "auth-" + "A" * 20,
            "sk-" + "proj-" + "A" * 30,
            "AKIA" + "A" * 16,
            "https://" + "user:password@" + "example.invalid/path",
            "192." + "168.1." + "42",
        ]
        for sample in suspicious:
            with self.subTest(sample_type=sample.split("-")[0]):
                self.assertTrue(
                    any(pattern.search(sample) for _label, pattern in make_release.SECRET_PATTERNS)
                )

        safe_examples = [
            "https://example.invalid/sub?token=REDACTED_TOKEN",
            "192.168.1.1",
            "192.168.1.0/24",
            "192.168.50.10",
        ]
        for sample in safe_examples:
            with self.subTest(safe_example=sample):
                self.assertFalse(
                    any(pattern.search(sample) for _label, pattern in make_release.SECRET_PATTERNS)
                )

    def test_archives_have_reproducible_safe_permissions(self):
        files = [ROOT / "README.md", ROOT / "install.sh"]
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first.tar.gz"
            second = Path(directory) / "second.tar.gz"
            make_release.write_tar(files, first, "home-gateway-test")
            make_release.write_tar(files, second, "home-gateway-test")
            self.assertEqual(make_release.sha256_file(first), make_release.sha256_file(second))
            with tarfile.open(first, "r:gz") as archive:
                members = {member.name: member for member in archive.getmembers()}
            self.assertEqual(members["home-gateway-test/install.sh"].mode, 0o755)
            self.assertEqual(members["home-gateway-test/README.md"].mode, 0o644)
            self.assertTrue(all(member.uid == 0 and member.gid == 0 for member in members.values()))

            zipped = Path(directory) / "release.zip"
            make_release.write_zip(files, zipped, "home-gateway-test")
            with zipfile.ZipFile(zipped) as archive:
                modes = {item.filename: item.external_attr >> 16 for item in archive.infolist()}
            self.assertEqual(modes["home-gateway-test/install.sh"] & 0o777, 0o755)
            self.assertEqual(modes["home-gateway-test/README.md"] & 0o777, 0o644)

    def test_github_actions_use_least_privilege_and_immutable_refs(self):
        workflows = list((ROOT / ".github" / "workflows").glob("*.yml"))
        self.assertGreaterEqual(len(workflows), 2)
        for workflow in workflows:
            text = workflow.read_text(encoding="utf-8")
            self.assertIn("permissions:", text, workflow.name)
            self.assertIn("timeout-minutes:", text, workflow.name)
            refs = re.findall(r"^\s*- uses:\s*[^@\s]+@([^\s#]+)", text, flags=re.MULTILINE)
            self.assertTrue(refs, workflow.name)
            self.assertTrue(all(re.fullmatch(r"[0-9a-f]{40}", ref) for ref in refs), workflow.name)
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("persist-credentials: false", ci)
        codeql = (ROOT / ".github" / "workflows" / "codeql.yml").read_text(encoding="utf-8")
        self.assertIn("github/codeql-action/init@02c5e83432fe5497fd85b873b6c9f16a8578e1d9", codeql)


if __name__ == "__main__":
    unittest.main()
