#!/usr/bin/env python3
import argparse
import ipaddress
import json
import os
import signal
import subprocess
import time
from pathlib import Path


TABLE = "home_gateway_telemetry"
running = True
ACTIVE_NEIGHBOUR_STATES = {"REACHABLE", "DELAY", "PROBE", "PERMANENT", "NOARP"}


def run(args: list[str], timeout: int = 8, input_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, input=input_text, text=True, capture_output=True, timeout=timeout, check=False)


def install_nft(cidr: str) -> None:
    check = run(["nft", "list", "table", "inet", TABLE])
    if check.returncode == 0:
        return
    rules = f"""table inet {TABLE} {{
  set upload {{ type ipv4_addr; flags dynamic; counter; }}
  set download {{ type ipv4_addr; flags dynamic; counter; }}
  chain account_forward {{
    type filter hook forward priority -5; policy accept;
    ip saddr {cidr} update @upload {{ ip saddr counter }}
    ip daddr {cidr} update @download {{ ip daddr counter }}
  }}
}}
"""
    result = run(["nft", "-f", "-"], input_text=rules)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "cannot install nft telemetry table")


def parse_set(name: str) -> dict[str, int]:
    if name not in {"upload", "download"}:
        return {}
    result = run(["nft", "-j", "list", "set", "inet", TABLE, name])
    if result.returncode != 0:
        return {}
    try:
        document = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {}
    counters = {}
    for item in document.get("nftables", []):
        elements = (item.get("set") or {}).get("elem") or []
        for element in elements:
            value = element.get("elem") if isinstance(element, dict) else None
            if not isinstance(value, dict):
                continue
            ip = value.get("val")
            counter = value.get("counter") or {}
            try:
                address = ipaddress.ip_address(str(ip))
                byte_count = max(0, int(counter.get("bytes") or 0))
            except (TypeError, ValueError, OverflowError):
                continue
            if address.version == 4:
                counters[str(address)] = byte_count
    return counters


def interface_bytes(interface: str) -> tuple[int, int]:
    for line in Path("/proc/net/dev").read_text().splitlines():
        if ":" not in line:
            continue
        name, values = line.split(":", 1)
        if name.strip() == interface:
            fields = values.split()
            if len(fields) < 9:
                return 0, 0
            try:
                return max(0, int(fields[0])), max(0, int(fields[8]))
            except ValueError:
                return 0, 0
    return 0, 0


def neighbours(interface: str, cidr: str) -> dict[str, dict]:
    result = run(["ip", "-j", "neigh", "show", "dev", interface])
    network = ipaddress.ip_network(cidr, strict=False)
    found = {}
    if result.returncode != 0:
        return found
    try:
        rows = json.loads(result.stdout)
    except json.JSONDecodeError:
        return found
    for row in rows:
        ip = row.get("dst", "")
        try:
            if ipaddress.ip_address(ip) not in network:
                continue
        except ValueError:
            continue
        states = row.get("state") or ["UNKNOWN"]
        state = states[0] if isinstance(states, list) else str(states)
        found[ip] = {"mac": str(row.get("lladdr") or "").upper(), "state": state}
    return found


