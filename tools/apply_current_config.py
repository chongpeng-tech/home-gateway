#!/usr/bin/env python3
import argparse
import sys

from gateway.config import ConfigStore, validate_config
from gateway.singbox import SystemController


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate and re-apply the currently saved gateway configuration.")
    parser.add_argument("--state", default="/var/lib/home-gateway/config.json")
    parser.add_argument("--sing-box", default="/etc/sing-box/config.json")
    args = parser.parse_args()
    store = ConfigStore(args.state, "", create=False)
    ok, message = SystemController(args.sing_box, execute=True).apply(validate_config(store.load()))
    print(message)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
