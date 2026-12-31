"""aidlc-change: change existing code from a prompt or a command (A2C v1.5, hub design note AD-01).

    aidlc-change --project services/o2c-agent-service \\
        --prompt "Refuse orders above the customer's credit limit, with reason CREDIT_LIMIT" \\
        [--target src/pkg/agents/order_agent.py::OrderAgent._evaluate_output] [--kind feature] \\
        [--llm profile:<name> | replay:<answers.json>] [--yes] [--signoff] [--pr] [--allow-infra]

  0. Identify  the developer (a2c_provenance); refuse if unknown; clean tree; the base commit
  1. Locate    index the project's Python code: classes, methods, which methods E2A owns
               (from E2A's own conformance data); rank them against the prompt
  2. Plan      the model proposes targets, kind, subject, changelog line; a declaration change
               (a new agent, tool, contract, setting, dependency) is refused here: declare it in
               the request and regenerate (C-02), then change the logic. The developer confirms
  3. Edit      the model answers with structured edits, only inside the plan and only where a
               developer could edit by hand: never a framework-owned method, never .a2c/, never
               pyproject/pom, Terraform/CI/Dockerfiles and agent rule files only with --allow-infra. An edit defines its own
               region and new names, nothing that exists already; other files are replaced as a whole
  4. Verify    compile, E2A conformance (no new findings), secret scan, the A2C critic's
               concurrency checks, the project's tests; failures go back to the model (3 tries)
  5. Record    version, changelog, manifest origins, change record, audit event
  6. Commit    on aidlc-change/<project>/<change-id>, authored by the developer; --pr opens the pull request

If verification still fails, or the run is interrupted, nothing is committed: the files are restored
byte for byte and the branch is removed. After failed checks the last attempt is left as
aidlc-change.patch with aidlc-change-report.json for the developer. When only the commit fails (a hook
refuses it, for example), the finished edits stay on the run's branch.

The model is bound through E2A: `profile:<name>` (e2a.bindings, any provider profile) or
`replay:<file>` (recorded answers, for tests and for re-running a reviewed session offline).
`--record <file>` saves a live session's answers for replay. Python projects since v1.5.0;
Java projects (Maven, e2a-java) since v1.5.1: members of a class are the regions, the methods
e2a-java declares `final` are owned, and Maven compiles and tests the change; without Maven the run is
refused before the model is asked.
"""
import argparse
import ast
import datetime as dt
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import tomllib
from contextlib import nullcontext
from tempfile import TemporaryDirectory
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import a2c_change_java as J
from a2c_concurrency import run_coro_sync
from a2c_convention import CONVENTION_FILE, Convention, ConventionError, load_convention, rules_prompt
from a2c_convention_check import TEST_FILE, check_sources, project_classes
from a2c_provenance import (CHANGES, KINDS, MANIFEST, Git, ProvenanceError, abandon_run, audit_event, commit_text,
                            emit_audit, file_hash, finish_run, redact, redact_all, secret_values, sha256, start_run)
from e2a.release import SECRET_PATTERNS

__all__ = ['ChangeError', 'Region', 'CodeIndex', 'Edit', 'apply_edits', 'check_edit', 'main', 'change',
           'replay_llm', 'MAX_ATTEMPTS']

MAX_ATTEMPTS = 3
SKIP_DIRS = {'.git', '.venv', 'venv', 'node_modules', 'target', '.terraform', '__pycache__', '.a2c',
             '.pytest_cache', 'build', 'dist', '.aidlc'}
BUILD_OUTPUT = SKIP_DIRS - {'.git', '.a2c', '.aidlc'}
# Protected files, in one place for aidlc-change and aidlc-verify. A list of names is never complete: review stays.
# Files a pipeline system reads. A folder may also be a link, which has no slash behind its name.
_PIPELINE = (r'(?:\.github|\.gitlab|\.circleci|\.buildkite|\.azuredevops|\.?azure-pipelines)(?:/|$)|CODEOWNERS$|'
             r'(?:[^/]*\.)?gitlab-ci[^/]*\.ya?ml$|Jenkinsfile(?:\.[^/]*)?$|\.?azure-pipelines[^/]*\.ya?ml$|'
             r'buildspec[^/]*\.ya?ml$|cloudbuild[^/]*\.(?:ya?ml|json)$|bitbucket-pipelines\.ya?ml$|'
             r'\.travis\.ya?ml$|\.drone\.ya?ml$')
PIPELINE = re.compile(rf'(?i)(^|/)(?:{_PIPELINE})')
INFRA = re.compile(rf'(?i)(^|/)(?:{_PIPELINE}|infra/|'
                   r'(?:[^/]+\.)?(?:Dockerfile|Containerfile)$|(?:Dockerfile|Containerfile)[^/]*$|'
                   r'(?:docker-|podman-)compose[^/]*$|compose(?:\.[^/]+)?\.ya?ml$|'
                   r'[^/]+\.(?:tf|tofu)(?:\.json)?$|[^/]+\.tfvars(?:\.json)?$|\.terraform\.lock\.hcl$|terragrunt\.hcl$)')
# What a coding agent or an editor reads on its own: rules it follows, and settings that can start programs (A2C-081)
AGENT_FILES = re.compile(r'(?i)(^|/)(?:'
                         r'(?:\.claude|\.claude-plugin|\.codex|\.agents|\.cursor|\.gemini|\.windsurf|\.clinerules|\.roo|'
                         r'\.continue|\.kiro|\.junie|\.amazonq|\.opencode|\.vscode|\.devcontainer)(?:/|$)|'
                         r'(?:AGENTS|CLAUDE|GEMINI)(?:\.(?:local|override))?\.md$|\.mcp\.json$|\.devcontainer\.json$|'
                         r'opencode\.jsonc?$|\.aider[^/]*$|\.(?:cursorrules|cursorignore|windsurfrules|roomodes|roorules|goosehints)$|'
                         r'\.github/(?:copilot-[^/]+$|(?:instructions|agents|prompts|chatmodes|skills|hooks)(?:/|$)))')
FORBIDDEN = re.compile(r'(^|/)(\.a2c/|\.env[^/]*$|\.git/)')
DEPENDENCIES = re.compile(r'(?i)(^|/)(pyproject\.toml|pom\.xml|setup\.(?:py|cfg)|poetry\.lock|uv\.lock|pdm\.lock|'
                          r'Pipfile(?:\.lock)?|(?:[^/]*[-_.])?(?:requirements|constraints)[^/]*\.(?:txt|in)|'
                          r'(?:requirements|constraints)/[^/]+\.(?:txt|in)|package(?:-lock)?\.json|yarn\.lock|'
                          r'pnpm-lock\.yaml|go\.(?:mod|sum)|(?:build|settings)\.gradle(?:\.kts)?|gradle\.lockfile)$')
CHANGELOG = re.compile(r'(^|/)CHANGELOG\.md$')
WHOLE_FILE = '<file>'             # the one region of a file that is neither Python nor Java
CHANGE_KINDS = [k for k in KINDS if k not in ('create', 'upgrade')]

PLAN_SYSTEM = """You are the A2C change planner for an E2A service. You receive a developer's change request, \
the candidate code regions of the project, and the rules. Answer with ONE JSON object and nothing else:
{"summary": str, "kind": "feature"|"fix"|"refactor"|"breaking", "subject": str (a conventional-commit \
subject, e.g. "feat(order-agent): refuse orders above the credit limit"), "body": str (what changes and why, \
for the commit message), "changelog": str (one line for CHANGELOG.md, written for its readers), \
"targets": [{"file": str, "region": str, "why": str}], "new_files": [str], "declaration_changes": [str]}.
Rules: a region is "Class.method", "function", "Class" (to add a method to it) or "<module>" (to append to \
a Python file). In Java a region is "Type.method" or "Type" (nested types: "Outer.Inner.method"). \
In every other file (README.md, YAML, JSON, SQL...) the only region is "<file>": the edit replaces the whole file, \
so plan it only when the whole file is meant. Every member that changes is a target of its own. Never target a method marked framework-owned. List in declaration_changes anything that needs a \
new agent, tool, contract, setting or dependency: those are declared in the request, not edited."""

EDIT_SYSTEM = """You are the A2C change implementer for an E2A service. Implement the approved plan. Answer \
with ONE JSON object and nothing else: {"edits": [{"op": "replace"|"add"|"create", "file": str, \
"region": str, "code": str}]}.
- replace: "code" is the complete new definition of the region ("Class.method" or "function"), with its \
decorators and docstring.
- add: "code" is one or more new methods (region "Class") or new top-level code (region "<module>").
- "code" may also bring a helper, an import or a constant when its name is new there. It must not define any \
other name that exists already. Write a member alone, without its class around it.
- In a file that is neither Python nor Java only replace with region "<file>" is possible: "code" is the complete \
new content of the file, with everything that must stay. Add is refused there.
- create: a new file from the plan's new_files; "code" is the whole file.
- In Java, "code" is the whole member: its Javadoc, annotations (@Override), signature and body; an \
added method goes inside the type. Java has no "<module>" region.
Write only inside the plan. Never define or override a framework-owned method. Keep the project's style; add \
or update tests for the behaviour you change."""


class ChangeError(RuntimeError):
    """The change cannot be made as asked (refused before anything is written)."""


# ------------------------------------------------------------------ 1. the code index
@dataclass
class Region:
    file: str                 # relative to the project
    name: str                 # Class.method | function | Class
    kind: str                 # method | function | class
    lineno: int
    end_lineno: int
    owned: bool = False       # framework-owned: never edited
    doc: str = ''
    bases: List[str] = field(default_factory=list)

    def ref(self) -> str:
        return f'{self.file}::{self.name}'


