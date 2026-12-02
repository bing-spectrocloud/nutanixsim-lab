"""Prism API: one store per environment, two Prism surfaces, health/summary.

Mirrors vcsim-lab's inventory API pattern: the service loads every
environment under ``environments/`` at startup, serves one *active*
environment by default, and lets callers switch or pin an environment:

* Globally: ``POST /api/environment {"name": "<env>"}`` switches the
  active environment (in-memory; restarts default to ``default``).
* Per request: ``?env=<name>`` (or the ``X-Environment`` header; the
  query param wins) serves one request from that environment without
  changing the active one. This is a lab extension — real Prism has
  no such parameter, and Prism paths otherwise match the real ones.

Auth is loose by design (a lab): any credentials — or none — are
accepted. The documented lab login comes from
``NUTANIXSIM_USERNAME`` / ``NUTANIXSIM_PASSWORD`` (default
``admin`` / ``NutanixLab123``). Real Prism Central would be HTTPS on
:9440; the lab serves plain HTTP — see README.

Routes
------
* ``GET  /`` and ``GET /health`` — liveness + pointers.
* ``GET  /api`` — summary: counts per kind for the active environment,
  plus the environment list and endpoint list.
* ``GET  /api/environments``, ``GET|POST /api/environment`` — registry.
* v3: ``POST /api/nutanix/v3/{kind}/list``, ``GET /api/nutanix/v3/{kind}/{uuid}``
* v4: ``GET`` list + by-extId under the real v4 path families for
  vms, clusters, hosts, subnets, images.
"""

from __future__ import annotations

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import config as config_mod
from . import v3 as v3mod
from . import v4 as v4mod
from .config import ApiConfig
from .store import KINDS, Store, load_store

V3_KINDS = list(KINDS.keys())

V4_ROUTES: dict[str, str] = {
    "vms": "/api/vmm/v4.0/ahv/config/vms",
    "clusters": "/api/clustermgmt/v4.0/config/clusters",
    "hosts": "/api/clustermgmt/v4.0/config/hosts",
    "subnets": "/api/networking/v4.0/config/subnets",
    "images": "/api/vmm/v4.0/content/images",
}


class V3ListRequest(BaseModel):
    kind: str | None = None
    length: int | None = None
    offset: int = 0
    filter: str | None = None
    sort_order: str | None = None
    sort_attribute: str | None = None


class EnvSwitchRequest(BaseModel):
    name: str


def _not_found(kind: str, uuid: str) -> JSONResponse:
    return JSONResponse(
        status_code=404,
        content={"code": 404, "message": f"{kind} with uuid {uuid} not found", "state": "ERROR"},
    )


class Registry:
    """Environment name -> Store, plus the active environment name."""

    def __init__(self, stores: dict[str, Store], descriptions: dict[str, dict], active: str):
        self.stores = stores
        self.descriptions = descriptions
        self.active = active if active in stores else next(iter(stores))

    def names(self) -> list[str]:
        return list(self.stores.keys())

    def resolve(self, request: Request) -> tuple[str, Store] | None:
        name = request.query_params.get("env") or request.headers.get("x-environment") or self.active
        store = self.stores.get(name)
        return (name, store) if store is not None else None

    def info(self) -> list[dict]:
        out = []
        for name, store in self.stores.items():
            meta = self.descriptions.get(name, {})
            out.append(
                {
                    "name": name,
                    "description": meta.get("description", ""),
                    "port": meta.get("port"),
                    "active": name == self.active,
                    "counts": store.counts(),
                    "total": store.total(),
                }
            )
        return out


def _build_registry(env_root=None, active_env: str = "default", store: Store | None = None) -> Registry:
    if store is not None:
        return Registry({"default": store}, {"default": {"description": "", "port": 9440}}, "default")
    # Single-file override (v0 layout).
    import os

    single = os.environ.get("NUTANIXSIM_INVENTORY") or os.environ.get("NUTANIX_LAB_INVENTORY")
    if single and env_root is None:
        return Registry(
            {"default": load_store(single)},
            {"default": {"description": "single-file inventory (NUTANIXSIM_INVENTORY)", "port": 9440}},
            "default",
        )
    only = None if env_root is not None else config_mod.envs_from_env_var()
    envs = config_mod.discover_environments(env_root, only=only)
    stores = {e.name: load_store(e.inventory_path) for e in envs}
    descriptions = {e.name: {"description": e.description, "port": e.port} for e in envs}
    return Registry(stores, descriptions, active_env)


