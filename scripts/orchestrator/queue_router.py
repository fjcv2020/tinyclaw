#!/usr/bin/env python3
"""
queue_router.py

Compatibility wrapper for the canonical queue poller.
Use this command when you want explicit router naming.
"""

from poll_queue import main


if __name__ == '__main__':
    raise SystemExit(main())
