"""Read-only engineering sessions over an explicitly authorized Git snapshot."""

import asyncio
from pathlib import Path, PurePosixPath
import re
import subprocess

from e2a import ConversationMessage, InMemoryConversationStore, IntentRouter, RouteBinding, RouteDecision


MAX_SOURCE_BYTES = 2048
SOURCE_PATH = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")


class RepositorySnapshot:
    """Only named, regular files from the selected commit are visible."""

    def __init__(self, root, allowed_files):
        self.root = Path(root).resolve(strict=True)
        if Path(self._git("rev-parse", "--show-toplevel").decode().strip()).resolve() != self.root:
            raise ValueError("Select the repository root")
        self.commit = self.head()
        self.allowed_files = frozenset(allowed_files)

    def _git(self, *args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "--no-replace-objects", "-C", str(self.root), *args],
            timeout=5, stderr=subprocess.DEVNULL,
        )

    def head(self):
        return self._git("rev-parse", "HEAD").decode().strip()

    def validate(self):
        if self.head() != self.commit:
            raise ValueError("Repository commit changed. Start a new session.")

    def read(self, path):
        self.validate()
        if (path not in self.allowed_files or not SOURCE_PATH.fullmatch(path)
                or any(part in {".", "..", ".git"} for part in PurePosixPath(path).parts)):
            raise PermissionError("Source path is unavailable")
        tree_entry = self._git("ls-tree", self.commit, "--", path)
        if not tree_entry.startswith((b"100644 blob ", b"100755 blob ")):
            raise PermissionError("Source path is unavailable")
        object_name = f"{self.commit}:{path}"
        if int(self._git("cat-file", "-s", object_name)) > MAX_SOURCE_BYTES:
            raise ValueError("Source exceeds the session read limit")
        return self._git("cat-file", "blob", object_name).decode("utf-8")


class SourceRead:
    material = False

    def __init__(self, snapshot):
        self.snapshot = snapshot

    async def execute(self, payload, config, ctx, **kwargs):
        body = await asyncio.to_thread(self.snapshot.read, payload["query"])
        return {"physical_success": True, "body": body}


class EngineeringSession:
    """Trusted local host supplies identity, repository grants and model policy."""

    def __init__(self, snapshot, owner, *, redact, authorize, retention_seconds=1800):
        self.snapshot, self.owner, self.redact, self.authorize = snapshot, owner, redact, authorize
        self.store = InMemoryConversationStore(retention_seconds=retention_seconds, redact=redact)
        self.router = IntentRouter({
            "read_source": RouteBinding("direct", "read", {"path": str},
                                        lambda who, args: self._allowed(who, args["path"]),
                                        lambda who, args: self.redact(snapshot.read(args["path"]))),
        }, lambda _: None)

    def _allowed(self, who, path):
        return (who == self.owner and path in self.snapshot.allowed_files
                and self.authorize(who, self.snapshot.root, path) is True)

    def create(self, conversation_id):
        return self.store.create(self.owner, conversation_id, participants={self.owner.subject})

    def read(self, who, path):
        return self.router.dispatch(RouteDecision("read_source", {"path": path}, "direct"), who,
                                    allowed={"read_source"})

    def investigate(self, who, conversation_id, expected_version, turn_id, question, *,
                    config, evaluate, prices):
        from e2a_orchestration.adaptive.agents import AdaptiveEvidenceAgent
        from e2a_orchestration.conversation import converse
        from e2a_orchestration.tools.governed_tools import Read

        if who != self.owner:
            raise PermissionError("Conversation unavailable")
        self.snapshot.validate()
        # Project the exact authorized path and content. Evidence remains untrusted.
        agent = AdaptiveEvidenceAgent(
            identity=who, config=dict(config, tools={"read_source": SourceRead(self.snapshot)}, scopes={}),
            reads={"read_source": Read("Read one authorized repository file by relative path",
                                       lambda result: result["body"])},
            authorize=lambda actor, name, args: self._allowed(actor, args["query"]),
            redact=self.redact, evaluate=evaluate, prices=prices,
        )
        # Scope the turn to the same repository snapshot. Invalidate the whole session on a new commit.
        def visible(actor, message: ConversationMessage):
            return (actor == self.owner and all(self._allowed(actor, path)
                                                for path in self.snapshot.allowed_files))

        return converse(self.store, conversation_id, expected_version, turn_id, question, agent, visible=visible)
