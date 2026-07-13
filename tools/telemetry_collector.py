#!/usr/bin/env python3
import argparse
import ipaddress
import json
import os
import secrets
import signal
import subprocess
import time
from pathlib import Path


TABLE = "home_gateway_telemetry"
TABLE_MARKER_V1 = "home-gateway-telemetry-v1:"
TABLE_MARKER_V2 = "home-gateway-telemetry-v2:"
running = True
ACTIVE_NEIGHBOUR_STATES = {"REACHABLE", "DELAY", "PROBE", "PERMANENT", "NOARP"}
NFT_BINARY = "/usr/sbin/nft"
IP_BINARY = "/usr/sbin/ip"


def run(args: list[str], timeout: int = 8, input_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, input=input_text, text=True, capture_output=True, timeout=timeout, check=False)


def _table_comments(document: object) -> list[str]:
    if not isinstance(document, dict):
        return []
    return [
        str(item["table"].get("comment", ""))
        for item in document.get("nftables", [])
        if isinstance(item, dict) and isinstance(item.get("table"), dict)
        and item["table"].get("family") == "inet" and item["table"].get("name") == TABLE
    ]


def _owned_comment(comment: str) -> bool:
    if comment.startswith(TABLE_MARKER_V1):
        cidr = comment[len(TABLE_MARKER_V1):]
        token = None
    elif comment.startswith(TABLE_MARKER_V2):
        remainder = comment[len(TABLE_MARKER_V2):]
        cidr, separator, token = remainder.rpartition(":")
        if not separator or len(token) != 32 or any(char not in "0123456789abcdef" for char in token):
            return False
    else:
        return False
    try:
        network = ipaddress.ip_network(cidr, strict=True)
    except ValueError:
        return False
    private = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
    return network.version == 4 and network.prefixlen >= 16 \
        and any(network.subnet_of(item) for item in private)


def _exact_keys(value: object, keys: set[str]) -> bool:
    return isinstance(value, dict) and set(value) == keys


def _nft_handle(value: object) -> bool:
    return type(value) is int and value >= 0


def _legacy_set_element(value: object, network: ipaddress.IPv4Network) -> bool:
    if not _exact_keys(value, {"elem"}):
        return False
    element = value["elem"]
    if not _exact_keys(element, {"val", "counter"}):
        return False
    counter = element["counter"]
    if not _exact_keys(counter, {"packets", "bytes"}):
        return False
    if not all(type(counter[key]) is int and counter[key] >= 0 for key in ("packets", "bytes")):
        return False
    try:
        address = ipaddress.ip_address(element["val"])
    except (TypeError, ValueError):
        return False
    return address.version == 4 and address in network and str(address) == element["val"]


def _legacy_set(value: object, name: str, network: ipaddress.IPv4Network) -> bool:
    keys = {"elem", "family", "flags", "handle", "name", "size", "stmt", "table", "type"}
    if not _exact_keys(value, keys):
        return False
    elements = value["elem"]
    return value["family"] == "inet" \
        and value["table"] == TABLE \
        and value["name"] == name \
        and value["type"] == "ipv4_addr" \
        and value["flags"] == ["dynamic"] \
        and value["size"] == 65535 \
        and value["stmt"] == [{"counter": None}] \
        and _nft_handle(value["handle"]) \
        and isinstance(elements, list) \
        and all(_legacy_set_element(element, network) for element in elements)


def _legacy_payload(value: object, field: str) -> bool:
    return _exact_keys(value, {"payload"}) \
        and value["payload"] == {"protocol": "ip", "field": field}


def _legacy_rule(value: object, field: str, set_name: str, network: ipaddress.IPv4Network) -> bool:
    keys = {"family", "table", "chain", "handle", "expr"}
    if not _exact_keys(value, keys):
        return False
    expressions = value["expr"]
    if not isinstance(expressions, list) or len(expressions) != 2:
        return False
    match_expression, set_expression = expressions
    if not _exact_keys(match_expression, {"match"}) \
            or not _exact_keys(match_expression["match"], {"op", "left", "right"}):
        return False
    match = match_expression["match"]
    prefix = {"prefix": {"addr": str(network.network_address), "len": network.prefixlen}}
    if match["op"] != "==" or not _legacy_payload(match["left"], field) or match["right"] != prefix:
        return False
    if not _exact_keys(set_expression, {"set"}) \
            or not _exact_keys(set_expression["set"], {"op", "set", "elem"}):
        return False
    update = set_expression["set"]
    return update["op"] == "update" \
        and update["set"] == f"@{set_name}" \
        and _legacy_payload(update["elem"], field) \
        and value["family"] == "inet" \
        and value["table"] == TABLE \
        and value["chain"] == "account_forward" \
        and _nft_handle(value["handle"])


