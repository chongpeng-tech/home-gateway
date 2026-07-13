#!/usr/bin/env python3
# Managed by Home Gateway
"""Own the dedicated Home Gateway USB Wi-Fi interface and its firewall."""

from __future__ import annotations

import argparse
import grp
import ipaddress
import json
import os
import pwd
import re
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path


CONFIG_PATH = Path("/etc/home-gateway-wifi.env")
STATUS_PATH = Path("/run/home-gateway/wifi.json")
MODE_MARKER_PATH = Path("/var/lib/home-gateway-status/wifi-mode.json")
FILTER_TABLE = ("inet", "home_gateway_wifi")
NAT_TABLE = ("ip", "home_gateway_wifi_nat")
IFACE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,15}$")
MAC_RE = re.compile(r"^[0-9a-f]{2}(?::[0-9a-f]{2}){5}$")
TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")
MAX_MODE_MARKER_BYTES = 128


def run(args: list[str], *, data: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
    completed = subprocess.run(args, input=data, text=True, capture_output=True, timeout=20, check=False)
    if check and completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "command failed").strip()
        raise RuntimeError(f"{Path(args[0]).name}: {detail[-1000:]}")
    return completed


def load_config() -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in CONFIG_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator or not re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            raise ValueError("invalid Wi-Fi configuration")
        values[key] = value.strip()

    interface = values.get("WIFI_INTERFACE", "hg-wifi0")
    mac = values.get("WIFI_MAC", "").lower()
    token = values.get("OWNER_TOKEN", "")
    country = values.get("WIFI_COUNTRY", "CN").upper()
    ssid = values.get("WIFI_SSID", "Home-Gateway")
    subnet = ipaddress.ip_network(values.get("WIFI_SUBNET", "192.168.88.0/24"), strict=True)
    gateway = ipaddress.ip_address(values.get("WIFI_GATEWAY", "192.168.88.1"))
    if (
        not IFACE_RE.fullmatch(interface)
        or not MAC_RE.fullmatch(mac)
        or not TOKEN_RE.fullmatch(token)
        or not re.fullmatch(r"[A-Z]{2}", country)
        or not 1 <= len(ssid.encode("utf-8")) <= 32
        or subnet.version != 4
        or gateway not in subnet
        or gateway in {subnet.network_address, subnet.broadcast_address}
    ):
        raise ValueError("unsafe Wi-Fi configuration")
    values.update({
        "WIFI_INTERFACE": interface,
        "WIFI_MAC": mac,
        "OWNER_TOKEN": token,
        "WIFI_COUNTRY": country,
        "WIFI_SSID": ssid,
        "WIFI_SUBNET": str(subnet),
        "WIFI_GATEWAY": str(gateway),
        "WIFI_PREFIX": str(subnet.prefixlen),
    })
    return values


def find_interface(mac: str) -> str:
    for address_path in Path("/sys/class/net").glob("*/address"):
        try:
            if address_path.read_text(encoding="ascii").strip().lower() == mac:
                return address_path.parent.name
        except OSError:
            continue
    raise RuntimeError("未找到配置的 USB Wi-Fi 网卡")


def ensure_interface(config: dict[str, str]) -> str:
    current = find_interface(config["WIFI_MAC"])
    target = config["WIFI_INTERFACE"]
    if current != target:
        if Path("/sys/class/net", target).exists():
            raise RuntimeError(f"接口名 {target} 已被其他设备占用")
        run(["/usr/sbin/ip", "link", "set", "dev", current, "down"])
        run(["/usr/sbin/ip", "link", "set", "dev", current, "name", target])
    return target


def table_comment(family: str, name: str) -> str | None:
    result = run(["/usr/sbin/nft", "-j", "list", "table", family, name], check=False)
    if result.returncode != 0:
        return None
    try:
        document = json.loads(result.stdout)
        for item in document.get("nftables", []):
            table = item.get("table") if isinstance(item, dict) else None
            if isinstance(table, dict) and table.get("family") == family and table.get("name") == name:
                return str(table.get("comment") or "")
    except (json.JSONDecodeError, AttributeError, TypeError):
        pass
    raise RuntimeError(f"无法验证 nftables 表 {family} {name} 的所有权")


def owned_comment(config: dict[str, str]) -> str:
    return f"home-gateway-wifi-v1:{config['OWNER_TOKEN']}"


