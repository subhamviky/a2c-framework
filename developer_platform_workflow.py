"""developer_platform_workflow.py — G2C top-level orchestrator (G2C Framework
Reference §10.2, §17).

DeveloperPlatformWorkflow(config).generate(request, config) -> GeneratorResult

  * One entry point for all four generator types. For inherited types the
    chain (abstract class first when abstract_class_source='generate', then
    P0 when request['scaffold'] is set, then the inherited class) runs inside
    the inherited generator after its claim, so a replay of a settled
    generator_key is the idempotent no-op: the stored result, no model call,
    no scaffold.
  * The result is a flat GeneratorResult (success, status, generator_key,
    generated_files, abstract_class_path, abstract_class_generated_fresh,
    scaffold_result incl. dev_request, critic_report, ...).
  * Shared abstract classes carry a compare-and-set ownership record.
    compensate() removes an abstract class only if this request generated it
    fresh and no other generator_key references it; one loaded from 'path'
    or 'package' is never removed. With the file it frees the claims that
    vouch for it, so the next order generates it again (A2C-035). A file that
    somebody changed is kept and named in the result.
"""
import os
from pathlib import Path

from a2c_generated import as_generated
from generator_factory import GeneratorFactory
import generator_templates as T
from a2c_concurrency import InMemoryArtifactRegistry, register_artifact, release_artifact

INHERITED = ("e2a_inherited", "a2c_inherited")


class DeveloperPlatformWorkflow:

    def __init__(self, config: dict = None, artifact_registry=None):
        self.config = config or {}
        self.artifact_registry = (artifact_registry or self.config.get('artifact_registry')
                                  or InMemoryArtifactRegistry())
        # by the request's own result, not "the last one": two requests on one object must not share a claim
        # store. The key has the base class file too: one order into two folders has one generator_key
        self._configs_by_result = {}

    def generate(self, request: dict, config: dict = None) -> dict:
        config = config if config is not None else self.config
        request = dict(request or {})
        if request.get("generator_type") in INHERITED:
            request.setdefault("abstract_class_source", "generate")
        result = GeneratorFactory.create(request, config).generate(request, config)
        if result.get("generator_key"):
            self._configs_by_result[self._result_key(result)] = config
        if result.get("success") and request.get("generator_type") in INHERITED:
            fresh = bool(result.get("abstract_class_generated_fresh"))
            for key in ("e2a_abstract_class_path", "abstract_class_path"):
                path = result.get(key)
                if path:
                    register_artifact(self.artifact_registry, path, result["generator_key"],
                                      created_fresh=fresh)
        return result

    def compensate(self, request: dict, result: dict, config: dict = None) -> dict:
        """Saga compensation for one request: release this request's
        references and delete an abstract class only where the registry says
        this caller may (creator, last reference, not already deleted).
        config (default: the one generate() got for this result,
        else the constructor's) names the claim store.
        The claims of the deleted files, and this request's own, are freed.
        'kept' says why a file that could be deleted was not: {path: reason}."""
        output = result.get("output", result)       # accepts the older wrapped shape
        key = output.get("generator_key")
        paths = [p for p in (output.get("abstract_class_path") or request.get("abstract_class_path"),
                             output.get("e2a_abstract_class_path")) if p]
        if not key or not paths:
            return {"released": False, "removed": False, "path": paths[0] if paths else None}
        config = config if config is not None else self._configs_by_result.get(self._result_key(output), self.config)
        store = config.get("idempotency_store")
        tenant_id = request.get("tenant_id") or config.get("tenant_id")
        free = getattr(store, "release", None)
        claims, own = self._claims(request, config) if store is not None else ({}, set())
        removed, may, kept = [], [], {}
        for path in paths:
            ok = release_artifact(self.artifact_registry, path, key)
            may.append(ok)
            if not (ok and os.path.isfile(path)):
                continue
            if not as_generated(path):
                kept[path] = "changed after it was generated (or it has no record)"
            elif store is not None and not callable(free):
                kept[path] = "the claim store has no release(): without the file, its claim would block every later order"
            else:
                os.remove(path)
                removed.append(path)
                if str(Path(path).resolve()) in claims:
                    free(claims[str(Path(path).resolve())], tenant_id=tenant_id)
        if removed and store is not None:
            for claim in own | {f"g2c:{key}"}:       # or this order would be replayed without its base class
                free(claim, tenant_id=tenant_id)
        return {"released": True, "removed": bool(removed), "removed_paths": removed,
                "may_delete": any(may), "path": paths[0], "kept": kept}

    @staticmethod
    def _result_key(result):
        return result["generator_key"], result.get("abstract_class_path"), result.get("e2a_abstract_class_path")

    @staticmethod
    def _claims(request, config):
        """({path of a foundation file: its claim}, {the claim of this request})."""
        if request.get("generator_type") not in INHERITED or not (request.get("runtime") and request.get("output_path")):
            return {}, set()
        generator = GeneratorFactory.create(request, config)
        claims = {}
        for gen_cls, sub in generator.foundation_orders(request, config):
            file = Path(sub["output_path"]) / T.ABSTRACT_FILES[sub["generator_type"]][sub["runtime"]]
            claims[str(file.resolve())] = f"g2c:{gen_cls(config)._generator_key(sub)}"
        return claims, {f"g2c:{generator._generator_key(request)}"}
