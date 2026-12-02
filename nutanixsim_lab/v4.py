"""Prism v4 rendering: same store, v4 shapes and envelope.

v4 uses ``extId`` (== the v3 uuid, by construction), ``$objectType``
markers, byte-sized memory/disk fields, and a ``data`` + ``$metadata``
envelope with ``totalAvailableResults``. Shapes here are *approximated*
where the lab does not model the full v4 schema — see README.
"""

from __future__ import annotations

from .store import Store

_OBJECT_TYPES = {
    "vms": "vmm.v4.ahv.config.Vm",
    "clusters": "clustermgmt.v4.config.Cluster",
    "hosts": "clustermgmt.v4.config.Host",
    "subnets": "networking.v4.config.Subnet",
    "images": "vmm.v4.content.Image",
}


def vm_v4(store: Store, vm: dict) -> dict:
    disks = []
    for i, disk in enumerate(vm.get("disks") or []):
        d: dict = {
            "$objectType": "vmm.v4.ahv.config.Disk",
            "extId": f"{vm['uuid']}-disk-{i}",
            "diskSizeBytes": int(disk["size_gb"]) * 1024**3,
            "backingInfo": {
                "$objectType": "vmm.v4.ahv.config.VmDisk",
                "dataSource": None,
                "isMigrationInProgress": False,
            },
            "diskAddress": {
                "$objectType": "vmm.v4.ahv.config.DiskAddress",
                "busType": (disk.get("bus") or "SCSI").upper(),
                "index": i,
            },
        }
        if disk.get("storage_container_uuid"):
            d["storageContainer"] = {"extId": disk["storage_container_uuid"]}
        if disk.get("volume_group_uuid"):
            d["volumeGroup"] = {"extId": disk["volume_group_uuid"]}
            d["backingInfo"]["$objectType"] = "vmm.v4.ahv.config.VolumeDisk"
        disks.append(d)

    nics = []
    for i, nic in enumerate(vm.get("nics") or []):
        n: dict = {
            "$objectType": "vmm.v4.ahv.config.Nic",
            "extId": f"{vm['uuid']}-nic-{i}",
            "backingInfo": {
                "$objectType": "vmm.v4.ahv.config.EmulatedNic",
                "model": "E1000",
                "isConnected": True,
                "macAddress": nic.get("mac_address"),
            },
            "networkInfo": {
                "$objectType": "vmm.v4.ahv.config.NetworkInfo",
                "subnet": {"extId": nic.get("subnet_uuid")},
                "ipv4Config": {
                    "$objectType": "vmm.v4.ahv.config.Ipv4Config",
                    "shouldAssignIp": (nic.get("ip_mode") or "DHCP").upper() == "DHCP",
                },
            },
        }
        if nic.get("ip_address"):
            n["networkInfo"]["ipv4Info"] = {
                "learnedIpAddresses": [{"value": nic["ip_address"]}]
            }
        nics.append(n)

    boot = vm.get("boot") or {}
    firmware = (boot.get("firmware") or "BIOS").upper()
    boot_config: dict = {
        "$objectType": "vmm.v4.ahv.config.UefiBoot"
        if firmware == "UEFI"
        else "vmm.v4.ahv.config.LegacyBoot",
        "bootDeviceOrder": ["CDROM", "DISK", "NETWORK"],
    }
    if firmware == "UEFI":
        boot_config["isSecureBootEnabled"] = bool(boot.get("secure_boot"))

    out: dict = {
        "$objectType": _OBJECT_TYPES["vms"],
        "$reserved": {},
        "$fvActual": {},
        "extId": vm["uuid"],
        "name": vm["name"],
        "description": vm.get("description", ""),
        "numSockets": int(vm.get("num_sockets", 1)),
        "numCoresPerSocket": int(vm.get("num_vcpus_per_socket", 1)),
        "numThreadsPerCore": 1,
        "memorySizeBytes": int(vm.get("memory_mib", 4096)) * 1024 * 1024,
        "powerState": (vm.get("power_state") or "ON").upper(),
        "disks": disks,
        "nics": nics,
        "bootConfig": boot_config,
        "guestOsName": vm.get("guest_os"),
        "categories": [
            {"extId": f"cat-{k}-{v}", "name": k, "value": v}
            for k, v in (vm.get("categories") or {}).items()
        ],
    }
    if vm.get("cluster_uuid"):
        out["cluster"] = {"extId": vm["cluster_uuid"]}
    if vm.get("host_uuid"):
        out["host"] = {"extId": vm["host_uuid"]}
    cdrom = vm.get("cdrom") or {}
    if cdrom:
        out["cdRoms"] = [
            {
                "$objectType": "vmm.v4.ahv.config.CdRom",
                "extId": f"{vm['uuid']}-cdrom-0",
                "diskAddress": {"busType": "IDE", "index": 0},
                "backingInfo": {
                    "$objectType": "vmm.v4.ahv.config.Iso",
                    "isEmpty": not bool(cdrom.get("image_uuid")),
                },
            }
        ]
        if cdrom.get("image_uuid"):
            out["cdRoms"][0]["backingInfo"]["image"] = {"extId": cdrom["image_uuid"]}
    gpu = vm.get("gpu") or {}
    if gpu.get("mode"):
        out["gpus"] = [
            {
                "$objectType": "vmm.v4.ahv.config.Gpu",
                "mode": gpu["mode"],
                "vendor": gpu.get("vendor", "NVIDIA"),
                "name": gpu.get("name", "NVIDIA GPU"),
            }
        ]
    ngt = vm.get("guest_tools") or {}
    if ngt:
        out["guestTools"] = {
            "$objectType": "vmm.v4.ahv.config.GuestTools",
            "isEnabled": ngt.get("state") == "ENABLED",
            "versionStatus": ngt.get("version_status", "installed"),
            "version": ngt.get("version"),
            "isInstalled": ngt.get("version_status") != "not_installed",
        }
    return out