def nft_document(config: dict[str, str]) -> str:
    interface = config["WIFI_INTERFACE"]
    subnet = config["WIFI_SUBNET"]
    comment = owned_comment(config)
    prefixes: list[str] = []
    for family, name in (FILTER_TABLE, NAT_TABLE):
        existing = table_comment(family, name)
        if existing is not None:
            if existing != comment:
                raise RuntimeError(f"拒绝接管非本程序创建的 nftables 表 {family} {name}")
            prefixes.append(f"delete table {family} {name}")
    prefixes.extend([
        f'''table inet home_gateway_wifi {{
 comment "{comment}"
 chain input {{
  type filter hook input priority -5; policy accept;
  iifname "{interface}" udp dport {{ 53, 67 }} accept
  iifname "{interface}" tcp dport {{ 53, 8088 }} accept
  iifname "{interface}" ip protocol icmp accept
  iifname "{interface}" drop
 }}
 chain forward {{
  type filter hook forward priority -5; policy accept;
  oifname "{interface}" ip daddr {subnet} ct state established,related accept
  iifname "{interface}" ip daddr {{ 10.0.0.0/8, 100.64.0.0/10, 172.16.0.0/12, 192.168.0.0/16 }} drop
  iifname "{interface}" ip saddr {subnet} accept
  oifname "{interface}" drop
 }}
}}''',
        f'''table ip home_gateway_wifi_nat {{
 comment "{comment}"
 chain postrouting {{
  type nat hook postrouting priority srcnat; policy accept;
  ip saddr {subnet} oifname != "{interface}" masquerade
 }}
}}''',
    ])
    return "\n".join(prefixes) + "\n"


def apply_nft(config: dict[str, str]) -> None:
    document = nft_document(config)
    run(["/usr/sbin/nft", "--check", "--file", "-"], data=document)
    run(["/usr/sbin/nft", "--file", "-"], data=document)


def remove_nft(config: dict[str, str]) -> None:
    comment = owned_comment(config)
    deletes = []
    for family, name in (FILTER_TABLE, NAT_TABLE):
        existing = table_comment(family, name)
        if existing == comment:
            deletes.append(f"delete table {family} {name}")
        elif existing is not None:
            raise RuntimeError(f"拒绝删除非本程序创建的 nftables 表 {family} {name}")
    if deletes:
        run(["/usr/sbin/nft", "--file", "-"], data="\n".join(deletes) + "\n")


def start(config: dict[str, str]) -> None:
    interface = ensure_interface(config)
    run(["/usr/sbin/iw", "reg", "set", config["WIFI_COUNTRY"]])
    run(["/usr/sbin/ip", "link", "set", "dev", interface, "down"])
    run([
        "/usr/sbin/ip", "address", "replace",
        f"{config['WIFI_GATEWAY']}/{config['WIFI_PREFIX']}", "dev", interface,
    ])
    run(["/usr/sbin/ip", "link", "set", "dev", interface, "up"])
    apply_nft(config)


def stop(config: dict[str, str]) -> None:
    remove_nft(config)
    try:
        interface = find_interface(config["WIFI_MAC"])
    except RuntimeError:
        return
    run([
        "/usr/sbin/ip", "address", "del",
        f"{config['WIFI_GATEWAY']}/{config['WIFI_PREFIX']}", "dev", interface,
    ], check=False)
    run(["/usr/sbin/ip", "link", "set", "dev", interface, "down"], check=False)


def _service_active(unit: str) -> bool:
    return run(["/usr/bin/systemctl", "is-active", "--quiet", unit], check=False).returncode == 0


def _canonical_mode_marker(interface: str, mode: str) -> bytes:
    return (
        json.dumps(
            {"interface": interface, "mode": mode, "version": 1},
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ) + "\n"
    ).encode("ascii")


