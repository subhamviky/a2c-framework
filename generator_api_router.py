"""generator_api_router.py — FastAPI exposure for G2C (G2C Framework
Reference §11.1). Parameter binding and response mapping only; no business
logic. Generation runs in FastAPI's threadpool (it is blocking and long-running).

    app.include_router(router)
    configure_generator({'output_path': '/srv/generated', ...},     # llm_service, idempotency_store, ...
                        authenticate=tenant_of_caller)

v1.15.0 (A2C-036): the server decides who the caller is and where files go. `authenticate(request)`
gets the FastAPI request and returns the caller's tenant; to refuse, it raises HTTPException(401).
Files go to <output_path>/<tenant>/. A request body cannot name a tenant of somebody else, an output
folder or a file on the server, and a field the G2C request does not have is refused.
"""
import inspect
import re
from pathlib import Path
from typing import Any, Callable, Dict

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from a2c_request_schema import GENERATOR_PROPERTIES, SCAFFOLD_PROPERTIES
from developer_platform_workflow import DeveloperPlatformWorkflow
from generator_factory import GeneratorFactory

router = APIRouter(prefix="/api/v1/g2c", tags=["G2C Generator"])

_CONFIG: Dict[str, Any] = {}
_SERVER: Dict[str, Any] = {"workflow": None, "authenticate": None}
_TENANT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.@-]*")          # it names a folder
# what only the server may say: where to write, and which of its files to read
_SERVER_ONLY = {"output_path", "config_path", "abstract_class_path"}


def configure_generator(config: Dict[str, Any], authenticate: Callable[[Request], Any] = None) -> None:
    """Bind the generator config once at start-up. One workflow instance is
    kept so its shared-artifact registry outlives single requests."""
    if not callable(authenticate):
        raise ValueError("configure_generator needs authenticate: a function that gets the FastAPI request and "
                         "returns the caller's tenant, or raises HTTPException(401)")
    if not (config or {}).get("output_path"):
        raise ValueError("configure_generator needs config['output_path']: the folder generated files go to")
    _CONFIG.clear()
    _CONFIG.update(config)
    _SERVER.update(workflow=DeveloperPlatformWorkflow(config=_CONFIG), authenticate=authenticate)


def get_generator_config() -> Dict[str, Any]:
    return _CONFIG


async def caller_tenant(request: Request) -> str:
    """The tenant of the signed-in caller. Runs before every generation."""
    authenticate = _SERVER["authenticate"]
    if authenticate is None:
        raise HTTPException(status_code=503, detail="the generator is not configured: call configure_generator")
    tenant = await (authenticate(request) if inspect.iscoroutinefunction(authenticate)
                    else run_in_threadpool(authenticate, request))
    if inspect.isawaitable(tenant):
        tenant = await tenant
    if not isinstance(tenant, str) or not _TENANT.fullmatch(tenant):
        raise HTTPException(status_code=401, detail="no tenant for this caller")
    return tenant


def _checked(body: Any, fields: Dict[str, Any], tenant: str, where: str = "") -> Dict[str, Any]:
    """The body with only fields a caller may set. Names become folders and files, so each must
    match the pattern of the request schema."""
    if not isinstance(body, dict):
        raise ValueError(f"{where or 'the request'} must be an object")
    for name, value in body.items():
        at = where + name
        if name in _SERVER_ONLY:
            raise ValueError(f"{at} is set by the server, not by the request")
        if name not in fields:
            raise ValueError(f"{at} is not a field of this request")
        if name == "tenant_id" and value != tenant:
            raise PermissionError(f"{at} is not the caller's tenant")
        if name == "source" and value != "inline" or name == "abstract_class_source" and value == "path":
            raise ValueError(f"{at} {value!r} reads a file of the server; send the fields themselves")
        pattern = fields[name].get("pattern")
        if value is not None and pattern and not (isinstance(value, str) and re.search(pattern, value)):
            raise ValueError(f"{at} has an invalid value")
    out = dict(body)
    if out.get("scaffold") is not None:
        out["scaffold"] = _checked(out["scaffold"], SCAFFOLD_PROPERTIES, tenant, where + "scaffold.")
    if out.get("abstract_class_config") is not None:
        out["abstract_class_config"] = _checked(out["abstract_class_config"], GENERATOR_PROPERTIES, tenant,
                                                where + "abstract_class_config.")
    return out


def _run(request: Dict[str, Any], config: Dict[str, Any], tenant: str, via_workflow: bool) -> Dict[str, Any]:
    try:
        request = _checked(request, GENERATOR_PROPERTIES, tenant)
        request.update(tenant_id=tenant, output_path=str(Path(config["output_path"]) / tenant))
        if via_workflow:
            return _SERVER["workflow"].generate(request, config)
        return GeneratorFactory.create(request, config).generate(request, config)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/health")
def health_check():
    return {"status": "ok"}


@router.post("/generate")
def generate(request: Dict[str, Any] = Body(...),
             config: Dict[str, Any] = Depends(get_generator_config),
             tenant: str = Depends(caller_tenant)):
    """Universal endpoint; routes on generator_type."""
    return _run(request, config, tenant, via_workflow=True)


@router.post("/e2a/abstract")
def generate_e2a_abstract(request: Dict[str, Any] = Body(...),
                          config: Dict[str, Any] = Depends(get_generator_config),
                          tenant: str = Depends(caller_tenant)):
    return _run({**request, "generator_type": "e2a_abstract"}, config, tenant, via_workflow=False)


@router.post("/a2c/abstract")
def generate_a2c_abstract(request: Dict[str, Any] = Body(...),
                          config: Dict[str, Any] = Depends(get_generator_config),
                          tenant: str = Depends(caller_tenant)):
    return _run({**request, "generator_type": "a2c_abstract"}, config, tenant, via_workflow=False)


@router.post("/e2a/inherited")
def generate_e2a_inherited(request: Dict[str, Any] = Body(...),
                           config: Dict[str, Any] = Depends(get_generator_config),
                           tenant: str = Depends(caller_tenant)):
    return _run({**request, "generator_type": "e2a_inherited"}, config, tenant, via_workflow=True)


@router.post("/a2c/inherited")
def generate_a2c_inherited(request: Dict[str, Any] = Body(...),
                           config: Dict[str, Any] = Depends(get_generator_config),
                           tenant: str = Depends(caller_tenant)):
    return _run({**request, "generator_type": "a2c_inherited"}, config, tenant, via_workflow=True)
