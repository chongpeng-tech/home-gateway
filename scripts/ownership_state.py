#!/usr/bin/env python3
# Managed by Home Gateway
"""Persist and restore account/file ownership changed by Home Gateway."""

from __future__ import annotations

import argparse
import json
import os
import stat
import subprocess
import tempfile
from pathlib import Path

try:
    import grp
    import pwd
except ImportError:  # pragma: no cover - Linux-only helper imported by Windows tests
    grp = None
    pwd = None


DEFAULT_STATE = Path("/var/lib/home-gateway-system/ownership-before-install.json")
MAX_STATE_BYTES = 64 * 1024
TRACKED_PATHS = {
    "/etc/sing-box": "directory",
    "/var/lib/sing-box": "directory",
    "/etc/sing-box/config.json": "file",
}
MEMBERSHIPS = {
    "home-gateway:home-gateway-singbox",
    "home-gateway:systemd-journal",
    "sing-box:home-gateway",
    "sing-box:home-gateway-singbox",
}
CREATED_FLAGS = {
    "home_gateway_user",
    "home_gateway_group",
    "home_gateway_singbox_group",
}


def _metadata(path_text: str, kind: str) -> dict[str, int] | None:
    path = Path(path_text)
    try:
        value = path.lstat()
    except FileNotFoundError:
        return None
    expected = stat.S_ISDIR(value.st_mode) if kind == "directory" else stat.S_ISREG(value.st_mode)
    if not expected or stat.S_ISLNK(value.st_mode) or (kind == "file" and value.st_nlink != 1):
        raise RuntimeError(f"受管路径类型或链接数不安全：{path}")
    return {"uid": value.st_uid, "gid": value.st_gid, "mode": value.st_mode & 0o7777}


def validate_state_value(value: object) -> dict:
    if not isinstance(value, dict) or set(value) != {"version", "created", "memberships", "paths"}:
        raise RuntimeError("权限恢复状态字段无效")
    if value.get("version") != 1:
        raise RuntimeError("权限恢复状态版本无效")
    created = value.get("created")
    memberships = value.get("memberships")
    paths = value.get("paths")
    if not isinstance(created, dict) or set(created) != CREATED_FLAGS \
            or not all(isinstance(item, bool) for item in created.values()):
        raise RuntimeError("权限恢复账户状态无效")
    if not isinstance(memberships, dict) or set(memberships) != MEMBERSHIPS \
            or not all(isinstance(item, bool) for item in memberships.values()):
        raise RuntimeError("权限恢复组成员状态无效")
    if not isinstance(paths, dict) or set(paths) != set(TRACKED_PATHS):
        raise RuntimeError("权限恢复路径状态无效")
    for path_text, metadata in paths.items():
        if metadata is None:
            continue
        if not isinstance(metadata, dict) or set(metadata) != {"uid", "gid", "mode"}:
            raise RuntimeError(f"权限恢复元数据无效：{path_text}")
        uid, gid, mode = metadata["uid"], metadata["gid"], metadata["mode"]
        if any(isinstance(item, bool) or not isinstance(item, int) for item in (uid, gid, mode)) \
                or not 0 <= uid <= 2**32 - 1 or not 0 <= gid <= 2**32 - 1 \
                or not 0 <= mode <= 0o7777:
            raise RuntimeError(f"权限恢复元数据范围无效：{path_text}")
    return value


def _read_state(path: Path) -> dict:
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        metadata = os.fstat(descriptor)
        current = path.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 0 or metadata.st_mode & 0o077 \
                or metadata.st_nlink != 1 or metadata.st_size > MAX_STATE_BYTES \
                or current.st_dev != metadata.st_dev or current.st_ino != metadata.st_ino:
            raise RuntimeError("权限恢复状态文件元数据不安全")
        payload = os.read(descriptor, MAX_STATE_BYTES + 1)
        if len(payload) > MAX_STATE_BYTES or os.read(descriptor, 1):
            raise RuntimeError("权限恢复状态文件过大")
    finally:
        os.close(descriptor)
    return validate_state_value(json.loads(payload.decode("utf-8", errors="strict")))


def _state_parent(path: Path) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadata = path.parent.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode) \
            or metadata.st_uid != 0 or metadata.st_mode & 0o077:
        raise RuntimeError("权限恢复状态目录不安全")


def _write_state(path: Path, value: dict) -> None:
    validate_state_value(value)
    _state_parent(path)
    descriptor, temporary = tempfile.mkstemp(prefix=".ownership-", dir=path.parent)
    try:
        os.fchmod(descriptor, 0o600)
        payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
        view = memoryview(payload)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise OSError("无法写入权限恢复状态")
            view = view[written:]
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def create_state(path: Path, args: argparse.Namespace) -> None:
    if path.exists() or path.is_symlink():
        _read_state(path)
        return
    value = {
        "version": 1,
        "created": {
            "home_gateway_user": bool(args.home_gateway_user_created),
            "home_gateway_group": bool(args.home_gateway_group_created),
            "home_gateway_singbox_group": bool(args.home_gateway_singbox_group_created),
        },
        "memberships": {
            "home-gateway:home-gateway-singbox": bool(args.gateway_shared_before),
            "home-gateway:systemd-journal": bool(args.gateway_journal_before),
            "sing-box:home-gateway": bool(args.singbox_gateway_before),
            "sing-box:home-gateway-singbox": bool(args.singbox_shared_before),
        },
        "paths": {name: _metadata(name, kind) for name, kind in TRACKED_PATHS.items()},
    }
    _write_state(path, value)


