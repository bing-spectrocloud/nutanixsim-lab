"""Config + environments: discovery, validation, switching, env vars."""

import pytest

from nutanixsim_lab import config
from nutanixsim_lab.store import load_store


def test_discover_environments():
    envs = config.discover_environments()
    assert [e.name for e in envs] == ["default", "dev"]  # default first
    by_name = {e.name: e for e in envs}
    assert by_name["default"].port == 9440
    assert by_name["dev"].port == 9441
    assert by_name["default"].inventory_path.exists()


def test_discover_only_and_missing():
    envs = config.discover_environments(only=["dev"])
    assert [e.name for e in envs] == ["dev"]
    with pytest.raises(config.ConfigError):
        config.discover_environments(only=["nope"])


def test_dev_environment_counts():
    env = next(e for e in config.discover_environments() if e.name == "dev")
    store = load_store(env.inventory_path)
    c = store.counts()
    assert c["vms"] == 3
    assert c["clusters"] == 1
    assert c["hosts"] == 1
    assert c["subnets"] == 1


def test_api_config_defaults(monkeypatch):
    for var in ("API_PORT", "PORT", "API_HOST", "NUTANIXSIM_USERNAME", "NUTANIXSIM_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    cfg = config.ApiConfig.from_env()
    assert (cfg.host, cfg.port, cfg.username) == ("127.0.0.1", 9440, "admin")


def test_api_config_port_fallback(monkeypatch):
    monkeypatch.delenv("API_PORT", raising=False)
    monkeypatch.setenv("PORT", "12345")  # Render injects $PORT
    assert config.ApiConfig.from_env().port == 12345
    monkeypatch.setenv("API_PORT", "9999")  # API_PORT wins over $PORT
    assert config.ApiConfig.from_env().port == 9999


def test_environments_endpoint(client):
    body = client.get("/api/environments").json()
    assert body["active"] == "default"
    names = {e["name"]: e for e in body["environments"]}
    assert names["default"]["counts"]["vms"] == 30
    assert names["dev"]["counts"]["vms"] == 3


def test_per_request_env_selection(client):
    r = client.post("/api/nutanix/v3/vms/list", params={"env": "dev"}, json={"length": 100})
    assert r.json()["metadata"]["total_matches"] == 3
    r = client.get("/api/vmm/v4.0/ahv/config/vms", params={"env": "dev", "$limit": 100})
    assert r.json()["$metadata"]["totalAvailableResults"] == 3
    # Header selection works too, and the default env is untouched.
    r = client.post(
        "/api/nutanix/v3/vms/list",
        headers={"X-Environment": "dev"},
        json={"length": 100},
    )
    assert r.json()["metadata"]["total_matches"] == 3
    r = client.post("/api/nutanix/v3/vms/list", json={"length": 100})
    assert r.json()["metadata"]["total_matches"] == 30


def test_unknown_env_404(client):
    r = client.post("/api/nutanix/v3/vms/list", params={"env": "nope"}, json={})
    assert r.status_code == 404


def test_switch_active_environment(client):
    try:
        r = client.post("/api/environment", json={"name": "dev"})
        assert r.status_code == 200 and r.json()["name"] == "dev"
        r = client.post("/api/nutanix/v3/vms/list", json={"length": 100})
        assert r.json()["metadata"]["total_matches"] == 3
        assert client.post("/api/environment", json={"name": "nope"}).status_code == 404
    finally:
        client.post("/api/environment", json={"name": "default"})
    r = client.post("/api/nutanix/v3/vms/list", json={"length": 100})
    assert r.json()["metadata"]["total_matches"] == 30
