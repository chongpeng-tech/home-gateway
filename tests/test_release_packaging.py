import unittest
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
        files = make_release.iter_release_files()
        self.assertGreater(len(files), 20)
        problems = make_release.validate(files)
        self.assertEqual(problems, [])
        rels = {path.relative_to(ROOT).as_posix() for path in files}
        self.assertIn("install.sh", rels)
        self.assertIn("scripts/install.sh", rels)
        self.assertNotIn(".env", rels)
        self.assertFalse(any("/__pycache__/" in f"/{name}/" for name in rels))


if __name__ == "__main__":
    unittest.main()
