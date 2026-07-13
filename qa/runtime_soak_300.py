#!/usr/bin/env python3
"""Run 300 end-to-end rounds against the deployed Ubuntu gateway."""

from __future__ import annotations

import argparse
import http.client
import json
import random
import socket
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gateway.network import NetworkOverview  # noqa: E402


def _skip_dns_name(packet: bytes, offset: int) -> int:
    while offset < len(packet):
        length = packet[offset]
        if length & 0xC0 == 0xC0:
            if offset + 1 >= len(packet):
                raise ValueError("truncated DNS compression pointer")
            return offset + 2
        offset += 1
        if length == 0:
            return offset
        if length > 63 or offset + length > len(packet):
            raise ValueError("invalid DNS label")
        offset += length
    raise ValueError("truncated DNS name")


def _dns_a_answers(packet: bytes) -> list[str]:
    if len(packet) < 12:
        return []
    questions = int.from_bytes(packet[4:6], "big")
    answers = int.from_bytes(packet[6:8], "big")
    offset = 12
    for _ in range(questions):
        offset = _skip_dns_name(packet, offset)
        if offset + 4 > len(packet):
            raise ValueError("truncated DNS question")
        offset += 4
    values = []
    for _ in range(answers):
        offset = _skip_dns_name(packet, offset)
        if offset + 10 > len(packet):
            raise ValueError("truncated DNS answer")
        record_type = int.from_bytes(packet[offset:offset + 2], "big")
        record_class = int.from_bytes(packet[offset + 2:offset + 4], "big")
        data_length = int.from_bytes(packet[offset + 8:offset + 10], "big")
        offset += 10
        if offset + data_length > len(packet):
            raise ValueError("truncated DNS answer data")
        if record_type == 1 and record_class == 1 and data_length == 4:
            values.append(socket.inet_ntoa(packet[offset:offset + 4]))
        offset += data_length
    return values


def http_get(host: str, port: int, path: str = "/") -> tuple[int, bytes, float]:
    started = time.perf_counter()
    connection = http.client.HTTPConnection(host, port, timeout=3)
    try:
        connection.request("GET", path, headers={"Connection": "close", "Accept": "text/html"})
        response = connection.getresponse()
        body = response.read(256 * 1024)
        return response.status, body, (time.perf_counter() - started) * 1000
    finally:
        connection.close()


def dns_query(name: str, server: str = "8.8.8.8") -> tuple[bool, float]:
    query_id = random.randint(0, 65535)
    header = query_id.to_bytes(2, "big") + b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00"
    question = b"".join(bytes([len(label)]) + label.encode("ascii") for label in name.split(".")) + b"\x00\x00\x01\x00\x01"
    started = time.perf_counter()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(3)
        sock.sendto(header + question, (server, 53))
        response, _ = sock.recvfrom(4096)
    duration = (time.perf_counter() - started) * 1000
    answers = _dns_a_answers(response)
    valid = len(response) >= 12 and int.from_bytes(response[:2], "big") == query_id and response[3] & 0x0F == 0
    if name == "doubleclick.net":
        valid = valid and "0.0.0.0" in answers
    else:
        valid = valid and any(answer != "0.0.0.0" for answer in answers)
    return valid, duration


