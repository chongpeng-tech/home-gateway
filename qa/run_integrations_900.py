#!/usr/bin/env python3
"""Three independent 300-round gates for Tailscale, AdGuard, and telemetry."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gateway.network as network_module  # noqa: E402
import tools.telemetry_collector as telemetry_module  # noqa: E402
from gateway.network import NetworkOverview, _iso_epoch  # noqa: E402
from tools.telemetry_collector import ACTIVE_NEIGHBOUR_STATES, build_devices, parse_set  # noqa: E402


@dataclass
class Result:
    round: int
    track: str
    check: str
    status: str
    evidence: str = ""


class Track:
    def __init__(self, name: str):
        self.name = name
        self.results: list[Result] = []

    def check(self, label: str, assertion, evidence: str = "") -> None:
        try:
            value = assertion() if callable(assertion) else assertion
            if not value:
                raise AssertionError("assertion returned false")
            status, detail = "passed", evidence
        except Exception as exc:  # the report must preserve every failure
            status, detail = "failed", f"{type(exc).__name__}: {exc}"
        self.results.append(Result(len(self.results) + 1, self.name, label, status, detail))

    def finish(self) -> None:
        if len(self.results) != 300:
            raise RuntimeError(f"{self.name}: {len(self.results)} rounds, expected 300")


def completed(stdout: str, returncode: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(["tailscale"], returncode, stdout=stdout, stderr="")


def tailscale_track() -> Track:
    track = Track("tailscale")
    now = 1_800_000_000
    route = "192.168.1.0/24"
    overview = NetworkOverview()

    for index in range(100):
        address = f"100.64.{index // 250}.{index % 250 + 1}"
        running = index % 4 != 0
        self_online = index % 5 != 0
        approved = index % 2 == 0
        expiry_delta = [-3600, 3600, 3 * 86400, 30 * 86400, None][index % 5]
        expiry = None if expiry_delta is None else datetime.fromtimestamp(now + expiry_delta, timezone.utc).isoformat().replace("+00:00", "Z")
        raw = {
            "BackendState": "Running" if running else "NeedsLogin",
            "TailscaleIPs": [address, "fd7a:115c:a1e0::1"],
            "CurrentTailnet": {"Name": "private-account@example.com"},
            "Self": {
                "Online": self_online,
                "DNSName": f"server-{index}.example.ts.net.",
                "AllowedIPs": [f"{address}/32"] + ([route] if approved else []),
                "KeyExpiry": expiry,
            },
        }

        def valid_case(document=raw, expected_ip=address, expected_online=running and self_online, expected_approved=approved, delta=expiry_delta):
            with patch.dict(network_module.os.environ, {"HG_TAILSCALE_LAN_ROUTE": route}, clear=False), \
                 patch.object(network_module, "_run", return_value=completed(json.dumps(document))), \
                 patch.object(network_module.time, "time", return_value=now):
                value = overview.tailscale()
            return (
                value["ip"] == expected_ip
                and value["online"] == expected_online
                and value["route_approved"] == expected_approved
                and value["remote_url"] == f"http://{expected_ip}:8088"
                and "tailnet" not in value
                and value["key_expired"] == bool(delta is not None and delta <= 0)
                and value["key_expires_soon"] == bool(delta is not None and 0 < delta <= 7 * 86400)
            )

        track.check(f"normalize valid daemon status {index + 1}", valid_case, "status, route, expiry, privacy")

    invalid_addresses = (
        [f"host-{i}.example" for i in range(20)]
        + [f"999.64.0.{i}" for i in range(20)]
        + [f"100.64.0.{i}/32" for i in range(10)]
        + [f"fd7a:115c:a1e0::{i}" for i in range(10)]
        + ["", "null", "127.0.0.1:80", "100.64.0.-1", "100.64.0.256"] * 2
    )
    assert len(invalid_addresses) == 70
    for index, address in enumerate(invalid_addresses):
        raw = {"BackendState": "Running", "TailscaleIPs": [address], "Self": {"Online": True, "AllowedIPs": []}}

        def invalid_ip_case(document=raw):
            with patch.object(network_module, "_run", return_value=completed(json.dumps(document))):
                value = overview.tailscale()
            return value["ip"] == "" and value["remote_url"] == "" and value["online"] is False

        track.check(f"reject invalid private address {index + 1}", invalid_ip_case, repr(address))

    for index in range(25):
        def command_failure(installed=index % 2 == 0):
            with patch.object(network_module, "_run", return_value=completed("", 1)), \
                 patch.object(network_module.Path, "is_file", return_value=installed):
                value = overview.tailscale()
            return value["installed"] == installed and value["online"] is False and "remote_url" not in value

        track.check(f"handle daemon command failure {index + 1}", command_failure, "distinguish install from login")

    malformed = ["", "{", "[]", "null", "true"] * 5
    for index, payload in enumerate(malformed):
        def malformed_case(body=payload):
            with patch.object(network_module, "_run", return_value=completed(body)):
                value = overview.tailscale()
            return value["online"] is False and isinstance(value["message"], str)

        track.check(f"handle malformed daemon JSON {index + 1}", malformed_case, repr(payload))

    for index in range(40):
        approved = index % 3 == 0
        allowed = ["100.64.0.1/32", route if approved else f"192.168.{index + 2}.0/24"]
        raw = {"BackendState": "Running", "TailscaleIPs": ["100.64.0.1"], "Self": {"Online": True, "AllowedIPs": allowed}}

        def route_case(document=raw, expected=approved):
            with patch.dict(network_module.os.environ, {"HG_TAILSCALE_LAN_ROUTE": route}, clear=False), \
                 patch.object(network_module, "_run", return_value=completed(json.dumps(document))):
                return overview.tailscale()["route_approved"] == expected

        track.check(f"require exact subnet approval {index + 1}", route_case, str(allowed))

    valid_base = datetime(2026, 7, 6, 5, 32, 52, tzinfo=timezone.utc)
    date_cases = []
    for index in range(20):
        moment = valid_base + timedelta(seconds=index)
        date_cases.append((moment.isoformat().replace("+00:00", "Z"), int(moment.timestamp())))
    date_cases += [(value, None) for value in ("", "bad", "2026-99-99", None, 1) * 4]
    assert len(date_cases) == 40
    for index, (value, expected) in enumerate(date_cases):
        track.check(f"parse key expiry safely {index + 1}", lambda v=value, e=expected: _iso_epoch(v) == e, repr(value))

    track.finish()
    return track


def adguard_track() -> Track:
    track = Track("adguard")
    overview = NetworkOverview()
    overview.adguard_user = "homegateway"
    overview.adguard_password = "secret"

    for index in range(120):
        queries = index * 97
        blocked = index * 11
        status = {"running": index % 7 != 0, "version": f"v0.107.{index}", "dns_port": 53}
        stats = {
            "num_dns_queries": queries,
            "num_blocked_filtering": blocked,
            "avg_processing_time": (index % 30) / 1000,
            "top_blocked_domains": [{f"ads-{item}.example": item + index} for item in range(8)],
            "top_clients": [{f"192.168.1.{item + 2}": item} for item in range(8)],
        }

        def normal_case(s=status, metrics=stats, q=queries, b=blocked):
            overview._adguard_get = lambda path: s if path.endswith("status") else metrics
            value = overview.adguard()
            expected_blocked = min(q, b)
            return (
                value["installed"] is True
                and value["queries"] == q
                and value["blocked"] == expected_blocked
                and 0 <= value["blocked_percent"] <= 100
                and len(value["top_blocked"]) <= 5
                and value["credentials_configured"] is True
            )

        track.check(f"normalize production statistics {index + 1}", normal_case, f"queries={queries}, blocked={blocked}")

    bad_values = [None, "", "bad", -1, -10**20, 10**100, float("nan"), float("inf"), [], {}]
    for index in range(80):
        bad = bad_values[index % len(bad_values)]
        status = {"dns_port": bad, "running": True}
        stats = {"num_dns_queries": bad, "num_blocked_filtering": bad, "avg_processing_time": bad}

        def malformed_numbers(s=status, metrics=stats):
            overview._adguard_get = lambda path: s if path.endswith("status") else metrics
            value = overview.adguard()
            return (
                isinstance(value["queries"], int)
                and isinstance(value["blocked"], int)
                and 0 <= value["blocked"] <= value["queries"]
                and 1 <= value["dns_port"] <= 65535
                and value["avg_processing_ms"] >= 0
            )

        track.check(f"survive malformed numeric field {index + 1}", malformed_numbers, type(bad).__name__)

    for index in range(50):
        payload = [
            {},
            {"": index},
            {f"domain-{index}.example": -index},
            {f"x{index}" * 100: 10**100},
            "not-an-object",
            None,
        ] * 2

        def top_item_case(value=payload):
            items = NetworkOverview._top_items(value)
            return len(items) <= 5 and all(item["name"] and len(item["name"]) <= 253 and item["count"] >= 0 for item in items)

        track.check(f"sanitize ranked domain data {index + 1}", top_item_case, "bounded labels and counts")

    failures = [OSError("down"), ValueError("bad"), TimeoutError("slow")]
    for index in range(50):
        overview._adguard_get = lambda _path, exc=failures[index % len(failures)]: (_ for _ in ()).throw(exc)

        def failure_case(installed=index % 2 == 0):
            with patch.object(network_module.Path, "is_file", return_value=installed):
                value = overview.adguard()
            return value["installed"] == installed and value["running"] is False and value["credentials_configured"] is True

        track.check(f"degrade cleanly on API failure {index + 1}", failure_case, "no false healthy state")

    track.finish()
    return track


def telemetry_track() -> Track:
    track = Track("telemetry")
    now = 1_800_000_000

    states = ["STALE", "REACHABLE", "FAILED", "DELAY", "INCOMPLETE", "PROBE", "PERMANENT", "NOARP"]
    for index in range(120):
        ip = f"192.168.1.{index % 200 + 2}"
        state = states[index % len(states)]
        traffic = index % 6 == 0
        previous = {ip: {"up": 1000, "down": 2000}}
        upload = {ip: 1200 if traffic else 1000}
        download = {ip: 2200 if traffic else 2000}
        totals, seen = {ip: {"up": 10, "down": 20}}, {ip: now - 601}
        neighbours_now = {ip: {"mac": "AA:BB:CC:DD:EE:FF", "state": state}}

        def activity_case(expected=traffic or state in ACTIVE_NEIGHBOUR_STATES):
            devices = build_devices(upload, download, neighbours_now, totals, previous, seen, "192.168.1.254", 2, now)
            return (
                len(devices) == 1
                and devices[0]["online"] == expected
                and devices[0]["tx_rate"] == (100 if traffic else 0)
                and devices[0]["rx_rate"] == (100 if traffic else 0)
            )

        track.check(f"derive truthful activity state {index + 1}", activity_case, f"state={state}, traffic={traffic}")

    for index in range(60):
        ip = f"192.168.2.{index + 2}"
        totals, previous, seen = {}, {}, {}
        neighbour = {ip: {"mac": "AA:00:00:00:00:01", "state": "STALE"}}

        def stale_lifecycle():
            first = build_devices({}, {}, neighbour, totals, previous, seen, "192.168.2.1", 2, now)
            second = build_devices({}, {}, neighbour, totals, previous, seen, "192.168.2.1", 2, now + 301)
            return first[0]["online"] is True and second[0]["online"] is False and seen[ip] == now

        track.check(f"do not refresh stale neighbour forever {index + 1}", stale_lifecycle, "one initial grace period")

    malformed_counts = [None, "", "bad", -1, [], {}, 10**100, float("inf")]
    for index in range(60):
        ip = f"192.168.3.{index + 2}"
        bad = malformed_counts[index % len(malformed_counts)]
        totals = {ip: {"up": bad, "down": bad}}
        previous = {ip: {"up": 5000, "down": 7000}}
        seen = {ip: now}

        def reset_or_corrupt_case(value=bad):
            devices = build_devices({ip: value}, {ip: 100}, {}, totals, previous, seen, "192.168.3.1", 2, now)
            device = devices[0]
            return 0 <= device["tx_bytes"] <= (1 << 63) - 1 and device["rx_bytes"] == 100 and device["rx_rate"] == 50

        track.check(f"survive counter reset or corrupt state {index + 1}", reset_or_corrupt_case, type(bad).__name__)

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "telemetry.json"
        overview = NetworkOverview()
        overview.telemetry_path = path
        for index in range(30):
            devices = [
                {
                    "ip": f"192.168.4.{item % 250 + 1}" if item % 5 else "invalid-ip",
                    "mac": "aa:bb:cc:dd:ee:ff-extra",
                    "state": "reachable-extra-long",
                    "online": item % 2 == 0,
                    "last_seen": -item,
                    "tx_bytes": -item,
                    "rx_bytes": item * 100,
                    "tx_rate": item,
                    "rx_rate": item,
                }
                for item in range(80)
            ]
            path.write_text(json.dumps({"interface": "eno1", "rx_rate": -1, "tx_rate": index, "devices": devices}), encoding="utf-8")

            def normalization_case():
                value = overview.telemetry()
                return (
                    value["available"] is True
                    and len(value["devices"]) <= 64
                    and all(item["ip"] != "invalid-ip" and item["tx_bytes"] >= 0 and len(item["mac"]) <= 17 for item in value["devices"])
                    and value["online_count"] == sum(item["online"] for item in value["devices"])
                )

            track.check(f"sanitize collector snapshot {index + 1}", normalization_case, "size and type bounds")

    for index in range(30):
        valid = index % 2 == 0
        element = {"elem": {"val": f"192.168.5.{index + 1}" if valid else "bad", "counter": {"bytes": index * 10 if valid else "bad"}}}
        document = {"nftables": [{"set": {"elem": [element, "junk", {"elem": None}]}}]}

        def nft_case(expected=valid, body=document, idx=index):
            with patch.object(telemetry_module, "run", return_value=subprocess.CompletedProcess([], 0, json.dumps(body), "")):
                value = parse_set("upload")
            return (len(value) == 1 and next(iter(value.values())) == idx * 10) if expected else value == {}

        track.check(f"parse nft counter defensively {index + 1}", nft_case, "malformed elements ignored")

    track.finish()
    return track


def main() -> int:
    started = time.perf_counter()
    tracks = [tailscale_track(), adguard_track(), telemetry_track()]
    results = [item for track in tracks for item in track.results]
    failures = [item for item in results if item.status != "passed"]
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(time.perf_counter() - started, 3),
        "summary": {track.name: {"passed": sum(item.status == "passed" for item in track.results), "total": 300} for track in tracks},
        "failures": [asdict(item) for item in failures],
        "results": [asdict(item) for item in results],
    }
    (ROOT / "qa" / "integrations-900.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# 家庭网络集成 900 轮门禁",
        "",
        f"生成时间：{payload['generated_at']}",
        f"耗时：{payload['duration_seconds']} 秒",
        "",
        "| 验证轨道 | 通过 | 结论 |",
        "|---|---:|---|",
    ]
    for track in tracks:
        passed = sum(item.status == "passed" for item in track.results)
        lines.append(f"| {track.name} | {passed}/300 | {'通过' if passed == 300 else '失败'} |")
    lines += ["", "## 失败项", ""]
    lines += [f"- {item.track} #{item.round} {item.check}: {item.evidence}" for item in failures] or ["无。"]
    (ROOT / "qa" / "integrations-900.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    if failures:
        print(f"FAILED: {len(failures)} / 900", file=sys.stderr)
        return 1
    print("PASSED: 900 / 900")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
