"""Prism v3 rendering: turn store objects into v3 entities.

Real v3 entities have a ``spec`` / ``status`` / ``metadata`` split.
VMs follow that split in detail (that is what migration / automation
tooling reads); the other kinds use the same split with the fields the
lab actually models. Anything the lab does not model is omitted, not
faked — see the README's honesty notes.
"""

from __future__ import annotations

from .store import KINDS, Store

CREATION_TIME = "2026-01-15T08:00:00.000-08:00"


def _ref(kind: str, uuid: str | None, name: str | None = None) -> dict | None:
    if not uuid:
        return None
    ref: dict = {"kind": kind, "uuid": uuid}
    if name:
        ref["name"] = name
    return ref


def _metadata(kind_singular: str, obj: dict, categories: dict | None = None) -> dict:
    md: dict = {
        "kind": kind_singular,
        "uuid": obj["uuid"],
        "spec_version": 0,
        "creation_time": obj.get("creation_time", CREATION_TIME),
        "last_update_time": obj.get("creation_time", CREATION_TIME),
    }
    if categories:
        md["categories"] = categories
    return md


def _vm_categories(store: Store, vm: dict) -> dict:
    """VM categories in the YAML are ``{category_name: value}``."""
    return dict(vm.get("categories") or {})


def vm_entity(store: Store, vm: dict) -> dict:
    cluster = store.get("clusters", vm.get("cluster_uuid") or "")
    host = store.get("hosts", vm.get("host_uuid") or "") if vm.get("host_uuid") else None

    disk_list = []
    for i, disk in enumerate(vm.get("disks") or []):
        entry: dict = {
            "device_properties": {
                "device_type": "DISK",
                "disk_address": {
                    "adapter_type": (disk.get("bus") or "SCSI").upper(),
                    "device_index": i,
                },
            },
            "data_source_reference": None,
            "disk_size_mib": int(disk["size_gb"]) * 1024,
            "storage_config": {
                "storage_container_reference": _ref(
                    "storage_container", disk.get("storage_container_uuid")
                )
            },
        }
        if disk.get("volume_group_uuid"):
            vg = store.get("volume_groups", disk["volume_group_uuid"])
            entry["volume_group_reference"] = _ref(
                "volume_group", disk["volume_group_uuid"], vg["name"] if vg else None
            )
            entry["is_volume_group"] = True
        if disk.get("image_uuid"):
            img = store.get("images", disk["image_uuid"])
            entry["data_source_reference"] = _ref(
                "image", disk["image_uuid"], img["name"] if img else None
            )
        disk_list.append(entry)

    # CD-ROM is modelled as an extra disk_list entry in real v3.
    cdrom = vm.get("cdrom") or {}
    if cdrom:
        cd_entry: dict = {
            "device_properties": {
                "device_type": "CDROM",
                "disk_address": {"adapter_type": "IDE", "device_index": 0},
            },
            "is_empty": not bool(cdrom.get("image_uuid")),
        }
        if cdrom.get("image_uuid"):
            img = store.get("images", cdrom["image_uuid"])
            cd_entry["data_source_reference"] = _ref(
                "image", cdrom["image_uuid"], img["name"] if img else None
            )
        disk_list.append(cd_entry)

    nic_list = []
    for nic in vm.get("nics") or []:
        subnet = store.get("subnets", nic.get("subnet_uuid") or "")
        entry = {
            "nic_type": "NORMAL_NIC",
            "subnet_reference": _ref(
                "subnet", nic.get("subnet_uuid"), subnet["name"] if subnet else None
            ),
            "is_connected": True,
            "ip_endpoint_list": [],
            "mac_address": nic.get("mac_address"),
            "network_function_chain_reference": None,
        }
        if nic.get("ip_address"):
            entry["ip_endpoint_list"] = [{"ip": nic["ip_address"]}]
        entry["_ip_mode"] = nic.get("ip_mode", "DHCP")  # lab helper, stripped below
        nic_list.append(entry)
    for entry in nic_list:
        entry.pop("_ip_mode", None)

    boot = vm.get("boot") or {}
    boot_config: dict = {
        "boot_device_order_list": ["CDROM", "DISK", "NETWORK"],
        "boot_type": "UEFI" if (boot.get("firmware") or "BIOS").upper() == "UEFI" else "LEGACY",
    }
    if boot_config["boot_type"] == "UEFI":
        boot_config["enable_secure_boot"] = bool(boot.get("secure_boot"))

    resources: dict = {
        "num_sockets": int(vm.get("num_sockets", 1)),
        "num_vcpus_per_socket": int(vm.get("num_vcpus_per_socket", 1)),
        "num_threads_per_core": 1,
        "memory_size_mib": int(vm.get("memory_mib", 4096)),
        "power_state": (vm.get("power_state") or "ON").upper(),
        "hardware_clock_timezone": "UTC",
        "disk_list": disk_list,
        "nic_list": nic_list,
        "boot_config": boot_config,
        "guest_os": vm.get("guest_os"),
        "is_agent_vm": False,
        "enable_cpu_passthrough": False,
    }
    gpu = vm.get("gpu") or {}
    if gpu.get("mode"):
        resources["gpu_list"] = [
            {
                "mode": gpu["mode"],  # PASSTHROUGH | VIRTUAL
                "vendor": gpu.get("vendor", "NVIDIA"),
                "name": gpu.get("name", "NVIDIA GPU"),
                "device_id": 0,
            }
        ]
    ngt = vm.get("guest_tools") or {}
    if ngt:
        resources["guest_tools"] = {
            "nutanix_guest_tools": {
                "state": ngt.get("state", "ENABLED"),
                "iso_mounted": bool(ngt.get("iso_mounted", False)),
            }
        }

    status_resources = dict(resources)
    status_resources["host_reference"] = _ref(
        "host", vm.get("host_uuid"), host["name"] if host else None
    )
    # In real v3 the *status* guest-tools block carries the live version state.
    if ngt:
        status_resources["guest_tools_status"] = {
            "state": ngt.get("state", "ENABLED"),
            "version_status": ngt.get("version_status", "installed"),
            "version": ngt.get("version"),
        }

    return {
        "spec": {
            "name": vm["name"],
            "description": vm.get("description", ""),
            "resources": resources,
            "cluster_reference": _ref(
                "cluster", vm.get("cluster_uuid"), cluster["name"] if cluster else None
            ),
        },
        "status": {
            "name": vm["name"],
            "state": "COMPLETE",
            "execution_context": {"task_uuid": []},
            "resources": status_resources,
            "power_state": (vm.get("power_state") or "ON").upper(),
            "cluster_reference": _ref(
                "cluster", vm.get("cluster_uuid"), cluster["name"] if cluster else None
            ),
            "host_reference": _ref(
                "host", vm.get("host_uuid"), host["name"] if host else None
            ),
        },
        "metadata": _metadata("vm", vm, _vm_categories(store, vm)),
    }


