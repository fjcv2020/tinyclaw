#!/usr/bin/env python3
from __future__ import annotations

import argparse

from metaos_orchestrator.control import (
    control_start,
    control_status,
    control_stop,
    control_sweep,
    pilot_run,
    print_json,
)


def main() -> int:
    parser = argparse.ArgumentParser(prog="metaclaw", description="MetaClawOS control CLI")
    sub = parser.add_subparsers(dest="entity", required=True)

    control = sub.add_parser("control")
    control_sub = control.add_subparsers(dest="action", required=True)

    start = control_sub.add_parser("start")
    start.add_argument("--repo", default="")
    start.add_argument("--interval-sec", type=int, default=1800)
    start.add_argument("--fail-fast-after", type=int, default=5)

    stop = control_sub.add_parser("stop")
    stop.add_argument("--timeout-sec", type=int, default=15)

    status = control_sub.add_parser("status")
    status.add_argument("--verbose", action="store_true")

    sweep = control_sub.add_parser("sweep")
    sweep.add_argument("--repo", default="")

    pilot = sub.add_parser("pilot")
    pilot_sub = pilot.add_subparsers(dest="pilot_action", required=True)
    run = pilot_sub.add_parser("run")
    run.add_argument("--hours", type=int, default=72)
    run.add_argument("--repo", default="")

    args = parser.parse_args()

    if args.entity == "control":
        if args.action == "start":
            print_json(control_start(repo=args.repo, interval_sec=args.interval_sec, fail_fast_after=args.fail_fast_after))
            return 0
        if args.action == "stop":
            print_json(control_stop(timeout_sec=args.timeout_sec))
            return 0
        if args.action == "status":
            print_json(control_status(verbose=args.verbose))
            return 0
        if args.action == "sweep":
            print_json(control_sweep(repo=args.repo))
            return 0

    if args.entity == "pilot" and args.pilot_action == "run":
        print_json(pilot_run(hours=max(1, args.hours), repo=args.repo))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
