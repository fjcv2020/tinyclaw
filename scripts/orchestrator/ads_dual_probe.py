#!/usr/bin/env python3
"""
ads_dual_probe.py

Run live, read-only benchmark queries for:
- Google Ads API
- Meta Ads (Graph API)

Outputs standardized demo payload to:
benchmarks/ads_dual/output/<engine>/demo.json
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


REQUIRED_DEMO_KEYS = {
    "engine",
    "timestamp_utc",
    "google_ads_ok",
    "meta_ads_ok",
    "queries",
    "latency_ms",
}


def iso_utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate_demo_payload(payload: dict) -> bool:
    if not REQUIRED_DEMO_KEYS.issubset(payload.keys()):
        return False
    if not isinstance(payload.get("queries"), dict):
        return False
    if not isinstance(payload.get("latency_ms"), dict):
        return False
    return True


def _read_json_response(req: urllib.request.Request, timeout_seconds: int) -> tuple[int, dict | list]:
    with urllib.request.urlopen(req, timeout=timeout_seconds) as response:
        status = response.getcode()
        raw = response.read().decode("utf-8")
        parsed = json.loads(raw) if raw else {}
        return status, parsed


def _count_google_rows(payload: dict | list) -> int:
    if isinstance(payload, list):
        return sum(_count_google_rows(item) for item in payload)
    if isinstance(payload, dict):
        results = payload.get("results")
        if isinstance(results, list):
            return len(results)
    return 0


def query_google_ads(args: argparse.Namespace) -> dict:
    required = [args.google_customer_id, args.google_developer_token, args.google_access_token]
    if not all(required):
        return {
            "ok": False,
            "error": "Missing Google Ads credentials. Expected customer_id, developer_token, access_token.",
            "rows": 0,
            "latency_ms": 0,
            "query": args.google_query,
        }

    endpoint = (
        f"https://googleads.googleapis.com/{args.google_api_version}/customers/"
        f"{args.google_customer_id}/googleAds:searchStream"
    )
    headers = {
        "Authorization": f"Bearer {args.google_access_token}",
        "developer-token": args.google_developer_token,
        "Content-Type": "application/json",
    }
    if args.google_login_customer_id:
        headers["login-customer-id"] = args.google_login_customer_id

    request_payload = {"query": args.google_query}
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(request_payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    started = time.perf_counter()
    try:
        status, response_json = _read_json_response(req, args.timeout_seconds)
        latency_ms = int((time.perf_counter() - started) * 1000)
        rows = _count_google_rows(response_json)
        return {
            "ok": 200 <= status < 300,
            "status": status,
            "rows": rows,
            "latency_ms": latency_ms,
            "query": args.google_query,
        }
    except urllib.error.HTTPError as error:
        latency_ms = int((time.perf_counter() - started) * 1000)
        body = error.read().decode("utf-8", errors="ignore")
        return {
            "ok": False,
            "status": error.code,
            "rows": 0,
            "latency_ms": latency_ms,
            "query": args.google_query,
            "error": body or str(error),
        }
    except Exception as error:  # noqa: BLE001
        latency_ms = int((time.perf_counter() - started) * 1000)
        return {
            "ok": False,
            "rows": 0,
            "latency_ms": latency_ms,
            "query": args.google_query,
            "error": str(error),
        }


def query_meta_ads(args: argparse.Namespace) -> dict:
    required = [args.meta_ad_account_id, args.meta_access_token]
    if not all(required):
        return {
            "ok": False,
            "error": "Missing Meta Ads credentials. Expected ad_account_id and access_token.",
            "rows": 0,
            "latency_ms": 0,
            "query": f"fields={args.meta_fields}&date_preset={args.meta_date_preset}",
        }

    params = {
        "fields": args.meta_fields,
        "date_preset": args.meta_date_preset,
        "access_token": args.meta_access_token,
        "limit": str(args.meta_limit),
    }
    query = urllib.parse.urlencode(params)
    endpoint = (
        f"https://graph.facebook.com/{args.meta_api_version}/act_{args.meta_ad_account_id}/insights?{query}"
    )
    req = urllib.request.Request(endpoint, method="GET")

    started = time.perf_counter()
    try:
        status, response_json = _read_json_response(req, args.timeout_seconds)
        latency_ms = int((time.perf_counter() - started) * 1000)
        data = response_json.get("data", []) if isinstance(response_json, dict) else []
        rows = len(data) if isinstance(data, list) else 0
        return {
            "ok": 200 <= status < 300,
            "status": status,
            "rows": rows,
            "latency_ms": latency_ms,
            "query": f"fields={args.meta_fields}&date_preset={args.meta_date_preset}",
        }
    except urllib.error.HTTPError as error:
        latency_ms = int((time.perf_counter() - started) * 1000)
        body = error.read().decode("utf-8", errors="ignore")
        return {
            "ok": False,
            "status": error.code,
            "rows": 0,
            "latency_ms": latency_ms,
            "query": f"fields={args.meta_fields}&date_preset={args.meta_date_preset}",
            "error": body or str(error),
        }
    except Exception as error:  # noqa: BLE001
        latency_ms = int((time.perf_counter() - started) * 1000)
        return {
            "ok": False,
            "rows": 0,
            "latency_ms": latency_ms,
            "query": f"fields={args.meta_fields}&date_preset={args.meta_date_preset}",
            "error": str(error),
        }


def write_output(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run dual live probes for Google Ads and Meta Ads.")
    parser.add_argument("--engine", required=True, choices=["metaos", "composio"])
    parser.add_argument(
        "--output",
        default="",
        help="Output demo JSON path. Defaults to benchmarks/ads_dual/output/<engine>/demo.json",
    )
    parser.add_argument("--timeout-seconds", type=int, default=30)
    parser.add_argument("--allow-partial-success", action="store_true")

    parser.add_argument("--google-api-version", default="v21")
    parser.add_argument("--google-customer-id", default="")
    parser.add_argument("--google-developer-token", default="")
    parser.add_argument("--google-access-token", default="")
    parser.add_argument("--google-login-customer-id", default="")
    parser.add_argument(
        "--google-query",
        default=(
            "SELECT campaign.id, campaign.name, metrics.impressions, metrics.clicks, metrics.cost_micros "
            "FROM campaign WHERE segments.date DURING LAST_7_DAYS LIMIT 10"
        ),
    )

    parser.add_argument("--meta-api-version", default="v22.0")
    parser.add_argument("--meta-ad-account-id", default="")
    parser.add_argument("--meta-access-token", default="")
    parser.add_argument("--meta-fields", default="campaign_name,impressions,clicks,spend")
    parser.add_argument("--meta-date-preset", default="last_7d")
    parser.add_argument("--meta-limit", type=int, default=10)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    output_path = (
        Path(args.output)
        if args.output
        else Path(f"benchmarks/ads_dual/output/{args.engine}/demo.json")
    )

    google = query_google_ads(args)
    meta = query_meta_ads(args)
    total_latency = int(google.get("latency_ms", 0)) + int(meta.get("latency_ms", 0))

    payload = {
        "engine": args.engine,
        "timestamp_utc": iso_utc_now(),
        "google_ads_ok": bool(google.get("ok")),
        "meta_ads_ok": bool(meta.get("ok")),
        "queries": {
            "google_ads": google.get("query"),
            "meta_ads": meta.get("query"),
        },
        "latency_ms": {
            "google_ads": int(google.get("latency_ms", 0)),
            "meta_ads": int(meta.get("latency_ms", 0)),
            "total": total_latency,
        },
        "details": {
            "google_ads": google,
            "meta_ads": meta,
        },
    }
    if not validate_demo_payload(payload):
        print("[ads-dual-probe] invalid demo payload shape")
        return 2

    write_output(output_path, payload)
    print(f"[ads-dual-probe] wrote {output_path}")
    print(
        f"[ads-dual-probe] google_ok={payload['google_ads_ok']} meta_ok={payload['meta_ads_ok']} "
        f"total_latency_ms={total_latency}"
    )

    if args.allow_partial_success:
        return 0 if (payload["google_ads_ok"] or payload["meta_ads_ok"]) else 1
    return 0 if (payload["google_ads_ok"] and payload["meta_ads_ok"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
