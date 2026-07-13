#!/usr/bin/env python3
# Managed by Home Gateway
"""Own and reconcile only the UFW rules created by Home Gateway."""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import secrets
import stat
import subprocess
import tempfile
from pathlib import Path


STATE = Path("/var/lib/home-gateway-system/ufw-rules.json")
INTERFACE_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,32}$")
COMMENT_ADMIN = "Home Gateway admin"
COMMENT_TAILSCALE = "Home Gateway via Tailscale"
COMMENT_ADGUARD = "AdGuard Home DNS"
OWNER_RE = re.compile(r"^[0-9a-f]{32}$")
TRUSTED_PATH = "/usr/sbin:/usr/bin:/sbin:/bin"
UFW_BINARY: str | None = None


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        text=True,
        capture_output=True,
        timeout=20,
        check=False,
        env={"PATH": TRUSTED_PATH, "LC_ALL": "C", "LANG": "C"},
    )


def _find_ufw() -> str | None:
    """Resolve UFW only from root-owned system locations.

    The helper runs as root, so honoring a caller-controlled PATH would turn a
    harmless firewall reconciliation into arbitrary command execution.
    """
    for candidate in (Path("/usr/sbin/ufw"), Path("/usr/bin/ufw")):
        try:
            resolved = candidate.resolve(strict=True)
            metadata = resolved.stat()
        except (OSError, RuntimeError):
            continue
        if stat.S_ISREG(metadata.st_mode) and metadata.st_uid == 0 \
                and not metadata.st_mode & 0o022 and os.access(resolved, os.X_OK):
            return str(resolved)
    return None


def _ufw(*args: str) -> subprocess.CompletedProcess[str]:
    if UFW_BINARY is None:
        raise RuntimeError("trusted UFW binary is unavailable")
    return _run([UFW_BINARY, *args])


def _rule(interface: str, cidr: str, port: int, protocol: str, comment: str) -> list[str]:
    return [
        "allow", "in", "on", interface, "from", cidr, "to", "any",
        "port", str(port), "proto", protocol, "comment", comment,
    ]


def _owned_comment(label: str, owner: str) -> str:
    if not OWNER_RE.fullmatch(owner):
        raise ValueError("invalid UFW owner token")
    return f"{label} [hg2:{owner}]"


def desired_rules(
    interface: str,
    cidr: str,
    admin_port: int,
    *,
    tailscale: bool,
    adguard: bool,
    owner: str,
) -> list[list[str]]:
    rules = [_rule(interface, cidr, admin_port, "tcp", _owned_comment(COMMENT_ADMIN, owner))]
    if tailscale:
        rules.append(["allow", "in", "on", "tailscale0", "to", "any", "port", str(admin_port),
                      "proto", "tcp", "comment", _owned_comment(COMMENT_TAILSCALE, owner)])
    if adguard:
        rules.extend([
            _rule(interface, cidr, 53, "udp", _owned_comment(COMMENT_ADGUARD, owner)),
            _rule(interface, cidr, 53, "tcp", _owned_comment(COMMENT_ADGUARD, owner)),
        ])
    return rules


def legacy_desired_rules(interface: str, cidr: str, admin_port: int, *, tailscale: bool, adguard: bool) -> list[list[str]]:
    rules = [_rule(interface, cidr, admin_port, "tcp", COMMENT_ADMIN)]
    if tailscale:
        rules.append(["allow", "in", "on", "tailscale0", "to", "any", "port", str(admin_port),
                      "proto", "tcp", "comment", COMMENT_TAILSCALE])
    if adguard:
        rules.extend([
            _rule(interface, cidr, 53, "udp", COMMENT_ADGUARD),
            _rule(interface, cidr, 53, "tcp", COMMENT_ADGUARD),
        ])
    return rules


def legacy_admin_rules(admin_port: int) -> list[list[str]]:
    """Rules emitted by releases before 0.1.1, reconstructed exactly."""
    return [
        ["allow", "from", cidr, "to", "any", "port", str(admin_port),
         "proto", "tcp", "comment", COMMENT_ADMIN]
        for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ]


