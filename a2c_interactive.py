"""Read-only engineering sessions over an explicitly authorized Git snapshot."""

import asyncio
from collections import deque
import json
from hashlib import sha256
from threading import Lock, RLock
from pathlib import Path
import re
import subprocess

from e2a import (BaseAgent, CapabilityReadTool, CapabilityRegistry, CapabilityRoute, CapabilitySpec,
                 ConversationMessage, ImplementationBinding, InMemoryConversationStore, IntentRouter,
                 LocalAgentDelegate, LocalAgentExecutor, RequestContext, RouteDecision, ToolDenied)
from pydantic import BaseModel, ConfigDict, Field


MAX_SOURCE_BYTES = 2048
CHANGE_ID = re.compile(r"chg-[0-9a-f]{8}")
PROJECT_PATH = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
SOURCE_PATH = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")



def _source_path(path):
    return (isinstance(path, str) and SOURCE_PATH.fullmatch(path)
            and not any(part in {".", "..", ".git"} for part in path.split("/")))


class RepositorySnapshot:
    """Only named, regular files from the selected commit are visible."""

    def __init__(self, root, allowed_files):
        self.root = Path(root).resolve(strict=True)
        if Path(self._git("rev-parse", "--show-toplevel").decode().strip()).resolve() != self.root:
            raise ValueError("Select the repository root")
        self.commit = self.head()
        self.allowed_files = frozenset(path for path in allowed_files if _source_path(path))

    def _git(self, *args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "--no-replace-objects", "--literal-pathspecs", "-C", str(self.root), *args],
            timeout=5, stderr=subprocess.DEVNULL,
        )

    def head(self):
        return self._git("rev-parse", "HEAD").decode().strip()

    def validate(self):
        if self.head() != self.commit:
            raise ValueError("Repository commit changed. Start a new session.")

    def read(self, path):
        self.validate()
        if not _source_path(path) or path not in self.allowed_files:
            raise PermissionError("Source path is unavailable")
        tree_entry = self._git("ls-tree", self.commit, "--", path)
        if not tree_entry.startswith((b"100644 blob ", b"100755 blob ")):
            raise PermissionError("Source path is unavailable")
        object_name = f"{self.commit}:{path}"
        if int(self._git("cat-file", "-s", object_name)) > MAX_SOURCE_BYTES:
            raise ValueError("Source exceeds the session read limit")
        return self._git("cat-file", "blob", object_name).decode("utf-8")


class SpecificationDraft:
    """A versioned in-memory proposal based on an approved Git document."""

    def __init__(self, source, path, *, start_version=0):
        document = json.loads(source)
        if type(document) is not dict or type(document.get("requirements")) is not list:
            raise ValueError("Expected a specification object with a requirements list")
        seen = set()
        for requirement in document["requirements"]:
            if (type(requirement) is not dict or not isinstance(requirement.get("id"), str)
                    or not requirement["id"].strip() or requirement["id"] in seen
                    or not isinstance(requirement.get("text"), str)):
                raise ValueError("Requirements need unique IDs and text")
            seen.add(requirement["id"])
        if not seen:
            raise ValueError("Specification has no requirements")
        self.path = path
        self.base_sha256 = sha256(source.encode("utf-8")).hexdigest()
        self._document = document
        self._version = start_version
        self._lock = Lock()

    def _report(self, affected=()):
        return {
            "status": "proposed", "path": self.path, "base_sha256": self.base_sha256,
            "version": self._version, "affected": list(affected),
            "specification": json.loads(json.dumps(self._document)),
        }

    def read(self):
        with self._lock:
            return self._report()

    def refine(self, expected_version, requirement_id, text):
        if (type(expected_version) is not int or not isinstance(requirement_id, str)
                or not isinstance(text, str) or not text.strip() or len(text.encode("utf-8")) > 1024):
            raise ValueError("Expected a version, requirement ID and bounded replacement text")
        with self._lock:
            if expected_version != self._version:
                raise ValueError("Specification version changed")
            for requirement in self._document["requirements"]:
                if requirement["id"] == requirement_id:
                    if requirement["text"] == text:
                        return self._report()
                    requirement["text"] = text
                    self._version += 1
                    return self._report((requirement_id,))
            raise ValueError("Unknown requirement ID")


class SourceRead:
    material = False

    def __init__(self, snapshot):
        self.snapshot = snapshot

    async def execute(self, payload, config, ctx, **kwargs):
        body = await asyncio.to_thread(self.snapshot.read, payload["query"])
        return {"physical_success": True, "body": body}


class RepositoryReadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=256)


class RepositoryReadOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


_SOURCE_WORKERS = LocalAgentExecutor(max_workers=2)


