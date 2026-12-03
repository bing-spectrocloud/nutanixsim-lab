# nutanixsim-lab

A declarative **Nutanix Prism simulator** in the spirit of
[vcsim-lab](https://github.com/squarebing/vcsim-lab): you define clusters,
hosts, VMs, disks, NICs and snapshots in YAML, and a small Python +
FastAPI service serves that inventory over **both** Prism REST
surfaces — v3 and v4 — from a single in-memory object store per
environment.

There is no official Nutanix equivalent of VMware's vcsim, and real
Nutanix Community Edition needs real hardware (32 GB+ RAM per node).
This lab is the other option: a from-scratch mock of the Prism API, for
testing automation and migration tooling against realistic Prism
response shapes without a cluster.

**One inventory, two APIs, one UUID space.** An object defined once in
an environment's `inventory.yaml` appears in both APIs with the same
identifier: v3 `metadata.uuid` == v4 `extId`, always. The test suite
checks that for every shared kind.

Read-only for now: no create/update/delete, no tasks, no TLS, no auth
enforcement (see *Honesty notes*).

## Quickstart

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt

.venv/bin/python scripts/serve_api.py        # plain HTTP on :9440, env: default
# or: .venv/bin/uvicorn nutanixsim_lab.api:app --port 9440

curl http://127.0.0.1:9440/health            # {"status": "ok", ...}
curl http://127.0.0.1:9440/api               # summary: counts per kind + endpoints
curl http://127.0.0.1:9440/api/environments  # both environments + counts

# Prism v3 (Prism Central style)
curl -X POST http://127.0.0.1:9440/api/nutanix/v3/vms/list \
  -H 'Content-Type: application/json' \
  -d '{"kind": "vm", "length": 5, "offset": 0}'
curl http://127.0.0.1:9440/api/nutanix/v3/vms/<uuid>

# Prism v4
curl 'http://127.0.0.1:9440/api/vmm/v4.0/ahv/config/vms?$limit=5&$page=0'
curl http://127.0.0.1:9440/api/vmm/v4.0/ahv/config/vms/<extId>

# Look at the lab without a server
.venv/bin/python scripts/query_lab.py        # table (--env dev, --json also work)
```

Lab credentials (documented, **not enforced** — any or no credentials
are accepted): user `admin`, password `NutanixLab123` by default,
configurable via `NUTANIXSIM_USERNAME` / `NUTANIXSIM_PASSWORD`.
Real Prism Central is HTTPS on :9440; the lab serves plain HTTP on the
same port number — point test tooling at `http://`, not `https://`.

Verify a checkout:

```bash
.venv/bin/python -m pytest tests/ -q         # 46 tests, no server needed
.venv/bin/python scripts/verify_lab.py       # boots the server, checks both surfaces live
```

Docker / Compose:

```bash
docker build -t nutanixsim-lab .
docker run -p 9440:9440 nutanixsim-lab       # $PORT overrides the port
# or: docker compose up -d --build
```

## Layout

```
environments/            one Prism simulation per directory
  default/               the full lab (30 VMs, port 9440)
    env.yaml             name, description, port
    inventory.yaml       the lab: every object (single source of truth)
  dev/                   small 3-VM environment (port 9441) — template for new environments
    env.yaml / inventory.yaml
nutanixsim_lab/
  config.py              environments discovery + env-var settings (API_*, NUTANIXSIM_*)
  store.py               YAML -> validated in-memory store (references checked at load)
  v3.py                  store objects -> Prism v3 entities (spec/status/metadata)
  v4.py                  store objects -> Prism v4 objects ($objectType, extId, bytes)
  api.py                 FastAPI app: health/summary, environment registry, both surfaces
scripts/
  serve_api.py           run the server [--host] [--port] [--active-env] [--env-root]
  query_lab.py           offline table / --json of an environment [--env]
  verify_lab.py          boot on an ephemeral port, check v3 + v4 live, exit 0/1
tests/
  test_inventory.py      counts + every variation dimension has at least one VM
  test_config.py         environment discovery, env vars, switching, ?env= selection
  test_v3.py             v3 envelope, pagination, filter, get, 404
  test_v4.py             v4 envelope, $limit/$page, get, 404, $filter
  test_cross_api.py      same counts, same UUIDs, same names on both surfaces
Dockerfile               python:3.12-slim + entrypoint serving the API on $PORT
docker-compose.yml       the API container on 127.0.0.1:9440
docker-entrypoint.sh     serve the API (all environments, or $NUTANIXSIM_ENVS)
render.yaml              Render Blueprint: web service Render builds from the Dockerfile
.env.example             API_HOST/API_PORT, NUTANIXSIM_USERNAME/PASSWORD, NUTANIXSIM_ENVS
PROMPTS.md               log of the prompts that built this project
requirements.txt         fastapi, uvicorn, pyyaml, httpx
requirements-dev.txt     + pytest
```

## Multiple environments

The repo holds one Prism simulation per directory under
`environments/`, each with its own `env.yaml` (name, description, port)
and `inventory.yaml`. The API serves all of them from the same
endpoints, and the caller picks which one two ways (this mirrors
vcsim-lab; it is a lab extension — real Prism has no such switch):

* Globally: `POST /api/environment {"name": "dev"}` switches the active
  environment (in-memory; restarts default to `default`).
* Per request: `?env=dev` (or the `X-Environment` header; the query
  param wins) serves one request from that environment.

`GET /api/environments` lists every environment with its counts.
To add an environment, copy `environments/dev`, rename it, pick an
unused port in its `env.yaml`, and edit its `inventory.yaml`.
`NUTANIXSIM_ENVS=default` (comma-separated) limits which environments
load at startup — useful on a small Render instance.

## Configuration

Everything is configured through files and environment variables —
nothing about the lab is hard-coded in the serving code:

| What | Where |
|---|---|
| Objects in the lab | `environments/<name>/inventory.yaml` (edit, restart) |
| Environments, ports | `environments/<name>/env.yaml` |
| Listen address | `API_HOST` / `API_PORT` (falls back to `$PORT`, then 9440) |
| Lab login (documented) | `NUTANIXSIM_USERNAME` / `NUTANIXSIM_PASSWORD` |
| Which environments load | `NUTANIXSIM_ENVS` (comma-separated) |
| Single-file mode | `NUTANIXSIM_INVENTORY=<path to one inventory.yaml>` bypasses the environments tree |

See `.env.example` for the full list.

## The lab (default environment)

| Kind | Count | Notes |
|---|---|---|
| Clusters | 2 | `prod-cluster-01` (3 hosts), `dev-cluster-01` (1 host) |
| Hosts | 4 | AHV, 16–32 cores, 128–256 GB RAM |
| Subnets | 4 | VLANs 10 / 100 / 200 / 300; 2 DHCP, 2 static |
| Images | 4 | Windows Server 2022 ISO, RHEL 9 ISO, Ubuntu 24.04 ISO, Ubuntu 24.04 disk-image template |
| Storage containers | 3 | `container-ssd-prod`, `container-hdd-archive`, `container-dev` |
| Volume groups | 2 | `vg-shared-db` (attached to VMs as shared disks), `vg-backup` |
| Categories | 6 | Environment=prod/dev, Owner=platform/dba/app-team/dev-team |
| VMs | 30 | table below; 21 ON / 9 OFF |
| Snapshots | 9 | across 8 VMs (one VM has 2) |
| Protection domains | 1 | `pd-prod-critical`, covering 5 VMs |

The `dev` environment is a 3-VM subset on the dev cluster
(`win11-ws02`, `ubuntu2204-dev01`, `centos7-legacy02`).

### VM variation matrix

Every dimension below is covered by at least one VM, and
`tests/test_inventory.py` fails if a future edit drops one:

- **Guest OS:** Windows Server 2022 (3), Windows Server 2019 (3),
  Windows 11 (4), RHEL 9 (6), RHEL 8 (3), Ubuntu 24.04 (5),
  Ubuntu 22.04 (4), legacy CentOS 7 (2)
- **Firmware:** Legacy BIOS and UEFI, with UEFI Secure Boot on and off
- **Power:** 21 ON, 9 OFF
- **Disk buses:** SCSI, SATA, IDE and PCI; sizes 20 GB to 4 TB;
  volume-group shared disks on `win2019-sql01`, `rhel9-db01`
  (and `vg-backup` on `rhel9-backup01`)
- **NICs:** single and dual NICs across different subnets, DHCP and
  static IPs, and one manual MAC (`ubuntu2204-dev01`,
  `50:6b:8d:de:ad:01`)
- **CPU topologies:** 1×8, 2×4 and 4×2 all present (plus 1×2 … 2×2)
- **Memory:** 4 GB to 128 GB
- **GPU:** one passthrough VM (`win11-gpu01`, RTX A6000), one vGPU VM
  (`ubuntu2404-ai01`)
- **Nutanix Guest Tools:** installed, outdated and not-installed VMs
- **CD-ROM:** empty on most VMs, ISO mounted on 4

| VM | Guest OS | Boot | Power | CPU | RAM | Disks | NICs | NGT | GPU |
|---|---|---|---|---|---|---|---|---|---|
| win2022-dc01 | Windows Server 2022 | UEFI +SB | ON | 2x2 | 8GB | SCSI 100GB | 1 | installed | - |
| win2022-app01 | Windows Server 2022 | UEFI +SB | ON | 2x4 | 16GB | SCSI 120GB, SCSI 500GB | 2 | installed | - |
| win2019-sql01 | Windows Server 2019 | BIOS | ON | 4x2 | 64GB | SCSI 200GB, SCSI 2048GB+VG | 1 | installed | - |
| win2019-app01 | Windows Server 2019 | BIOS | OFF | 1x4 | 8GB | SATA 80GB | 1 | outdated | - |
| win11-ws01 | Windows 11 | UEFI +SB | ON | 2x2 | 16GB | SCSI 128GB | 1 | installed | - |
| win11-ws02 | Windows 11 | UEFI | OFF | 1x8 | 8GB | PCI 256GB | 1 | not_installed | - |
| win11-gpu01 | Windows 11 | UEFI +SB | ON | 2x4 | 32GB | PCI 512GB | 1 | installed | PASSTHROUGH |
| rhel9-web01 | RHEL 9 | UEFI +SB | ON | 2x2 | 8GB | SCSI 60GB | 1 | installed | - |
| rhel9-web02 | RHEL 9 | UEFI | ON | 2x2 | 8GB | SCSI 60GB | 2 | installed | - |
| rhel9-db01 | RHEL 9 | BIOS | ON | 4x2 | 32GB | SCSI 100GB, SCSI 1024GB+VG | 1 | installed | - |
| rhel9-app01 | RHEL 9 | UEFI | OFF | 1x8 | 16GB | SATA 80GB | 1 | outdated | - |
| rhel8-web01 | RHEL 8 | BIOS | ON | 1x4 | 4GB | SCSI 50GB | 1 | not_installed | - |
| rhel8-app01 | RHEL 8 | BIOS | OFF | 2x2 | 8GB | IDE 40GB | 1 | outdated | - |
| rhel8-db01 | RHEL 8 | UEFI | ON | 2x4 | 16GB | SCSI 100GB, SCSI 500GB | 1 | installed | - |
| ubuntu2404-web01 | Ubuntu 24.04 | UEFI +SB | ON | 2x2 | 8GB | SCSI 40GB | 1 | installed | - |
| ubuntu2404-k8s01 | Ubuntu 24.04 | UEFI | ON | 4x2 | 16GB | SCSI 80GB | 2 | installed | - |
| ubuntu2404-k8s02 | Ubuntu 24.04 | BIOS | ON | 4x2 | 16GB | SCSI 80GB | 2 | not_installed | - |
| ubuntu2404-ai01 | Ubuntu 24.04 | UEFI +SB | ON | 2x4 | 64GB | PCI 200GB, PCI 1000GB | 1 | installed | VIRTUAL (vGPU) |
| ubuntu2204-web01 | Ubuntu 22.04 | BIOS | ON | 1x2 | 4GB | SATA 40GB | 1 | installed | - |
| ubuntu2204-dev01 | Ubuntu 22.04 | UEFI | OFF | 2x2 | 8GB | SCSI 60GB | 1 (manual MAC) | outdated | - |
| ubuntu2204-db01 | Ubuntu 22.04 | BIOS | ON | 2x4 | 32GB | SCSI 100GB, SCSI 500GB | 1 | installed | - |
| centos7-legacy01 | CentOS 7 | BIOS | ON | 1x2 | 4GB | IDE 20GB | 1 | not_installed | - |
| centos7-legacy02 | CentOS 7 | BIOS | OFF | 1x4 | 8GB | IDE 30GB | 1 | not_installed | - |
| win2022-file01 | Windows Server 2022 | BIOS | ON | 2x2 | 16GB | SATA 100GB, SATA 2048GB | 1 | installed | - |
| rhel9-cache01 | RHEL 9 | UEFI | ON | 1x8 | 32GB | PCI 100GB | 1 | installed | - |
| ubuntu2404-mem01 | Ubuntu 24.04 | UEFI +SB | ON | 2x4 | 128GB | SCSI 80GB | 1 | installed | - |
| win2019-rds01 | Windows Server 2019 | UEFI | ON | 4x2 | 32GB | SCSI 120GB | 2 | installed | - |
| ubuntu2204-test01 | Ubuntu 22.04 | BIOS | OFF | 1x2 | 4GB | SATA 20GB | 1 | not_installed | - |
| win11-dev01 | Windows 11 | UEFI +SB | OFF | 2x4 | 16GB | SCSI 128GB | 1 | outdated | - |
| rhel9-backup01 | RHEL 9 | BIOS | OFF | 2x2 | 16GB | SCSI 200GB, SCSI 4096GB+VG | 1 | installed | - |

## Endpoints

Health / summary / environments:

- `GET /` — name, pointers, counts for the active environment
- `GET /health` — `{"status": "ok", ...}` with per-environment counts
- `GET /api` — counts per kind + endpoint list (active environment)
- `GET /api/environments` — all environments with counts
- `GET /api/environment` — the active environment
- `POST /api/environment {"name": "dev"}` — switch the active environment
- `GET /docs` — FastAPI's OpenAPI UI

Prism v3 (base path style of Prism Central, plain HTTP):

- `POST /api/nutanix/v3/{kind}/list` — body `{kind, length, offset, filter}`;
  returns `{entities, metadata: {total_matches, length, offset, kind}}`.
  Kinds: `vms`, `hosts`, `clusters`, `subnets`, `images`,
  `volume_groups`, `categories`, plus `storage_containers`,
  `protection_domains`, `snapshots`.
  Filter subset: `name==value`, `name!=value`, `power_state==ON`,
  clauses joined with `;` (AND).
- `GET /api/nutanix/v3/{kind}/{uuid}` — one entity, v3
  `spec` / `status` / `metadata` split. VM `spec.resources` carries
  `num_sockets`, `num_vcpus_per_socket`, `memory_size_mib`,
  `disk_list`, `nic_list`, `boot_config`; `status` carries
  `power_state`, `host_reference`, `cluster_reference`.

Prism v4 (real v4 path families):

- `GET /api/vmm/v4.0/ahv/config/vms` and `/{extId}`
- `GET /api/clustermgmt/v4.0/config/clusters` and `/{extId}`
- `GET /api/clustermgmt/v4.0/config/hosts` and `/{extId}`
- `GET /api/networking/v4.0/config/subnets` and `/{extId}`
- `GET /api/vmm/v4.0/content/images` and `/{extId}`

List query params: `$limit`, `$page` (0-based), `$filter`
(`name eq 'value'`, single clause). Envelope:
`{data: [...], $metadata: {totalAvailableResults}}`. A single-object
GET returns `{data: {...}, $metadata: {...}}`.

## API examples

All examples use the local base URL `http://127.0.0.1:9440`. The
hosted instance takes the same paths — just swap the base for
`https://nutanixsim-lab.onrender.com`. No credentials are needed
(the lab login `admin` / `NutanixLab123` is accepted but not
enforced, so `-u admin:NutanixLab123` works too if your client
insists on sending auth). Responses below are trimmed with `…`
where a field repeats.

### Prism v3

List the first page of VMs (v3 lists are POSTs with a JSON body):

```bash
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/vms/list \
  -H 'Content-Type: application/json' \
  -d '{"kind": "vm", "length": 2, "offset": 0}'
```

```json
{
  "entities": [
    {
      "spec": {
        "name": "win2022-dc01",
        "resources": {
          "num_sockets": 2, "num_vcpus_per_socket": 2,
          "memory_size_mib": 8192, "power_state": "ON",
          "disk_list": [ … ], "nic_list": [ … ],
          "boot_config": {"boot_type": "UEFI", "enable_secure_boot": true, …},
          "guest_os": "Windows Server 2022"
        },
        "cluster_reference": {"kind": "cluster",
          "uuid": "20000000-0000-4000-8000-000000000001", "name": "prod-cluster-01"}
      },
      "status": {"name": "win2022-dc01", "state": "COMPLETE",
                 "resources": { …, "power_state": "ON",
                   "host_reference": {"kind": "host",
                     "uuid": "20000000-0000-4000-8000-000000000003", "name": "host-prod-01"}}},
      "metadata": {"kind": "vm", "uuid": "20000000-0000-4000-8000-000000000026",
                   "categories": {"Environment": "prod", "Owner": "platform"}}
    },
    { … win2022-app01 … }
  ],
  "metadata": {"total_matches": 30, "length": 2, "offset": 0, "kind": "vm"}
}
```

Page through the rest by moving `offset` (`length` is the page size):

```bash
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/vms/list \
  -H 'Content-Type: application/json' \
  -d '{"kind": "vm", "length": 10, "offset": 20}'
```

Filter (subset: `==` / `!=` on `name` and `power_state`, `;` = AND):

```bash
# Only powered-on VMs
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/vms/list \
  -H 'Content-Type: application/json' \
  -d '{"kind": "vm", "length": 50, "filter": "power_state==ON"}'

# One VM by name; and powered-off VMs that are not the legacy CentOS box
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/vms/list \
  -H 'Content-Type: application/json' \
  -d '{"kind": "vm", "filter": "name==rhel9-db01"}'
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/vms/list \
  -H 'Content-Type: application/json' \
  -d '{"kind": "vm", "filter": "power_state==OFF;name!=centos7-legacy02"}'
```

Every other kind lists the same way — only the path and `kind` change:

```bash
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/hosts/list \
  -H 'Content-Type: application/json' -d '{"kind": "host", "length": 20}'
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/clusters/list \
  -H 'Content-Type: application/json' -d '{"kind": "cluster", "length": 20}'
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/subnets/list \
  -H 'Content-Type: application/json' -d '{"kind": "subnet", "length": 20}'
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/images/list \
  -H 'Content-Type: application/json' -d '{"kind": "image", "length": 20}'
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/volume_groups/list \
  -H 'Content-Type: application/json' -d '{"kind": "volume_group", "length": 20}'
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/storage_containers/list \
  -H 'Content-Type: application/json' -d '{"kind": "storage_container", "length": 20}'
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/categories/list \
  -H 'Content-Type: application/json' -d '{"kind": "category", "length": 20}'
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/snapshots/list \
  -H 'Content-Type: application/json' -d '{"kind": "snapshot", "length": 20}'
curl -s -X POST http://127.0.0.1:9440/api/nutanix/v3/protection_domains/list \
  -H 'Content-Type: application/json' -d '{"kind": "protection_domain", "length": 20}'
```

Get one object by UUID:

```bash
curl -s http://127.0.0.1:9440/api/nutanix/v3/vms/20000000-0000-4000-8000-000000000026
curl -s http://127.0.0.1:9440/api/nutanix/v3/clusters/20000000-0000-4000-8000-000000000001
curl -s http://127.0.0.1:9440/api/nutanix/v3/hosts/20000000-0000-4000-8000-000000000003
curl -s http://127.0.0.1:9440/api/nutanix/v3/subnets/20000000-0000-4000-8000-000000000007
curl -s http://127.0.0.1:9440/api/nutanix/v3/images/20000000-0000-4000-8000-000000000011
curl -s http://127.0.0.1:9440/api/nutanix/v3/volume_groups/20000000-0000-4000-8000-000000000018
```

An unknown UUID returns `404` with a v3-style error body.

### Prism v4

v4 lists are plain GETs with query parameters (`$limit`, 0-based
`$page`, single-clause `$filter`); quote the URL so the shell does
not eat the `$`:

```bash
curl -s 'http://127.0.0.1:9440/api/vmm/v4.0/ahv/config/vms?$limit=2&$page=0'
```

```json
{
  "data": [
    {
      "$objectType": "vmm.v4.ahv.config.Vm",
      "extId": "20000000-0000-4000-8000-000000000026",
      "name": "win2022-dc01",
      "numSockets": 2, "numCoresPerSocket": 2,
      "memorySizeBytes": 8589934592, "powerState": "ON",
      "disks": [ … ], "nics": [ … ],
      "bootConfig": {"$objectType": "vmm.v4.ahv.config.UefiBoot",
                     "isSecureBootEnabled": true, …},
      "guestOsName": "Windows Server 2022",
      "cluster": {"extId": "20000000-0000-4000-8000-000000000001"},
      "host": {"extId": "20000000-0000-4000-8000-000000000003"}
    },
    { … win2022-app01 … }
  ],
  "$metadata": {"totalAvailableResults": 30,
                "flags": [{"name": "hasError", "value": false}], "links": []}
}
```

Next page, and a name filter:

```bash
curl -s 'http://127.0.0.1:9440/api/vmm/v4.0/ahv/config/vms?$limit=10&$page=2'
curl -s "http://127.0.0.1:9440/api/vmm/v4.0/ahv/config/vms?\$filter=name%20eq%20'rhel9-db01'"
```

The other v4 collections:

```bash
curl -s 'http://127.0.0.1:9440/api/clustermgmt/v4.0/config/clusters?$limit=10'
curl -s 'http://127.0.0.1:9440/api/clustermgmt/v4.0/config/hosts?$limit=10'
curl -s 'http://127.0.0.1:9440/api/networking/v4.0/config/subnets?$limit=10'
curl -s 'http://127.0.0.1:9440/api/vmm/v4.0/content/images?$limit=10'
```

Get one object by `extId`:

```bash
curl -s http://127.0.0.1:9440/api/vmm/v4.0/ahv/config/vms/20000000-0000-4000-8000-000000000026
curl -s http://127.0.0.1:9440/api/clustermgmt/v4.0/config/clusters/20000000-0000-4000-8000-000000000001
curl -s http://127.0.0.1:9440/api/clustermgmt/v4.0/config/hosts/20000000-0000-4000-8000-000000000003
curl -s http://127.0.0.1:9440/api/networking/v4.0/config/subnets/20000000-0000-4000-8000-000000000007
curl -s http://127.0.0.1:9440/api/vmm/v4.0/content/images/20000000-0000-4000-8000-000000000011
```

### Same object, both APIs

The v3 `metadata.uuid` and the v4 `extId` are the same value, so a
collector can cross-reference the two surfaces directly:

```bash
UUID=20000000-0000-4000-8000-000000000026   # win2022-dc01
curl -s http://127.0.0.1:9440/api/nutanix/v3/vms/$UUID \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["metadata"]["uuid"], d["spec"]["name"])'
curl -s http://127.0.0.1:9440/api/vmm/v4.0/ahv/config/vms/$UUID \
  | python3 -c 'import json,sys; d=json.load(sys.stdin)["data"]; print(d["extId"], d["name"])'
# both print: 20000000-0000-4000-8000-000000000026 win2022-dc01
```

### Picking an environment (lab extension)

Both surfaces accept `?env=` per request (or an `X-Environment`
header); real Prism has no equivalent:

```bash
# The 3-VM dev environment, on both surfaces
curl -s -X POST 'http://127.0.0.1:9440/api/nutanix/v3/vms/list?env=dev' \
  -H 'Content-Type: application/json' -d '{"kind": "vm", "length": 20}'
curl -s 'http://127.0.0.1:9440/api/vmm/v4.0/ahv/config/vms?env=dev&$limit=20'
curl -s -H 'X-Environment: dev' 'http://127.0.0.1:9440/api/vmm/v4.0/ahv/config/vms?$limit=20'

# What's loaded, and which environment is active
curl -s http://127.0.0.1:9440/api/environments
curl -s http://127.0.0.1:9440/health
```

(On the hosted instance only `default` is loaded —
`NUTANIXSIM_ENVS=default` — so `?env=dev` answers there only when
the variable is widened.)

## CI/CD pipeline (GitHub → Render, no Docker Hub)

A push to `main` redeploys the service directly on Render — Docker
Hub is not involved:

```
push to main
  -> GitHub Actions (.github/workflows/docker-publish.yml, "Deploy to Render")
  -> POST the Render deploy hook (the workflow's only step)
  -> Render pulls the repo, builds the Dockerfile itself, deploys
```

`render.yaml` declares the service with `runtime: docker`, so Render
builds the image from the repo's `Dockerfile`; `autoDeploy` is off,
so the hook is the single deploy trigger. Docs-only pushes are
skipped and superseded runs are cancelled.

One-time setup:

1. **Render Blueprint** — Render Dashboard → New → Blueprint →
   connect `squarebing/nutanixsim-lab`. `render.yaml` creates the
   free web service `nutanixsim-lab`, served at
   `https://nutanixsim-lab.onrender.com` (Render may append a suffix
   if the name is taken — the dashboard shows the real URL). Set
   `NUTANIXSIM_ENVS` when prompted (`default` is enough — see
   "Multiple environments").
2. **Deploy hook** — copy the service's Deploy Hook URL (service →
   Settings → Deploy Hook) into the `RENDER_DEPLOY_HOOK` GitHub
   repo secret (repo → Settings → Secrets and variables → Actions).
   Without it the workflow fails loudly with instructions; it never
   silently skips the deploy.
