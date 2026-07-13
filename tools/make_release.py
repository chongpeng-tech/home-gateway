#!/usr/bin/env python3
"""Build a clean GitHub Release package for Home Gateway."""

from __future__ import annotations

import argparse
import fnmatch
import gzip
import hashlib
import io
import re
import subprocess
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
    "enhanced",
    ".local",
    "node_modules",
    "qa",
    "tests",
    "upstream",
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

# GitHub source archives already contain the complete development history.  The
# downloadable installer is intentionally smaller and excludes generated QA
# evidence plus the archived v2rayA source snapshot, neither of which executes
# in the supported Home Gateway runtime.
RELEASE_EXCLUDED_PREFIXES = ("enhanced/", "qa/", "tests/", "upstream/")

# Runtime releases are opt-in.  A newly tracked file is not published merely
# because a maintainer forgot to add it to a denylist.
RELEASE_ALLOWED_GLOBS = {
    ".editorconfig", ".gitattributes", ".gitignore",
    ".github/ISSUE_TEMPLATE/*.yml", ".github/dependabot.yml",
    ".github/pull_request_template.md", ".github/workflows/ci.yml",
    ".github/workflows/codeql.yml",
    "AGENTS.md", "CHANGELOG.md", "CODE_OF_CONDUCT.md", "CONTRIBUTING.md",
    "DISCLAIMER.md", "LICENSE", "NOTICE.md", "QUICKSTART.md", "README.md",
    "ROADMAP.md", "SECURITY.md", "SUPPORT.md", "app.py", "install.sh",
    "pyproject.toml", "uninstall.sh",
    "docs/*.md", "gateway/*.py",
    "scripts/01-netcfg-static.yaml", "scripts/adguard_config.py", "scripts/home-gateway-routing.sh",
    "scripts/home-gateway-wifi.py",
    "scripts/home-gateway-subscription-import.py", "scripts/home-gateway-ufw.py", "scripts/ownership_state.py", "scripts/routing_rules.py",
    "scripts/singbox_version_check.py",
    "scripts/install-integrations.sh", "scripts/install.sh", "scripts/uninstall.sh",
    "static/*.css", "static/*.html", "static/*.js", "static/*.svg",
    "static/fonts/*.woff2",
    "systemd/*.conf", "systemd/*.path", "systemd/*.rules", "systemd/*.service", "systemd/*.timer",
    "third_party/login-effects/README.md", "third_party/lucide/LICENSE",
    "third_party/lucide/README.md", "third_party/lucide/icons/*.svg",
    "third_party/magicui/LICENSE.md", "third_party/magicui/README.md",
    "third_party/primer-brand/LICENSE", "third_party/primer-brand/README.md",
    "third_party/primer-brand/fonts.css",
    "tools/apply_current_config.py", "tools/build_icon_sprite.py",
    "tools/configure_shellcrash_upstream.py", "tools/make_release.py",
    "tools/project_check.py", "tools/telemetry_collector.py", "tools/ui_smoke.mjs",
    "tools/safe_admin_client.py", "tools/verify_deployment.py",
}

EXECUTABLE_GLOBS = (
    "install.sh",
    "uninstall.sh",
    "scripts/*.sh",
    "scripts/*.py",
    "enhanced/*.sh",
)

MAX_RELEASE_FILE_SIZE = 16 * 1024 * 1024
ARCHIVE_MTIME = 315532800  # 1980-01-01, also valid for ZIP timestamps.

REQUIRED_FILES = {
    "install.sh",
    "uninstall.sh",
    "scripts/install.sh",
    "scripts/uninstall.sh",
    "scripts/adguard_config.py",
    "scripts/home-gateway-ufw.py",
    "scripts/ownership_state.py",
    "scripts/singbox_version_check.py",
    "scripts/routing_rules.py",
    "scripts/home-gateway-wifi.py",
    "tools/safe_admin_client.py",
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
    ".github/workflows/codeql.yml",
    ".github/dependabot.yml",
    ".github/pull_request_template.md",
    ".github/ISSUE_TEMPLATE/bug_report.yml",
    ".github/ISSUE_TEMPLATE/feature_request.yml",
    ".github/ISSUE_TEMPLATE/question.yml",
    ".github/ISSUE_TEMPLATE/config.yml",
    "pyproject.toml",
    "app.py",
    "systemd/home-gateway-wifi-network.service",
    "systemd/home-gateway-wifi-ap.service",
    "systemd/home-gateway-wifi-dhcp.service",
    "systemd/home-gateway-wifi-status.service",
    "systemd/home-gateway-wifi-status.timer",
}

