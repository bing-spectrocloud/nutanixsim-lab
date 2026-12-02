"""Prism v3 surface: list envelope, pagination, filter, get, 404."""


def v3_list(client, kind, **body):
    body.setdefault("kind", kind.rstrip("s") if kind != "categories" else "category")
    r = client.post(f"/api/nutanix/v3/{kind}/list", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_health_and_summary(client):
    assert client.get("/health").json()["status"] == "ok"
    summary = client.get("/api").json()
    assert summary["counts"]["vms"] == 30
    assert summary["total"] > 30


def test_v3_vm_list_envelope(client):
    data = v3_list(client, "vms", length=100)
    assert data["metadata"]["total_matches"] == 30
    assert data["metadata"]["kind"] == "vm"
    assert len(data["entities"]) == 30


def test_v3_list_all_kinds(client):
    expected = {
        "hosts": 4,
        "clusters": 2,
        "subnets": 4,
        "images": 4,
        "volume_groups": 2,
        "categories": 6,
        "storage_containers": 3,
        "protection_domains": 1,
    }
    for kind, count in expected.items():
        data = v3_list(client, kind, length=100)
        assert data["metadata"]["total_matches"] == count, kind


def test_v3_pagination(client):
    page1 = v3_list(client, "vms", length=5, offset=0)
    page2 = v3_list(client, "vms", length=5, offset=5)
    assert len(page1["entities"]) == 5 and len(page2["entities"]) == 5
    uuids1 = {e["metadata"]["uuid"] for e in page1["entities"]}
    uuids2 = {e["metadata"]["uuid"] for e in page2["entities"]}
    assert not uuids1 & uuids2
    assert page1["metadata"]["total_matches"] == 30


def test_v3_filter_by_name(client, store):
    name = store.all("vms")[0]["name"]
    data = v3_list(client, "vms", length=100, filter=f"name=={name}")
    assert data["metadata"]["total_matches"] == 1
    assert data["entities"][0]["spec"]["name"] == name


def test_v3_vm_entity_shape(client, store):
    vm = store.all("vms")[0]
    r = client.get(f"/api/nutanix/v3/vms/{vm['uuid']}")
    assert r.status_code == 200
    e = r.json()
    assert e["metadata"]["uuid"] == vm["uuid"]
    assert e["metadata"]["kind"] == "vm"
    assert e["spec"]["name"] == vm["name"]
    res = e["spec"]["resources"]
    assert res["num_sockets"] == vm["num_sockets"]
    assert res["num_vcpus_per_socket"] == vm["num_vcpus_per_socket"]
    assert res["memory_size_mib"] == vm["memory_mib"]
    assert res["disk_list"] and res["nic_list"]
    assert "boot_config" in res
    assert e["status"]["power_state"] == vm["power_state"]
    assert e["status"]["cluster_reference"]["uuid"] == vm["cluster_uuid"]
    if vm.get("host_uuid"):
        assert e["status"]["host_reference"]["uuid"] == vm["host_uuid"]


def test_v3_get_each_kind(client, store):
    for plural in ("hosts", "clusters", "subnets", "images", "volume_groups", "categories"):
        obj = store.all(plural)[0]
        r = client.get(f"/api/nutanix/v3/{plural}/{obj['uuid']}")
        assert r.status_code == 200, plural
        assert r.json()["metadata"]["uuid"] == obj["uuid"]


def test_v3_get_404(client):
    r = client.get("/api/nutanix/v3/vms/00000000-0000-4000-8000-999999999999")
    assert r.status_code == 404


def test_v3_unknown_kind_404(client):
    assert client.post("/api/nutanix/v3/nope/list", json={}).status_code == 404
    assert client.get("/api/nutanix/v3/nope/abc").status_code == 404


def test_v3_list_empty_body(client):
    r = client.post("/api/nutanix/v3/vms/list", json={})
    assert r.status_code == 200
    assert r.json()["metadata"]["total_matches"] == 30