def validate_inputs(interface: str, cidr: str, port: int) -> tuple[str, str, int]:
    if not INTERFACE_RE.fullmatch(interface):
        raise ValueError("invalid LAN interface")
    network = ipaddress.ip_network(cidr, strict=False)
    private = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
    if network.version != 4 or network.prefixlen < 16 or not any(network.subnet_of(item) for item in private):
        raise ValueError("invalid LAN CIDR")
    if not 1024 <= port <= 65535:
        raise ValueError("invalid admin port")
    return interface, str(network), port


def validate_state_value(value: object) -> tuple[int, str, list[list[str]]]:
    if not isinstance(value, dict) or value.get("version") not in {1, 2} or not isinstance(value.get("rules"), list):
        raise RuntimeError("invalid UFW state")
    version = value["version"]
    owner = ""
    if version == 2:
        owner = value.get("owner", "")
        if not isinstance(owner, str) or not OWNER_RE.fullmatch(owner):
            raise RuntimeError("invalid UFW owner token")
        allowed_comments = {
            _owned_comment(COMMENT_ADMIN, owner),
            _owned_comment(COMMENT_TAILSCALE, owner),
            _owned_comment(COMMENT_ADGUARD, owner),
        }
    else:
        if set(value) != {"version", "rules"}:
            raise RuntimeError("invalid legacy UFW state")
        allowed_comments = {COMMENT_ADMIN, COMMENT_TAILSCALE, COMMENT_ADGUARD}
    if version == 2 and set(value) != {"version", "owner", "rules"}:
        raise RuntimeError("invalid UFW state fields")
    rules: list[list[str]] = []
    for raw in value["rules"]:
        if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
            raise RuntimeError("invalid UFW rule state")
        valid = False
        if len(raw) == 14 and raw[:3] == ["allow", "in", "on"] and raw[4] == "from" \
                and raw[6:9] == ["to", "any", "port"] and raw[10] == "proto" and raw[12] == "comment":
            interface, cidr, port_text, protocol, comment = raw[3], raw[5], raw[9], raw[11], raw[13]
            try:
                network = ipaddress.ip_network(cidr, strict=False)
                port = int(port_text)
            except ValueError:
                pass
            else:
                private = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
                valid = (
                    bool(INTERFACE_RE.fullmatch(interface))
                    and network.version == 4 and network.prefixlen >= 16
                    and any(network.subnet_of(item) for item in private)
                    and protocol in {"tcp", "udp"}
                    and comment in allowed_comments
                    and ((comment.startswith(COMMENT_ADMIN) and protocol == "tcp" and 1024 <= port <= 65535)
                         or (comment.startswith(COMMENT_ADGUARD) and port == 53))
                )
        elif len(raw) == 12 and raw[:4] == ["allow", "in", "on", "tailscale0"] \
                and raw[4:7] == ["to", "any", "port"] and raw[8] == "proto" \
                and raw[9] == "tcp" and raw[10] == "comment" \
                and raw[11] in allowed_comments and raw[11].startswith(COMMENT_TAILSCALE):
            valid = raw[7].isdigit() and 1024 <= int(raw[7]) <= 65535
        if not valid or raw[-1] not in allowed_comments:
            raise RuntimeError("unexpected UFW rule grammar")
        rules.append(raw)
    return version, owner, rules


def load_state() -> tuple[int, str, list[list[str]]]:
    if not STATE.exists() and not STATE.is_symlink():
        return 2, "", []
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(STATE, flags)
    try:
        metadata = os.fstat(descriptor)
        current = STATE.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 0 \
                or metadata.st_mode & 0o022 or metadata.st_size > 65536 \
                or metadata.st_nlink != 1 or current.st_dev != metadata.st_dev \
                or current.st_ino != metadata.st_ino:
            raise RuntimeError("unsafe UFW state metadata")
        payload = b""
        while len(payload) <= 65536:
            chunk = os.read(descriptor, 65536 - len(payload) + 1)
            if not chunk:
                break
            payload += chunk
        if len(payload) > 65536:
            raise RuntimeError("oversized UFW state")
    finally:
        os.close(descriptor)
    return validate_state_value(json.loads(payload.decode("utf-8", errors="strict")))