def _framework_owned() -> Dict[str, Set[str]]:
    """E2A class name -> methods a subclass must not define (E2A's own conformance data)."""
    from e2a import conformance
    return {name: set(fc.owned) | set(fc.private) for name, fc in conformance._framework_classes().items()}


class CodeIndex:
    lang = 'python'

    def __init__(self, project: Path) -> None:
        self.project = Path(project)
        self.regions: Dict[str, Region] = {}
        self.files: List[str] = []
        self._owned = _framework_owned()
        self._build()

    def _py_files(self):
        for path in sorted(self.project.rglob('*.py')):
            rel = path.relative_to(self.project)
            if not (SKIP_DIRS & set(rel.parts)):
                yield path, rel.as_posix()

    def _build(self) -> None:
        from e2a import conformance
        classes: Dict[str, Tuple[str, ast.ClassDef, Dict[str, str]]] = {}
        for path, rel in self._py_files():
            self.files.append(rel)
            try:
                tree = ast.parse(path.read_text(encoding='utf-8'))
            except SyntaxError:
                continue
            aliases = conformance._framework_aliases(tree, self._owned)
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self._add(Region(rel, node.name, 'function', _first(node), node.end_lineno,
                                     doc=(ast.get_docstring(node) or '').split('\n')[0]))
                elif isinstance(node, ast.ClassDef):
                    classes[node.name] = (rel, node, aliases)
        for cname, (rel, node, aliases) in classes.items():
            owned = self._owned_for(cname, classes)
            bases = [conformance._base_name(b) for b in node.bases]
            self._add(Region(rel, cname, 'class', _first(node), node.end_lineno,
                             doc=(ast.get_docstring(node) or '').split('\n')[0], bases=bases))
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self._add(Region(rel, f'{cname}.{item.name}', 'method', _first(item), item.end_lineno,
                                     owned=item.name in owned,
                                     doc=(ast.get_docstring(item) or '').split('\n')[0]))

    def _owned_for(self, cname: str, classes, seen=None) -> Set[str]:
        """Methods owned by any E2A class this class inherits from, through project classes too."""
        seen = seen or set()
        if cname in seen or cname not in classes:
            return set()
        seen.add(cname)
        from e2a import conformance
        rel, node, aliases = classes[cname]
        owned: Set[str] = set()
        for base in node.bases:
            name = conformance._base_name(base)
            if name in aliases and aliases[name] in self._owned:
                owned |= self._owned[aliases[name]]
            owned |= self._owned_for(name, classes, seen)
        return owned

    def _add(self, region: Region) -> None:
        self.regions[region.ref()] = region

    def owned_methods(self, file: str, cls: str) -> Set[str]:
        return {r.name.split('.', 1)[1] for r in self.regions.values()
                if r.file == file and r.kind == 'method' and r.name.startswith(cls + '.') and r.owned}

    def class_owned(self, file: str, cls: str) -> Set[str]:
        """Every framework-owned name for a class (including the ones it does not define)."""
        classes = {}
        for path, rel in self._py_files():
            if rel != file:
                continue
            tree = ast.parse(path.read_text(encoding='utf-8'))
            from e2a import conformance
            aliases = conformance._framework_aliases(tree, self._owned)
            classes = {n.name: (rel, n, aliases) for n in tree.body if isinstance(n, ast.ClassDef)}
        return self._owned_for(cls, classes)

    def candidates(self, prompt: str, limit: int = 25) -> List[Region]:
        words = {w for w in re.findall(r'[a-z0-9]+', _split_camel(prompt).lower()) if len(w) > 2}
        scored = []
        for region in self.regions.values():
            if region.owned:
                continue
            text = _split_camel(f'{region.file} {region.name} {region.doc}').lower()
            tokens = set(re.findall(r'[a-z0-9]+', text))
            score = len(words & tokens) + (0.5 if region.kind != 'function' and '/agents/' in region.file else 0)
            if '/tests/' in f'/{region.file}' or region.file.startswith('tests/'):
                score -= 0.25
            scored.append((score, region.ref(), region))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [r for _, _, r in scored[:limit]]


class JavaIndex(CodeIndex):
    """The same index for a Maven project on e2a-java (a2c_change_java)."""
    lang = 'java'

    def __init__(self, project: Path) -> None:
        self.project = Path(project)
        self.regions, self.files = {}, []
        owned = J.e2a_java_owned(self.project)
        self.owned_source = 'javap' if owned is not None else 'fallback'
        self._owned = owned or {}
        self._types: Dict[str, Tuple[str, Any]] = {}
        self._build()

    def _build(self) -> None:
        for path in sorted(self.project.rglob('*.java')):
            rel = path.relative_to(self.project)
            if SKIP_DIRS & set(rel.parts):
                continue
            rel = rel.as_posix()
            self.files.append(rel)
            for t in J.parse(path.read_text(encoding='utf-8')):
                self._types[t.name] = (rel, t)
        for name, (rel, t) in self._types.items():
            owned = self._owned_names(name)
            self._add(Region(rel, name, 'class', t.start, t.end, bases=[t.extends] if t.extends else []))
            for mem in t.members:
                self._add(Region(rel, f'{name}.{mem.name}', 'method', mem.start, mem.end, owned=mem.name in owned))

    def _owned_names(self, name: str, seen=None) -> Set[str]:
        seen = seen or set()
        if name in seen or name not in self._types:
            return set()
        seen.add(name)
        base = self._types[name][1].extends
        if not base:
            return set()
        if base in self._types:
            return self._owned_names(base, seen)
        if self.owned_source == 'javap':
            return set(self._owned.get(base, set()))
        return set(J.FALLBACK_OWNED) if base.startswith('Base') else set()

    def class_owned(self, file: str, cls: str) -> Set[str]:
        return self._owned_names(cls)


def index_for(project: Path) -> CodeIndex:
    project = Path(project)
    if (project / 'pom.xml').is_file() and not (project / 'pyproject.toml').is_file():
        return JavaIndex(project)
    return CodeIndex(project)


def is_java(project: Path) -> bool:
    return (Path(project) / 'pom.xml').is_file() and not (Path(project) / 'pyproject.toml').is_file()


def _first(node) -> int:
    return min([node.lineno] + [d.lineno for d in getattr(node, 'decorator_list', [])])


def _split_camel(text: str) -> str:
    return re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', text).replace('_', ' ')


# ------------------------------------------------------------------ 3. edits
@dataclass
class Edit:
    op: str
    file: str
    region: str = ''
    code: str = ''


def _link(project: Path, rel: str) -> Optional[str]:
    """The first link on the way to a file of the project, or None. A link can lead to a protected file or
    out of the repository, and the rules for paths would only see its name."""
    path = Path(project)
    for part in Path(rel).parts:
        path = path / part
        if path.is_symlink():
            return path.relative_to(project).as_posix()
    whole = Path(project).resolve()
    return None if path.resolve() == whole / rel else rel


def _path_rule(rel: str, allow_infra: bool, project: Optional[Path] = None) -> Optional[str]:
    if rel.startswith('/') or '..' in Path(rel).parts:
        return f'{rel}: outside the project'
    if FORBIDDEN.search(rel):
        return f'{rel}: never edited by the tool (records and secrets)'
    if DEPENDENCIES.search(rel) or CHANGELOG.search(rel):
        return f'{rel}: versions, dependencies and the changelog are the tool\'s or the request\'s, not an edit'
    if INFRA.search(rel) and not allow_infra:
        return f'{rel}: infrastructure, CI or container file; pass --allow-infra to change it'
    if AGENT_FILES.search(rel) and not allow_infra:
        return f'{rel}: rules or settings of a coding agent; pass --allow-infra to change it'
    link = _link(project, rel) if project is not None else None
    if link:
        return f'{rel}: goes through the link {link}; name the file by its real path'
    return None


# ---- what a piece of Python defines, and what it changes
class _Names(ast.NodeVisitor):
    """The names some statements bind in their own scope (`bound`), and the objects whose attributes or
    items they set (`changed`: `Gate.approve = ...`, `LIMITS["x"] = ...`). Function bodies are not entered."""

    def __init__(self, body) -> None:
        self.bound: List[str] = []
        self.changed: List[str] = []
        self.imports: Dict[str, Tuple[str, str]] = {}
        for node in body:
            self.visit(node)

    def visit_FunctionDef(self, node) -> None:
        self.bound.append(node.name)
        for part in node.decorator_list + node.args.defaults + [d for d in node.args.kw_defaults if d]:
            self.visit(part)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node) -> None:
        self.bound.append(node.name)
        for part in node.decorator_list + node.bases + [k.value for k in node.keywords]:
            self.visit(part)

    def visit_Lambda(self, node) -> None:
        pass

    def _comprehension(self, node) -> None:          # its own variables are local; `:=` is not
        self.bound += [n.target.id for n in ast.walk(node) if isinstance(n, ast.NamedExpr)]

    visit_ListComp = visit_SetComp = visit_DictComp = visit_GeneratorExp = _comprehension

    def visit_Import(self, node) -> None:
        for a in node.names:
            name = a.asname or a.name.split('.')[0]
            self.bound.append(name)
            self.imports[name] = ('', a.name if a.asname else name)

    def visit_ImportFrom(self, node) -> None:
        for a in node.names:
            self.bound.append(a.asname or a.name)
            self.imports[a.asname or a.name] = ('.' * node.level + (node.module or ''), a.name)

    def visit_Name(self, node) -> None:
        if not isinstance(node.ctx, ast.Load):
            self.bound.append(node.id)

    def _part(self, node) -> None:
        root = node
        while isinstance(root, (ast.Attribute, ast.Subscript)):
            root = root.value
        if not isinstance(node.ctx, ast.Load) and isinstance(root, ast.Name):
            self.changed.append(root.id)
        self.generic_visit(node)

    visit_Attribute = visit_Subscript = _part

    def visit_ExceptHandler(self, node) -> None:
        self.bound += [node.name] if node.name else []
        self.generic_visit(node)

    def visit_MatchAs(self, node) -> None:
        self.bound += [node.name] if node.name else []
        self.generic_visit(node)

    visit_MatchStar = visit_MatchAs

    def visit_MatchMapping(self, node) -> None:
        self.bound += [node.rest] if node.rest else []
        self.generic_visit(node)


