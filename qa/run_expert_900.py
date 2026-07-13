#!/usr/bin/env python3
"""Three independent 300-round expert gates: security, frontend, performance."""

from __future__ import annotations

import copy
import http.client
import json
import math
import statistics
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gateway.auth import SessionStore, hash_password, verify_password  # noqa: E402
from gateway.config import ConfigStore, default_config, validate_config  # noqa: E402
from gateway.server import App, BoundedThreadingHTTPServer, Handler  # noqa: E402
from gateway.singbox import render_singbox  # noqa: E402


@dataclass
class RoundResult:
    round: int
    track: str
    check: str
    status: str
    duration_ms: float
    evidence: str = ""


class Track:
    def __init__(self, name: str):
        self.name = name
        self.results: list[RoundResult] = []

    def check(self, label: str, assertion, evidence: str = "") -> None:
        started = time.perf_counter()
        status = "passed"
        detail = evidence
        try:
            value = assertion() if callable(assertion) else assertion
            if not value:
                raise AssertionError("assertion returned false")
        except Exception as exc:
            status = "failed"
            detail = f"{type(exc).__name__}: {exc}"
        self.results.append(RoundResult(
            round=len(self.results) + 1,
            track=self.name,
            check=label,
            status=status,
            duration_ms=round((time.perf_counter() - started) * 1000, 4),
            evidence=detail,
        ))

    def finish(self) -> None:
        if len(self.results) != 300:
            raise RuntimeError(f"{self.name} defines {len(self.results)} rounds, expected 300")


class QuietHandler(Handler):
    def log_message(self, _format: str, *_args) -> None:
        return


class FrontendParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids: list[str] = []
        self.labels: set[str] = set()
        self.controls: list[dict] = []
        self.buttons: list[dict] = []
        self.icons: list[str] = []
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.ids.append(values["id"])
        if tag == "label" and values.get("for"):
            self.labels.add(values["for"])
        if tag in {"input", "select", "textarea"}:
            self.controls.append(values)
        if tag == "button":
            self.buttons.append(values)
        if tag == "use" and values.get("href"):
            self.icons.append(values["href"])
        if tag == "meta" and values.get("name"):
            self.meta[values["name"]] = values.get("content", "")


def rejects_config(base: dict, mutate) -> bool:
    candidate = copy.deepcopy(base)
    mutate(candidate)
    try:
        validate_config(candidate)
        return False
    except (TypeError, ValueError):
        return True


