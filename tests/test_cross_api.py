"""Cross-API consistency: one store, one UUID space.

The core promise of the lab: an object defined once in inventory.yaml
appears in both APIs, and v3 ``uuid`` == v4 ``extId`` for every object
that exists on both surfaces.
"""

SHARED = {
    "vms": "/api/vmm/v4.0/ahv/config/vms",
    "clusters": "/api/clustermgmt/v4.0/config/clusters",
    "hosts": "/api/clustermgmt/v4.0/config/hosts",
    "subnets": "/api/networking/v4.0/config/subnets",
    "images": "/api/vmm/v4.0/content/images",
}


def test_same_counts_and_ids(client):
    for plural, v4_path in SHARED.items():
        v3 = client.post(f"/api/nutanix/v3/{plural}/list", json={"length": 100}).json()
        v4 = client.get(v4_path, params={"$limit": 100}).json()
        v3_ids = sorted(e["metadata"]["uuid"] for e in v3["entities"])
        v4_ids = sorted(d["extId"] for d in v4["data"])
        assert v3["metadata"]["total_matches"] == v4["$metadata"]["totalAvailableResults"], plural
        assert v3_ids == v4_ids, plural


def test_same_names(client):
    for plural, v4_path in SHARED.items():
        v3 = client.post(f"/api/nutanix/v3/{plural}/list", json={"length": 100}).json()
        v4 = client.get(v4_path, params={"$limit": 100}).json()
        v3_names = {e["metadata"]["uuid"]: e["spec"]["name"] for e in v3["entities"]}
        v4_names = {d["extId"]: d["name"] for d in v4["data"]}
        assert v3_names == v4_names, plural


def test_get_agrees_with_list(client, store):
    vm = store.all("vms")[0]
    v3 = client.get(f"/api/nutanix/v3/vms/{vm['uuid']}").json()
    v4 = client.get(f"/api/vmm/v4.0/ahv/config/vms/{vm['uuid']}").json()["data"]
    assert v3["metadata"]["uuid"] == v4["extId"] == vm["uuid"]
    assert v3["spec"]["resources"]["memory_size_mib"] * 1024 * 1024 == v4["memorySizeBytes"]
    assert v3["spec"]["resources"]["num_sockets"] == v4["numSockets"]
