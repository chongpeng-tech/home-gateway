#!/usr/bin/env python3
"""Verify a deployed Home Gateway without storing or printing its password."""

from __future__ import annotations

import argparse
import getpass
import http.cookiejar
import json
import urllib.error
import urllib.request


def request(opener, url: str, *, data=None, headers=None):
    body = None if data is None else json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers or {})
    try:
        with opener.open(req, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"message": raw[:500]}
        return exc.code, payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url", help="例如 http://192.168.1.5:8088")
    parser.add_argument("--check-service-stop", action="store_true")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    password = getpass.getpass("管理密码：")
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    common = {"Content-Type": "application/json", "Origin": base}

    status, login = request(opener, base + "/api/login", data={"password": password}, headers=common)
    password = ""
    if status != 200 or not login.get("ok") or not login.get("csrf"):
        print(json.dumps({"login": status, "ok": False, "message": login.get("message", "登录失败")}, ensure_ascii=False))
        return 1

    report = {"login": status, "session": None, "service_stop": None, "ok": True}
    session_status, session = request(opener, base + "/api/session")
    report["session"] = session_status
    report["ok"] = report["ok"] and session_status == 200 and bool(session.get("ok"))

    if args.check_service_stop:
        service_headers = dict(common)
        service_headers["X-CSRF-Token"] = login["csrf"]
        service_status, service = request(
            opener, base + "/api/service", data={"action": "stop"}, headers=service_headers
        )
        report["service_stop"] = service_status
        report["service_message"] = service.get("message", "")[:300]
        report["ok"] = report["ok"] and service_status == 200 and bool(service.get("ok"))

    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