class RepositorySourceSpecialist(BaseAgent):
    """Read one file using the same snapshot and grants as direct investigation."""

    def _prepare(self, state, ctx, io_read):
        result = io_read.call("snapshot_source", state["arguments"])
        if not result["physical_success"]:
            raise ToolDenied("repository evidence unavailable")
        state["response"] = result["body"]

    def _build_messages(self, state, ctx):
        return None


def _repository_capability(snapshot, identity, authorize, specialist, *, capability_name="read_source",
                           redact=None):
    reader = SourceRead(snapshot)

    async def direct(args, ctx):
        result = await reader.execute(args.model_dump(), {}, ctx)
        return {"text": result["body"] if redact is None else redact(result["body"])}

    def binding(name, handler, priority, *, kind="service"):
        return ImplementationBinding(f"engineering.{name}", 1, (1,), kind, "local", "read", priority,
                                     handler, authorize, cost_micros=0)

    description = ("Read one committed specification by its authorized relative path."
                   if capability_name == "read_spec" else "Read one authorized repository file by relative path.")

    def spec(name, bindings):
        return CapabilitySpec(f"engineering.{name}", 1, description,
                              RepositoryReadInput, RepositoryReadOutput, "read", authorize, bindings)

    candidates = [binding("direct_source", direct, 10)]
    if specialist:
        leaf = spec("snapshot_source", (binding("snapshot_source", direct, 0),))
        tool = CapabilityReadTool(CapabilityRegistry([leaf]), leaf.capability_id, leaf.version,
                                  identity=identity, granted_implementations={"engineering.snapshot_source"})
        delegate = LocalAgentDelegate(
            _SOURCE_WORKERS, RepositorySourceSpecialist, lambda response: response,
            config={"tools": {"snapshot_source": tool}}, granted_tools={"snapshot_source"},
        )
        candidates.append(binding("source_specialist", delegate, 0, kind="agent"))
    return spec(capability_name, tuple(candidates))


def _repository_read(snapshot, identity, authorize, specialist, *, capability_name="read_source"):
    from e2a_orchestration.tools.governed_tools import LogicalRead

    capability = _repository_capability(snapshot, identity, authorize, specialist, capability_name=capability_name)
    return LogicalRead(CapabilityRegistry([capability]), capability.capability_id, capability.version,
                       frozenset(candidate.implementation_id for candidate in capability.implementations),
                       lambda body: body["text"])