def generic_entity(store: Store, plural: str, obj: dict) -> dict:
    singular = KINDS[plural]
    if plural == "vms":
        return vm_entity(store, obj)
    # Copy declared fields (minus identity) into both spec and status resources.
    resources = {
        k: v
        for k, v in obj.items()
        if k not in ("uuid", "name", "description", "creation_time")
        and not k.endswith("_uuids")
    }
    entity: dict = {
        "spec": {
            "name": obj["name"],
            "description": obj.get("description", ""),
            "resources": resources,
        },
        "status": {
            "name": obj["name"],
            "state": "COMPLETE",
            "resources": dict(resources),
        },
        "metadata": _metadata(singular, obj),
    }
    # Resolve the common *_uuid references into *_reference blocks.
    for field, kind in (
        ("cluster_uuid", "cluster"),
        ("host_uuid", "host"),
        ("vm_uuid", "vm"),
    ):
        if obj.get(field):
            target_plural = {v: k for k, v in KINDS.items()}[kind]
            target = store.get(target_plural, obj[field])
            ref = _ref(kind, obj[field], target["name"] if target else None)
            entity["status"][f"{kind}_reference"] = ref
            entity["spec"][f"{kind}_reference"] = ref
    if plural == "categories":
        entity["spec"]["resources"] = {
            "name": obj["name"],
            "description": obj.get("description", ""),
            "value": obj.get("value"),
            "values": obj.get("values", []),
        }
        entity["status"]["resources"] = dict(entity["spec"]["resources"])
    return entity


def entity(store: Store, plural: str, obj: dict) -> dict:
    return generic_entity(store, plural, obj)


# -- list filtering --------------------------------------------------------
_FILTER_FIELDS = {
    "name": lambda e: (e.get("spec") or {}).get("name") or (e.get("status") or {}).get("name"),
    "power_state": lambda e: ((e.get("status") or {}).get("resources") or {}).get(
        "power_state"
    )
    or (e.get("status") or {}).get("power_state"),
}


def apply_filter(entities: list[dict], filter_str: str | None) -> list[dict]:
    """Minimal FIQL-ish filter: ``field==value`` / ``field!=value``, ``;`` = AND.

    Unknown fields / operators are ignored (documented in the README) —
    the lab implements the subset its tests and typical callers use.
    """
    if not filter_str:
        return entities
    out = entities
    for clause in str(filter_str).split(";"):
        clause = clause.strip()
        if not clause:
            continue
        for op in ("==", "!="):
            if op in clause:
                field, _, value = clause.partition(op)
                field, value = field.strip(), value.strip().strip("'\"")
                getter = _FILTER_FIELDS.get(field)
                if getter is None:
                    break
                if op == "==":
                    out = [e for e in out if str(getter(e)) == value]
                else:
                    out = [e for e in out if str(getter(e)) != value]
                break
    return out


def list_response(
    store: Store,
    plural: str,
    length: int | None = None,
    offset: int = 0,
    filter_str: str | None = None,
) -> dict:
    entities = [entity(store, plural, obj) for obj in store.all(plural)]
    entities = apply_filter(entities, filter_str)
    total = len(entities)
    if length is None:
        length = total
    page = entities[offset : offset + length]
    return {
        "api_version": "3.1.0",
        "code": 200,
        "message": "",
        "entities": page,
        "metadata": {
            "kind": KINDS[plural],
            "total_matches": total,
            "length": len(page),
            "offset": offset,
            "sort_order": "ASCENDING",
            "sort_attribute": "name",
        },
    }