BINARY_SUFFIXES = {".woff2"}

SECRET_MARKERS = {
    "BEGIN " + "OPENSSH PRIVATE KEY",
    "BEGIN " + "RSA PRIVATE KEY",
    "BEGIN " + "EC PRIVATE KEY",
    "BEGIN " + "DSA PRIVATE KEY",
    "BEGIN " + "PRIVATE KEY",
    "OPENAI_API_KEY=" + "sk-",
}

SECRET_PATTERNS = (
    (
        "疑似 GitHub token",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    ),
    (
        "疑似 GitLab token",
        re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b"),
    ),
    (
        "疑似 Tailscale 密钥",
        re.compile(r"\btskey-(?:auth|api|client|k8s)-[A-Za-z0-9_-]{10,}\b", re.I),
    ),
    (
        "疑似 OpenAI API 密钥",
        re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b"),
    ),
    (
        "疑似 AWS 访问密钥",
        re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    ),
    (
        "疑似带用户信息的 URL",
        re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s/:@]+:[^\s/@]+@", re.I),
    ),
    (
        "疑似代理节点 URI",
        re.compile(r"\b(?:vmess|vless|trojan|hysteria2|anytls|ss)://[^\s<>{}]+", re.I),
    ),
    (
        "疑似带凭据的订阅 URL",
        re.compile(
            r"https://[^\s<>{}]+[?&](?:token|key|auth|secret)="
            r"(?!…|\.{3}|(?:YOUR|REDACTED|EXAMPLE)[-_])[^\s&<>{}]+",
            re.I,
        ),
    ),
    (
        "疑似真实家庭局域网主机地址",
        re.compile(
            r"(?<!\d)192\.168\.1\."
            r"(?:[2-9]|[1-9]\d|1\d{2}|2[0-4]\d|25[0-4])(?!\d)"
        ),
    ),
)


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


def _strict_glob(value: str, pattern: str) -> bool:
    """Match a path glob without allowing ``*`` to consume ``/``."""
    value_parts = value.split("/")
    pattern_parts = pattern.split("/")
    return len(value_parts) == len(pattern_parts) and all(
        fnmatch.fnmatchcase(part, expected)
        for part, expected in zip(value_parts, pattern_parts, strict=True)
    )


def is_excluded(path: Path) -> bool:
    rel = relative(path)
    parts = set(path.relative_to(ROOT).parts)
    if parts & EXCLUDED_DIRS:
        return True
    if rel.startswith(RELEASE_EXCLUDED_PREFIXES):
        return True
    return any(
        _strict_glob(rel, pattern)
        or ("/" not in pattern and fnmatch.fnmatchcase(Path(rel).name, pattern))
        for pattern in EXCLUDED_GLOBS
    )


def is_allowed(path: Path) -> bool:
    rel = relative(path)
    return any(_strict_glob(rel, pattern) for pattern in RELEASE_ALLOWED_GLOBS)


def _git_names(args: list[str]) -> list[str]:
    completed = subprocess.run(["git", *args, "-z"], cwd=ROOT, capture_output=True, check=True)
    return [raw.decode("utf-8", errors="strict") for raw in completed.stdout.split(b"\0") if raw]


def iter_release_files(*, include_untracked: bool = False) -> list[Path]:
    """Return allowlisted tracked files, plus opt-in untracked development files.

    A real release rejects a dirty worktree.  The optional untracked mode exists
    only so tests can validate newly created allowlisted files before commit;
    local state below .local remains impossible to package.
    """
    try:
        names = _git_names(["ls-files"])
        if include_untracked:
            names.extend(_git_names(["ls-files", "--others", "--exclude-standard"]))
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        raise RuntimeError("生成发布包需要在带 .git 的源码工作树中运行") from exc
    files: list[Path] = []
    for name in sorted(set(names)):
        path = ROOT / name
        if is_excluded(path) or not is_allowed(path):
            continue
        files.append(path)
    return sorted(files, key=relative)


