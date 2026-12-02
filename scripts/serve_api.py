#!/usr/bin/env python3
"""Serve the nutanixsim-lab Prism API.

Usage (from the project root):
    python scripts/serve_api.py                    # http://127.0.0.1:9440, env: default
    python scripts/serve_api.py --host 0.0.0.0 --port 9000 --active-env dev
    API_PORT=8080 python scripts/serve_api.py

The API serves every environment in environments/ (see README
"Multiple environments"): the Prism endpoints serve the active
environment by default (--active-env, default ``default``),
POST /api/environment switches it, and ?env=<name> selects one
environment for a single request.

The listen address comes from API_HOST/API_PORT (API_PORT falls back
to $PORT, which Render injects, then 9440). The documented lab login
comes from NUTANIXSIM_USERNAME / NUTANIXSIM_PASSWORD (accepted
loosely — no auth is enforced).
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from nutanixsim_lab import config  # noqa: E402
from nutanixsim_lab.api import create_app  # noqa: E402


def _default_port() -> int:
    for var in ("API_PORT", "PORT"):
        value = os.environ.get(var)
        if value:
            return int(value)
    return 9440


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve the nutanixsim-lab Prism API.")
    parser.add_argument("--host", default=os.environ.get("API_HOST", "127.0.0.1"),
                        help="listen address (default: $API_HOST or 127.0.0.1; use 0.0.0.0 in a container)")
    parser.add_argument("--port", type=int, default=_default_port(),
                        help="listen port (default: $API_PORT, $PORT, or 9440)")
    parser.add_argument("--env-root", default=None,
                        help="environments directory (default: environments/)")
    parser.add_argument("--active-env", default=config.DEFAULT_ENVIRONMENT,
                        help="environment served by default (default: default)")
    parser.add_argument("--log-level", default="info")
    args = parser.parse_args()

    try:
        import uvicorn
    except ImportError:
        print("uvicorn is not installed; run: pip install -r requirements.txt", file=sys.stderr)
        return 1
    try:
        app = create_app(env_root=args.env_root, active_env=args.active_env)
    except (ValueError, config.ConfigError) as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    registry = app.state.registry
    print(
        f"Prism API on http://{args.host}:{args.port}  (/, /health, /api, /docs)\n"
        f"environments: {', '.join(registry.names())} (active: {registry.active})"
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level=args.log_level)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