class EngineeringSession:
    """Trusted local host supplies identity, repository grants and model policy."""

    def __init__(self, snapshot, owner, *, redact, authorize, retention_seconds=1800,
                 allowed_changes=(), specialist_reads=False, allowed_specs=()):
        self.snapshot, self.owner, self.redact, self.authorize = snapshot, owner, redact, authorize
        self.allowed_changes = frozenset(allowed_changes)
        self.specialist_reads = specialist_reads
        self.allowed_specs = frozenset(allowed_specs)
        if not self.allowed_specs <= snapshot.allowed_files:
            raise ValueError("specification grants must belong to the authorized snapshot")
        self.specifications = {}
        self._lock = RLock()
        self._history = {}
        self._next_draft_version = {}
        self.store = InMemoryConversationStore(retention_seconds=retention_seconds, redact=redact)

    def _allowed(self, who, path):
        return (who == self.owner and path in self.snapshot.allowed_files
                and self.authorize(who, self.snapshot.root, path) is True)

    def create(self, conversation_id):
        with self._lock:
            return self.store.create(self.owner, conversation_id, participants={self.owner.subject})

    def refresh(self, who):
        """Pin the current HEAD after comparing all granted evidence paths."""
        if who != self.owner:
            raise PermissionError("Session unavailable")
        with self._lock:
            previous = self.snapshot
            if not all(self._allowed(who, path) for path in previous.allowed_files):
                raise PermissionError("Repository evidence unavailable")
            current = RepositorySnapshot(previous.root, previous.allowed_files)
            changed = [
                path for path in sorted(previous.allowed_files)
                if previous._git("ls-tree", previous.commit, "--", path)
                != current._git("ls-tree", current.commit, "--", path)
            ]
            current.validate()
            if changed:
                # The existing conversation helper stores dialogue without per-answer dependencies.
                # Any change in visible evidence invalidates the whole previous evidence context.
                self._history.clear()
                for path, draft in self.specifications.items():
                    self._next_draft_version[path] = draft.read()["version"] + 1
                self.specifications.clear()
            self.snapshot = current
            return {
                "commit": current.commit, "retained_context": not changed,
                "changed_evidence_count": len(changed),
            }

    def read(self, who, path):
        with self._lock:
            if type(path) is not str:
                raise ValueError("Expected a source path")
            if who != self.owner:
                raise PermissionError("Repository evidence unavailable")
            capability = _repository_capability(
                self.snapshot, who, lambda identity, args: self._allowed(identity, args.query),
                False, redact=self.redact,
            )
            capability_id, version = capability.capability_id, capability.version
            router = IntentRouter({capability_id: CapabilityRoute(version)}, lambda _: None,
                                  capabilities=CapabilityRegistry([capability]))
            result = router.dispatch(
                RouteDecision(capability_id, {"query": path}, "direct", capability_version=version),
                who, allowed={capability_id}, ctx=RequestContext.begin(tenant_id=who.tenant_id),
                granted_implementations={"engineering.direct_source"},
            )
            if result["status"] == "COMPLETED":
                return result["body"]["text"]
            if result["status"] == "FAILED":
                self.snapshot.validate()
                raise ValueError("Unable to read source within the session limits")
            raise PermissionError("Repository evidence unavailable")

    def specification(self, who, path):
        with self._lock:
            if not self._allowed(who, path):
                raise PermissionError("Specification unavailable")
            self.snapshot.validate()
            if path not in self.specifications:
                source = self.snapshot.read(path)
                if self.redact(source) != source:
                    raise PermissionError("Specification cannot be shown under the current redaction policy")
                self.specifications[path] = SpecificationDraft(
                    source, path, start_version=self._next_draft_version.get(path, 0))
            return self.specifications[path].read()

    def refine_specification(self, who, path, expected_version, requirement_id, text):
        with self._lock:
            self.specification(who, path)
            if isinstance(text, str) and self.redact(text) != text:
                raise PermissionError("Proposed requirement contains redacted content")
            return self.specifications[path].refine(expected_version, requirement_id, text)

    def change_status(self, who, project, change_id):
        """Read only explicitly granted change records at a fixed local branch tip."""
        if not PROJECT_PATH.fullmatch(project) or not CHANGE_ID.fullmatch(change_id):
            raise ValueError("Expected a project name and a change ID")
        path = f"{project}/.a2c/changes/{change_id}.json"
        if (who != self.owner or path not in self.allowed_changes
                or self.authorize(who, self.snapshot.root, path) is not True):
            raise PermissionError("Change status unavailable")
        branch = f"refs/heads/aidlc-change/{project}/{change_id}"
        result = {"change_id": change_id, "status": "unresolved"}
        git = self.snapshot._git
        try:
            commit = git("rev-parse", "--verify", branch).decode().strip()
            # A branch can exist before a run commits its provenance. Do not replay it.
            entry = git("ls-tree", commit, "--", path)
            if not entry.startswith(b"100644 blob "):
                return result
            if int(git("cat-file", "-s", f"{commit}:{path}")) > 65536:
                return result
            record = json.loads(git("cat-file", "blob", f"{commit}:{path}"))
            if type(record) is not dict or record.get("id") != change_id:
                return result
            parents = git("rev-list", "--parents", "-n", "1", commit).decode().split()
            if parents != [commit, record.get("base_commit")]:
                return result
            verification = record.get("verification")
            checks = verification.get("checks") if isinstance(verification, dict) else None
            if not isinstance(checks, dict) or not checks:
                return result
            # Expose fixed summary fields only. The record may contain untrusted text.
            return {**result, "status": "committed", "commit": commit,
                    "checks_passed": sum(value == "passed" for value in checks.values()),
                    "checks_total": len(checks)}
        except (subprocess.CalledProcessError, UnicodeError, ValueError):
            return result

    def investigate(self, who, conversation_id, expected_version, turn_id, question, *,
                    config, evaluate, prices):
        with self._lock:
            from e2a_orchestration.adaptive.agents import AdaptiveEvidenceAgent
            from e2a_orchestration.conversation import converse

            if who != self.owner:
                raise PermissionError("Conversation unavailable")
            self.snapshot.validate()
            def may_read(actor, args):
                return self._allowed(actor, args.query)

            def may_read_spec(actor, args):
                return args.query in self.allowed_specs and may_read(actor, args)

            reads = {"read_source": _repository_read(self.snapshot, who, may_read, self.specialist_reads)}
            if self.allowed_specs:
                reads["read_spec"] = _repository_read(self.snapshot, who, may_read_spec, False,
                                                      capability_name="read_spec")
            agent = AdaptiveEvidenceAgent(
                identity=who, config=dict(config, tools={}, scopes={}), reads=reads,
                authorize=lambda actor, name, args: self._allowed(actor, args["query"]),
                redact=self.redact, evaluate=evaluate, prices=prices, reuse_prepared_answer=True,
            )
            history = self._history.get(conversation_id, ())

            def visible(actor, message: ConversationMessage):
                return (message.message_id in history
                        and all(self._allowed(actor, path) for path in self.snapshot.allowed_files))

            result = converse(self.store, conversation_id, expected_version, turn_id,
                              question, agent, visible=visible)
            if result.verified:
                self._history.setdefault(conversation_id, deque(maxlen=4)).append(turn_id)
            return result


