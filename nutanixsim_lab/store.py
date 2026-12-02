"""Object store: load an environment's ``inventory.yaml``, validate it, serve both APIs.

The inventory is the single source of truth. Every object carries an
explicit ``uuid`` in the YAML; that one value is used as the v3
``metadata.uuid`` and as the v4 ``extId`` — there is no second ID space.

Validation is deliberately strict about references (a VM must point at
a real cluster / host / subnet / image / volume group / storage
container): a broken lab should fail at load, not at query time.
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml

# Kinds, in the plural form used by the v3 ``/list`` routes and the
# ``/api`` summary. Singular is the v3 ``kind`` string.
KINDS: dict[str, str] = {
    "clusters": "cluster",
    "hosts": "host",
    "subnets": "subnet",
    "images": "image",
    "storage_containers": "storage_container",
    "volume_groups": "volume_group",
    "categories": "category",
    "vms": "vm",
    "snapshots": "snapshot",
    "protection_domains": "protection_domain",
}

DEFAULT_INVENTORY = (
    Path(__file__).resolve().parent.parent / "environments" / "default" / "inventory.yaml"
)


def inventory_path() -> Path:
    # NUTANIXSIM_INVENTORY (new) or NUTANIX_LAB_INVENTORY (v0 name) point
    # at a single inventory file, bypassing the environments tree.
    env = os.environ.get("NUTANIXSIM_INVENTORY") or os.environ.get("NUTANIX_LAB_INVENTORY")
    return Path(env) if env else DEFAULT_INVENTORY


class InventoryError(ValueError):
    """Raised when inventory.yaml is missing, malformed or inconsistent."""


class Store:
    """In-memory store: ``{plural_kind: {uuid: object_dict}}``, order-preserving."""

    def __init__(self, data: dict):
        self.raw = data
        self._by_kind: dict[str, dict[str, dict]] = {}
        for plural in KINDS:
            items = data.get(plural) or []
            if not isinstance(items, list):
                raise InventoryError(f"{plural}: expected a list")
            table: dict[str, dict] = {}
            for item in items:
                if not isinstance(item, dict) or not item.get("uuid"):
                    raise InventoryError(f"{plural}: every object needs a uuid: {item!r}")
                if not item.get("name"):
                    raise InventoryError(f"{plural}: every object needs a name: {item!r}")
                if item["uuid"] in table:
                    raise InventoryError(f"{plural}: duplicate uuid {item['uuid']}")
                table[item["uuid"]] = item
            self._by_kind[plural] = table
        self._validate_references()

    # -- lookups ---------------------------------------------------------
    def all(self, plural: str) -> list[dict]:
        return list(self._by_kind[plural].values())

    def get(self, plural: str, uuid: str) -> dict | None:
        return self._by_kind[plural].get(uuid)

    def counts(self) -> dict[str, int]:
        return {plural: len(table) for plural, table in self._by_kind.items()}

    def total(self) -> int:
        return sum(self.counts().values())

    # -- validation ------------------------------------------------------
    def _require(self, plural: str, uuid: str | None, where: str):
        if uuid is not None and uuid not in self._by_kind[plural]:
            raise InventoryError(f"{where}: unknown {plural} uuid {uuid}")

    def _validate_references(self):
        for host in self.all("hosts"):
            self._require("clusters", host.get("cluster_uuid"), f"host {host['name']}")
        for subnet in self.all("subnets"):
            self._require("clusters", subnet.get("cluster_uuid"), f"subnet {subnet['name']}")
        for vg in self.all("volume_groups"):
            self._require("clusters", vg.get("cluster_uuid"), f"volume_group {vg['name']}")
        for vm in self.all("vms"):
            where = f"vm {vm['name']}"
            self._require("clusters", vm.get("cluster_uuid"), where)
            self._require("hosts", vm.get("host_uuid"), where)
            for disk in vm.get("disks") or []:
                self._require(
                    "storage_containers", disk.get("storage_container_uuid"), where
                )
                self._require("volume_groups", disk.get("volume_group_uuid"), where)
                self._require("images", disk.get("image_uuid"), where)
            for nic in vm.get("nics") or []:
                self._require("subnets", nic.get("subnet_uuid"), where)
            cdrom = vm.get("cdrom") or {}
            self._require("images", cdrom.get("image_uuid"), where)
            for snap_uuid in vm.get("snapshot_uuids") or []:
                self._require("snapshots", snap_uuid, where)
        for snap in self.all("snapshots"):
            self._require("vms", snap.get("vm_uuid"), f"snapshot {snap['name']}")
        for pd in self.all("protection_domains"):
            for vm_uuid in pd.get("vm_uuids") or []:
                self._require("vms", vm_uuid, f"protection_domain {pd['name']}")


def load_store(path: Path | str | None = None) -> Store:
    p = Path(path) if path else inventory_path()
    if not p.exists():
        raise InventoryError(f"inventory file not found: {p}")
    with p.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise InventoryError(f"{p}: top level must be a mapping")
    return Store(data)
