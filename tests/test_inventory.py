"""Inventory counts and the VM variation matrix.

Every dimension in the design must be exercised by at least one VM —
these tests fail if a future inventory edit quietly drops a dimension.
"""


def test_counts(store):
    c = store.counts()
    assert c["clusters"] == 2
    assert c["hosts"] == 4
    assert c["subnets"] == 4
    assert c["images"] == 4
    assert c["storage_containers"] == 3
    assert c["volume_groups"] == 2
    assert c["vms"] == 30
    assert c["protection_domains"] == 1
    assert c["snapshots"] >= 5
    assert c["categories"] >= 4


def test_hosts_split_across_clusters(store):
    by_cluster = {}
    for h in store.all("hosts"):
        by_cluster[h["cluster_uuid"]] = by_cluster.get(h["cluster_uuid"], 0) + 1
    assert sorted(by_cluster.values()) == [1, 3]


def test_subnets_vlans_and_ip_modes(store):
    vlans = {s["vlan_id"] for s in store.all("subnets")}
    assert len(vlans) == 4
    modes = {s["ip_assignment"] for s in store.all("subnets")}
    assert modes == {"DHCP", "STATIC"}


def test_images_kinds(store):
    types = {i["type"] for i in store.all("images")}
    assert types == {"ISO_IMAGE", "DISK_IMAGE"}
    names = " ".join(i["name"] for i in store.all("images")).lower()
    for token in ("win", "rhel", "ubuntu"):
        assert token in names


def test_guest_os_mix(store):
    oses = {v["guest_os"] for v in store.all("vms")}
    for expected in (
        "Windows Server 2019",
        "Windows Server 2022",
        "Windows 11",
        "RHEL 8",
        "RHEL 9",
        "Ubuntu 22.04",
        "Ubuntu 24.04",
        "CentOS 7",
    ):
        assert expected in oses, expected


def test_firmware_and_secure_boot(store):
    boots = [(v["boot"]["firmware"], v["boot"].get("secure_boot")) for v in store.all("vms")]
    assert any(f == "BIOS" for f, _ in boots)
    assert any(f == "UEFI" and s for f, s in boots)
    assert any(f == "UEFI" and not s for f, s in boots)


def test_power_mix(store):
    states = {v["power_state"] for v in store.all("vms")}
    assert states == {"ON", "OFF"}


def test_disk_buses_and_sizes(store):
    buses = set()
    sizes = []
    for v in store.all("vms"):
        for d in v["disks"]:
            buses.add(d["bus"])
            sizes.append(d["size_gb"])
    assert {"SCSI", "SATA", "IDE", "PCI"} <= buses
    assert min(sizes) <= 20
    assert max(sizes) >= 2048


def test_volume_group_shared_disk(store):
    vg_uuids = {vg["uuid"] for vg in store.all("volume_groups")}
    attached = [
        d
        for v in store.all("vms")
        for d in v["disks"]
        if d.get("volume_group_uuid") in vg_uuids
    ]
    assert attached, "no VM disk is attached to a volume group"


def test_nic_variation(store):
    nic_counts = {len(v["nics"]) for v in store.all("vms")}
    assert 1 in nic_counts and 2 in nic_counts
    modes = {n["ip_mode"] for v in store.all("vms") for n in v["nics"]}
    assert modes == {"DHCP", "STATIC"}
    macs = {n["mac_address"] for v in store.all("vms") for n in v["nics"]}
    assert "50:6b:8d:de:ad:01" in macs, "the manual-MAC VM is gone"
    subnets_used = {n["subnet_uuid"] for v in store.all("vms") for n in v["nics"]}
    assert len(subnets_used) >= 3


def test_cpu_topologies(store):
    topos = {(v["num_sockets"], v["num_vcpus_per_socket"]) for v in store.all("vms")}
    assert (1, 8) in topos
    assert (2, 4) in topos
    assert (4, 2) in topos


def test_memory_range(store):
    mems = [v["memory_mib"] for v in store.all("vms")]
    assert min(mems) <= 4096
    assert max(mems) >= 131072


def test_gpu_variation(store):
    modes = {v["gpu"]["mode"] for v in store.all("vms") if v.get("gpu")}
    assert modes == {"PASSTHROUGH", "VIRTUAL"}


def test_guest_tools_states(store):
    states = {v["guest_tools"]["version_status"] for v in store.all("vms")}
    assert {"installed", "not_installed", "outdated"} <= states


def test_cdrom_variation(store):
    mounted = [v for v in store.all("vms") if (v.get("cdrom") or {}).get("image_uuid")]
    empty = [v for v in store.all("vms") if not (v.get("cdrom") or {}).get("image_uuid")]
    assert mounted and empty


def test_snapshots_and_protection_domain(store):
    snap_vm_uuids = {s["vm_uuid"] for s in store.all("snapshots")}
    assert len(snap_vm_uuids) >= 5
    pd = store.all("protection_domains")[0]
    assert len(pd["vm_uuids"]) >= 3
    vm_uuids = {v["uuid"] for v in store.all("vms")}
    assert set(pd["vm_uuids"]) <= vm_uuids


def test_categories_on_vms(store):
    envs = {v["categories"].get("Environment") for v in store.all("vms")}
    assert envs == {"prod", "dev"}
    owners = {v["categories"].get("Owner") for v in store.all("vms")}
    assert len(owners) >= 3


def test_all_uuids_unique(store):
    seen = []
    for plural in store.counts():
        seen += [o["uuid"] for o in store.all(plural)]
    assert len(seen) == len(set(seen))
