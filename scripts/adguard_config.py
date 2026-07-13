#!/usr/bin/env python3
"""Safely constrain the AdGuard Home configuration owned by Home Gateway.

The project deliberately avoids a runtime YAML dependency.  AdGuard Home's
generated file has a stable indentation-based shape, so this helper edits only
the small set of exact keys it owns and rejects duplicate or ambiguous keys.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import re
import stat
import tempfile
from pathlib import Path


MAX_CONFIG_SIZE = 16 * 1024 * 1024


def _read_safe(path: Path) -> str:
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        metadata = os.fstat(descriptor)
        current = path.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 \
                or metadata.st_size > MAX_CONFIG_SIZE \
                or current.st_dev != metadata.st_dev or current.st_ino != metadata.st_ino:
            raise ValueError("AdGuard config is not a safe regular file")
        payload = b""
        while len(payload) <= MAX_CONFIG_SIZE:
            chunk = os.read(descriptor, min(1024 * 1024, MAX_CONFIG_SIZE - len(payload) + 1))
            if not chunk:
                break
            payload += chunk
        if len(payload) > MAX_CONFIG_SIZE:
            raise ValueError("AdGuard config is too large")
        return payload.decode("utf-8", errors="strict")
    finally:
        os.close(descriptor)


def _section(lines: list[str], key: str, indent: int = 0) -> tuple[int, int]:
    prefix = " " * indent
    expected = f"{prefix}{key}:"
    starts = [index for index, line in enumerate(lines) if line.rstrip() == expected]
    if len(starts) != 1:
        raise ValueError(f"AdGuard config requires exactly one {key} section")
    start = starts[0]
    end = len(lines)
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        leading = len(line) - len(line.lstrip(" "))
        if leading <= indent:
            end = index
            break
    return start, end


def _field(lines: list[str], section: tuple[int, int], key: str, indent: int = 2) -> tuple[int, int]:
    start, end = section
    prefix = " " * indent
    pattern = re.compile(rf"^{re.escape(prefix + key)}:\s*(?:#.*)?$")
    indexes = [index for index in range(start + 1, end) if pattern.fullmatch(lines[index])]
    if len(indexes) != 1:
        raise ValueError(f"AdGuard config requires exactly one {key} field")
    field_start = indexes[0]
    field_end = end
    for index in range(field_start + 1, end):
        line = lines[index]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        leading = len(line) - len(line.lstrip(" "))
        compact_sequence_item = leading == indent and line.startswith(prefix + "-")
        if leading < indent or (leading == indent and not compact_sequence_item):
            field_end = index
            break
    return field_start, field_end


def _scalar(lines: list[str], section: tuple[int, int], key: str, indent: int = 2) -> tuple[int, str]:
    prefix = " " * indent
    pattern = re.compile(rf"^{re.escape(prefix + key)}:\s*([^#]*?)(?:\s+#.*)?$")
    matches: list[tuple[int, str]] = []
    for index in range(section[0] + 1, section[1]):
        match = pattern.fullmatch(lines[index])
        if match:
            matches.append((index, match.group(1).strip()))
    if len(matches) != 1:
        raise ValueError(f"AdGuard config requires exactly one {key} value")
    return matches[0]


def _list_values(lines: list[str], bounds: tuple[int, int]) -> list[str]:
    values: list[str] = []
    field_line = lines[bounds[0]]
    indent = len(field_line) - len(field_line.lstrip(" "))
    for line in lines[bounds[0] + 1:bounds[1]]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.fullmatch(rf" {{{indent}}}(?:  )?-\s+([^#]+?)(?:\s+#.*)?", line)
        if not match:
            raise ValueError("AdGuard list contains an unexpected YAML shape")
        values.append(match.group(1).strip().strip("\"'"))
    return values


def _atomic_write(path: Path, text: str) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=".AdGuardHome.yaml-", dir=path.parent)
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(descriptor, 0o600)
        else:  # Windows-only compatibility for repository tests.
            os.chmod(temporary, 0o600)
        payload = text.encode("utf-8")
        view = memoryview(payload)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise OSError("cannot write AdGuard config")
            view = view[written:]
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
        os.replace(temporary, path)
        if os.name == "posix":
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


def configure(path: Path, lan_ip: str, upstream: str, http_proxy: str) -> None:
    lan = ipaddress.ip_address(lan_ip)
    if lan.version != 4 or not lan.is_private:
        raise ValueError("LAN address must be a private IPv4 address")
    if not upstream or "\n" in upstream or "\r" in upstream:
        raise ValueError("invalid managed AdGuard upstream")
    if "\n" in http_proxy or "\r" in http_proxy or '"' in http_proxy:
        raise ValueError("invalid managed AdGuard proxy")

    lines = _read_safe(path).splitlines()
    dns = _section(lines, "dns")
    bind = _field(lines, dns, "bind_hosts")
    lines[bind[0]:bind[1]] = ["  bind_hosts:", "  - 127.0.0.1", f"  - {lan}"]

    dns = _section(lines, "dns")
    upstream_bounds = _field(lines, dns, "upstream_dns")
    lines[upstream_bounds[0]:upstream_bounds[1]] = ["  upstream_dns:", f"  - {upstream}"]

    dns = _section(lines, "dns")
    rate_index, _ = _scalar(lines, dns, "ratelimit")
    lines[rate_index] = "  ratelimit: 20"

    proxy_indexes = [index for index, line in enumerate(lines)
                     if re.fullmatch(r"http_proxy:\s*.*", line)]
    proxy_line = f'http_proxy: "{http_proxy}"'
    if len(proxy_indexes) > 1:
        raise ValueError("AdGuard config contains duplicate http_proxy keys")
    if proxy_indexes:
        lines[proxy_indexes[0]] = proxy_line
    else:
        lines.append(proxy_line)
    _atomic_write(path, "\n".join(lines) + "\n")


def _parse_address(value: str) -> tuple[ipaddress.IPv4Address | ipaddress.IPv6Address, int]:
    value = value.strip().strip("\"'")
    if value.startswith("[") and "]:" in value:
        host, port_text = value[1:].split("]:", 1)
    else:
        host, separator, port_text = value.rpartition(":")
        if not separator:
            raise ValueError("address has no port")
    return ipaddress.ip_address(host), int(port_text)


def validate(path: Path, web_port: int, lan_ip: str) -> None:
    if not 1024 <= web_port <= 65535:
        raise ValueError("invalid AdGuard web port")
    lan = ipaddress.ip_address(lan_ip)
    if lan.version != 4 or not lan.is_private:
        raise ValueError("invalid LAN address")
    lines = _read_safe(path).splitlines()

    http_sections = [index for index, line in enumerate(lines) if line.rstrip() == "http:"]
    if http_sections:
        http = _section(lines, "http")
        _, raw_address = _scalar(lines, http, "address")
        host, port = _parse_address(raw_address)
    else:
        top = ( -1, len(lines))
        _, raw_host = _scalar(lines, top, "bind_host", indent=0)
        _, raw_port = _scalar(lines, top, "bind_port", indent=0)
        host, port = ipaddress.ip_address(raw_host.strip("\"'")), int(raw_port)
    if not host.is_loopback or port != web_port:
        raise ValueError(f"AdGuard web UI must listen only on loopback:{web_port}")

    dns = _section(lines, "dns")
    bind_values = _list_values(lines, _field(lines, dns, "bind_hosts"))
    if not bind_values:
        raise ValueError("AdGuard DNS has no bind host")
    allowed = {ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address("::1"), lan}
    try:
        bound = {ipaddress.ip_address(value) for value in bind_values}
    except ValueError as exc:
        raise ValueError("AdGuard DNS bind_hosts must contain literal IP addresses") from exc
    if not bound.issubset(allowed) or lan not in bound:
        raise ValueError("AdGuard DNS may bind only to loopback and the selected LAN address")
    _, dns_port = _scalar(lines, dns, "port")
    if int(dns_port) != 53:
        raise ValueError("AdGuard DNS must listen on port 53")


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="action", required=True)
    configure_parser = subparsers.add_parser("configure")
    configure_parser.add_argument("--path", required=True, type=Path)
    configure_parser.add_argument("--lan-ip", required=True)
    configure_parser.add_argument("--upstream", required=True)
    configure_parser.add_argument("--http-proxy", default="")
    validate_parser = subparsers.add_parser("validate")
    validate_parser.add_argument("--path", required=True, type=Path)
    validate_parser.add_argument("--lan-ip", required=True)
    validate_parser.add_argument("--web-port", required=True, type=int)
    args = parser.parse_args()
    if args.action == "configure":
        configure(args.path, args.lan_ip, args.upstream, args.http_proxy)
    else:
        validate(args.path, args.web_port, args.lan_ip)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
