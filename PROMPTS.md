# Prompts

A chronological log of the prompts (user requests) that built this project,
kept so the reasoning behind the code stays traceable. Prompts are quoted
or paraphrased from the chats; each entry notes what it produced.

Times are US/Pacific. Append new entries at the end as the project evolves.

## 1. 2026-12-02 — Build the Nutanix lab (design + first build)

> Similar to vcsim-lab, I want to build a lab env with Nutanix, can you do that?
> (follow-ups the same day: how Nutanix differs from vCenter, whether it
> should be a separate repo, whether Prism is a single entry point like
> vCenter, and when the v4 APIs were released — then approval of the
> proposed design)

Approved design: a Nutanix Prism simulator in the spirit of vcsim-lab,
in its own repo, with ONE declarative object inventory served over BOTH
a Prism v3 endpoint and a Prism v4 endpoint, with the same UUID on both
surfaces (v3 uuid == v4 extId).

Outcome (first build, as `nutanix-lab`): `inventory.yaml` (2 clusters,
4 hosts, 4 subnets, 4 images, 3 storage containers, 2 volume groups,
6 categories, 30 VMs, 9 snapshots, 1 protection domain), a FastAPI
package serving v3 + v4 read-only, 37 tests, a live verify script,
README and a Dockerfile. Verified locally; not pushed (the repo name
was not yet settled).

## 2. 2026-12-02 — Publish as nutanixsim-lab, vcsim-lab structure, on Render

> As we discussed in the main chat, please build a nutanix lab based on
> simulation here: https://github.com/squarebing/nutanixsim-lab. The code
> should be structured similar to vcsim-lab and configurable. Once done,
> it should be available on render.
> Same object set we scoped: ~30 VMs across the variation matrix,
> 2 clusters, 4 hosts, subnets, images, storage containers, volume
> groups, categories, snapshots, one protection domain. One declarative
> inventory in a single object store, served read-only over both
> surfaces: Prism v3 (/api/nutanix/v3/.../list + get-by-uuid,
> spec/status shape) and v4 (/api/vmm/v4.0/...,
> /api/clustermgmt/v4.0/..., /api/networking/v4.0/...), with the same
> UUIDs on both sides. Tests plus a live verify script, README with
> the variation tables, PROMPTS.md started, Dockerfile included.

Outcome: the project restructured as `nutanixsim-lab`, mirroring
vcsim-lab — `environments/` (default = the full 30-VM lab, dev = a
3-VM template environment, each with `env.yaml` + `inventory.yaml`),
the `nutanixsim_lab` package (`config` / `store` / `v3` / `v4` /
`api` with an environment registry: `GET /api/environments`,
`GET|POST /api/environment`, per-request `?env=` / `X-Environment`),
`scripts/` (`serve_api.py`, `query_lab.py`, `verify_lab.py`),
configuration via `.env.example` (`API_HOST`/`API_PORT`/`$PORT`,
`NUTANIXSIM_USERNAME`/`PASSWORD`, `NUTANIXSIM_ENVS`,
`NUTANIXSIM_INVENTORY`), `docker-compose.yml`, `docker-entrypoint.sh`,
`render.yaml` (Blueprint from the Docker Hub image, service
`nutanixsim-lab`), and the Docker Hub → Render workflow prepared for
`.github/workflows/docker-publish.yml` (the GitHub connector cannot
push workflow files — it is added via the GitHub web UI, the same
split as vcsim-lab). 46 tests pass; live verify 20/20 checks pass.
The empty repo `squarebing/nutanixsim-lab` was created by Bing on
github.com (the connector cannot create repos).

## 3. 2026-12-02 — Pipeline live on Render

Bing added the workflow via the GitHub web UI (as
`.github/workflows/nutanixsim-lab-docker-publish.yml`, commit a2df2ec)
and added the repo secrets (DOCKERHUB_USERNAME / DOCKERHUB_TOKEN /
RENDER_DEPLOY_HOOK). The first run failed at the secrets check (same
sequencing as vcsim-lab); after the secrets were in, the re-run went
green, published `squarebing/nutanixsim-lab:latest` to Docker Hub,
and the Render Blueprint service came up at
https://nutanixsim-lab.onrender.com with NUTANIXSIM_ENVS=default.
Verified live from outside: /health ok (30 VMs, 65 objects), v3 list
total_matches 30, v4 totalAvailableResults 30, and the same UUID
(20000000-0000-4000-8000-000000000026, win2022-dc01) resolves on
both surfaces. (Local PROMPTS.md entry — reaches GitHub on the next
snapshot push.)

## 4. 2026-12-02 — More v3 and v4 examples in the README

> can you add more v3 and v4 examples in the readme

Outcome: a new "API examples" section between Endpoints and the
CI/CD pipeline — v3 list/pagination/filters, list calls for every
kind, get-by-UUID for six kinds, and a trimmed real VM list
response; v4 list with $limit/$page/$filter, all four collections,
get-by-extId, and a trimmed real VM response; a cross-API example
showing the same UUID on both surfaces (win2022-dc01,
20000000-0000-4000-8000-000000000026); and ?env= / X-Environment
examples. Sample outputs were generated from the actual store
renderers and checked against the code (v3 list metadata, v4
$metadata flags shape, kind singulars, 404 body) rather than
written from memory.

## 5. 2026-12-02 — Deploy directly to Render, no Docker Hub

> update nutanix-lab and vcsim-lab, so the workflow goes directly
> to render, without going through docker hub

Outcome: both labs switched from the Docker Hub pipeline to direct
Render deploys. `render.yaml` now declares `runtime: docker` with
`dockerfilePath: ./Dockerfile` (no `image:` block), so Render pulls
the repo and builds the Dockerfile itself. The workflow shrank to a
single step — POST the `RENDER_DEPLOY_HOOK` secret; if the secret
is unset it fails loudly with setup instructions (secret checked in
shell, never in an `if:`). No Docker Hub secrets, login, build, or
push remain. README CI/CD sections rewritten in both repos; the new
workflow contents are prepared for the GitHub web UI (the connector
cannot push workflow files), keeping the same filenames. Migration
note: an existing image-runtime Render service cannot be converted
in place — the service must be recreated from the Blueprint, and
the new service's deploy hook replaces `RENDER_DEPLOY_HOOK`.
