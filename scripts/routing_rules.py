#!/usr/bin/env python3
# Managed by Home Gateway
"""Validate ownership markers before the routing helper mutates iptables."""

from __future__ import annotations

import shlex
import sys


MANAGED_CHAINS = {"HG-SINGBOX-IN", "HG-SINGBOX-FWD"}
RULE_MARKER = "home-gateway-routing-v1"
MAX_SAVE_BYTES = 1024 * 1024


def validate_iptables_save(text: str) -> None:
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(":") or not line.startswith("-A "):
            continue
        try:
            tokens = shlex.split(line)
        except ValueError as exc:
            raise ValueError(f"cannot parse iptables-save output: {exc}") from exc
        chain = tokens[1] if len(tokens) > 1 else ""
        target = tokens[tokens.index("-j") + 1] \
            if "-j" in tokens and tokens.index("-j") + 1 < len(tokens) else ""
        if chain not in MANAGED_CHAINS and target not in MANAGED_CHAINS:
            continue
        comment = tokens[tokens.index("--comment") + 1] \
            if "--comment" in tokens and tokens.index("--comment") + 1 < len(tokens) else ""
        if comment != RULE_MARKER:
            raise ValueError("managed iptables chain or jump has no Home Gateway ownership marker")


def main() -> int:
    payload = sys.stdin.buffer.read(MAX_SAVE_BYTES + 1)
    if len(payload) > MAX_SAVE_BYTES:
        raise SystemExit("iptables-save output is unexpectedly large")
    try:
        text = payload.decode("utf-8", errors="strict")
        validate_iptables_save(text)
    except (UnicodeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
