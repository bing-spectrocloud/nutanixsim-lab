import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient

from nutanixsim_lab.api import create_app
from nutanixsim_lab.store import load_store


@pytest.fixture(scope="session")
def store():
    # The default environment's store, directly.
    from nutanixsim_lab import config

    env = next(e for e in config.discover_environments() if e.name == "default")
    return load_store(env.inventory_path)


@pytest.fixture(scope="session")
def client():
    # Full app: all environments loaded, default active.
    return TestClient(create_app())