def _restore_membership(user_name: str, group_name: str, wanted: bool) -> None:
    try:
        account = pwd.getpwnam(user_name)
        group = grp.getgrnam(group_name)
    except KeyError:
        return
    current = user_name in group.gr_mem or account.pw_gid == group.gr_gid
    if wanted and not current:
        subprocess.run(["/usr/sbin/usermod", "-a", "-G", group_name, user_name], check=True)
    elif not wanted and user_name in group.gr_mem and account.pw_gid != group.gr_gid:
        subprocess.run(["/usr/bin/gpasswd", "-d", user_name, group_name], check=True)


def _restore_descriptor(path: Path, metadata: dict[str, int], kind: str) -> None:
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    if kind == "directory":
        flags |= getattr(os, "O_DIRECTORY", 0)
    descriptor = os.open(path, flags)
    try:
        current = os.fstat(descriptor)
        latest = path.lstat()
        expected = stat.S_ISDIR(current.st_mode) if kind == "directory" else stat.S_ISREG(current.st_mode)
        if not expected or (kind == "file" and current.st_nlink != 1) \
                or latest.st_dev != current.st_dev or latest.st_ino != current.st_ino:
            raise RuntimeError(f"无法安全恢复受管路径：{path}")
        os.fchown(descriptor, metadata["uid"], metadata["gid"])
        os.fchmod(descriptor, metadata["mode"])
    finally:
        os.close(descriptor)


def restore_state(path: Path) -> None:
    value = _read_state(path)
    for membership, wanted in value["memberships"].items():
        user_name, group_name = membership.split(":", 1)
        _restore_membership(user_name, group_name, wanted)

    try:
        singbox = pwd.getpwnam("sing-box")
        fallback_uid, fallback_gid = singbox.pw_uid, singbox.pw_gid
    except KeyError:
        fallback_uid = fallback_gid = 0
    fallbacks = {
        "/etc/sing-box": {"uid": fallback_uid, "gid": fallback_gid, "mode": 0o750},
        "/var/lib/sing-box": {"uid": fallback_uid, "gid": fallback_gid, "mode": 0o750},
        "/etc/sing-box/config.json": {"uid": fallback_uid, "gid": fallback_gid, "mode": 0o640},
    }
    # Files first, then their directories, so directory permission restoration
    # cannot prevent access to the child descriptor.
    ordered = ["/etc/sing-box/config.json", "/var/lib/sing-box", "/etc/sing-box"]
    for path_text in ordered:
        target = Path(path_text)
        if not target.exists() and not target.is_symlink():
            continue
        metadata = value["paths"][path_text] or fallbacks[path_text]
        _restore_descriptor(target, metadata, TRACKED_PATHS[path_text])


def _safe_project_account() -> bool:
    try:
        account = pwd.getpwnam("home-gateway")
    except KeyError:
        return True
    return account.pw_uid != 0 and account.pw_dir == "/var/lib/home-gateway" \
        and Path(account.pw_shell).name in {"nologin", "false"}


def purge_accounts(path: Path) -> None:
    value = _read_state(path)
    if value["created"]["home_gateway_user"] and not _safe_project_account():
        raise RuntimeError("home-gateway 账户已被管理员改变，拒绝自动删除")
    if value["created"]["home_gateway_user"]:
        subprocess.run(["/usr/sbin/userdel", "home-gateway"], check=False)
        try:
            pwd.getpwnam("home-gateway")
        except KeyError:
            pass
        else:
            raise RuntimeError("无法安全删除 home-gateway 账户")
    for key, name in (
        ("home_gateway_singbox_group", "home-gateway-singbox"),
        ("home_gateway_group", "home-gateway"),
    ):
        if value["created"][key]:
            subprocess.run(["/usr/sbin/groupdel", name], check=False)
            try:
                grp.getgrnam(name)
            except KeyError:
                continue
            raise RuntimeError(f"无法安全删除 {name} 组")
    path.unlink()
    directory = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    subparsers = parser.add_subparsers(dest="action", required=True)
    create = subparsers.add_parser("create")
    for option in (
        "home-gateway-user-created", "home-gateway-group-created",
        "home-gateway-singbox-group-created", "gateway-shared-before",
        "gateway-journal-before", "singbox-gateway-before", "singbox-shared-before",
    ):
        create.add_argument(f"--{option}", type=int, choices=(0, 1), required=True)
    subparsers.add_parser("validate")
    subparsers.add_parser("restore")
    subparsers.add_parser("purge-accounts")
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("权限恢复助手必须由 root 运行")
    if grp is None or pwd is None:
        raise SystemExit("权限恢复助手只支持 Linux")
    if args.state != DEFAULT_STATE:
        raise SystemExit("只允许固定的权限恢复状态路径")
    if args.action == "create":
        create_state(args.state, args)
    elif args.action == "validate":
        _read_state(args.state)
    elif args.action == "restore":
        restore_state(args.state)
    else:
        purge_accounts(args.state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