def create_app(
    store: Store | None = None,
    env_root=None,
    active_env: str = "default",
    api_config: ApiConfig | None = None,
) -> FastAPI:
    registry = _build_registry(env_root=env_root, active_env=active_env, store=store)
    api_config = api_config or ApiConfig.from_env()
    app = FastAPI(
        title="nutanixsim-lab",
        version="0.1.0",
        description="Declarative Nutanix Prism simulator (v3 + v4, read-only).",
    )
    app.state.registry = registry
    app.state.store = registry.stores[registry.active]
    app.state.api_config = api_config

    def resolve_or_404(request: Request):
        resolved = registry.resolve(request)
        return resolved

    # -- root / health / summary ----------------------------------------
    @app.get("/")
    def root(request: Request):
        resolved = resolve_or_404(request)
        if resolved is None:
            return _not_found("environment", request.query_params.get("env", ""))
        _name, st = resolved
        return {
            "name": "nutanixsim-lab",
            "description": "Nutanix Prism simulator: declarative inventories served over Prism v3 and v4 (read-only).",
            "health": "/health",
            "summary": "/api",
            "docs": "/docs",
            "credentials": api_config.credentials(),
            "environment": _name,
            "environments": registry.names(),
            "counts": st.counts(),
        }

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "environment": registry.active,
            "environments": {
                name: {"objects": st.total(), "counts": st.counts()}
                for name, st in registry.stores.items()
            },
        }

    @app.get("/api")
    def api_summary(request: Request):
        resolved = resolve_or_404(request)
        if resolved is None:
            return _not_found("environment", request.query_params.get("env", ""))
        name, st = resolved
        return {
            "name": "nutanixsim-lab summary",
            "environment": name,
            "counts": st.counts(),
            "total": st.total(),
            "environments": "/api/environments",
            "v3": {
                "list": "POST /api/nutanix/v3/{kind}/list",
                "get": "GET /api/nutanix/v3/{kind}/{uuid}",
                "kinds": V3_KINDS,
            },
            "v4": {
                "list": "GET <collection>?$limit=&$page=",
                "get": "GET <collection>/{extId}",
                "collections": V4_ROUTES,
            },
            "credentials": api_config.credentials(),
        }

    @app.get("/api/environments")
    def environments():
        return {"environments": registry.info(), "active": registry.active}

    @app.get("/api/environment")
    def environment():
        info = next(i for i in registry.info() if i["name"] == registry.active)
        return info

    @app.post("/api/environment")
    def switch_environment(body: EnvSwitchRequest):
        if body.name not in registry.stores:
            return _not_found("environment", body.name)
        registry.active = body.name
        app.state.store = registry.stores[body.name]
        return next(i for i in registry.info() if i["name"] == body.name)

    # -- v3 ---------------------------------------------------------------
    @app.post("/api/nutanix/v3/{kind}/list")
    def v3_list(kind: str, request: Request, body: V3ListRequest | None = None):
        if kind not in KINDS:
            return _not_found("kind", kind)
        resolved = resolve_or_404(request)
        if resolved is None:
            return _not_found("environment", request.query_params.get("env", ""))
        _name, st = resolved
        body = body or V3ListRequest()
        return v3mod.list_response(
            st, kind, length=body.length, offset=body.offset or 0, filter_str=body.filter
        )

    @app.get("/api/nutanix/v3/{kind}/{uuid}")
    def v3_get(kind: str, uuid: str, request: Request):
        if kind not in KINDS:
            return _not_found("kind", kind)
        resolved = resolve_or_404(request)
        if resolved is None:
            return _not_found("environment", request.query_params.get("env", ""))
        _name, st = resolved
        obj = st.get(kind, uuid)
        if obj is None:
            return _not_found(KINDS[kind], uuid)
        return v3mod.entity(st, kind, obj)

    # -- v4 ---------------------------------------------------------------
    def make_v4_list(plural: str):
        def _list(
            request: Request,
            limit: int | None = Query(default=None, alias="$limit"),
            page: int = Query(default=0, alias="$page"),
            filter_str: str | None = Query(default=None, alias="$filter"),
            orderby: str | None = Query(default=None, alias="$orderby"),
        ):
            resolved = resolve_or_404(request)
            if resolved is None:
                return _not_found("environment", request.query_params.get("env", ""))
            _name, st = resolved
            return v4mod.list_response(st, plural, limit=limit, page=page, filter_str=filter_str)

        return _list

    def make_v4_get(plural: str):
        def _get(ext_id: str, request: Request):
            resolved = resolve_or_404(request)
            if resolved is None:
                return _not_found("environment", request.query_params.get("env", ""))
            _name, st = resolved
            obj = st.get(plural, ext_id)
            if obj is None:
                return JSONResponse(
                    status_code=404,
                    content={
                        "data": {
                            "$objectType": "nutanix.error",
                            "code": 404,
                            "message": f"{plural} with extId {ext_id} not found",
                        },
                        "$metadata": {"totalAvailableResults": 0},
                    },
                )
            return {"data": v4mod.entity(st, plural, obj), "$metadata": {"totalAvailableResults": 1}}

        return _get

    for plural, path in V4_ROUTES.items():
        app.add_api_route(path, make_v4_list(plural), methods=["GET"], name=f"v4-list-{plural}")
        app.add_api_route(path + "/{ext_id}", make_v4_get(plural), methods=["GET"], name=f"v4-get-{plural}")

    return app


# Uvicorn entrypoint: `uvicorn nutanixsim_lab.api:app`
try:
    app = create_app()
except Exception:  # pragma: no cover - inventory missing during early scaffolding
    app = None  # type: ignore[assignment]
