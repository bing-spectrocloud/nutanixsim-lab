"""Configuration: environments on disk + settings from the environment.

An *environment* is one Prism simulation: a directory under
``environments/`` holding

* ``env.yaml`` — name, description, port, and
* ``inventory.yaml`` — the declarative object inventory for that lab.

This mirrors vcsim-lab's ``environments/`` layout. Settings that are
not per-environment (listen address, lab credentials) come from
environment variables — see ``.env.example``:

* ``API_HOST`` / ``API_PORT`` — API listen address (``API_PORT`` falls
  back to ``$PORT``, which Render injects, then 9440).
* ``NUTANIXSIM_USERNAME`` / ``NUTANIXSIM_PASSWORD`` — the documented
  lab login (default admin / NutanixLab123). Accepted loosely: the API
  enforces no auth, these only document what a client may send.
* ``NUTANIXSIM_ENVS`` — comma-separated environment names to load at
  startup (default: all directories under ``environments/``). This is
  how a small Render instance can run only ``default``.
* ``NUTANIXSIM_INVENTORY`` — path to a single inventory.yaml; when set
  it overrides the environments tree with one anonymous ``default``
  environment (the v0 layout, kept for simple local runs).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENVIRONMENTS_DIR = PROJECT_ROOT / "environments"
DEFAULT_ENVIRONMENT = "default"


class ConfigError(ValueError):
    """Raised when an env.yaml / environments tree is malformed."""


@dataclass(frozen=True)
class Environment:
    name: str
    description: str
    port: int
    root: Path  # the environment's directory

    @property
    def inventory_path(self) -> Path:
        return self.root / "inventory.yaml"


def _load_env_yaml(root: Path) -> Environment:
    path = root / "env.yaml"
    if not path.exists():
        raise ConfigError(f"{root}: missing env.yaml")
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    name = data.get("name") or root.name
    if name != root.name:
        raise ConfigError(f"{path}: name {name!r} does not match directory {root.name!r}")
    return Environment(
        name=name,
        description=data.get("description", ""),
        port=int(data.get("port", 9440)),
        root=root,
    )


def discover_environments(
    env_root: Path | str | None = None, only: list[str] | None = None
) -> list[Environment]:
    """All environments under ``env_root`` (default: the project's
    ``environments/``), sorted with ``default`` first, then by name."""
    root = Path(env_root) if env_root else ENVIRONMENTS_DIR
    if not root.exists():
        raise ConfigError(f"environments directory not found: {root}")
    envs = []
    for child in sorted(root.iterdir()):
        if child.is_dir() and (child / "env.yaml").exists():
            if only and child.name not in only:
                continue
            envs.append(_load_env_yaml(child))
    if only:
        missing = set(only) - {e.name for e in envs}
        if missing:
            raise ConfigError(f"unknown environment(s): {', '.join(sorted(missing))}")
    if not envs:
        raise ConfigError(f"no environments found under {root}")
    envs.sort(key=lambda e: (e.name != DEFAULT_ENVIRONMENT, e.name))
    return envs


def envs_from_env_var() -> list[str] | None:
    raw = os.environ.get("NUTANIXSIM_ENVS")
    if not raw:
        return None
    return [part.strip() for part in raw.split(",") if part.strip()] or None


@dataclass(frozen=True)
class ApiConfig:
    host: str = "127.0.0.1"
    port: int = 9440
    username: str = "admin"
    password: str = "NutanixLab123"

    @classmethod
    def from_env(cls) -> "ApiConfig":
        port = os.environ.get("API_PORT") or os.environ.get("PORT") or "9440"
        return cls(
            host=os.environ.get("API_HOST", "127.0.0.1"),
            port=int(port),
            username=os.environ.get("NUTANIXSIM_USERNAME", "admin"),
            password=os.environ.get("NUTANIXSIM_PASSWORD", "NutanixLab123"),
        )

    def credentials(self) -> dict:
        return {
            "username": self.username,
            "password": self.password,
            "note": "lab only, accepted loosely — no auth is enforced",
        }