def percentile(values: list[float], percentile_value: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * percentile_value))]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lan", default="192.0.2.15", help="LAN 地址；默认值仅为 RFC 5737 文档示例")
    parser.add_argument("--tailscale", default="100.64.0.1", help="Tailscale 地址；默认值仅为测试示例")
    parser.add_argument("--port", type=int, default=8088)
    parser.add_argument("--rounds", type=int, default=300)
    parser.add_argument("--output", default="/tmp/home-gateway-runtime-300.json")
    args = parser.parse_args()
    if args.rounds != 300:
        raise SystemExit("this release gate must run exactly 300 rounds")

    overview = NetworkOverview()
    results = []
    lan_times: list[float] = []
    tailscale_times: list[float] = []
    dns_times: list[float] = []
    started = time.perf_counter()
    initial_queries = None
    for index in range(300):
        failures = []
        try:
            lan_status, lan_body, lan_ms = http_get(args.lan, args.port)
            lan_times.append(lan_ms)
            if lan_status != 200 or b'id="network"' not in lan_body:
                failures.append(f"LAN HTTP {lan_status}")
        except Exception as exc:
            failures.append(f"LAN HTTP {type(exc).__name__}: {exc}")
        try:
            ts_status, ts_body, ts_ms = http_get(args.tailscale, args.port)
            tailscale_times.append(ts_ms)
            if ts_status != 200 or b'id="network"' not in ts_body:
                failures.append(f"Tailscale HTTP {ts_status}")
        except Exception as exc:
            failures.append(f"Tailscale HTTP {type(exc).__name__}: {exc}")
        try:
            snapshot = overview.snapshot()
            tailscale = snapshot["tailscale"]
            adguard = snapshot["adguard"]
            traffic = snapshot["traffic"]
            if not tailscale.get("online") or tailscale.get("ip") != args.tailscale or tailscale.get("key_expired"):
                failures.append("Tailscale status unhealthy")
            if not adguard.get("running") or not adguard.get("credentials_configured"):
                failures.append("AdGuard status unhealthy")
            if initial_queries is None:
                initial_queries = adguard.get("queries", 0)
            if not traffic.get("available") or int(time.time()) - traffic.get("updated_at", 0) > 15:
                failures.append("telemetry stale or unavailable")
            if traffic.get("online_count", 0) > len(traffic.get("devices", [])):
                failures.append("telemetry online count inconsistent")
        except Exception as exc:
            failures.append(f"overview {type(exc).__name__}: {exc}")
        try:
            # Query the gateway address directly: this proves the DNS service clients
            # are configured to use, without depending on host-local TUN interception.
            dns_ok, dns_ms = dns_query("doubleclick.net" if index % 2 == 0 else "baidu.com", args.lan)
            dns_times.append(dns_ms)
            if not dns_ok:
                failures.append("DNS answer did not match filtering policy")
        except Exception as exc:
            failures.append(f"DNS {type(exc).__name__}: {exc}")
        results.append({"round": index + 1, "status": "passed" if not failures else "failed", "failures": failures})

    final = overview.snapshot()
    final_queries = final["adguard"].get("queries", 0)
    failures = [item for item in results if item["status"] != "passed"]
    metrics = {
        "lan_http_median_ms": round(statistics.median(lan_times), 3),
        "lan_http_p95_ms": round(percentile(lan_times, 0.95), 3),
        "tailscale_http_median_ms": round(statistics.median(tailscale_times), 3),
        "tailscale_http_p95_ms": round(percentile(tailscale_times, 0.95), 3),
        "dns_median_ms": round(statistics.median(dns_times), 3),
        "dns_p95_ms": round(percentile(dns_times, 0.95), 3),
        "adguard_query_growth": max(0, int(final_queries) - int(initial_queries or 0)),
        "duration_seconds": round(time.perf_counter() - started, 3),
    }
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "rounds": 300,
        "passed": 300 - len(failures),
        "failed": len(failures),
        "metrics": metrics,
        "tailscale_key_expires_soon": bool(final["tailscale"].get("key_expires_soon")),
        "tailscale_route_approved": bool(final["tailscale"].get("route_approved")),
        "failures": failures,
        "results": results,
    }
    Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("rounds", "passed", "failed", "metrics", "tailscale_key_expires_soon", "tailscale_route_approved")}, ensure_ascii=False))
    # sing-box and AdGuard intentionally cache repeated DNS answers; growth proves
    # the filter was reached, while every round already validates the actual reply.
    return 1 if failures or metrics["adguard_query_growth"] < 2 else 0


if __name__ == "__main__":
    raise SystemExit(main())