def generic_v4(store: Store, plural: str, obj: dict) -> dict:
    if plural == "vms":
        return vm_v4(store, obj)
    out: dict = {
        "$objectType": _OBJECT_TYPES.get(plural, "nutanix.v4.generic.Object"),
        "$reserved": {},
        "$fvActual": {},
        "extId": obj["uuid"],
        "name": obj["name"],
        "description": obj.get("description", ""),
    }
    # Carry the declared fields through, renaming the common ones to v4 style.
    skip = {"uuid", "name", "description", "creation_time"}
    for k, v in obj.items():
        if k in skip:
            continue
        if k == "cluster_uuid":
            out["cluster"] = {"extId": v}
        elif k == "vlan_id":
            out["vlanId"] = v
        elif k == "size_bytes":
            out["sizeBytes"] = v
        else:
            out[k] = v
    return out


def entity(store: Store, plural: str, obj: dict) -> dict:
    return generic_v4(store, plural, obj)


def _matches_filter(obj_v4: dict, filter_str: str | None) -> bool:
    """Minimal OData-ish filter: ``name eq 'value'`` (single clause)."""
    if not filter_str:
        return True
    parts = filter_str.strip().split()
    if len(parts) == 3 and parts[1] == "eq":
        field, _, value = parts[0], parts[1], parts[2].strip("'\"")
        return str(obj_v4.get(field)) == value
    return True


def list_response(
    store: Store,
    plural: str,
    limit: int | None = None,
    page: int = 0,
    filter_str: str | None = None,
) -> dict:
    items = [entity(store, plural, obj) for obj in store.all(plural)]
    items = [i for i in items if _matches_filter(i, filter_str)]
    total = len(items)
    if limit is None:
        limit = total if total else 50
    start = page * limit
    data = items[start : start + limit]
    return {
        "data": data,
        "$metadata": {
            "totalAvailableResults": total,
            "flags": [{"name": "hasError", "value": False}],
            "links": [],
        },
    }