3. Later pushes redeploy automatically through the hook. Free
   Render services spin down after ~15 idle minutes and take ~1
   minute to wake; the lab is rebuilt from the YAML in memory on
   every wake, so a wake always serves the current inventory.

Note: the GitHub App used by Muse cannot create or edit workflow
files, so `.github/workflows/docker-publish.yml` is maintained
through the GitHub web UI (its exact contents are prepared with the
project) — everything else is pushed by Muse.

## Honesty notes — declared vs. real

Same rule as vcsim-lab: say what is approximated, don't fake the rest.

- **This is a mock, not Nutanix software.** No AHV, no AOS, nothing
  boots. Responses are rendered from the YAML inventories only.
- **v3 VM entities follow the real spec/status split closely**; the
  other v3 kinds use the same split with the fields the lab models —
  real Prism returns many more fields (tasks, messages, usage stats).
- **v4 shapes are approximated.** `extId`, `$objectType`, byte-sized
  fields, disk/NIC/boot sub-objects and the `data`/`$metadata`
  envelope follow v4 conventions, but the full v4 schemas (ETags,
  `$reserved`/`$fvActual` semantics, links, error detail types) are
  not reproduced. `$reserved`/`$fvActual` are returned empty.
- **Filtering is a subset.** v3 implements `==`/`!=` on `name` and
  `power_state`; v4 implements a single `name eq '...'` clause.
  Unknown filter fields are ignored, not errored.
- **Auth is not enforced.** Real Prism requires authenticated calls;
  the lab accepts anything and documents one lab login, so client
  code that sends Basic auth works unchanged.
- **No TLS, no writes, no tasks.** Create/update/delete, async task
  polling, and Prism's HTTPS are out of scope for this build.
- **Powered-off VMs still name a host** in the inventory (their last
  host); real Prism may report no host for a VM that has never run.
- **Guest Tools state is declared**, exactly as written in the YAML —
  there is no guest agent reporting live state.
- **Environment switching (`?env=`, `POST /api/environment`) is a lab
  invention**, borrowed from vcsim-lab — real Prism Central has one
  inventory, not switchable environments.