def release_bytes(path: Path) -> bytes:
    payload = path.read_bytes()
    if path.suffix.lower() in BINARY_SUFFIXES:
        return payload
    try:
        text_value = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{relative(path)} 不是允许的 UTF-8 文本或白名单二进制") from exc
    return text_value.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def scan_text_file(path: Path) -> list[str]:
    if path.suffix.lower() in BINARY_SUFFIXES:
        return []
    try:
        data = release_bytes(path).decode("utf-8")
    except (UnicodeDecodeError, ValueError):
        return [f"{relative(path)} 不是 UTF-8 文本"]
    findings = [f"{relative(path)} 包含敏感标记：{marker}" for marker in SECRET_MARKERS if marker in data]
    for label, pattern in SECRET_PATTERNS:
        if pattern.search(data):
            findings.append(f"{relative(path)} 包含{label}")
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
        if path.is_symlink():
            problems.append(f"发布包不允许符号链接：{relative(path)}")
            continue
        if not path.is_file():
            problems.append(f"发布项不是普通文件：{relative(path)}")
            continue
        try:
            payload = release_bytes(path)
        except ValueError as exc:
            problems.append(str(exc))
            continue
        if len(payload) > MAX_RELEASE_FILE_SIZE:
            problems.append(f"发布文件超过 16 MiB：{relative(path)}")
        problems.extend(scan_text_file(path))
    return problems


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_commit() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True, check=True,
    ).stdout.strip()


def git_dirty() -> bool:
    return bool(subprocess.run(
        ["git", "status", "--porcelain=v1", "--untracked-files=all"],
        cwd=ROOT, text=True, capture_output=True, check=True,
    ).stdout.strip())


def write_manifest(files: list[Path], output: Path, *, dirty: bool = False) -> Artifact:
    lines = [
        "# Home Gateway release manifest v2",
        f"# source_commit {git_commit()}",
        f"# dirty_worktree {'yes' if dirty else 'no'}",
        "# sha256 mode path",
    ]
    for path in files:
        payload = release_bytes(path)
        lines.append(f"{hashlib.sha256(payload).hexdigest()} {archive_mode(path):04o} {relative(path)}")
    body = "\n".join(lines) + "\n"
    output.write_text(body, encoding="utf-8", newline="\n")
    return Artifact(output, sha256_file(output), output.stat().st_size)


def archive_mode(path: Path) -> int:
    rel = relative(path)
    return 0o755 if any(_strict_glob(rel, pattern) for pattern in EXECUTABLE_GLOBS) else 0o644


def archive_directories(files: list[Path], prefix: str) -> list[str]:
    directories = {prefix}
    for path in files:
        parent = Path(prefix) / Path(relative(path)).parent
        while parent.as_posix() not in {".", ""}:
            directories.add(parent.as_posix())
            if parent.as_posix() == prefix:
                break
            parent = parent.parent
    return sorted(directories, key=lambda value: (value.count("/"), value))


def write_tar(files: list[Path], output: Path, prefix: str) -> Artifact:
    with output.open("wb") as raw_output:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_output, compresslevel=9, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
                for directory in archive_directories(files, prefix):
                    info = tarfile.TarInfo(directory + "/")
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o755
                    info.uid = info.gid = 0
                    info.uname = info.gname = "root"
                    info.mtime = ARCHIVE_MTIME
                    archive.addfile(info)
                for path in files:
                    data = release_bytes(path)
                    info = tarfile.TarInfo(f"{prefix}/{relative(path)}")
                    info.size = len(data)
                    info.mode = archive_mode(path)
                    info.uid = info.gid = 0
                    info.uname = info.gname = "root"
                    info.mtime = ARCHIVE_MTIME
                    archive.addfile(info, io.BytesIO(data))
    return Artifact(output, sha256_file(output), output.stat().st_size)


def write_zip(files: list[Path], output: Path, prefix: str) -> Artifact:
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            info = zipfile.ZipInfo(f"{prefix}/{relative(path)}", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = archive_mode(path) << 16
            archive.writestr(info, release_bytes(path), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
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
    parser.add_argument("--allow-dirty", action="store_true", help="仅供开发验证：允许并标记脏工作树")
    parser.add_argument("--output-dir", default="dist", help="发布产物目录，默认 dist/")
    args = parser.parse_args()

    dirty = git_dirty()
    if dirty and not args.allow_dirty:
        print("发布失败：工作树不是干净且可追溯的提交；请先提交变更，或仅为开发验证使用 --allow-dirty。", file=sys.stderr)
        return 1
    files = iter_release_files(include_untracked=args.allow_dirty)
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

    manifest = write_manifest(files, output_dir / f"{prefix}.MANIFEST.txt", dirty=dirty)
    tarball = write_tar(files, output_dir / f"{prefix}.tar.gz", prefix)
    zipball = write_zip(files, output_dir / f"{prefix}.zip", prefix)
    checksum = write_checksum([tarball, zipball, manifest], output_dir / f"{prefix}.sha256")

    print("发布包已生成：")
    for artifact in (tarball, zipball, manifest, checksum):
        print(f"- {artifact.path.relative_to(ROOT)}  {human_size(artifact.size)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
