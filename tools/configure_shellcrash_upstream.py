#!/usr/bin/env python3
"""Configure Home Gateway to use a local ShellCrash mixed port as upstream."""

from __future__ import annotations

import argparse
import getpass
import http.cookiejar
import json
import urllib.error
import urllib.request


def open_json(opener, request):
    try:
        with opener.open(request, timeout=75) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"ok": False, "message": raw[:500]}


def post(opener, url, payload, headers):
    return open_json(
        opener,
        urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url")
    parser.add_argument("--upstream-port", type=int, default=7890)
    parser.add_argument("--mixed-port", type=int, default=7891)
    parser.add_argument("--upstream-uid", type=int, required=True)
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    password = getpass.getpass("管理密码：")
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    common = {"Content-Type": "application/json", "Origin": base}

    status, login = post(opener, base + "/api/login", {"password": password}, common)
    password = ""
    if status != 200 or not login.get("csrf"):
        print(json.dumps({"ok": False, "stage": "login", "status": status, "message": login.get("message", "")}, ensure_ascii=False))
        return 1

    status, payload = open_json(opener, urllib.request.Request(base + "/api/config"))
    if status != 200 or not isinstance(payload.get("config"), dict):
        print(json.dumps({"ok": False, "stage": "read", "status": status}, ensure_ascii=False))
        return 1

    config = payload["config"]
    config["gateway"]["mixed_port"] = args.mixed_port
    config["gateway"]["exclude_uid"] = [args.upstream_uid]
    config["proxy"] = {
        "type": "socks",
        "tag": "proxy",
        "name": "ShellCrash 本机上游",
        "server": "127.0.0.1",
        "server_port": args.upstream_port,
        "version": "5",
        "advanced": {},
    }
    headers = dict(common)
    headers["X-CSRF-Token"] = login["csrf"]
    status, applied = post(opener, base + "/api/apply", {"config": config}, headers)
    report = {
        "ok": status == 200 and bool(applied.get("ok")),
        "stage": "apply",
        "status": status,
        "message": applied.get("message", ""),
        "mixed_port": args.mixed_port,
        "upstream_port": args.upstream_port,
        "excluded_uid": args.upstream_uid,
    }
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