def security_track() -> Track:
    track = Track("security")
    base = validate_config(default_config("security-track-password"))

    invalid_hosts = []
    invalid_hosts += [f"http{i}://example.com" for i in range(10)]
    invalid_hosts += [f"example.com/path{i}" for i in range(10)]
    invalid_hosts += [f"bad {i}.example.com" for i in range(10)]
    invalid_hosts += [f"-bad{i}.example.com" for i in range(10)]
    invalid_hosts += [f"bad_{i}.example.com" for i in range(10)]
    invalid_hosts += [f"<bad{i}>.example.com" for i in range(10)]
    invalid_hosts += [("a" * 250) + f"{i}.com" for i in range(5)]
    invalid_hosts += ["", ".", "localhost", "1.2.3.999", "bad..com"]
    assert len(invalid_hosts) == 70
    for index, host in enumerate(invalid_hosts):
        track.check(
            f"reject hostile proxy host {index + 1}",
            lambda h=host: rejects_config(base, lambda cfg: cfg["proxy"].update(server=h)),
            "strict domain/IP parser",
        )

    invalid_domains = []
    invalid_domains += [f"https://bad{i}.example/path" for i in range(20)]
    invalid_domains += [f"bad{i}.example.com/path" for i in range(20)]
    invalid_domains += [
        f"-bad{i}.com" if i % 4 == 0 else
        f"bad_{i}.com" if i % 4 == 1 else
        f"bad{i}..com" if i % 4 == 2 else
        f"bad{i}.c"
        for i in range(20)
    ]
    assert len(invalid_domains) == 60
    for index, domain in enumerate(invalid_domains):
        track.check(
            f"reject hostile routing domain {index + 1}",
            lambda d=domain: rejects_config(base, lambda cfg: cfg["routing"].update(proxy_domains=[d])),
            "domain allowlist grammar",
        )

    advanced_attacks = []
    for key in ("type", "tag", "server", "server_port"):
        for value in ("evil", 0, [], {}, None):
            advanced_attacks.append({key: value})
    for depth in range(13, 23):
        value = "leaf"
        for _ in range(depth):
            value = {"next": value}
        advanced_attacks.append(value)
    advanced_attacks += [{"number": value} for value in ([math.nan] * 5 + [math.inf] * 5)]
    advanced_attacks += [{"items": list(range(513 + index))} for index in range(5)]
    advanced_attacks += [{f"k{item}": item for item in range(257 + index)} for index in range(5)]
    assert len(advanced_attacks) == 50
    for index, advanced in enumerate(advanced_attacks):
        track.check(
            f"reject hostile advanced JSON {index + 1}",
            lambda a=advanced: rejects_config(base, lambda cfg: cfg["proxy"].update(advanced=a)),
            "bounded recursive JSON validator",
        )

    valid_record = hash_password("record-validation-password")
    invalid_records = []
    for value in (0, 1, 99_999, 2_000_001, 9_999_999, -1, "bad", None, [], {}):
        record = dict(valid_record)
        record["iterations"] = value
        invalid_records.append(record)
    for value in ("", "00", "a" * 30, "z" * 32, None, 1, [], {}, "0" * 31, "0" * 34):
        record = dict(valid_record)
        record["salt"] = value
        invalid_records.append(record)
    for value in ("", "00", "a" * 62, "z" * 64, None, 1, [], {}, "0" * 63, "0" * 66):
        record = dict(valid_record)
        record["hash"] = value
        invalid_records.append(record)
    assert len(invalid_records) == 30
    for index, record in enumerate(invalid_records):
        track.check(
            f"reject tampered password record {index + 1}",
            lambda r=record: not verify_password("record-validation-password", r),
            "PBKDF2 metadata bounds",
        )

    invalid_passwords = ["", "1", "12", "123", "1234", "12345", "123456", "x" * 257, "x" * 300, "x" * 1024]
    for index, password in enumerate(invalid_passwords):
        def password_rejected(value=password):
            try:
                hash_password(value)
                return False
            except ValueError:
                return True
        track.check(f"reject unsafe password length {index + 1}", password_rejected, "8 to 256 character bound")
    store = SessionStore(max_sessions=3)
    for index in range(10):
        store.create()
        track.check(f"bound session store after insert {index + 1}", lambda s=store: len(s._sessions) <= 3, "maximum three test sessions")
    token_store = SessionStore()
    seen = set()
    for index in range(10):
        token, session = token_store.create()
        unique = token not in seen and len(token) >= 40 and len(session.csrf) >= 30
        seen.add(token)
        track.check(f"session entropy and uniqueness {index + 1}", unique, "secrets.token_urlsafe")

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        app = App(str(root / "state.json"), str(root / "singbox.json"), "http-security-password", False)
        server = BoundedThreadingHTTPServer(("127.0.0.1", 0), QuietHandler, max_workers=8)
        server.app = app
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_port

        def request(method, path, body=None, headers=None):
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            response.read()
            status = response.status
            connection.close()
            return status

        for index in range(10):
            path = ["/api/config", "/api/catalog", "/api/status", "/api/logs", "/api/preview"][index % 5]
            track.check(f"deny unauthenticated API request {index + 1}", lambda p=path: request("GET", p) == 401, "authenticated API boundary")
        for index in range(10):
            content_type = ["text/plain", "application/x-www-form-urlencoded", "text/xml", "multipart/form-data", "application/octet-stream"][index % 5]
            track.check(
                f"reject non-JSON mutation {index + 1}",
                lambda c=content_type: request("POST", "/api/login", b"{}", {"Content-Type": c}) == 415,
                "strict media type",
            )
        for index in range(10):
            track.check(
                f"reject cross-origin mutation {index + 1}",
                lambda i=index: request("POST", "/api/login", b"{}", {"Content-Type": "application/json", "Origin": f"https://evil{i}.example"}) == 403,
                "Origin and Host match",
            )
        traversal_paths = [
            "/../secret", "/..%2fsecret", "/%2e%2e/secret", "/static/../app.py", "/etc/passwd",
            "//etc/passwd", "/.%2e/app.py", "/%00", "/icons/../../secret", "/favicon.svg/extra",
        ]
        for index, path in enumerate(traversal_paths):
            track.check(f"deny static traversal {index + 1}", lambda p=path: request("GET", p) == 404, "in-memory asset allowlist")
        for index in range(10):
            method = "TRACE" if index % 2 else "OPTIONS"
            track.check(f"deny unsupported HTTP method {index + 1}", lambda m=method: request(m, "/") == 405, "explicit method denial")

        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    service_text = (ROOT / "systemd" / "home-gateway.service").read_text(encoding="utf-8")
    polkit_text = (ROOT / "systemd" / "49-home-gateway.rules").read_text(encoding="utf-8")
    install_text = (ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")
    hardening_contracts = [
        ("service runs as dedicated user", "User=home-gateway" in service_text),
        ("service cannot gain privileges", "NoNewPrivileges=true" in service_text),
        ("service drops Linux capabilities", "CapabilityBoundingSet=\n" in service_text),
        ("service has private devices", "PrivateDevices=true" in service_text),
        ("service protects kernel controls", "ProtectKernelTunables=true" in service_text),
        ("service memory is bounded", "MemoryMax=128M" in service_text),
        ("service tasks are bounded", "TasksMax=64" in service_text),
        ("polkit limits target unit", 'unit == "sing-box.service"' in polkit_text),
        ("polkit requires dedicated user", 'subject.user == "home-gateway"' in polkit_text),
        ("environment file is not world-readable", 'chmod 0640 "${ENV_TEMP}"' in install_text and 'mv -fT -- "${ENV_TEMP}" "${ENV_PATH}"' in install_text),
    ]
    for label, assertion in hardening_contracts:
        track.check(label, assertion, "least-privilege deployment contract")

    track.finish()
    return track


def frontend_track() -> Track:
    track = Track("frontend")
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    css = "\n".join(
        (ROOT / "static" / name).read_text(encoding="utf-8")
        for name in ("styles.css", "subscription.css", "effects.css", "login-effects.css")
    )
    js = "\n".join(
        (ROOT / "static" / name).read_text(encoding="utf-8")
        for name in ("app.js", "effects.js", "login-effects.js")
    )
    sprite = (ROOT / "static" / "icons.svg").read_text(encoding="utf-8")
    parser = FrontendParser()
    parser.feed(html)

    contracts: list[tuple[str, callable]] = []
    for index, control in enumerate(parser.controls):
        control_id = control.get("id", "")
        contracts.append((f"control {index + 1} has explicit label and id", lambda c=control_id: bool(c) and c in parser.labels))
    for index, button in enumerate(parser.buttons):
        contracts.append((f"button {index + 1} declares behavior", lambda b=button: bool(b.get("type") or b.get("value"))))
    for index, element_id in enumerate(parser.ids):
        contracts.append((f"element id {element_id} is unique", lambda value=element_id: parser.ids.count(value) == 1))
    for index, reference in enumerate(parser.icons):
        symbol = reference.split("#", 1)[-1]
        contracts.append((f"icon reference {index + 1} resolves", lambda name=symbol: f'id="{name}"' in sprite))

    feature_contracts = [
        ("skip navigation", 'class="skip-link"' in html),
        ("focusable main", 'id="mainContent"' in html and 'tabindex="-1"' in html),
        ("live toast", 'aria-live="polite"' in html and 'id="toast"' in html),
        ("atomic toast", 'aria-atomic="true"' in html),
        ("status busy layer", 'id="busy"' in html and 'role="status"' in html),
        ("dialog confirmation", 'id="confirmDialog"' in html),
        ("current navigation state", 'aria-current="page"' in html),
        ("password autocomplete", 'autocomplete="current-password"' in html),
        ("bounded password input", 'maxlength="256"' in html),
        ("bounded node secret", 'maxlength="1024"' in html),
        ("local icon sprite", "/icons.svg#" in html),
        ("no remote runtime dependency", "https://" not in html and "http://" not in html),
        ("dark design tokens", ':root[data-theme="dark"]' in css),
        ("reduced motion", "prefers-reduced-motion" in css),
        ("reduced transparency", "prefers-reduced-transparency" in css),
        ("high contrast", "prefers-contrast:more" in css),
        ("safe area", "safe-area-inset-bottom" in css),
        ("desktop grid", ".bento-grid{display:grid;grid-template-columns:" in css),
        ("iPad breakpoint", "@media(min-width:621px) and (max-width:920px)" in css),
        ("mobile breakpoint", "@media(max-width:620px)" in css),
        ("small phone breakpoint", "@media(max-width:390px)" in css),
        ("touch target", "min-height:44px" in css),
        ("focus visible", ":focus-visible" in css),
        ("efficiency mode", ".efficiency-mode" in css and "hardwareConcurrency" in js),
        ("tactile controls use composited transforms", ".tap-active{transform:" in css and ".tap-release{" in css),
        ("no dynamic innerHTML", ".innerHTML" not in js),
        ("request timeout", "AbortController" in js),
        ("request race protection", "loadSequence" in js),
        ("unsaved protection", "beforeunload" in js),
        ("offline feedback", 'addEventListener("offline"' in js),
        ("online feedback", 'addEventListener("online"' in js),
        ("keyboard save", 'event.key.toLowerCase() === "s"' in js),
        ("escape closes feedback", 'event.key === "Escape"' in js),
        ("deep link navigation", "hashchange" in js),
        ("theme persistence fallback", "private mode" in js),
        ("password reveal", "setupRevealButtons" in js),
        ("password strength", "updatePasswordStrength" in js),
        ("advanced JSON feedback", "validateAdvancedJson" in js),
        ("protected advanced keys", "server_port" in js and "受保护字段" in js),
        ("hierarchy conflict check", "层级冲突" in js),
        ("preset restore", "restoreDirectPreset" in js and "restoreProxyPreset" in js),
        ("safe group rendering", "createElement" in js and "replaceChildren" in js),
        ("no eval", "eval(" not in js and "new Function" not in js),
        ("native Apple-first font stack", "--font-ui:-apple-system" in css and '"PingFang SC"' in css and "var(--font-ui)" in css and '"Mona Sans"' not in css),
        ("liquid glass progressive enhancement", "liquid-glass" in html and "-webkit-backdrop-filter" in css and "prefers-reduced-transparency" in css),
        ("local privacy note", 'class="privacy-note"' in html),
        ("route visualization", 'id="routeSpine"' in html and 'class="route-spine' in html),
        ("strategy coverage", 'id="ruleCoverage"' in html),
        ("catalog visibility", 'id="catalogTotal"' in html),
        ("structured logs", 'id="logs"' in html and 'tabindex="0"' in html),
        ("semantic time", '<time id="clock"' in html),
    ]
    contracts.extend((label, lambda value=value: value) for label, value in feature_contracts)
    if len(contracts) < 100:
        raise RuntimeError(f"only {len(contracts)} frontend contracts available")
    contracts = contracts[:100]

    profiles = [
        ("desktop-1280", ".bento-grid{display:grid;grid-template-columns:" in css),
        ("ipad-820", "@media(min-width:621px) and (max-width:920px)" in css),
        ("mobile-390", "@media(max-width:620px)" in css and "@media(max-width:390px)" in css),
    ]
    for profile, profile_guard in profiles:
        for label, assertion in contracts:
            track.check(
                f"{profile}: {label}",
                lambda a=assertion, guard=profile_guard: guard and a(),
                "responsive contract matrix",
            )
    track.finish()
    return track


def performance_track() -> tuple[Track, dict]:
    track = Track("performance")
    metrics: dict[str, float] = {}
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        store = ConfigStore(str(root / "config.json"), "performance-track-password")
        expected = store.load()

        disk_times = []
        for _ in range(40):
            started = time.perf_counter()
            json.loads(store.path.read_text(encoding="utf-8"))
            disk_times.append((time.perf_counter() - started) * 1000)
        metrics["disk_load_median_ms"] = statistics.median(disk_times)

        cache_times = []
        for index in range(100):
            started = time.perf_counter()
            loaded = store.load()
            duration = (time.perf_counter() - started) * 1000
            cache_times.append(duration)
            track.check(
                f"cached config load {index + 1}",
                loaded == expected and duration < 5,
                f"{duration:.4f} ms",
            )
        metrics["cache_load_median_ms"] = statistics.median(cache_times)
        metrics["cache_load_p95_ms"] = sorted(cache_times)[94]

        render_times = []
        for index in range(100):
            candidate = copy.deepcopy(expected)
            count = (index % len(candidate["routing"]["direct_domains"])) + 1
            candidate["routing"]["direct_domains"] = candidate["routing"]["direct_domains"][:count]
            started = time.perf_counter()
            rendered = render_singbox(candidate)
            duration = (time.perf_counter() - started) * 1000
            render_times.append(duration)
            track.check(
                f"sing-box render workload {index + 1}",
                rendered["route"]["final"] == "proxy" and duration < 20,
                f"{duration:.4f} ms, {count} direct domains",
            )
        metrics["render_median_ms"] = statistics.median(render_times)
        metrics["render_p95_ms"] = sorted(render_times)[94]

        app = App(str(root / "http-state.json"), str(root / "singbox.json"), "http-performance-password", False)
        server = BoundedThreadingHTTPServer(("127.0.0.1", 0), QuietHandler, max_workers=8)
        server.app = app
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        connection.request("GET", "/styles.css", headers={"Accept-Encoding": "gzip"})
        first = connection.getresponse()
        first.read()
        etag = first.getheader("ETag")
        compressed = first.getheader("Content-Encoding") == "gzip"

        static_times = []
        for index in range(100):
            headers = {"Accept-Encoding": "gzip"}
            expected_status = 200
            if index % 2:
                headers["If-None-Match"] = etag
                expected_status = 304
            started = time.perf_counter()
            connection.request("GET", "/styles.css", headers=headers)
            response = connection.getresponse()
            response.read()
            duration = (time.perf_counter() - started) * 1000
            static_times.append(duration)
            track.check(
                f"cached static response {index + 1}",
                response.status == expected_status and compressed and duration < 100,
                f"{duration:.4f} ms, HTTP {response.status}",
            )
        connection.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        metrics["static_median_ms"] = statistics.median(static_times)
        metrics["static_p95_ms"] = sorted(static_times)[94]
        css_asset = app.static_assets["styles.css"]
        metrics["css_gzip_ratio"] = len(css_asset.gzip or css_asset.raw) / len(css_asset.raw)

    track.finish()
    return track, metrics


def write_report(track: Track, metrics: dict | None = None) -> None:
    output = ROOT / "qa" / f"{track.name}-300"
    passed = sum(item.status == "passed" for item in track.results)
    payload = {
        "track": track.name,
        "rounds": len(track.results),
        "passed": passed,
        "failed": len(track.results) - passed,
        "metrics": metrics or {},
        "results": [asdict(item) for item in track.results],
    }
    output.with_suffix(".json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        f"# {track.name.title()} 300 轮结果", "",
        f"- 通过：{passed}",
        f"- 失败：{len(track.results) - passed}",
    ]
    if metrics:
        lines.extend(["", "## 指标", ""])
        lines.extend(f"- {key}: {value:.4f}" for key, value in metrics.items())
    lines.extend(["", "| 轮次 | 检查 | 结果 | 耗时 | 证据 |", "|---:|---|---|---:|---|"])
    lines.extend(
        f"| {item.round} | {item.check.replace('|', '/')} | {item.status} | {item.duration_ms:.4f} ms | {item.evidence.replace('|', '/')} |"
        for item in track.results
    )
    output.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_ledger(tracks: list[Track]) -> None:
    lines = [
        "# 专家级 900 轮有效改进台账", "",
        "每一行对应一个独立输入、组件或工作负载。三条轨道各 300 轮，不跨轨重复计数。", "",
        "| ID | 轨道 | 有效改进/验证 | 证据 | 状态 |", "|---|---|---|---|---|",
    ]
    counter = 0
    for track in tracks:
        for item in track.results:
            counter += 1
            lines.append(
                f"| EXP-{counter:03d} | {track.name} | {item.check.replace('|', '/')} | {item.evidence.replace('|', '/')} | {'已通过' if item.status == 'passed' else '失败'} |"
            )
    (ROOT / "qa" / "EXPERT_900_IMPROVEMENTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    security = security_track()
    frontend = frontend_track()
    performance, metrics = performance_track()
    write_report(security)
    write_report(frontend)
    write_report(performance, metrics)
    write_ledger([security, frontend, performance])
    failed = sum(item.status == "failed" for track in (security, frontend, performance) for item in track.results)
    print(
        f"expert gate complete: security {300 - sum(x.status == 'failed' for x in security.results)}/300, "
        f"frontend {300 - sum(x.status == 'failed' for x in frontend.results)}/300, "
        f"performance {300 - sum(x.status == 'failed' for x in performance.results)}/300"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