def _python_code(edit: Edit) -> Tuple[str, ast.Module]:
    """The code of an edit and its tree. The class written around a member of that class is taken off."""
    code = textwrap.dedent(edit.code.replace('\r\n', '\n')).strip('\n')
    tree = ast.parse(code)
    cls = _owner(edit)
    if cls and len(tree.body) == 1 and isinstance(tree.body[0], ast.ClassDef) and tree.body[0].name == cls:
        body = tree.body[0].body
        while body and (isinstance(body[0], ast.Pass) or (isinstance(body[0], ast.Expr)
                                                          and isinstance(body[0].value, ast.Constant))):
            body = body[1:]                          # its docstring, `...` or `pass`
        lines = code.split('\n')
        first = _first(body[0]) if body else 0
        if not body or lines[first - 1][:len(_indent_of(lines[first - 1]))] == '':
            raise ChangeError(f'write the member alone, without the class {cls} around it')
        while lines[first - 2].strip().startswith('#'):
            first -= 1
        code = textwrap.dedent('\n'.join(lines[first - 1:]))
        tree = ast.parse(code)
    return code, tree


def _owner(edit: Edit) -> str:
    """The class whose members the edit writes, or '' for the module."""
    if edit.region == '<module>':
        return ''
    if edit.op == 'add':
        return edit.region
    return edit.region.rpartition('.')[0]


def _python_names(edit: Edit, tree: ast.Module, text: str) -> Optional[str]:
    """Why the names of an edit are refused, or None: the region itself and new names are allowed."""
    where, cls, member = f'{edit.file}::{edit.region}', _owner(edit), edit.region.split('.')[-1]
    if not tree.body:
        return f'{where}: the code defines nothing'
    whole = ast.parse(text)
    module = _Names(whole.body)
    here = module
    if cls:
        node, _ = _locate(whole, cls)
        here = _Names(node.body) if isinstance(node, ast.ClassDef) else module
    new = _Names(tree.body)
    if edit.op == 'replace':
        defined = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == member]
        if not defined:
            return f'{where}: the code must define {member}'
        if len(defined) > 1:
            return f'{where}: the code defines {member} {len(defined)} times; write it once'
        if _locate(whole, edit.region, _accessor(defined[0]))[0] is None:
            return f'{where}: {member} is defined more than once in the file; which one to replace is not clear'
    if '*' in new.bound:
        return f'{where}: "import *" can replace names that exist; import the names you need'
    if cls and cls in new.bound:
        return f'{where}: write the member alone, without the class {cls} around it'

    def same_import(name: str) -> bool:
        return (name in new.imports and new.imports[name] == here.imports.get(name)
                and new.bound.count(name) == here.bound.count(name) == 1)
    taken = {n for n in new.bound if n in here.bound and not same_import(n)}
    taken |= {n for n in new.changed if n in here.bound or n in module.bound}
    if edit.op == 'replace':
        taken.discard(member)
    return _taken(where, taken) if taken else None


def _taken(where: str, names) -> str:
    return (f'{where}: also defines or changes {", ".join(sorted(names))}, which exists already and is not this region. '
            'A helper needs a new name; a member that exists needs a target of its own in the plan')


def _java_names(edit: Edit, index: CodeIndex, text: str) -> Tuple[Optional[str], List[str]]:
    """(why the names of a Java edit are refused or None, the names it defines)."""
    where, member = f'{edit.file}::{edit.region}', edit.region.split('.')[-1]
    owner = _owner(edit)
    new = J.fragment(edit.code, owner)
    if new.problem:
        return f'{where}: {new.problem}', []
    names = [m.name for m in new.members] + new.fields + new.types
    if not names:
        return f'{where}: the code defines nothing', names
    here = next((t for t in J.parse(text) if t.name == owner), None)
    if here is None:
        return f'{where}: not found', names
    # a nested type hides an imported or a project type of the same name
    known = {n.split('.')[-1] for n in getattr(index, '_types', {})} | set(re.findall(r'(?m)^\s*import\s[\w.]*?(\w+)\s*;', text))
    taken = {t for t in new.types if t in known} | (set(new.types) & {name for name, _ in here.types})
    taken |= set(new.fields) & set(here.fields)
    if edit.op == 'replace':
        count = sum(m.name == member for m in new.members)
        if count != 1:
            return f'{where}: the code must define {member}' + (' once' if count else ''), names
        taken |= {m.name for m in new.members if m.name != member} & {m.name for m in here.members}
    else:                                            # an overload is new when its parameter types are
        taken |= {m.name for m in new.members} & {h.name for m in new.members for h in here.members
                                                  if (h.name, h.params) == (m.name, m.params)}
    return (_taken(where, taken) if taken else None), names


def check_edit(edit: Edit, plan: Dict[str, Any], index: CodeIndex, allow_infra: bool) -> Optional[str]:
    """Why this edit is refused, or None. Checked BEFORE anything is written."""
    if edit.op not in ('replace', 'add', 'create'):
        return f'unknown edit op {edit.op!r}'
    why = _path_rule(edit.file, allow_infra, index.project)
    if why:
        return why
    targets = {(t.get('file'), t.get('region')) for t in plan.get('targets', [])}
    if edit.op == 'create':
        if edit.file not in plan.get('new_files', []):
            return f'{edit.file}: not a new file of the plan'
        if (index.project / edit.file).exists():
            return f'{edit.file}: already exists'
        return None
    if (edit.file, edit.region) not in targets:
        return f'{edit.file}::{edit.region}: not in the plan'
    if not (index.project / edit.file).is_file():
        return f'{edit.file}: no such file'
    if not edit.file.endswith(('.py', '.java')):
        if edit.op != 'replace' or edit.region != WHOLE_FILE:
            return f'{edit.file}::{edit.region}: {_WHOLE_FILE_RULE}'
        return None
    java, broken = edit.file.endswith('.java'), None
    text = (index.project / edit.file).read_text(encoding='utf-8')
    region = index.regions.get(f'{edit.file}::{edit.region}')
    if java and edit.region == '<module>':
        return f'{edit.file}: Java has no module-level code; add to a class'
    if edit.op == 'replace':
        if region is None or region.kind == 'class':
            return f'{edit.file}::{edit.region}: replace needs an existing method or function'
        if region.owned:
            return f'{edit.file}::{edit.region}: framework-owned; E2A runs it, the project only fills hooks'
        if java and J.locate(text, edit.region) is None:
            return f'{edit.file}::{edit.region}: overloaded or not found; replace one member at a time'
    if edit.op == 'add' and edit.region != '<module>':
        if region is None or region.kind != 'class':
            return f'{edit.file}::{edit.region}: add needs a class (or <module>)'
    if java:
        broken, names = _java_names(edit, index, text)
    else:
        try:
            _, tree = _python_code(edit)
            names = _Names(tree.body).bound
            broken = _python_names(edit, tree, text)
        except (SyntaxError, ValueError) as e:
            return f'{edit.file}::{edit.region}: the code does not parse ({getattr(e, "msg", e)}, line {getattr(e, "lineno", "?")})'
        except ChangeError as e:
            return f'{edit.file}::{edit.region}: {e}'
    cls = _owner(edit)
    if cls:
        owned = index.class_owned(edit.file, cls)
        bad = [n for n in names if n in owned]
        if bad:
            return f'{edit.file}::{edit.region}: defines framework-owned {sorted(bad)}'
    return broken


_WHOLE_FILE_RULE = (f'this file has no regions, so it can only be replaced as a whole: op "replace", region "{WHOLE_FILE}", '
                    'with the complete new content. Nothing can be added to it')


def _indent_of(line: str) -> str:
    return line[:len(line) - len(line.lstrip())]


class Originals(dict):
    """{file: its bytes before the run changed it, None for a new file}. The caller owns it, so an attempt
    that stops half way can still be undone. It also knows what the run wrote and which folders it made."""

    def __init__(self, *args) -> None:
        super().__init__(*args)
        self.written: Dict[str, bytes] = {}
        self.folders: List[Path] = []
        self.writing = ''

    def write(self, project: Path, rel: str, data: bytes) -> None:
        path = Path(project) / rel
        if rel not in self:
            self[rel] = path.read_bytes() if path.exists() else None
        missing = [p for p in path.parents if not p.exists()]
        self.folders += reversed(missing)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.writing, self.written[rel] = rel, data
        path.write_bytes(data)
        self.writing = ''