def build_parser():
    """aidlc-session's options (v1.12.0: a function, so a2c_request_schema can describe them)."""
    import argparse

    parser = argparse.ArgumentParser(prog="aidlc-session", description=main.__doc__)
    parser.add_argument("repository")
    parser.add_argument("--allow", action="append", required=True, metavar="PATH",
                        help="Grant reads of this committed repository-relative file")
    parser.add_argument("--allow-spec", action="append", default=[], metavar="PATH",
                        help="Grant deterministic reads of a committed specification")
    parser.add_argument("--allow-change", action="append", default=[], metavar="PROJECT:CHANGE_ID",
                        help="Grant read-only access to this local change record")
    parser.add_argument("--specialist-reads", action="store_true",
                        help="Delegate adaptive snapshot reads to the bounded local specialist")
    parser.add_argument("--policy-factory", metavar="MODULE:CALLABLE",
                        help="Trusted local factory for redact, config, evaluate and prices")
    return parser


def main(argv=None):
    """Start a local, single-user session over a committed snapshot."""
    from getpass import getuser
    from importlib import import_module
    import sys
    from uuid import uuid4

    from e2a import ConversationConflict, Identity

    parser = build_parser()
    args = parser.parse_args(argv)
    owner = Identity("local", getuser())
    change_paths = set()
    for grant in args.allow_change:
        project, _, change_id = grant.partition(":")
        if not PROJECT_PATH.fullmatch(project) or not CHANGE_ID.fullmatch(change_id):
            parser.error("--allow-change needs PROJECT:CHANGE_ID")
        change_paths.add(f"{project}/.a2c/changes/{change_id}.json")
    snapshot = RepositorySnapshot(args.repository, [*args.allow, *args.allow_spec])
    policy = {}
    if args.policy_factory:
        module, sep, name = args.policy_factory.partition(":")
        if not sep or not module or not name:
            parser.error("--policy-factory needs MODULE:CALLABLE")
        policy = getattr(import_module(module), name)()
    redact = policy.get("redact", lambda _: "[source withheld without a redactor]")
    session = EngineeringSession(snapshot, owner, redact=redact,
                                 authorize=lambda who, root, path: root == snapshot.root,
                                 allowed_changes=change_paths, specialist_reads=args.specialist_reads, allowed_specs=args.allow_spec)
    conversation_id = uuid4().hex
    session.create(conversation_id)
    version = 0
    print(json.dumps({"commit": snapshot.commit, "conversation_id": conversation_id}))
    for line in sys.stdin:
        request = line.strip()
        if not request:
            continue
        if request == "/quit":
            break
        try:
            if request == "/refresh":
                output = session.refresh(owner)
            elif request.startswith("/read "):
                output = {"text": session.read(owner, request[6:].strip()), "version": version}
            elif request.startswith("/status "):
                fields = request.split()
                if len(fields) != 3:
                    raise ValueError("Expected /status PROJECT CHANGE_ID")
                output = session.change_status(owner, fields[1], fields[2])
            elif request.startswith("/spec "):
                output = session.specification(owner, request[6:].strip())
            elif request.startswith("/refine "):
                change = json.loads(request[8:])
                if type(change) is not dict or set(change) != {"path", "version", "id", "text"}:
                    raise ValueError("Refinement requires path, version, id and text")
                if not isinstance(change["path"], str):
                    raise ValueError("Expected a specification path")
                output = session.refine_specification(owner, change["path"], change["version"],
                                                      change["id"], change["text"])
            elif not policy:
                output = {"error": "Investigation requires an explicit trusted policy factory"}
            else:
                # a turn that ended with an error has moved the version
                version = session.store.load(owner, conversation_id).version
                application_policy = {key: policy[key] for key in ("config", "evaluate", "prices")}
                answer = session.investigate(owner, conversation_id, version, uuid4().hex,
                                             request, **application_policy)
                version = answer.version
                output = {"text": answer.text, "version": version, "verified": answer.verified}
        except (PermissionError, ValueError, ConversationConflict, subprocess.SubprocessError) as exc:
            output = {"error": str(exc)}
        print(json.dumps(output))
    return 0
