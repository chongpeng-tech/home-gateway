#!/usr/bin/env python3
"""Build a clean GitHub Release package for Home Gateway."""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import os
import sys
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11 fallback
    import tomli as tomllib  # type: ignore


ROOT = Path(__file__).resolve().parent.parent

EXCLUDED_DIRS = {
    ".git",
    ".idea",
    ".pytest_cache",
    ".vscode",
    "__pycache__",
    "dist",
    "node_modules",
}

EXCLUDED_GLOBS = {
    ".env",
    ".env.*",
    "*.local.json",
    "*.pyc",
    ".coverage",
    "htmlcov/*",
    "qa/browser/*",
    "qa/frontend-300-live.json",
    "qa/frontend-300-live.md",
    "qa/reveal-replay-report.json",
    "qa/subscription-ui-report.json",
}

REQUIRED_FILES = {
    "install.sh",
    "uninstall.sh",
    "scripts/install.sh",
    "scripts/uninstall.sh",
    "README.md",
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
    "pyproject.toml",
    "app.py",
}

TEXT_SUFFIXES = {
    ".css",
    ".html",
    ".js",
    ".json",
    ".md",
    ".mjs",
    ".path",
    ".py",
    ".rules",
    ".service",
    ".sh",
    ".svg",
    ".toml",
    ".txt",
    ".yml",
    ".yaml",
}

SECRET_MARKERS = {
    "BEGIN " + "OPENSSH PRIVATE KEY",
    "BEGIN " + "RSA PRIVATE KEY",
    "OPENAI_API_KEY=" + "sk-",
}


@dataclass(frozen=True)
class Artifact:
    path: Path
    sha256: str
    size: int


def configure_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def project_version() -> str:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return str(data["project"]["version"])


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def is_excluded(path: Path) -> bool:
    rel = relative(path)
    parts = set(path.relative_to(ROOT).parts)
    if parts & EXCLUDED_DIRS:
        return True
    return any(fnmatch.fnmatch(rel, pattern) for pattern in EXCLUDED_GLOBS)


def iter_release_files() -> list[Path]:
    files: list[Path] = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or is_excluded(path):
            continue
        files.append(path)
    return files


def scan_text_file(path: Path) -> list[str]:
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return []
    try:
        data = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return [f"{relative(path)} 不是 UTF-8 文本"]
    findings = [f"{relative(path)} 包含敏感标记：{marker}" for marker in SECRET_MARKERS if marker in data]
    if "\r\n" in data and path.suffix.lower() in {".sh", ".py", ".service", ".path", ".rules", ".conf"}:
        findings.append(f"{relative(path)} 使用 CRLF；Linux 发布文件应为 LF")
    return findings


def validate(files: list[Path]) -> list[str]:
    rels = {relative(path) for path in files}
    problems = [f"缺少发布必需文件：{name}" for name in sorted(REQUIRED_FILES - rels)]

    for rel in rels:
      if rel.startswith("dist/") or "/__pycache__/" in f"/{rel}/":
          problems.append(f"发布包包含临时文件：{rel}")

    for path in files:
        problems.extend(scan_text_file(path))
    return problems


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_manifest(files: list[Path], output: Path) -> Artifact:
    body = "\n".join(relative(path) for path in files) + "\n"
    output.write_text(body, encoding="utf-8", newline="\n")
    return Artifact(output, sha256_file(output), output.stat().st_size)


def write_tar(files: list[Path], output: Path, prefix: str) -> Artifact:
    with tarfile.open(output, "w:gz", compresslevel=9) as archive:
        for path in files:
            archive.add(path, arcname=f"{prefix}/{relative(path)}", recursive=False)
    return Artifact(output, sha256_file(output), output.stat().st_size)


def write_zip(files: list[Path], output: Path, prefix: str) -> Artifact:
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            archive.write(path, arcname=f"{prefix}/{relative(path)}")
    return Artifact(output, sha256_file(output), output.stat().st_size)


def write_checksum(artifacts: list[Artifact], output: Path) -> Artifact:
    lines = [f"{artifact.sha256}  {artifact.path.name}" for artifact in artifacts]
    output.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return Artifact(output, sha256_file(output), output.stat().st_size)


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{size} B"


def main() -> int:
    configure_output()
    parser = argparse.ArgumentParser(description="生成 Home Gateway GitHub Release 发布包")
    parser.add_argument("--check", action="store_true", help="只检查发布包内容，不写入 dist/")
    parser.add_argument("--output-dir", default="dist", help="发布产物目录，默认 dist/")
    args = parser.parse_args()

    files = iter_release_files()
    problems = validate(files)
    if problems:
        print("发布检查失败：", file=sys.stderr)
        for problem in problems:
            print(f"- {problem}", file=sys.stderr)
        return 1

    version = project_version()
    prefix = f"home-gateway-{version}"

    if args.check:
        print(f"发布检查通过：{len(files)} 个文件会进入 {prefix} 发布包。")
        return 0

    output_dir = (ROOT / args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = write_manifest(files, output_dir / f"{prefix}.MANIFEST.txt")
    tarball = write_tar(files, output_dir / f"{prefix}.tar.gz", prefix)
    zipball = write_zip(files, output_dir / f"{prefix}.zip", prefix)
    checksum = write_checksum([tarball, zipball, manifest], output_dir / f"{prefix}.sha256")

    print("发布包已生成：")
    for artifact in (tarball, zipball, manifest, checksum):
        print(f"- {artifact.path.relative_to(ROOT)}  {human_size(artifact.size)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