def apply_edits(project: Path, edits: Sequence[Edit], originals: Optional[Originals] = None) -> Originals:
    """Apply the edits; fills and returns `originals`. Regions are found again in the current text for each
    edit, so several edits to one file stay correct. The line endings of a file stay as they are. After each
    edit the file is read again: the region must be there, and nothing beside it may have changed."""
    originals = Originals() if originals is None else originals
    for edit in edits:
        path = Path(project) / edit.file
        if edit.op == 'create':
            originals.write(project, edit.file, (edit.code.rstrip('\n') + '\n').encode('utf-8'))
            continue
        text = path.read_bytes().decode('utf-8')
        newline = '\r\n' if text.count('\r\n') * 2 > text.count('\n') else '\n'
        if not edit.file.endswith(('.py', '.java')):         # the whole file
            new = edit.code.replace('\r\n', '\n').rstrip('\n') + '\n'
            originals.write(project, edit.file, new.replace('\n', newline).encode('utf-8'))
            continue
        if edit.file.endswith('.java'):
            new, names = _apply_java(edit, text, newline)
            before, after = J.outline(text), J.outline(new)
        else:
            new, names = _apply_python(edit, text, newline)
            before, after = _outline(ast.parse(text)), _outline(ast.parse(new))
        if not new.endswith('\n'):
            new = new.removesuffix('\r') + newline
        problem = _misplaced(edit, before, after, names)
        if problem:
            raise ChangeError(f'{edit.file}::{edit.region}: {problem}')
        originals.write(project, edit.file, new.encode('utf-8'))
    return originals


def _block(code: str, indent: str, newline: str) -> str:
    return textwrap.indent(code, indent).replace('\n', newline)


def _apply_java(edit: Edit, text: str, newline: str) -> Tuple[str, List[str]]:
    new = J.fragment(edit.code, _owner(edit))
    names = [m.name for m in new.members] + new.fields + new.types
    found = J.locate(text, edit.region)
    if found is None:
        raise ChangeError(f'{edit.file}::{edit.region}: not found')
    start, end, indent, _ = found
    if edit.op == 'add':
        return J.insert(text, edit.region, _block(new.code, indent, newline), newline), names
    lines = text.split('\n')
    lines[start - 1:end] = [_block(new.code, indent, newline) + ('\r' if newline == '\r\n' else '')]
    return '\n'.join(lines), names


def _apply_python(edit: Edit, text: str, newline: str) -> Tuple[str, List[str]]:
    code, tree = _python_code(edit)
    names, end = _Names(tree.body).bound, '\r' if newline == '\r\n' else ''
    if edit.region == '<module>':
        return text.rstrip('\r\n') + newline * 3 + _block(code, '', newline) + newline, names
    member = edit.region.split('.')[-1]
    kind = next((_accessor(n) for n in tree.body if getattr(n, 'name', None) == member), '')
    node, _ = _locate(ast.parse(text), edit.region, kind if edit.op == 'replace' else None)
    if node is None:
        raise ChangeError(f'{edit.file}::{edit.region}: not found')
    lines = text.split('\n')
    if edit.op == 'replace':
        indent = _indent_of(lines[_first(node) - 1])
        lines[_first(node) - 1:node.end_lineno] = [_block(code, indent, newline) + end]
        return '\n'.join(lines), names
    first = lines[node.body[0].lineno - 1].encode('utf-8')       # col_offset counts bytes
    head, rest = (part.decode('utf-8') for part in (first[:node.body[0].col_offset], first[node.body[0].col_offset:]))
    indent, last = _indent_of(first.decode('utf-8')), node.end_lineno
    if head.strip():                                 # `class A(B): pass`: the body moves to its own line
        indent = _indent_of(lines[node.lineno - 1]) + '    '
        lines[node.body[0].lineno - 1:node.body[0].lineno] = [head.rstrip() + end, indent + rest]
        last += 1
    if last == len(lines):                           # the class is the end of a file without a final newline
        lines[-1] = lines[-1].removesuffix('\r') + end
    lines[last:last] = [end, _block(code, indent, newline) + end]
    return '\n'.join(lines), names


def _outline(tree: ast.Module) -> Dict[str, List[str]]:
    """{name: what defines it} for the module and its classes; statements without a name under '()'."""
    out: Dict[str, List[str]] = {}

    def scope(body, prefix: str) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef) and not prefix:
                out.setdefault(node.name, []).append(
                    ' '.join(ast.dump(n) for n in node.decorator_list + node.bases + node.keywords))
                scope(node.body, node.name + '.')
                continue
            for name in _Names([node]).bound or ['()']:
                out.setdefault(prefix + name, []).append(ast.dump(node))
    scope(tree.body, '')
    return out


def _misplaced(edit: Edit, before: Dict[str, List[str]], after: Dict[str, List[str]], names: List[str]) -> Optional[str]:
    """What an edit did besides its own region, or None."""
    cls = _owner(edit)
    scope = f'{cls}.' if cls else ''
    outside = sorted(k for k in after if k not in before and not k.startswith(scope))
    absent = sorted({n for n in names if scope + n not in after})
    if outside or absent:
        return f'the code would land outside {cls or "the module"}: {", ".join(outside or absent)}'
    for name, old in before.items():
        new = after.get(name, [])
        if name.endswith('()'):                      # new statements may stand between the old ones
            rest = iter(new)
            same = all(any(o == n for n in rest) for o in old)
        elif name == edit.region and edit.op == 'replace':
            same = len(new) == len(old) - 1 + names.count(name.split('.')[-1])
        elif name.startswith(scope) and name[len(scope):] in names:
            # the same import again, or a Java overload: what was there must still be there
            same = all(o in new for o in old) and (edit.file.endswith('.java')
                                                   or all(n in old or n.startswith('Import') for n in new))
        else:
            same = new == old
        if not same:
            return f'the edit would also change or remove {name}; write one region at a time, on lines of its own'
    return None


def _accessor(node) -> str:
    """'setter' for a function under @x.setter, 'deleter', 'getter', else ''."""
    return next((d.attr for d in getattr(node, 'decorator_list', []) if isinstance(d, ast.Attribute)
                 and d.attr in ('setter', 'deleter', 'getter')), '')


def _locate(tree: ast.Module, region: str, accessor: Optional[str] = None):
    """The definition of a region. With `accessor`, the one of that kind when a name is defined more than
    once (a property and its setter), or none when that does not settle it."""
    parts = region.split('.')
    scope, parent = tree.body, None
    for i, part in enumerate(parts):
        found = [n for n in scope if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                 and n.name == part]
        if i == len(parts) - 1 and accessor is not None and len(found) > 1:
            found = [n for n in found if _accessor(n) == accessor]
            found = found if len(found) == 1 else []
        if not found:
            return None, None
        if i == len(parts) - 1:
            return found[0], parent
        parent, scope = found[0], found[0].body
    return None, None


def restore(project: Path, originals: Originals) -> List[str]:
    """Undo the edits byte for byte. A file that somebody else changed after the run wrote it is left as
    it is, and returned: it may be the developer's own work."""
    kept = []
    for rel, data in originals.items():
        path = Path(project) / rel
        now = path.read_bytes() if path.is_file() else None
        if now == data:
            continue
        if rel in originals.written and rel != originals.writing and now != originals.written[rel]:
            kept.append(rel)
        elif data is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    for folder in reversed(originals.folders):
        try:
            folder.rmdir()                           # only when nothing else is in it
        except OSError:
            pass
    return kept


def diff(project: Path, originals: Originals, prefix: str = '') -> str:
    out = []
    for rel, data in originals.items():
        text = (data or b'').decode('utf-8', errors='replace')
        path = Path(project) / rel
        now = path.read_bytes().decode('utf-8', errors='replace') if path.exists() else ''
        out += difflib.unified_diff(text.splitlines(keepends=True), now.splitlines(keepends=True),
                                    '/dev/null' if data is None else f'a/{prefix}{rel}', f'b/{prefix}{rel}')
    return ''.join(out)


# ------------------------------------------------------------------ 4. verification
def _conformance(project: Path) -> List[str]:
    if is_java(project):                         # e2a-java: no class may define a method the base owns
        index = JavaIndex(project)
        return sorted(f'{r.file}: {r.name} overrides a final e2a-java method' for r in index.regions.values()
                      if r.owned)
    from e2a.conformance import check_paths, failed
    src = project / 'src'
    roots = [str(src)] if src.is_dir() else [str(project)]
    findings = check_paths(roots)
    return sorted(str(f).replace(str(project) + '/', '') for f in findings if f.severity == 'error')


def _finding_key(finding: str) -> str:
    """A conformance finding without its line number ('path:12: R1 ...' -> 'path: R1 ...')."""
    return re.sub(r'^([^:]+):\d+: ', r'\1: ', finding)


MAVEN_VERIFY = ['mvn', '-B', '-q', 'verify']


