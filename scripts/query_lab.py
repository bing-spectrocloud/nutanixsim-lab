#!/usr/bin/env python3
"""Query a lab environment's inventory (offline, straight from the store).

Usage:
    python scripts/query_lab.py                 # table, default environment
    python scripts/query_lab.py --env dev       # the small environment
    python scripts/query_lab.py --json          # machine-readable (v3 entities)

This reads the same Store the API serves — no server needs to be
running. To query a *running* server instead, use its HTTP endpoints
(see README), e.g. `curl http://127.0.0.1:9440/api`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from nutanixsim_lab import config, v3  # noqa: E402
from nutanixsim_lab.store import load_store  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Query a nutanixsim-lab environment.")
    parser.add_argument("--env", default=config.DEFAULT_ENVIRONMENT)
    parser.add_argument("--env-root", default=None)
    parser.add_argument("--json", action="store_true", help="print v3 VM entities as JSON")
    args = parser.parse_args()

    envs = config.discover_environments(args.env_root)
    env = next((e for e in envs if e.name == args.env), None)
    if env is None:
        print(f"unknown environment {args.env!r}; have: {', '.join(e.name for e in envs)}", file=sys.stderr)
        return 2
    store = load_store(env.inventory_path)

    if args.json:
        entities = [v3.entity(store, "vms", vm) for vm in store.all("vms")]
        print(json.dumps({"environment": env.name, "counts": store.counts(), "vms": entities}, indent=2))
        return 0

    print(f"environment: {env.name} — {env.description}")
    print(f"counts: {store.counts()}")
    print()
    print(f"{'VM':<22} {'OS':<22} {'Power':<6} {'CPU':<6} {'RAM':<7} Host")
    for vm in store.all("vms"):
        host = store.get("hosts", vm.get("host_uuid") or "")
        cpu = f"{vm['num_sockets']}x{vm['num_vcpus_per_socket']}"
        print(f"{vm['name']:<22} {vm['guest_os']:<22} {vm['power_state']:<6} {cpu:<6} "
              f"{vm['memory_mib'] // 1024:<4}GB  {host['name'] if host else '-'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
