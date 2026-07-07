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


if __name__ == "__main__":
    unittest.main()