def load_state(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_json(path: Path, value: dict, mode: int = 0o640) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.chmod(temp, mode)
    os.replace(temp, path)


def delta(current: int, previous: int) -> int:
    return current - previous if current >= previous else current


def safe_count(value) -> int:
    try:
        parsed = int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0
    return parsed if 0 <= parsed <= (1 << 63) - 1 else 0


def build_devices(
    upload: dict[str, int],
    download: dict[str, int],
    neighbours_now: dict[str, dict],
    totals: dict,
    previous_devices: dict,
    last_seen: dict,
    server_ip: str,
    elapsed: float,
    now_epoch: int,
) -> list[dict]:
    all_ips = (set(upload) | set(download) | set(neighbours_now) | set(totals)) - {server_ip}
    devices = []
    for ip in all_ips:
        try:
            if ipaddress.ip_address(ip).version != 4:
                continue
        except ValueError:
            continue
        raw_up = safe_count(upload.get(ip, 0))
        raw_down = safe_count(download.get(ip, 0))
        old = previous_devices.get(ip) if isinstance(previous_devices.get(ip), dict) else {}
        up_delta = delta(raw_up, safe_count(old.get("up")))
        down_delta = delta(raw_down, safe_count(old.get("down")))
        total = totals.get(ip) if isinstance(totals.get(ip), dict) else {"up": 0, "down": 0}
        total["up"] = min((1 << 63) - 1, safe_count(total.get("up")) + up_delta)
        total["down"] = min((1 << 63) - 1, safe_count(total.get("down")) + down_delta)
        totals[ip] = total
        neighbour = neighbours_now.get(ip) if isinstance(neighbours_now.get(ip), dict) else {}
        state = str(neighbour.get("state") or "UNKNOWN").upper()
        has_recent_activity = bool(up_delta or down_delta or state in ACTIVE_NEIGHBOUR_STATES)
        if has_recent_activity or (ip in neighbours_now and ip not in last_seen):
            last_seen[ip] = now_epoch
        seen = safe_count(last_seen.get(ip))
        devices.append({
            "ip": ip,
            "mac": str(neighbour.get("mac") or "")[:17].upper(),
            "state": state[:16],
            "online": bool(seen and now_epoch - seen <= 300),
            "last_seen": seen,
            "tx_bytes": total["up"],
            "rx_bytes": total["down"],
            "tx_rate": round(up_delta / max(0.25, elapsed)),
            "rx_rate": round(down_delta / max(0.25, elapsed)),
        })
        previous_devices[ip] = {"up": raw_up, "down": raw_down}
    devices.sort(key=lambda item: (item["tx_bytes"] + item["rx_bytes"], item["ip"]), reverse=True)
    return devices


def stop(_signum, _frame) -> None:
    global running
    running = False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--interface", required=True)
    parser.add_argument("--cidr", required=True)
    parser.add_argument("--server-ip", required=True)
    parser.add_argument("--output", default="/run/home-gateway/telemetry.json")
    parser.add_argument("--state", default="/var/lib/home-gateway-telemetry/state.json")
    parser.add_argument("--interval", type=float, default=2.0)
    args = parser.parse_args()
    ipaddress.ip_network(args.cidr, strict=False)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    install_nft(args.cidr)

    output_path = Path(args.output)
    state_path = Path(args.state)
    state = load_state(state_path)
    totals = state.get("totals") if isinstance(state.get("totals"), dict) else {}
    previous_devices = state.get("raw") if isinstance(state.get("raw"), dict) else {}
    last_seen = state.get("last_seen") if isinstance(state.get("last_seen"), dict) else {}
    previous_iface = interface_bytes(args.interface)
    previous_time = time.monotonic()
    last_save = 0.0

    while running:
        started = time.monotonic()
        upload = parse_set("upload")
        download = parse_set("download")
        neighbours_now = neighbours(args.interface, args.cidr)
        current_iface = interface_bytes(args.interface)
        now_mono = time.monotonic()
        elapsed = max(0.25, now_mono - previous_time)
        now_epoch = int(time.time())
        devices = build_devices(
            upload, download, neighbours_now, totals, previous_devices, last_seen,
            args.server_ip, elapsed, now_epoch,
        )
        expired = [ip for ip, seen in last_seen.items() if now_epoch - safe_count(seen) > 30 * 86400]
        for ip in expired:
            last_seen.pop(ip, None)
            totals.pop(ip, None)
            previous_devices.pop(ip, None)
        payload = {
            "interface": args.interface,
            "cidr": args.cidr,
            "rx_rate": round(delta(current_iface[0], previous_iface[0]) / elapsed),
            "tx_rate": round(delta(current_iface[1], previous_iface[1]) / elapsed),
            "rx_bytes": current_iface[0],
            "tx_bytes": current_iface[1],
            "online_count": sum(1 for item in devices if item["online"]),
            "devices": devices[:64],
            "updated_at": now_epoch,
            "message": "统计仅包含流量大小，不记录访问内容",
        }
        save_json(output_path, payload)
        if now_mono - last_save >= 30:
            save_json(state_path, {"totals": totals, "raw": previous_devices, "last_seen": last_seen}, 0o600)
            last_save = now_mono
        previous_iface = current_iface
        previous_time = now_mono
        time.sleep(max(0.1, args.interval - (time.monotonic() - started)))

    save_json(state_path, {"totals": totals, "raw": previous_devices, "last_seen": last_seen}, 0o600)


if __name__ == "__main__":
    main()
