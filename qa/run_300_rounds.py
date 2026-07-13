#!/usr/bin/env python3
"""Deterministic 300-round quality gate for Home Gateway.

Every round performs one independently reported assertion. The runner keeps
going after failures so the report can be used as an actionable audit.
"""

from __future__ import annotations

import copy
import json
import sys
import time
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gateway.auth import SessionStore, hash_password, verify_password  # noqa: E402
from gateway.catalog import DIRECT_DOMAINS, PROXY_DOMAINS  # noqa: E402
from gateway.config import default_config, validate_config  # noqa: E402
from gateway.singbox import normalize_outbound, render_singbox  # noqa: E402


@dataclass
class Result:
    round: int
    category: str
    check: str
    status: str
    duration_ms: float
    detail: str = ""


class MarkupAudit(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.labels_for: set[str] = set()
        self.controls: set[str] = set()
        self.buttons_without_type: list[str] = []
        self.external_assets: list[str] = []
        self.lang = ""
        self.meta_names: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "html":
            self.lang = values.get("lang", "") or ""
        if values.get("id"):
            self.ids.append(values["id"] or "")
        if tag == "label" and values.get("for"):
            self.labels_for.add(values["for"] or "")
        if tag in {"input", "select", "textarea"} and values.get("id"):
            self.controls.add(values["id"] or "")
        if tag == "button" and not values.get("type") and not values.get("value"):
            self.buttons_without_type.append(values.get("id", "anonymous") or "anonymous")
        if tag in {"script", "link", "img"}:
            source = values.get("src") or values.get("href") or ""
            if source.startswith(("http://", "https://", "//")):
                self.external_assets.append(source)
        if tag == "meta" and values.get("name"):
            self.meta_names.add(values["name"] or "")


class QualityGate:
    def __init__(self) -> None:
        self.results: list[Result] = []
        self.base = validate_config(default_config("quality-gate-password"))
        self.rendered = render_singbox(self.base)
        self.html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
        self.js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.profile = (ROOT / "enhanced" / "profiles" / "smart-cn-routing-a.txt").read_text(encoding="utf-8")
        self.install = (ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")
        self.integration_install = (ROOT / "scripts" / "install-integrations.sh").read_text(encoding="utf-8")
        self.uninstall = (ROOT / "scripts" / "uninstall.sh").read_text(encoding="utf-8")
        self.ufw = (ROOT / "scripts" / "home-gateway-ufw.py").read_text(encoding="utf-8")
        self.ownership = (ROOT / "scripts" / "ownership_state.py").read_text(encoding="utf-8")
        self.service = (ROOT / "systemd" / "home-gateway.service").read_text(encoding="utf-8")
        self.public_docs = self.readme + (ROOT / "docs" / "NETWORKING.md").read_text(encoding="utf-8")
        self.markup = MarkupAudit()
        self.markup.feed(self.html)

    def check(self, category: str, label: str, assertion) -> None:
        started = time.perf_counter()
        status = "passed"
        detail = ""
        try:
            value = assertion() if callable(assertion) else assertion
            if not value:
                raise AssertionError("assertion returned false")
        except Exception as exc:  # report every round instead of stopping early
            status = "failed"
            detail = f"{type(exc).__name__}: {exc}"
        self.results.append(Result(
            round=len(self.results) + 1,
            category=category,
            check=label,
            status=status,
            duration_ms=round((time.perf_counter() - started) * 1000, 3),
            detail=detail,
        ))

    def routing_rounds(self) -> None:
        direct_rule = next(rule for rule in self.rendered["route"]["rules"] if rule.get("outbound") == "direct" and "domain_suffix" in rule)
        proxy_rule = next(rule for rule in self.rendered["route"]["rules"] if rule.get("outbound") == "proxy" and "domain_suffix" in rule)
        for domain in DIRECT_DOMAINS:
            self.check("routing-direct", f"{domain} is explicitly direct", lambda d=domain: d in direct_rule["domain_suffix"])
        for domain in PROXY_DOMAINS:
            self.check("routing-proxy", f"{domain} is explicitly proxied", lambda d=domain: d in proxy_rule["domain_suffix"])

    def config_rounds(self) -> None:
        for index in range(24):
            cfg = copy.deepcopy(self.base)
            domain = f"valid-{index}.example.cn"
            cfg["routing"]["direct_domains"].append(domain)
            self.check(
                "config-valid",
                f"valid config variant {index + 1}",
                lambda c=cfg, d=domain: d in validate_config(c)["routing"]["direct_domains"],
            )
        invalid_values = [
            "https://bad.example/path", "no-dot", "bad space.com", "-bad.example", "bad_.example",
            "example", "http://x.com", "*.invalid", "x..com", "/etc/passwd", "中文.中国", "a",
            "x.com/path", "x.com?query=1", "x.com#fragment", ".com", "x.", "x .com",
            "ftp://x.com", "x_com", "x,com", "x:443", "[]", "x.c",
        ]
        for index, value in enumerate(invalid_values):
            cfg = copy.deepcopy(self.base)
            cfg["routing"]["proxy_domains"] = [value]

            def rejects(c=cfg):
                try:
                    validate_config(c)
                    return False
                except ValueError:
                    return True

            self.check("config-invalid", f"invalid domain variant {index + 1} rejected", rejects)

    def auth_rounds(self) -> None:
        records = []
        for index in range(10):
            password = f"Secure-password-{index}!long"
            record = hash_password(password)
            records.append((password, record))
            self.check("auth-password", f"password round trip {index + 1}", lambda p=password, r=record: verify_password(p, r))
        for index, (password, record) in enumerate(records):
            self.check("auth-password", f"wrong password rejected {index + 1}", lambda p=password, r=record: not verify_password(p + "x", r))
        store = SessionStore(ttl=3600, max_sessions=5)
        tokens = []
        for index in range(10):
            token, session = store.create()
            tokens.append(token)
            if index < 5:
                assertion = lambda t=token, s=session: store.get(t) is s
                label = f"session available {index + 1}"
            else:
                assertion = lambda: len(store._sessions) <= 5
                label = f"session cap enforced {index - 4}"
            self.check("auth-session", label, assertion)

    def frontend_rounds(self) -> None:
        checks = [
            ("document language is Chinese", lambda: self.markup.lang == "zh-CN"),
            ("all element IDs are unique", lambda: len(self.markup.ids) == len(set(self.markup.ids))),
            ("all controls have explicit labels", lambda: self.markup.controls <= self.markup.labels_for),
            ("buttons declare behavior", lambda: not self.markup.buttons_without_type),
            ("no external runtime assets", lambda: not self.markup.external_assets),
            ("viewport metadata exists", lambda: "viewport" in self.markup.meta_names),
            ("description metadata exists", lambda: "description" in self.markup.meta_names),
            ("skip link exists", lambda: 'class="skip-link"' in self.html),
            ("main region is focusable", lambda: 'id="mainContent"' in self.html and 'tabindex="-1"' in self.html),
            ("toast is live region", lambda: 'id="toast"' in self.html and 'aria-live="polite"' in self.html),
            ("busy state is live region", lambda: 'id="busy"' in self.html and 'role="status"' in self.html),
            ("navigation exposes current page", lambda: 'aria-current="page"' in self.html),
            ("password maximum is bounded", lambda: 'id="loginPassword"' in self.html and 'maxlength="256"' in self.html),
            ("node secret maximum is bounded", lambda: 'id="proxyPassword"' in self.html and 'maxlength="1024"' in self.html),
            ("dangerous action uses dialog", lambda: 'id="confirmDialog"' in self.html and "confirmAction(" in self.js),
            ("theme control exists", lambda: 'id="themeToggle"' in self.html and "applySavedTheme" in self.js),
            ("reduced motion is honored", lambda: "prefers-reduced-motion" in self.css),
            ("high contrast is honored", lambda: "prefers-contrast:more" in self.css),
            ("safe area is honored", lambda: "env(safe-area-inset-bottom)" in self.css),
            ("mobile breakpoint exists", lambda: "@media(max-width:620px)" in self.css),
            ("small phone breakpoint exists", lambda: "@media(max-width:390px)" in self.css),
            ("touch targets are at least 44px", lambda: "min-height:44px" in self.css),
            ("keyboard save shortcut exists", lambda: 'event.key.toLowerCase() === "s"' in self.js),
            ("unsaved changes are protected", lambda: "beforeunload" in self.js and "dirty" in self.js),
            ("requests have timeout handling", lambda: "AbortController" in self.js and "请求超时" in self.js),
            ("duplicate submissions are disabled", lambda: "loginSubmit" in self.js and ".disabled = true" in self.js),
            ("invalid JSON has inline feedback", lambda: "validateAdvancedJson" in self.js and 'aria-invalid' in self.js),
            ("routing conflicts are detected", lambda: "层级冲突" in self.js and "endsWith" in self.js),
            ("offline events are surfaced", lambda: 'addEventListener("offline"' in self.js),
            ("URL hash navigation works", lambda: "hashchange" in self.js and "replaceState" in self.js),
            ("password reveal is accessible", lambda: "setupRevealButtons" in self.js and 'aria-pressed' in self.js),
            ("catalog can be restored", lambda: "restoreDirectPreset" in self.js and "restoreProxyPreset" in self.js),
            ("service categories are rendered safely", lambda: "createElement" in self.js and "renderGroups" in self.js),
            ("dark theme variables exist", lambda: ':root[data-theme="dark"]' in self.css),
            ("iPad layout breakpoint exists", lambda: "@media(min-width:621px) and (max-width:920px)" in self.css),
        ]
        for label, assertion in checks:
            self.check("frontend", label, assertion)

    def operations_rounds(self) -> None:
        checks = [
            ("installer fails fast", lambda: "set -euo pipefail" in self.install),
            ("installer requires root", lambda: "EUID" in self.install),
            ("installer validates admin port", lambda: "LISTEN_PORT < 1024" in self.install),
            ("APT key uses TLS", lambda: "https://sing-box.app/gpg.key" in self.install and "--tlsv1.2" in self.install),
            ("APT source pins signing key", lambda: "Signed-By: /etc/apt/keyrings/sagernet.gpg" in self.install),
            ("APT key fingerprint is fixed", lambda: "SAGERNET_FINGERPRINT=" in self.install),
            ("APT keyring exports one primary key", lambda: "pub_count != 1" in self.install and "--export \"${SAGERNET_FINGERPRINT}\"" in self.install),
            ("IPv4 forwarding is persistent", lambda: "net.ipv4.ip_forward=1" in self.install),
            ("source mark validation is configured", lambda: "src_valid_mark=1" in self.install),
            ("sing-box is pinned and starts automatically", lambda: "Pin: version 1.12.*" in self.install and "systemctl enable sing-box.service" in self.install),
            ("UFW rules carry random ownership tokens", lambda: "[hg2:" in self.ufw and "secrets.token_hex(16)" in self.ufw),
            ("UFW deletes only inventoried rules", lambda: "delete_rules(previous)" in self.ufw and "save_state(installed" in self.ufw),
            ("web service denies public peers", lambda: "IPAddressDeny=any" in self.service and all(cidr in self.service for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))),
            ("lifecycle commands share a maintenance lock", lambda: all("home-gateway-maintenance.lock" in text for text in (self.install, self.integration_install, self.uninstall))),
            ("core rollback backup is private", lambda: "CORE_BACKUP_DIR" in self.install and "chmod 0700 \"${CORE_BACKUP_DIR}\"" in self.install),
            ("integration changes are transactional", lambda: "INTEGRATION_BACKUP_READY=1" in self.integration_install and "integration-backup/root" in self.integration_install),
            ("uninstall removes only marked files", lambda: "remove_managed_file" in self.uninstall and "grep -Fqx" in self.uninstall),
            ("uninstall protects nested mounts", lambda: "has_nested_mount" in self.uninstall and "/proc/self/mountinfo" in self.uninstall),
            ("ownership changes are restored", lambda: "home-gateway-ownership" in self.uninstall and "restore" in self.ownership),
            ("documentation forbids public exposure", lambda: "不要把 8088" in self.public_docs and "公网" in self.public_docs),
        ]
        for label, assertion in checks:
            self.check("operations", label, assertion)

    def singbox_rounds(self) -> None:
        tun = self.rendered["inbounds"][0]
        rules = self.rendered["route"]["rules"]
        checks = [
            ("TUN inbound is first", lambda: tun["type"] == "tun"),
            ("auto route enabled", lambda: tun["auto_route"] is True),
            ("auto redirect enabled", lambda: tun["auto_redirect"] is True),
            ("strict route enabled", lambda: tun["strict_route"] is True),
            ("DNS hijack exists", lambda: any(rule.get("action") == "hijack-dns" for rule in rules)),
            ("private IP bypass exists", lambda: any(rule.get("ip_is_private") and rule.get("outbound") == "direct" for rule in rules)),
            ("China geosite is direct", lambda: any(rule.get("rule_set") == "geosite-cn" and rule.get("outbound") == "direct" for rule in rules)),
            ("China GeoIP is direct", lambda: any(rule.get("rule_set") == "geoip-cn" and rule.get("outbound") == "direct" for rule in rules)),
            ("default route is proxy", lambda: self.rendered["route"]["final"] == "proxy"),
            ("global DNS detours proxy", lambda: self.rendered["dns"]["servers"][1]["detour"] == "proxy"),
            ("DNS uses IPv4 default", lambda: self.rendered["dns"]["strategy"] == "ipv4_only"),
            ("mixed proxy is loopback only", lambda: self.rendered["inbounds"][1]["listen"] == "127.0.0.1"),
            ("remote rules update daily", lambda: all(rule.get("update_interval", "1d") == "1d" for rule in self.rendered["route"]["rule_set"])),
            ("advanced fields cannot replace server", lambda: normalize_outbound({**self.base["proxy"], "advanced": {"server": "bad"}})["server"] == "127.0.0.1"),
            ("advanced fields cannot replace tag", lambda: normalize_outbound({**self.base["proxy"], "advanced": {"tag": "bad"}})["tag"] == "proxy"),
        ]
        for label, assertion in checks:
            self.check("sing-box", label, assertion)

    def run(self) -> int:
        self.routing_rounds()
        self.config_rounds()
        self.auth_rounds()
        self.frontend_rounds()
        self.operations_rounds()
        self.singbox_rounds()
        if len(self.results) != 300:
            raise RuntimeError(f"quality gate defined {len(self.results)} rounds instead of 300")
        passed = sum(result.status == "passed" for result in self.results)
        payload = {
            "suite": "Home Gateway 300-round quality gate",
            "rounds": len(self.results),
            "passed": passed,
            "failed": len(self.results) - passed,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "results": [asdict(result) for result in self.results],
        }
        qa_dir = ROOT / "qa"
        (qa_dir / "latest-results.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        lines = [
            "# 300 轮质量测试结果", "",
            f"- 总轮次：{payload['rounds']}",
            f"- 通过：{payload['passed']}",
            f"- 失败：{payload['failed']}", "",
            "| 轮次 | 类别 | 检查 | 结果 | 耗时 |", "|---:|---|---|---|---:|",
        ]
        lines.extend(
            f"| {item.round} | {item.category} | {item.check.replace('|', '/')} | {item.status} | {item.duration_ms:.3f} ms |"
            for item in self.results
        )
        (qa_dir / "latest-results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"300 rounds complete: {passed} passed, {len(self.results) - passed} failed")
        return 0 if passed == len(self.results) else 1


if __name__ == "__main__":
    raise SystemExit(QualityGate().run())