def _legacy_table_matches(document: object, cidr: str) -> bool:
    """Match only the exact unmarked nft table emitted by Home Gateway 0.1.0."""
    try:
        network = ipaddress.ip_network(cidr, strict=True)
    except ValueError:
        return False
    if network.version != 4 or not _exact_keys(document, {"nftables"}):
        return False
    objects = document["nftables"]
    if not isinstance(objects, list):
        return False
    if objects and _exact_keys(objects[0], {"metainfo"}):
        metadata = objects[0]["metainfo"]
        if not _exact_keys(metadata, {"version", "release_name", "json_schema_version"}) \
                or not isinstance(metadata["version"], str) \
                or not isinstance(metadata["release_name"], str) \
                or type(metadata["json_schema_version"]) is not int:
            return False
        objects = objects[1:]
    if len(objects) != 6:
        return False
    table_item, upload_item, download_item, chain_item, upload_rule, download_rule = objects
    if not _exact_keys(table_item, {"table"}) \
            or not _exact_keys(table_item["table"], {"family", "handle", "name"}):
        return False
    table = table_item["table"]
    if table["family"] != "inet" or table["name"] != TABLE or not _nft_handle(table["handle"]):
        return False
    if not _exact_keys(upload_item, {"set"}) or not _legacy_set(upload_item["set"], "upload", network):
        return False
    if not _exact_keys(download_item, {"set"}) or not _legacy_set(download_item["set"], "download", network):
        return False
    chain_keys = {"family", "table", "name", "handle", "type", "hook", "prio", "policy"}
    if not _exact_keys(chain_item, {"chain"}) or not _exact_keys(chain_item["chain"], chain_keys):
        return False
    chain = chain_item["chain"]
    if chain != {
        "family": "inet", "table": TABLE, "name": "account_forward", "handle": chain["handle"],
        "type": "filter", "hook": "forward", "prio": -5, "policy": "accept",
    } or not _nft_handle(chain["handle"]):
        return False
    return _exact_keys(upload_rule, {"rule"}) \
        and _legacy_rule(upload_rule["rule"], "saddr", "upload", network) \
        and _exact_keys(download_rule, {"rule"}) \
        and _legacy_rule(download_rule["rule"], "daddr", "download", network)


def install_nft(cidr: str, owner_token: str) -> str:
    network = ipaddress.ip_network(cidr, strict=False)
    private = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
    if network.version != 4 or network.prefixlen < 16 or not any(network.subnet_of(item) for item in private):
        raise ValueError("telemetry CIDR must be a bounded IPv4 network")
    cidr = str(network)
    if len(owner_token) != 32 or any(char not in "0123456789abcdef" for char in owner_token):
        raise ValueError("invalid telemetry owner token")
    check = run([NFT_BINARY, "list", "table", "inet", TABLE])
    if check.returncode == 0:
        structured = run([NFT_BINARY, "-j", "list", "table", "inet", TABLE])
        try:
            document = json.loads(structured.stdout) if structured.returncode == 0 else {}
            comments = _table_comments(document)
        except (json.JSONDecodeError, KeyError, TypeError):
            document = {}
            comments = []
        marked_table = len(comments) == 1 and _owned_comment(comments[0])
        if not marked_table and not _legacy_table_matches(document, cidr):
            raise RuntimeError("同名 nftables 表不是 Home Gateway 创建的，已拒绝接管")
        removed = run([NFT_BINARY, "delete", "table", "inet", TABLE])
        if removed.returncode != 0:
            raise RuntimeError(removed.stderr.strip() or "cannot reconcile nft telemetry table")
    owner_comment = f"{TABLE_MARKER_V2}{cidr}:{owner_token}"
    rules = f"""table inet {TABLE} {{
  comment "{owner_comment}"
  set upload {{ type ipv4_addr; flags dynamic; size 65536; counter; }}
  set download {{ type ipv4_addr; flags dynamic; size 65536; counter; }}
  chain account_forward {{
    type filter hook forward priority -5; policy accept;
    ip saddr {cidr} update @upload {{ ip saddr counter }}
    ip daddr {cidr} update @download {{ ip daddr counter }}
  }}
}}
"""
    result = run([NFT_BINARY, "-f", "-"], input_text=rules)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "cannot install nft telemetry table")
    return owner_comment


def remove_nft(owner_comment: str) -> None:
    structured = run([NFT_BINARY, "-j", "list", "table", "inet", TABLE])
    if structured.returncode != 0:
        return
    try:
        comments = _table_comments(json.loads(structured.stdout))
    except (json.JSONDecodeError, KeyError, TypeError):
        return
    if comments != [owner_comment]:
        return
    removed = run([NFT_BINARY, "delete", "table", "inet", TABLE])
    if removed.returncode != 0:
        raise RuntimeError(removed.stderr.strip() or "cannot remove nft telemetry table")


def parse_set(name: str) -> dict[str, int]:
    if name not in {"upload", "download"}:
        return {}
    result = run([NFT_BINARY, "-j", "list", "set", "inet", TABLE, name])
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
    result = run([IP_BINARY, "-j", "neigh", "show", "dev", interface])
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
    owner_comment = install_nft(args.cidr, secrets.token_hex(16))

    output_path = Path(args.output)
    state_path = Path(args.state)
    state = load_state(state_path)
    totals = state.get("totals") if isinstance(state.get("totals"), dict) else {}
    previous_devices = state.get("raw") if isinstance(state.get("raw"), dict) else {}
    last_seen = state.get("last_seen") if isinstance(state.get("last_seen"), dict) else {}
    previous_iface = interface_bytes(args.interface)
    previous_time = time.monotonic()
    last_save = 0.0

    try:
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
    finally:
        save_json(state_path, {"totals": totals, "raw": previous_devices, "last_seen": last_seen}, 0o600)
        remove_nft(owner_comment)


if __name__ == "__main__":
    main()
