#!/usr/bin/env python3
"""Compatibility entry point used by the production systemd unit."""

from gateway.settings import main


if __name__ == "__main__":
    main()