def _test_command(project: Path, given: Optional[str]) -> Optional[List[str]]:
    if given:
        return ['bash', '-c', given]
    if is_java(project):
        return list(MAVEN_VERIFY)
    if not ((project / 'tests').is_dir() or list(project.glob('test_*.py'))):
        return None
    return [sys.executable, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider']


# What a GitHub job gives its steps, and no test needs (A2C-083). This is a second line: a process can also look
# at its parent, so the workflow runs the tests in a job that has no such token
JOB_CREDENTIALS = ('GITHUB_TOKEN', 'GH_TOKEN', 'ACTIONS_ID_TOKEN_REQUEST_TOKEN', 'ACTIONS_ID_TOKEN_REQUEST_URL',
                   'ACTIONS_RUNTIME_TOKEN', 'MODEL_API_KEY', 'GOOGLE_APPLICATION_CREDENTIALS', 'GOOGLE_GHA_CREDS_PATH',
                   'CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE')


def run_tests(project: Path, command: Optional[List[str]], timeout: int = 900,
              why_not: str = 'no tests found') -> Tuple[Optional[bool], str]:
    if command is None:
        return None, why_not
    env = dict(os.environ)
    if env.get('GITHUB_ACTIONS') == 'true':
        for name in (*JOB_CREDENTIALS, env.get('MODEL_API_KEY_ENV', '')):
            env.pop(name, None)
    src = project / 'src'
    env['PYTHONPATH'] = os.pathsep.join([p for p in (str(src) if src.is_dir() else str(project),
                                                     env.get('PYTHONPATH', '')) if p])
    # Timestamp-based bytecode can survive a rapid source edit of the same size.
    default_pytest = command[:3] == [sys.executable, '-m', 'pytest']
    cache = TemporaryDirectory(prefix='aidlc-pycache-') if default_pytest else nullcontext()
    try:
        with cache as cache_path:
            if cache_path is not None:
                env['PYTHONPYCACHEPREFIX'] = cache_path
            proc = subprocess.run(command, cwd=project, capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return False, f'tests timed out after {timeout} s'
    out = (proc.stdout + proc.stderr).strip()
    return proc.returncode == 0, redact(out)[-3000:]


NO_MAVEN = 'Maven (mvn) was not found, so the Java code cannot be compiled'


# The files the concurrency and provider rules skip. Under src/ a Python file is production code, whatever its name.
_TEST_CODE = re.compile(r'^(?!src/)(.*/)?((test_[^/]*|[^/]*_test)\.py|tests?/([^/]+/)*[^/]+\.py)$|(^|/)src/test/.*\.java$')


def _convention_of_change(project: Path, before: Dict[str, Optional[bytes]],
                          convention: Convention) -> Tuple[List[str], List[str]]:
    """(findings, exemptions) of the Python functions a change added or altered, by the checker of aidlc-verify.
    `before`: each changed file as it was, None for a new one. Test files are not judged."""
    sources = {p.relative_to(project).as_posix(): p.read_text(encoding='utf-8-sig', errors='replace')
               for p in project.rglob('*.py') if p.is_file() and not SKIP_DIRS & set(p.relative_to(project).parts)}
    classes = project_classes(sources)
    findings, exemptions = [], []
    for rel in sorted(before):
        if rel not in sources or TEST_FILE.search(rel):
            continue
        old = before[rel]
        found, allowed = check_sources(rel, sources[rel], None if old is None else old.decode('utf-8-sig', 'replace'),
                                       convention, classes)
        findings += found
        exemptions += allowed
    return findings, exemptions


def verify(project: Path, changed: List[str], baseline_conformance: List[str], test_cmd: Optional[List[str]],
           why_no_tests: str = 'no tests found', known_secrets: Sequence[str] = (), run_code: bool = True,
           conventional: Optional[Tuple[Convention, Dict[str, Optional[bytes]]]] = None) -> Dict[str, Any]:
    """Without `run_code` nothing of the project is started, so Maven neither: its pom.xml can run any program.

    `conventional`: the project's convention and each changed file as it was. Its findings are returned in
    `convention`, not among the failures: the caller decides by the enforcement. aidlc-verify runs its own check."""
    from generator_critic_agent import GeneratorCriticAgent
    checks: Dict[str, Any] = {}
    failures: List[str] = []
    compile_errors = []
    for rel in changed:
        path = project / rel
        if rel.endswith('.py') and path.exists():
            try:
                compile(path.read_text(encoding='utf-8'), rel, 'exec')
            except SyntaxError as e:
                compile_errors.append(f'{rel}:{e.lineno}: {e.msg}')
            except ValueError as e:                  # not UTF-8, or a null byte
                compile_errors.append(f'{rel}: {e}')
    java, java_changed = is_java(project), any(r.endswith('.java') for r in changed)
    with_tests = java and test_cmd == MAVEN_VERIFY       # Maven compiles before it runs the tests
    compiled = 'passed'
    if java and java_changed and not run_code:
        compiled = 'the Java files were not compiled here, because Maven runs code of the project'
    elif java and java_changed and not shutil.which('mvn'):
        compile_errors.append(NO_MAVEN)              # never "passed" when nothing was compiled (A2C-068)
    elif java and java_changed and not with_tests:
        ok, out = run_tests(project, ['mvn', '-B', '-q', '-DskipTests', 'test-compile'])
        if ok is False:
            compile_errors.append(out[-1500:])
    elif java and not java_changed:
        compiled = 'not run: no Java file changed'
    elif java_changed:
        compiled = 'passed for Python; the Java files were not compiled (no pom.xml)' if not java else compiled
    checks['compile'] = compile_errors or compiled
    failures += [f'compile: {e}' for e in compile_errors]
    if not compile_errors:
        before = {_finding_key(f) for f in baseline_conformance}     # a shifted line is not a new finding
        new = sorted(f for f in _conformance(project) if _finding_key(f) not in before)
        checks['conformance'] = 'passed' if not new else new
        failures += [f'conformance: {f}' for f in new]
    secrets = []
    for rel in changed:
        path = project / rel
        if path.exists():
            text = path.read_text(encoding='utf-8', errors='replace')
            secrets += [f'{rel}: {name}' for name, pattern in SECRET_PATTERNS if pattern.search(text)]
            secrets += [f'{rel}: a secret of the change request' for value in known_secrets if value in text][:1]
    checks['secret_scan'] = 'passed' if not secrets else secrets
    failures += [f'secret scan: {s}' for s in secrets]
    critic = GeneratorCriticAgent()
    concurrency = []
    for rel in changed:
        path = project / rel
        if _TEST_CODE.search(rel):      # these rules judge code that serves requests: a test may gate or stub it
            continue
        if rel.endswith('.py') and path.exists() and not compile_errors:
            concurrency += [f'{rel}: {f}' for f in critic.concurrency_findings(path.read_text(encoding='utf-8'))]
        elif rel.endswith('.java') and path.exists():
            text = path.read_text(encoding='utf-8')
            concurrency += [f'{rel}: {msg}' for pattern, msg in J.JAVA_CRITIC if pattern.search(text)]
    checks['critic_concurrency'] = 'passed' if not concurrency else concurrency
    failures += [f'critic: {c}' for c in concurrency]
    findings: List[str] = []
    exemptions: List[str] = []
    if conventional and not compile_errors:
        findings, exemptions = _convention_of_change(project, conventional[1], conventional[0])
        if not findings:
            checks['convention'] = 'passed'          # findings are listed beside the checks, not as one of them
    if not failures:
        ok, out = run_tests(project, test_cmd, why_not=why_no_tests)
        checks['tests'] = 'passed' if ok else ('not run: ' + out if ok is None else 'failed')
        if with_tests:
            checks['compile'] = 'with the tests (Maven)'
        if ok is False:
            failures.append('tests failed:\n' + out)
    elif with_tests and java_changed and not compile_errors:
        checks['compile'] = 'not run: another check failed first'
    return {'passed': not failures, 'checks': checks, 'failures': failures, 'convention': findings,
            'convention_exemptions': exemptions}


# ------------------------------------------------------------------ the model
def _json_answer(text: str) -> Dict[str, Any]:
    text = (text or '').strip()
    fence = re.search(r'```(?:json)?\s*(.*?)```', text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end < start:
        raise ChangeError(f'the model did not answer with JSON: {redact(text)[:200]!r}')
    try:
        return json.loads(text[start:end + 1])
    except ValueError as e:
        raise ChangeError(f'the model answered invalid JSON: {e}') from e


def replay_llm(path: Path):
    """Recorded answers, in call order (a JSON list of strings or objects)."""
    from e2a_simulated_llm import SimulatedLLMService
    answers = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(answers, list):
        raise ChangeError(f'{path}: a JSON list of answers')
    queue = [a if isinstance(a, str) else json.dumps(a) for a in answers]

    def next_answer(messages, ctx):
        if not queue:
            raise ChangeError(f'{path}: no recorded answer left')
        return queue.pop(0)
    return SimulatedLLMService(default_response=next_answer)


def bind_llm(spec: Optional[str]):
    """(service, model label) from --llm: replay:<file>, profile:<name> or a bare profile name."""
    spec = spec or os.environ.get('E2A_PROVIDER_PROFILE', '')
    if not spec:
        raise ChangeError('no model: pass --llm profile:<name> (an E2A provider profile) or replay:<file>, '
                          'or set E2A_PROVIDER_PROFILE')
    if spec.startswith('replay:'):
        return replay_llm(Path(spec[len('replay:'):])), 'replay'
    name = spec[len('profile:'):] if spec.startswith('profile:') else spec
    from e2a.bindings import bindings_from_profile
    bindings = bindings_from_profile(name)
    try:
        model = bindings.setting('model_id') or name
    except (KeyError, AttributeError, ValueError):
        model = name
    return bindings.get('llm_service'), str(model)


class Model:
    def __init__(self, service, label: str, record: Optional[Path] = None) -> None:
        self.service, self.label, self.record = service, label, record
        self.answers: List[str] = []

    def ask(self, system: str, user: str) -> Dict[str, Any]:
        out = run_coro_sync(self.service.process_inference(
            [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}], tenant_id='aidlc-change'))
        if out.get('status') != 'SUCCESS':
            raise ChangeError(f"model call failed: {out.get('error', out.get('status'))}")
        text = out.get('text', '')
        self.answers.append(text)
        if self.record:
            self.record.write_text(json.dumps(self.answers, indent=2) + '\n', encoding='utf-8')
        return _json_answer(text)


# ------------------------------------------------------------------ 2. the plan
def make_plan(model: Model, index: CodeIndex, prompt: str, target: Optional[str],
              kind: Optional[str]) -> Dict[str, Any]:
    if target:
        file, _, region = target.partition('::')
        found = index.regions.get(f'{file}::{region}')
        if found is None:
            raise ChangeError(f'--target {target}: not found in the project')
        if found.owned:
            raise ChangeError(f'--target {target}: framework-owned; change a hook instead')
        candidates = [found]
    else:
        candidates = index.candidates(prompt)
    listing = '\n'.join(f'- {r.ref()} ({r.kind}{", framework-owned" if r.owned else ""})'
                        f'{": " + r.doc if r.doc else ""}' for r in candidates)
    user = (f'Change request:\n{prompt}\n\nCandidate regions:\n{listing}\n\n'
            f'Project files:\n' + '\n'.join(f'- {f}' for f in index.files[:200]) +
            (f'\n\nThe developer named the target {target}; plan around it.' if target else '') +
            (f'\n\nThe developer says the kind is {kind}.' if kind else ''))
    plan = model.ask(PLAN_SYSTEM, user)
    plan['kind'] = kind or plan.get('kind')
    if plan['kind'] not in CHANGE_KINDS:
        raise ChangeError(f"the plan's kind {plan['kind']!r} is not one of {CHANGE_KINDS}")
    for key in ('subject', 'targets'):
        if not plan.get(key):
            raise ChangeError(f'the plan has no {key}')
    lists = [plan.get(k) or [] for k in ('targets', 'new_files', 'declaration_changes')]
    if (any(not isinstance(plan.get(k) or '', str) for k in ('subject', 'summary', 'body', 'changelog'))
            or any(not isinstance(x, list) for x in lists)
            or any(not isinstance(t, dict) or not isinstance(t.get('file'), str) or not isinstance(t.get('region'), str)
                   for t in lists[0]) or any(not isinstance(x, str) for x in lists[1])):
        raise ChangeError('the plan does not have the expected form (texts, targets with file and region, file names)')
    for key in ('new_files', 'declaration_changes', 'body', 'changelog'):
        if plan.get(key, '') is None:
            del plan[key]
    plan.setdefault('new_files', [])
    plan.setdefault('declaration_changes', [])
    plan.setdefault('body', plan.get('summary', ''))
    plan.setdefault('changelog', plan.get('summary', plan['subject']))
    return plan


def _clean_plan(plan: Dict[str, Any], prompt: str) -> Dict[str, Any]:
    """The plan as it is shown, recorded and committed: without the secrets of the request, and without
    trailer lines, which only the tool and the developer write (A2C-074, A2C-075)."""
    known = secret_values(prompt)
    plan = {**plan, 'targets': [{**t, 'why': redact(str(t.get('why') or ''), known)} for t in plan['targets']],
            'declaration_changes': redact_all(plan.get('declaration_changes') or [], known)}
    plan.update({k: commit_text(plan[k], known) for k in ('subject', 'summary', 'body', 'changelog') if plan.get(k)})
    if not plan['subject']:
        raise ChangeError('the plan has no subject')
    return plan


def show_plan(plan: Dict[str, Any], change: str) -> str:
    lines = [f'Change {change}: {plan["subject"]} ({plan["kind"]})', '', plan.get('summary', ''), '', 'Targets:']
    lines += [f'  - {t.get("file")}::{t.get("region")}  {t.get("why", "")}'
              + (' (the WHOLE file is replaced)' if t.get('region') == WHOLE_FILE else '') for t in plan['targets']]
    if plan['new_files']:
        lines += ['New files:'] + [f'  - {f}' for f in plan['new_files']]
    lines += ['', f'Changelog: {plan.get("changelog", "")}', '', 'Commit message (the tool adds its trailers):',
              textwrap.indent('\n\n'.join(t for t in (plan['subject'], plan.get('body', '')) if t), '  ')]
    return '\n'.join(lines)


def check_plan(plan: Dict[str, Any], index: CodeIndex, allow_infra: bool) -> List[str]:
    problems = [f'declaration change: {d}' for d in plan.get('declaration_changes') or []]
    for t in plan['targets']:
        rel, region = t.get('file', ''), t.get('region', '')
        why = _path_rule(rel, allow_infra, index.project)
        if not why and not rel.endswith(('.py', '.java')) and region != WHOLE_FILE:
            why = f'{rel}::{region}: {_WHOLE_FILE_RULE}'
        if why:
            problems.append(why)
            continue
        found = index.regions.get(f'{rel}::{region}')
        if rel.endswith('.py') and region != '<module>' and found is None:
            problems.append(f'{rel}::{region}: not found')
        elif found is not None and found.owned:
            problems.append(f'{rel}::{region}: framework-owned')
    for rel in plan.get('new_files', []):
        why = _path_rule(rel, allow_infra, index.project)
        if why:
            problems.append(why)
    named = [t.get('file', '') for t in plan['targets']] + plan.get('new_files', [])
    for rel in dict.fromkeys(named if not problems else []):
        if Git(index.project).run('check-ignore', '--', rel, check=False):       # git add would refuse it at the end
            problems.append(f'{rel}: covered by .gitignore, so it cannot be committed')
    return problems


def _sources(index: CodeIndex, plan: Dict[str, Any]) -> str:
    out = []
    for rel in dict.fromkeys(t['file'] for t in plan['targets']):
        path = index.project / rel
        if path.is_file():
            text = path.read_text(encoding='utf-8')
            out.append(f'=== {rel}\n{text}')
            if rel.endswith(('.py', '.java')):
                for cls in {t['region'].split('.')[0] for t in plan['targets'] if t['file'] == rel and t['region'] != '<module>'}:
                    owned = sorted(index.class_owned(rel, cls))
                    if owned:
                        out.append(f'(framework-owned in {cls}, never define: {", ".join(owned)})')
    return '\n\n'.join(out)


_REVIEWED_PATH = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")


def reviewed_plan(args, run, prompt):
    """Verify the operator's exact local review before entering the edit loop."""
    source = getattr(args, 'reviewed_plan', None)
    digest = getattr(args, 'reviewed_digest', None)
    if source is None and digest is None:
        return None
    if not source or not digest or args.pr or args.allow_infra or args.no_tests or args.test_command:
        raise ChangeError('reviewed changes require a plan and digest, normal tests and local execution')
    if args.target or args.kind or not 1 <= args.max_attempts <= MAX_ATTEMPTS:
        raise ChangeError('reviewed changes use the reviewed targets and kind with bounded attempts')
    try:
        raw = Path(source).read_bytes()
        if len(raw) > 65536:
            raise ValueError('reviewed plan is too large')
        content = raw.decode('utf-8')
        if sha256(content) != digest:
            raise ValueError('reviewed plan digest changed')
        review = json.loads(content)
        if type(review) is not dict:
            raise ValueError('expected a reviewed plan object')
        if (review['base_commit'] != run.base_commit or review['project'] != run.rel(run.project_dir)
                or review['repository'] != str(run.repo_root)
                or review['reviewer'] != run.developer.email or review['prompt_sha256'] != sha256(prompt)):
            raise ValueError('review no longer matches the repository, developer or request')
        spec = review['spec_path']
        if not isinstance(spec, str) or not _REVIEWED_PATH.fullmatch(spec):
            raise ValueError('invalid specification path')
        if any(part in {'.', '..', '.git'} for part in spec.split('/')):
            raise ValueError('invalid specification path')
        entry = run.git.run('ls-tree', run.base_commit, '--', spec)
        if not entry.startswith(('100644 blob ', '100755 blob ')):
            raise ValueError('specification must be a committed regular file')
        specification = run.repo_root / spec
        if (not specification.is_file() or specification.is_symlink()
                or not specification.resolve().is_relative_to(run.repo_root)
                or file_hash(specification) != review['spec_sha256']
                or run.git.run('hash-object', '--no-filters', '--', str(specification))
                != run.git.run('rev-parse', f'{run.base_commit}:{spec}')):
            raise ValueError('specification changed since review')
        plan = review['plan']
        if (type(plan) is not dict or plan.get('kind') not in CHANGE_KINDS
                or not isinstance(plan.get('subject'), str) or not plan['subject'].strip()
                or not isinstance(plan.get('targets'), list) or not plan['targets']):
            raise ValueError('invalid reviewed change plan')
        for target in plan['targets']:
            if type(target) is not dict or any(not isinstance(target.get(key), str) for key in ('file', 'region')):
                raise ValueError('invalid reviewed target')
        for key in ('new_files', 'declaration_changes'):
            if not isinstance(plan.get(key, []), list) or any(not isinstance(x, str) for x in plan.get(key, [])):
                raise ValueError('invalid reviewed plan file list')
            plan.setdefault(key, [])
        for relative in [target['file'] for target in plan['targets']] + plan['new_files']:
            if not _REVIEWED_PATH.fullmatch(relative) or any(
                    part in {'.', '..', '.git'} for part in relative.split('/')):
                raise ValueError('invalid reviewed target path')
            target_path = run.project_dir / relative
            if (target_path.resolve() != target_path
                    or target_path == specification):
                raise ValueError('reviewed targets cannot use symlinks or revise the approved specification')
        for key in ('summary', 'body', 'changelog'):
            if key in plan and not isinstance(plan[key], str):
                raise ValueError('invalid reviewed plan text')
        return plan
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ChangeError(f'invalid review: {error}') from error


# ------------------------------------------------------------------ the command
def _edits(answer: Dict[str, Any]) -> List[Edit]:
    """The edits of an answer. A malformed answer is a failed attempt, not a crash."""
    given = answer.get('edits')
    if not isinstance(given, list) or not given:
        raise ChangeError('the model proposed no edits')
    edits = []
    for e in given:
        values = [e.get(k) for k in ('op', 'file', 'region', 'code')] if isinstance(e, dict) else [None]
        if len(values) == 4 and values[2] is None:
            values[2] = ''                           # a new file has no region
        if any(not isinstance(v, str) for v in values):
            raise ChangeError('malformed edit: each edit is an object with the texts op, file, region and code')
        edits.append(Edit(*values))
    return edits


def _record_path(run) -> str:
    return run.rel(run.project_dir / CHANGES / f'{run.change}.json')


def _finished(run) -> bool:
    """Does the run's branch hold this change? Its change record is committed there, for this change id and
    base commit. A branch alone proves nothing: a run that stopped leaves one too (A2C-062)."""
    text = run.git.run('show', f'refs/heads/{run.branch}:{_record_path(run)}', check=False)
    try:
        record = json.loads(text)
        return record['id'] == run.change and record['base_commit'] == run.base_commit
    except (ValueError, KeyError, TypeError):
        return False


def _leftovers(run, originals: Originals, known: Set[str], record: Optional[str]) -> List[str]:
    """Changed files that would not be in the commit, though the tests passed with them (A2C-063)."""
    expected = known | {run.rel(run.project_dir / rel) for rel in originals}
    return _unexpected(run, expected, record)


def _unexpected(run, expected: Set[str], record: Optional[str]) -> List[str]:
    if record and Path(record).resolve().is_relative_to(run.repo_root):
        expected = expected | {run.rel(Path(record))}
    return sorted(p for p in run.git.changed() - expected if not BUILD_OUTPUT & set(Path(p).parts))


def _moved_on(run, plan: Dict[str, Any], already: Set[str], record: Optional[str]) -> Optional[str]:
    """What the developer did while the plan was made or shown, or None. The tree was clean at the start; an
    edit made since then would end up in the commit of this change (A2C-063)."""
    if run.git.head() != run.base_commit or run.git.current_branch() != run.start_branch:
        return 'the repository is on another commit or branch than when the run started'
    planned = {run.rel(run.project_dir / rel) for rel in [t['file'] for t in plan['targets']] + plan['new_files']}
    files = _unexpected(run, already - planned, record)
    return f'these files changed since the run started: {", ".join(files)}' if files else None


def _shrunk(project: Path, originals: Originals) -> List[str]:
    """Files replaced as a whole that lost more than half of their lines: easy to miss in a review."""
    out = []
    for rel, data in originals.items():
        if data and not rel.endswith(('.py', '.java')):
            old, now = data.splitlines(), set((project / rel).read_bytes().splitlines())
            gone = sum(line not in now for line in old)
            if gone * 2 > len(old):
                out.append(f'{rel}: {gone} of its {len(old)} lines are gone; check that this is meant')
    return out


def change(args: argparse.Namespace, out=print, ask=input) -> Dict[str, Any]:
    project = Path(args.project).resolve()
    if not project.is_dir():
        raise ChangeError(f'{project}: no such project')
    prompt = args.prompt or (Path(args.prompt_file).read_text(encoding='utf-8') if args.prompt_file else '')
    if not prompt.strip():
        raise ChangeError('no change request: pass --prompt or --prompt-file')
    if args.kind and args.kind not in CHANGE_KINDS:
        raise ChangeError(f'--kind must be one of {CHANGE_KINDS}')
    run = start_run(project, kind=args.kind or 'feature', author=args.author, reuse_branch=True,
                    change_parts=[project.name, prompt], branch=f'aidlc-change/{project.name}/{{change}}')
    exact_plan = reviewed_plan(args, run, prompt)
    if run.git.branch_exists(run.branch):
        if exact_plan is not None:
            raise ChangeError(f'a branch already exists at {run.branch}. Inspect its change record before retrying.')
        if not _finished(run):
            raise ChangeError(f'{run.branch} exists, but it does not hold this finished change: an earlier run '
                              'stopped before its commit. Keep what you need from it, delete the branch '
                              f'(git branch -D {run.branch}) and run the command again')
        return {'success': True, 'reused': True, 'change_id': run.change, 'branch': run.branch,
                'message': f'this change was already made on {run.branch}; review or merge it there'}
    if is_java(project) and not shutil.which('mvn'):
        raise ChangeError(f'{NO_MAVEN}. Every Java change is compiled: install Maven, then run the command again')
    service, label = bind_llm(args.llm)
    model = Model(service, args.model_id or label, Path(args.record) if args.record else None)
    test_cmd = None if args.no_tests else _test_command(project, args.test_command)
    if exact_plan is not None and test_cmd is None:
        raise ChangeError('reviewed changes require an existing supported test suite')
    if test_cmd is not None:
        ok, output = run_tests(project, test_cmd)
        if ok is False:
            raise ChangeError('the project\'s tests already fail on the base commit; fix them first:\n' + output)
    already = run.git.changed()                      # what the project's own tests write
    baseline = _conformance(project)
    index = index_for(project)
    plan = exact_plan if exact_plan is not None else make_plan(model, index, prompt, args.target, args.kind)
    plan = _clean_plan(plan, prompt)
    run.kind = plan['kind']
    problems = check_plan(plan, index, args.allow_infra)
    if problems:
        abandon_run(run, model=model.label, outcome='refused', reason='; '.join(problems), stream=_stderr)
        hint = (' Declare it in the request and run `aidlc-build --upgrade --request <file> --commit`, then '
                'run aidlc-change for the logic.' if plan.get('declaration_changes') else '')
        raise ChangeError('the plan cannot be carried out: ' + '; '.join(problems) + hint)
    out(show_plan(plan, run.change))
    if exact_plan is None and not args.yes:
        if not sys.stdin.isatty() and ask is input:
            raise ChangeError('confirm the plan interactively, or pass --yes (the workflow does; the pull request '
                              'review is the confirmation there)')
        if ask('Go ahead with this plan? [y/N] ').strip().lower() not in ('y', 'yes'):
            abandon_run(run, model=model.label, outcome='declined', reason='the developer declined the plan',
                        stream=_stderr)
            return {'success': False, 'declined': True, 'change_id': run.change}
    if exact_plan is not None:
        if run.git.head() != run.base_commit or not run.git.is_clean():
            raise ChangeError('repository changed after verification. Review a new plan.')
        if reviewed_plan(args, run, prompt) != exact_plan:
            raise ChangeError('reviewed plan changed after verification')
    moved = _moved_on(run, plan, already, args.record)
    if moved:
        abandon_run(run, model=model.label, outcome='refused', reason=moved, stream=_stderr)
        raise ChangeError(f'{moved}. Nothing was written; commit or stash your work, then run the command again')
    originals, attempts, result = Originals(), [], {}
    try:
        run.git.switch_new(run.branch)
        result = _attempts(args, run, model, index, plan, baseline, test_cmd, secret_values(prompt), already,
                           originals, attempts)
        if not result.get('passed'):
            return _give_up(run, model, project, plan, attempts, result.get('patch', ''))
        if run.git.head() != run.base_commit or run.git.current_branch() != run.branch:
            raise ChangeError('the repository moved to another commit or branch during the run, so nothing was committed')
    except BaseException as error:                   # also Ctrl-C: no edits and no empty branch are left behind
        kept = restore(project, originals)
        abandon_run(run, model=model.label, outcome='stopped', reason=f'{type(error).__name__}: {error}',
                    stream=_stderr)
        if kept:
            _stderr(f'left as they are, because they changed during the run: {", ".join(kept)}')
        raise
    warnings = _shrunk(project, originals)
    for warning in warnings:
        _stderr(f'WARNING {warning}')
    changed = [run.rel(project / rel) for rel in originals]
    before = {run.rel(project / rel): (hashlib.sha256(data).hexdigest() if data is not None else None)
              for rel, data in originals.items()}
    records = Originals({rel: (project / rel).read_bytes() if (project / rel).is_file() else None
                         for rel in ('pyproject.toml', 'pom.xml', 'CHANGELOG.md', MANIFEST.as_posix(),
                                     (CHANGES / f'{run.change}.json').as_posix())})
    try:
        committed = finish_run(
            run, subject=plan['subject'], body=plan.get('body', ''), model=model.label, files=changed, before=before,
            prompt=prompt, plan={k: plan[k] for k in ('summary', 'kind', 'targets', 'new_files') if k in plan},
            verification={'checks': result['checks'], 'attempts': attempts, **_left_by_convention(result),
                          **({'reviewed_plan_sha256': args.reviewed_digest} if exact_plan is not None else {})},
            changelog_line=plan.get('changelog', ''), origin='changed', signoff=args.signoff, stream=_stderr)
    except BaseException as error:
        if run.git.head() != run.base_commit:        # the commit is there; only something after it failed
            raise
        if isinstance(error, Exception):             # e.g. a hook refused it: the finished edits are kept
            emit_audit(audit_event(change=run.change, kind=run.kind, developer=run.developer, model=model.label,
                                   outcome='not committed', files_changed=0, project=project.name,
                                   reason=redact(str(error))[:500]), _stderr)
            raise ChangeError(
                f'{redact(str(error))}\nThe change passed its checks, but it is NOT committed. The finished edits are '
                f'in your working tree on {run.branch}: correct the cause and commit them there. To start again, put '
                f'them aside (git stash -u), go back (git switch {run.start_branch}), delete the branch (git branch '
                f'-D {run.branch}) and run the command again') from error
        run.git.run('reset', '-q', '--', *changed, *(run.rel(project / rel) for rel in records), check=False)
        restore(project, records)
        restore(project, originals)
        abandon_run(run, model=model.label, outcome='stopped', reason=type(error).__name__, stream=_stderr)
        raise
    report = {'success': True, **committed, 'plan': plan['subject'], 'checks': result['checks'],
              'attempts': len(attempts), **({'warnings': warnings} if warnings else {}), **_left_by_convention(result)}
    if args.pr:
        report['pull_request'] = _open_pr(run, plan, committed, result)
    return report


def _attempts(args, run, model: Model, index: CodeIndex, plan: Dict[str, Any], baseline: List[str],
              test_cmd: Optional[List[str]], known: List[str], already: Set[str], originals: Originals,
              attempts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Edit and verify until every check passes. Each failed attempt is undone before the next one, so what
    is tested is what is committed. `originals` and `attempts` belong to the caller.

    In a project with coding_convention.toml the findings about the changed functions go back to the model too,
    within the same attempts. With enforcement "warn" the attempt with the fewest is kept and they are listed;
    with "block" a finding that remains fails the change."""
    project = run.project_dir
    try:
        convention = load_convention(project)
    except ConventionError as error:
        raise ChangeError(str(error)) from None
    blocks = bool(convention) and convention.blocks(dt.date.today())
    told = EDIT_SYSTEM
    if convention:
        section = tomllib.loads((project / CONVENTION_FILE).read_text(encoding='utf-8-sig'))
        told = f"{EDIT_SYSTEM}\n{rules_prompt(section, 'java' if is_java(project) else 'python')}"
    best: Optional[Tuple[List[Edit], Dict[str, Any]]] = None   # "warn": passing edits with the fewest findings
    why_no_tests = '--no-tests was given' if args.no_tests else 'no tests found'
    failures: List[str] = []
    result: Dict[str, Any] = {}

    def undo() -> None:
        kept = restore(project, originals)
        if kept:
            raise ChangeError(f'{", ".join(kept)} changed while the run was working, and not by the run. The '
                              'file is left as it is; commit or stash it, then run the command again')
        originals.clear()
        originals.written.clear()
        originals.folders.clear()

    for attempt in range(1, args.max_attempts + 1):
        user = (f'Approved plan:\n{json.dumps(plan, indent=2)}\n\nCurrent sources:\n{_sources(index, plan)}'
                + (f'\n\nYour previous attempt failed these checks; fix them:\n' + '\n'.join(failures)
                   if failures else ''))
        try:
            edits = _edits(model.ask(told, user))
            refused = [why for why in (check_edit(e, plan, index, args.allow_infra) for e in edits) if why]
            if refused:
                raise ChangeError('\n'.join(f'refused edit: {r}' for r in refused))
            apply_edits(project, edits, originals)
            result = verify(project, list(originals), baseline, test_cmd, why_no_tests, known,
                            conventional=(convention, originals) if convention else None)
        except (ChangeError, SyntaxError, ValueError, OSError) as e:
            failures = str(e).split('\n') if str(e).startswith('refused edit: ') else [str(e)]
            attempts.append({'attempt': attempt, 'failures': failures})
            undo()
            continue
        findings = result.get('convention') or []
        attempts.append({'attempt': attempt, 'failures': result['failures'],
                         **({'convention': findings} if findings else {})})
        left = _leftovers(run, originals, already, args.record) if result['passed'] else []
        if result['passed'] and not left:
            fewest = best is None or len(findings) <= len(best[1]['convention'])
            if not findings or (not blocks and attempt == args.max_attempts and fewest):
                return result
            if blocks:
                result = {**result, 'passed': False, 'failures': [f'convention: {f}' for f in findings]}
                attempts[-1]['failures'] = result['failures']
            elif fewest:
                best = (edits, result)
        result['patch'] = diff(project, originals, run.rel(project) + '/')
        if left:                                     # not the model's to correct, and not the run's to delete
            result['passed'] = False
            attempts[-1]['failures'] = [
                f'these files changed too, but are not part of the change: {", ".join(left)}. The checks passed with '
                'them, so the commit would not be what was tested. Commit, remove or ignore them, then run again']
            undo()
            return result
        failures = result['failures'] + ([] if blocks else [f'convention: {f}' for f in findings])
        undo()
    if best:                                     # these bytes passed every check: apply them again
        apply_edits(project, best[0], originals)
        return best[1]
    return {**result, 'passed': False}


def _give_up(run, model, project: Path, plan, attempts, patch: str) -> Dict[str, Any]:
    root = run.repo_root
    (root / 'aidlc-change.patch').write_text(patch or '', encoding='utf-8')
    report = {'success': False, 'change_id': run.change, 'plan': plan, 'attempts': redact_all(attempts),
              'patch': 'aidlc-change.patch', 'message': 'verification failed; nothing was '
              'committed. The last attempt is in aidlc-change.patch for you to review or finish by hand.'}
    (root / 'aidlc-change-report.json').write_text(json.dumps(report, indent=2, default=str) + '\n', encoding='utf-8')
    abandon_run(run, model=model.label, outcome='failed verification',
                reason='; '.join(attempts[-1]['failures'])[:500] if attempts else '', stream=_stderr)
    return report


def _left_by_convention(result: Dict[str, Any]) -> Dict[str, List[str]]:
    """What the report, the change record and the pull request say about the convention: the findings that
    remain (enforcement "warn") and the exemption comments with their reasons."""
    named = {'convention_findings': result.get('convention'),
             'convention_exemptions': result.get('convention_exemptions')}
    return {key: value for key, value in named.items() if value}


def _open_pr(run, plan, committed, result: Dict[str, Any]) -> Dict[str, Any]:
    if not shutil.which('gh'):
        return {'opened': False, 'how': f'git push -u origin {run.branch} && gh pr create --head {run.branch}'}
    push = subprocess.run(['git', '-C', str(run.repo_root), 'push', '-u', 'origin', run.branch],
                          capture_output=True, text=True)
    if push.returncode != 0:
        return {'opened': False, 'error': push.stderr.strip()[-500:]}
    body = (f"{plan.get('summary', '')}\n\n**Plan**\n" +
            '\n'.join(f"- `{t['file']}::{t['region']}`: {t.get('why', '')}" for t in plan['targets']) +
            f"\n\n**Checks**\n" + '\n'.join(f'- {k}: {v if isinstance(v, str) else "see the change record"}'
                                          for k, v in result['checks'].items()) +
            ''.join(f"\n\n**{key.replace('_', ' ').capitalize()}**\n" + '\n'.join(f'- {line}' for line in lines)
                    for key, lines in _left_by_convention(result).items()) +
            f"\n\n**Change record** `{committed['change_record']}`\n\n"
            'Made with aidlc-change (A2C). Merge or rebase; a squash merge must keep the commit trailers.')
    proc = subprocess.run(['gh', 'pr', 'create', '--head', run.branch, '--base', run.start_branch,
                           '--title', plan['subject'], '--body', body], cwd=run.repo_root, capture_output=True, text=True)
    return {'opened': proc.returncode == 0, 'url': proc.stdout.strip(), 'error': proc.stderr.strip()[-500:]}


def _stderr(line: str) -> None:
    print(line, file=sys.stderr)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog='aidlc-change', description=__doc__.split('\n')[0])
    p.add_argument('--project', required=True, help='the project folder (with src/ and tests/)')
    p.add_argument('--prompt', help='the change request')
    p.add_argument('--prompt-file', help='the change request, from a file')
    p.add_argument('--reviewed-plan', help='JSON plan envelope from a trusted local reviewer')
    p.add_argument('--reviewed-digest', help='SHA-256 of the exact reviewed plan envelope')
    p.add_argument('--target', help='path::Class.method (relative to the project) to change')
    p.add_argument('--kind', choices=CHANGE_KINDS, help='feature | fix | refactor | breaking (else the plan proposes)')
    p.add_argument('--llm', help='profile:<E2A provider profile> or replay:<answers.json> (default: E2A_PROVIDER_PROFILE)')
    p.add_argument('--model-id', help='the model name recorded in the trailer and the change record')
    p.add_argument('--record', help='save the model\'s answers to this file, for replay')
    p.add_argument('--test-command', help='how to run the project\'s tests (default: pytest with src/ on the path)')
    p.add_argument('--no-tests', action='store_true', help='do not run the tests (the project CI still does)')
    p.add_argument('--max-attempts', type=int, default=MAX_ATTEMPTS)
    p.add_argument('--allow-infra', action='store_true', help='allow Terraform, CI and container files, and the rule files of coding agents, in the plan')
    p.add_argument('--author', help='locally: "Name <email>"; the email must be your git identity')
    p.add_argument('--signoff', action='store_true', help='add your Signed-off-by (never added on its own)')
    p.add_argument('--yes', action='store_true', help='do not ask to confirm the plan (the workflow)')
    p.add_argument('--pr', action='store_true', help='push the branch and open the pull request (gh)')
    return p


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        report = change(args, out=_stderr)        # the plan on stderr: stdout is only the JSON result
    except (ChangeError, ProvenanceError) as error:
        print(json.dumps({'success': False, 'error': str(error)}, indent=2))
        return 1
    print(json.dumps({k: v for k, v in report.items() if k != 'audit'}, indent=2, default=str))
    return 0 if report.get('success') else 1


if __name__ == '__main__':
    sys.exit(main())