def _read_mode_marker(path: Path, interface: str) -> str | None:
    try:
        account = pwd.getpwnam("home-gateway")
        group = grp.getgrnam("home-gateway")
        current_parent = path.parent.lstat()
    except (FileNotFoundError, KeyError):
        return None
    if stat.S_ISLNK(current_parent.st_mode) or not stat.S_ISDIR(current_parent.st_mode) \
            or stat.S_IMODE(current_parent.st_mode) != 0o750 \
            or current_parent.st_uid != account.pw_uid or current_parent.st_gid != group.gr_gid:
        raise ValueError("unsafe Wi-Fi mode state directory")
    directory_flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) \
        | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    directory = os.open(path.parent, directory_flags)
    try:
        parent = os.fstat(directory)
        latest_parent = path.parent.lstat()
        if not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) != 0o750 \
                or parent.st_uid != account.pw_uid or parent.st_gid != group.gr_gid \
                or (parent.st_dev, parent.st_ino) != (current_parent.st_dev, current_parent.st_ino) \
                or (latest_parent.st_dev, latest_parent.st_ino) != (parent.st_dev, parent.st_ino):
            raise ValueError("Wi-Fi mode state directory changed while opening")
        try:
            current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return None
        if not stat.S_ISREG(current.st_mode) or current.st_nlink != 1 \
                or stat.S_IMODE(current.st_mode) != 0o640 \
                or current.st_uid != account.pw_uid or current.st_gid != group.gr_gid \
                or current.st_size > MAX_MODE_MARKER_BYTES:
            raise ValueError("unsafe Wi-Fi mode marker")
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path.name, flags, dir_fd=directory)
        try:
            metadata = os.fstat(descriptor)
            latest = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 \
                    or stat.S_IMODE(metadata.st_mode) != 0o640 \
                    or metadata.st_uid != account.pw_uid or metadata.st_gid != group.gr_gid \
                    or (metadata.st_dev, metadata.st_ino) != (current.st_dev, current.st_ino) \
                    or (latest.st_dev, latest.st_ino) != (metadata.st_dev, metadata.st_ino) \
                    or metadata.st_size != current.st_size:
                raise ValueError("Wi-Fi mode marker changed while opening")
            payload = os.read(descriptor, MAX_MODE_MARKER_BYTES + 1)
            after = os.fstat(descriptor)
            latest_after = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            if os.read(descriptor, 1) or len(payload) != metadata.st_size \
                    or (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) != \
                    (metadata.st_dev, metadata.st_ino, metadata.st_size,
                     metadata.st_mtime_ns, metadata.st_ctime_ns) \
                    or (latest_after.st_dev, latest_after.st_ino) != \
                    (metadata.st_dev, metadata.st_ino):
                raise ValueError("Wi-Fi mode marker changed while reading")
        finally:
            os.close(descriptor)
    finally:
        os.close(directory)
    try:
        value = json.loads(payload.decode("ascii"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid Wi-Fi mode marker") from exc
    if not isinstance(value, dict) or set(value) != {"interface", "mode", "version"} \
            or type(value.get("version")) is not int or value["version"] != 1 \
            or value.get("interface") != interface \
            or value.get("mode") not in {"smart", "direct"} \
            or payload != _canonical_mode_marker(interface, value["mode"]):
        raise ValueError("invalid Wi-Fi mode marker schema")
    return value["mode"]


def applied_mode(interface: str) -> str:
    try:
        return _read_mode_marker(MODE_MARKER_PATH, interface) or "unknown"
    except (OSError, ValueError):
        return "unknown"


def collect_status(config: dict[str, str]) -> dict:
    interface = config["WIFI_INTERFACE"]
    info = run(["/usr/sbin/iw", "dev", interface, "info"], check=False)
    station = run(["/usr/sbin/iw", "dev", interface, "station", "dump"], check=False)
    active = _service_active("home-gateway-wifi-ap.service") and info.returncode == 0
    channel = 0
    frequency = 0
    match = re.search(r"channel\s+(\d+)\s+\((\d+)\s+MHz\)", info.stdout)
    if match:
        channel, frequency = int(match.group(1)), int(match.group(2))
    clients = len(re.findall(r"^Station\s", station.stdout, flags=re.MULTILINE)) if station.returncode == 0 else 0
    mode = applied_mode(interface)
    if not active:
        message = "热点服务当前未运行"
    elif mode == "direct":
        message = "手动代理模式：热点直连，可在设备上开启小火箭"
    elif mode == "smart":
        message = "智能分流模式：国内直连，国际流量自动代理"
    else:
        message = "热点模式正在同步，请稍后刷新"
    return {
        "active": active,
        "interface": interface,
        "ssid": config["WIFI_SSID"],
        "subnet": config["WIFI_SUBNET"],
        "band": "5 GHz" if frequency >= 5000 else "2.4 GHz" if frequency else "",
        "channel": channel,
        "clients": clients,
        "mode": mode,
        "message": message,
        "updated_at": int(time.time()),
    }


def write_status(config: dict[str, str]) -> None:
    payload = (json.dumps(collect_status(config), ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    STATUS_PATH.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
    try:
        group_id = grp.getgrnam("home-gateway").gr_gid
        os.chown(STATUS_PATH.parent, 0, group_id)
        os.chmod(STATUS_PATH.parent, 0o750)
    except KeyError:
        group_id = 0
    descriptor, temporary = tempfile.mkstemp(prefix=".wifi-", dir=STATUS_PATH.parent)
    try:
        os.write(descriptor, payload)
        os.fchmod(descriptor, 0o640)
        try:
            os.fchown(descriptor, 0, group_id)
        except PermissionError:
            pass
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
        os.replace(temporary, STATUS_PATH)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "stop", "status"))
    args = parser.parse_args()
    try:
        config = load_config()
        if args.action == "start":
            start(config)
        elif args.action == "stop":
            stop(config)
        else:
            write_status(config)
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"home-gateway-wifi: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
