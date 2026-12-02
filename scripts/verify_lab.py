#!/usr/bin/env python3
"""Live verify: boot the server on an ephemeral port, check both surfaces.

Checks health, the /api summary, v3 list/get for VMs, v4 list/get for
VMs, and that the two surfaces agree on VM count and UUIDs/extIds.
Exits 0 when every check passes, 1 otherwise.

Usage: python scripts/verify_lab.py [--port 19555]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=19555)
    args = ap.parse_args()
    base = f"http://127.0.0.1:{args.port}"
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "nutanixsim_lab.api:app", "--host", "127.0.0.1", "--port", str(args.port)],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    failures: list[str] = []

    def check(label: str, ok: bool, detail: str = ""):
        print(f"{'PASS' if ok else 'FAIL'}  {label}  {detail}")
        if not ok:
            failures.append(label)

    try:
        # Wait for health (up to ~20s).
        deadline = time.time() + 20
        healthy = False
        # trust_env=False: ignore *_proxy env vars — the target is localhost,
        # and some sandboxes set NO_PROXY entries httpx cannot parse.
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            try:
                r = httpx.get(f"{base}/health", timeout=2, trust_env=False)
                if r.status_code == 200:
                    healthy = True
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.3)
        check("health endpoint", healthy)
        if not healthy:
            out = proc.stdout.read() if proc.stdout else ""
            print(out[-2000:])
            return 1

        with httpx.Client(base_url=base, timeout=10, trust_env=False) as client:
            summary = client.get("/api").json()
            counts = summary["counts"]
            check("summary VM count is 30", counts.get("vms") == 30, str(counts))

            envs = client.get("/api/environments").json()
            env_names = sorted(e["name"] for e in envs["environments"])
            check("environments are default+dev", env_names == ["default", "dev"], str(env_names))
            dev = client.post("/api/nutanix/v3/vms/list", params={"env": "dev"}, json={"kind": "vm", "length": 100}).json()
            check("dev env VM count is 3 (per-request ?env=)", dev["metadata"]["total_matches"] == 3, str(dev["metadata"]))

            v3 = client.post("/api/nutanix/v3/vms/list", json={"kind": "vm", "length": 100}).json()
            v3_uuids = sorted(e["metadata"]["uuid"] for e in v3["entities"])
            check("v3 VM list total_matches", v3["metadata"]["total_matches"] == 30, str(v3["metadata"]))
            check("v3 VM list length", len(v3_uuids) == 30)

            first = v3["entities"][0]
            got = client.get(f"/api/nutanix/v3/vms/{first['metadata']['uuid']}")
            check("v3 VM get", got.status_code == 200 and got.json()["metadata"]["uuid"] == first["metadata"]["uuid"])

            v4 = client.get("/api/vmm/v4.0/ahv/config/vms", params={"$limit": 100}).json()
            v4_ids = sorted(d["extId"] for d in v4["data"])
            check("v4 VM list totalAvailableResults", v4["$metadata"]["totalAvailableResults"] == 30, str(v4["$metadata"]))
            check("cross-API UUIDs identical", v3_uuids == v4_ids)

            got4 = client.get(f"/api/vmm/v4.0/ahv/config/vms/{v4_ids[0]}")
            check("v4 VM get", got4.status_code == 200 and got4.json()["data"]["extId"] == v4_ids[0])

            for label, path in [
                ("v4 clusters", "/api/clustermgmt/v4.0/config/clusters"),
                ("v4 hosts", "/api/clustermgmt/v4.0/config/hosts"),
                ("v4 subnets", "/api/networking/v4.0/config/subnets"),
                ("v4 images", "/api/vmm/v4.0/content/images"),
            ]:
                r = client.get(path)
                check(label, r.status_code == 200 and r.json()["$metadata"]["totalAvailableResults"] > 0)

            for kind in ["hosts", "clusters", "subnets", "images", "volume_groups", "categories"]:
                r = client.post(f"/api/nutanix/v3/{kind}/list", json={"kind": kind, "length": 100})
                check(f"v3 {kind} list", r.status_code == 200 and r.json()["metadata"]["total_matches"] > 0)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    if failures:
        print(f"\n{len(failures)} check(s) failed")
        return 1
    print("\nAll live checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
