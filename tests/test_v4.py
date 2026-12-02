"""Prism v4 surface: envelope, $limit/$page, get by extId, 404."""

COLLECTIONS = {
    "vms": ("/api/vmm/v4.0/ahv/config/vms", 30),
    "clusters": ("/api/clustermgmt/v4.0/config/clusters", 2),
    "hosts": ("/api/clustermgmt/v4.0/config/hosts", 4),
    "subnets": ("/api/networking/v4.0/config/subnets", 4),
    "images": ("/api/vmm/v4.0/content/images", 4),
}


def test_v4_list_envelopes(client):
    for plural, (path, count) in COLLECTIONS.items():
        r = client.get(path, params={"$limit": 100})
        assert r.status_code == 200, path
        body = r.json()
        assert body["$metadata"]["totalAvailableResults"] == count, path
        assert len(body["data"]) == count, path
        assert all("extId" in d for d in body["data"])


def test_v4_pagination(client):
    path = COLLECTIONS["vms"][0]
    p0 = client.get(path, params={"$limit": 5, "$page": 0}).json()
    p1 = client.get(path, params={"$limit": 5, "$page": 1}).json()
    assert len(p0["data"]) == 5 and len(p1["data"]) == 5
    assert p0["$metadata"]["totalAvailableResults"] == 30
    ids0 = {d["extId"] for d in p0["data"]}
    ids1 = {d["extId"] for d in p1["data"]}
    assert not ids0 & ids1


def test_v4_vm_shape(client, store):
    vm = next(v for v in store.all("vms") if v["name"] == "win2022-app01")
    r = client.get(f"/api/vmm/v4.0/ahv/config/vms/{vm['uuid']}")
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["extId"] == vm["uuid"]
    assert d["name"] == "win2022-app01"
    assert d["numSockets"] == vm["num_sockets"]
    assert d["numCoresPerSocket"] == vm["num_vcpus_per_socket"]
    assert d["memorySizeBytes"] == vm["memory_mib"] * 1024 * 1024
    assert d["powerState"] == "ON"
    assert d["cluster"]["extId"] == vm["cluster_uuid"]
    assert len(d["disks"]) == 2
    assert len(d["nics"]) == 2


def test_v4_get_each_collection(client, store):
    for plural, (path, _count) in COLLECTIONS.items():
        obj = store.all(plural)[0]
        r = client.get(f"{path}/{obj['uuid']}")
        assert r.status_code == 200, path
        assert r.json()["data"]["extId"] == obj["uuid"]


def test_v4_get_404(client):
    r = client.get("/api/vmm/v4.0/ahv/config/vms/00000000-0000-4000-8000-999999999999")
    assert r.status_code == 404


def test_v4_filter_name(client, store):
    name = store.all("vms")[3]["name"]
    r = client.get(
        "/api/vmm/v4.0/ahv/config/vms",
        params={"$filter": f"name eq '{name}'", "$limit": 100},
    )
    body = r.json()
    assert body["$metadata"]["totalAvailableResults"] == 1
    assert body["data"][0]["name"] == name