def _ensure_state_parent() -> None:
    if not STATE.parent.exists() and not STATE.parent.is_symlink():
        STATE.parent.mkdir(mode=0o700, parents=True)
    metadata = STATE.parent.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode) or metadata.st_uid != 0 \
            or metadata.st_mode & 0o022:
        raise RuntimeError("unsafe Home Gateway system state directory")


def save_state(rules: list[list[str]], *, owner: str, version: int = 2) -> None:
    _ensure_state_parent()
    value = {"version": version, "rules": rules}
    if version == 2:
        value["owner"] = owner
    validate_state_value(value)
    descriptor, temporary = tempfile.mkstemp(prefix=".ufw-rules-", dir=STATE.parent)
    try:
        os.fchmod(descriptor, 0o600)
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
        view = memoryview(payload)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise OSError("cannot write UFW state")
            view = view[written:]
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
        os.replace(temporary, STATE)
        directory = os.open(STATE.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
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


def delete_rules(rules: list[list[str]]) -> None:
    for rule in reversed(rules):
        # A previous interrupted install may have duplicated a rule.  Bound the
        # cleanup loop so unexpected ufw behavior cannot hang an uninstall.
        for _ in range(8):
            result = _ufw("--force", "delete", *rule)
            if result.returncode != 0 or "Could not delete non-existent rule" in (result.stdout + result.stderr):
                break


def ufw_active() -> bool:
    result = _ufw("status")
    return result.returncode == 0 and result.stdout.startswith("Status: active")


def main() -> int:
    global UFW_BINARY
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="action", required=True)
    reconcile = subparsers.add_parser("reconcile")
    reconcile.add_argument("--interface", required=True)
    reconcile.add_argument("--cidr", required=True)
    reconcile.add_argument("--admin-port", required=True, type=int)
    reconcile.add_argument("--tailscale", action="store_true")
    reconcile.add_argument("--adguard", action="store_true")
    reconcile.add_argument("--preserve-integrations", action="store_true")
    subparsers.add_parser("clear")
    args = parser.parse_args()

    if os.geteuid() != 0:
        raise SystemExit("must run as root")
    UFW_BINARY = _find_ufw()
    if UFW_BINARY is None:
        return 0

    previous_version, previous_owner, previous = load_state()
    if args.action == "clear":
        delete_rules(previous)
        STATE.unlink(missing_ok=True)
        return 0

    interface, cidr, port = validate_inputs(args.interface, args.cidr, args.admin_port)
    if not ufw_active():
        # An inactive UFW still retains its on-disk rules.  Do not silently
        # destroy either those rules or our ownership inventory during upgrade.
        return 0
    owner = previous_owner if previous_version == 2 and previous_owner else secrets.token_hex(16)
    preserve_tailscale = args.preserve_integrations and any(rule[-1].startswith(COMMENT_TAILSCALE) for rule in previous)
    preserve_adguard = args.preserve_integrations and any(rule[-1].startswith(COMMENT_ADGUARD) for rule in previous)
    desired = desired_rules(
        interface, cidr, port,
        tailscale=args.tailscale or preserve_tailscale,
        adguard=args.adguard or preserve_adguard,
        owner=owner,
    )
    delete_rules(previous)
    if previous_version != 2 or not previous_owner:
        # One-time migration of exact pre-token project rules.  Current rules
        # always carry an unguessable token and are never discovered by shape.
        delete_rules(legacy_desired_rules(
            interface, cidr, port,
            tailscale=args.tailscale or preserve_tailscale,
            adguard=args.adguard or preserve_adguard,
        ))
        delete_rules(legacy_admin_rules(port))
    installed: list[list[str]] = []
    if ufw_active():
        for rule in desired:
            result = _ufw(*rule)
            if result.returncode != 0:
                delete_rules(installed)
                restored: list[list[str]] = []
                for old_rule in previous:
                    rollback = _ufw(*old_rule)
                    if rollback.returncode == 0:
                        restored.append(old_rule)
                if previous_version == 2 and not previous_owner:
                    STATE.unlink(missing_ok=True)
                else:
                    save_state(restored, owner=previous_owner, version=previous_version)
                raise RuntimeError(result.stderr.strip() or "cannot add UFW rule")
            installed.append(rule)
    save_state(installed, owner=owner)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
