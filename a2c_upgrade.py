"""Upgrading a scaffold (A2C v1.2, wave C design note C-02, item A-6).

Every `aidlc-build` writes `<project>/.a2c/manifest.json`: the A2C version, the request
and the SHA-256 of every generated file (paths relative to the repository root, so the
root workflows of a monorepo are included). `aidlc-build --upgrade <project>` then:

  1. regenerates the request with the installed (new) version into a temporary folder;
  2. replaces every file you have not changed (its hash equals the manifest);
  3. adds files the new version generates for the first time;
  4. for every file you have changed, writes a unified diff to `a2c-upgrade.patch`
     (from the old generated file to the new one, when a baseline is given; otherwise
     from your file to the new generated one) for you to review and apply;
  5. never touches a file that is not in the manifest, and never deletes one.

A file from step 4 stays pending until you change it (A2C-070): the manifest keeps its hash, and every
later upgrade names it again under `yours` and `still_pending` and writes its patch again. Once its content is
different from what the upgrade saw, the patch counts as handled, and the report says so in `notes`.
An upgrade that stops half way puts back every file it wrote.

v1.10.1: step 3 skips two kinds of new file, and reports them instead:
  - moved: a source file the new version generates under another path (the same file name
    as one the old version generated and the new one no longer does). Your file stays where
    it is; the generated copy is not added beside it.
  - needs a missing file: a new file that imports (or loads by path) a generated file you
    deleted, or a moved file that was not added (for example a contract test for a module you removed).
Both stay in the manifest, so the next upgrade keeps them out as files you deleted.

A project scaffolded before v1.2 has no manifest: pass `--baseline <dir>`, a folder
where the project's original A2C version regenerated the same request (the
aidlc-upgrade workflow does this with the version you name).
"""
import copy
import datetime as dt
import difflib
import hashlib
import json
import re
import tempfile
import tomllib
from importlib import metadata
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from a2c_convention import CONVENTION_FILE, NONE, ConventionError, parse_convention
from a2c_generated import recorded_files, same_content
from a2c_layout import GENERATED
from base_project_bootstrapper import SCAFFOLD_MARKER

MANIFEST = Path('.a2c') / 'manifest.json'
VOLATILE = {'docs/aidlc/build-report.json'}
SKIP_DIRS = {'.a2c', '.git', '.venv', '__pycache__', 'target', '.terraform', 'node_modules', '.pytest_cache'}


class UpgradeError(RuntimeError):
    """The upgrade cannot proceed safely."""


_NOT_MOVES = {'__init__.py', 'package-info.java', 'module-info.java'}


def _is_source(rel: str) -> bool:
    return rel.endswith(('.py', '.java')) and Path(rel).name not in _NOT_MOVES


def _moves(added: List[str], gone: List[str]) -> Dict[str, str]:
    """New path -> old path, for a source file whose name only one no-longer-generated file shares."""
    by_name: Dict[str, List[str]] = {}
    for rel in gone:
        if _is_source(rel):
            by_name.setdefault(Path(rel).name, []).append(rel)
    return {rel: by_name[Path(rel).name][0] for rel in added
            if _is_source(rel) and len(by_name.get(Path(rel).name, [])) == 1}


def _references(text: str, subject: str) -> bool:
    """Does a Python or Java file import the generated file `subject` (a path from the repository root),
    or name its path inside the project (a test that loads it with importlib)?"""
    parts = Path(subject).parts
    if len(parts) > 2 and '/'.join(parts[1:]) in text:
        return True
    if subject.endswith('.py') and Path(subject).name != '__init__.py':
        mod = list(parts[parts.index('src') + 1:] if 'src' in parts else parts[1:])
        mod[-1] = mod[-1][:-3]
        name, parent = '.'.join(mod), '.'.join(mod[:-1])
        pattern = rf'^\s*(?:from\s+{re.escape(name)}\s+import\b|import\s+{re.escape(name)}\b)'
        if parent:
            pattern += rf'|^\s*from\s+{re.escape(parent)}\s+import\s+[^\n]*\b{re.escape(mod[-1])}\b'
        return re.search(pattern, text, re.M) is not None
    if subject.endswith('.java') and 'java' in parts:
        fqn = list(parts[len(parts) - parts[::-1].index('java'):])
        cls = fqn[-1][:-5]
        pkg = '.'.join(fqn[:-1])
        if re.search(rf'^\s*import\s+{re.escape(pkg)}\.(?:{re.escape(cls)}|\*)\s*;', text, re.M):
            return True
        own = re.search(r'^\s*package\s+([\w.]+)\s*;', text, re.M)
        return bool(own and own.group(1) == pkg and re.search(rf'\b{re.escape(cls)}\b', text))
    return False


def a2c_version() -> str:
    try:
        return metadata.version('a2c-framework')
    except metadata.PackageNotFoundError:          # running from a checkout
        return 'unknown'


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generated_files(output: Path, project: str) -> Dict[str, str]:
    """{path relative to the repository root: sha256} of a build of `project` in `output`."""
    files = {}
    root = Path(output) / project
    for p in sorted(root.rglob('*')):
        rel = p.relative_to(root)
        if p.is_file() and not (SKIP_DIRS & set(rel.parts)) and rel.as_posix() not in VOLATILE:
            files[f'{project}/{rel.as_posix()}'] = sha(p)
    for name in GENERATED:                           # a monorepo's; other files with a similar name are not ours (A2C-059)
        p = Path(output) / '.github' / 'workflows' / f'{project}-{name}'
        if p.is_file():
            files[p.relative_to(output).as_posix()] = sha(p)
    instructions = Path(output) / '.github' / 'instructions' / f'{project}.instructions.md'
    if instructions.is_file():                       # B-4, monorepo: Copilot's file at the repository root
        files[instructions.relative_to(output).as_posix()] = sha(instructions)
    return files


def clean_request(request: Dict[str, Any]) -> Dict[str, Any]:
    """The request as the user wrote it (the CLI's own additions removed)."""
    r = copy.deepcopy(request)
    r.pop('_request_dir', None)
    r.get('context', {}).pop('contract_schemas', None)
    for part in (r.get('context'), r.get('harness'), (r.get('harness') or {}).get('scaffold')):
        if isinstance(part, dict):
            part.pop('output_path', None)         # v1.15.0 (A2C-048): --output names the folder, never the request
    return r


def built_files(output: Path, project: str) -> Dict[str, str]:
    """`generated_files` without the files a person added: a build into an existing project finds those too, and
    they are not its own (A2C-106). A file counts when a generator recorded it or an earlier manifest lists it."""
    files, known = generated_files(output, project), recorded_files(output, project)
    return {rel: sha for rel, sha in files.items() if rel in known} if known else files


def write_manifest(output: Path, project: str, request: Dict[str, Any],
                   convention: Optional[Dict[str, Any]] = None) -> Path:
    path = Path(output) / project / MANIFEST
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_manifest({'generator': 'a2c-framework', 'version': a2c_version(),
                                   'request': clean_request(request),
                                   'files': built_files(output, project),
                                   **({'coding_convention': convention} if convention else {})}), encoding='utf-8')
    return path


def dump_manifest(data: Dict[str, Any]) -> str:
    """The manifest as JSON: every key sorted except inside `request`, which keeps the order the
    user wrote. Generation follows that order (an output schema's fields become a model's fields in
    order), so an upgrade that reads the request back from the manifest must see the same order."""
    ordered = {k: (data[k] if k == 'request' else json.loads(json.dumps(data[k], sort_keys=True)))
               for k in sorted(data)}
    return json.dumps(ordered, indent=2) + '\n'


def _text(path: Path) -> List[str]:
    return path.read_text(encoding='utf-8', errors='replace').splitlines(keepends=True)


def upgrade(project_dir: Path, build: Callable[[Dict[str, Any], Path], Dict[str, Any]],
            request: Optional[Dict[str, Any]] = None, baseline: Optional[Path] = None) -> Dict[str, Any]:
    """Bring a scaffold to the installed A2C version. `build(request, output)` is aidlc-build."""
    project_dir = Path(project_dir).resolve()
    repo, project = project_dir.parent, project_dir.name
    manifest_path = project_dir / MANIFEST
    manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.is_file() else None
    if manifest is None and baseline is None:
        raise UpgradeError(f'{project}: no {MANIFEST}; pass --baseline <dir> (the same request regenerated by '
                           'the A2C version that scaffolded the project)')
    from_manifest = request is None
    request = request or (manifest or {}).get('request')
    if not request:
        raise UpgradeError('no request: pass --request, or keep the manifest')
    if request.get('context', {}).get('project_name') != project:
        raise UpgradeError(f"the request builds {request.get('context', {}).get('project_name')!r}, not {project!r}")
    old = manifest['files'] if manifest else generated_files(Path(baseline), project)
    dispositions = (manifest or {}).get('dispositions', {})   # v1.7: kept across upgrades
    origins = (manifest or {}).get('origins', {})      # v1.5 (AD-01): files aidlc-change changed are yours
    waiting = (manifest or {}).get('pending', {})      # A2C-070: {file: its hash when its patch was written}

    report = {'from': (manifest or {}).get('version', 'baseline'), 'to': a2c_version(), 'replaced': [],
              'added': [], 'unchanged': [], 'yours': [], 'kept_deleted': [], 'no_longer_generated': [],
              'moved': [], 'needs_missing_file': [], 'still_pending': [], 'notes': []}
    patches: List[str] = []
    pending: Dict[str, str] = {}
    with tempfile.TemporaryDirectory() as tmp, _PutBack() as files:
        # the temporary folder is empty: without the record it would be built as a new project (ADR 0012)
        record = _convention_to_follow(project_dir, (manifest or {}).get('coding_convention'))
        # without a new --request the file also outranks the section the first build was asked for
        own_file = from_manifest and record != NONE
        result = build({**clean_request(request), '_convention_record': record,
                        **({'_convention_wins': True} if own_file else {})}, Path(tmp))
        if not result.get('success'):
            raise UpgradeError(f"regeneration failed: {result.get('errors')}")
        new = generated_files(Path(tmp), project)
        if not new:
            raise UpgradeError('regeneration wrote no files into its temporary folder; nothing was changed')
        candidates = [rel for rel in new if old.get(rel) is None and not (repo / rel).exists()]
        moves = _moves(candidates, sorted(set(old) - set(new)))
        missing = [rel for rel in new if old.get(rel) is not None and not (repo / rel).exists()]
        missing += list(moves)
        held = set(moves)
        changed = True
        while changed:                                           # a test of a held file is held too
            changed = False
            for rel in candidates:
                if rel in held or not rel.endswith(('.py', '.java')):
                    continue
                text = (Path(tmp) / rel).read_text(encoding='utf-8', errors='replace')
                need = next((m for m in missing if _references(text, m)), None)
                if need:
                    held.add(rel)
                    missing.append(rel)
                    report['needs_missing_file'].append({'file': rel, 'needs': need})
                    changed = True
        for rel, old_rel in moves.items():
            report['moved'].append({'to': rel, 'from': old_rel, 'yours_kept': (repo / old_rel).exists()})
        handled: List[str] = []
        for rel, new_hash in new.items():
            if rel in held:
                continue
            current, fresh = repo / rel, Path(tmp) / rel
            old_hash = old.get(rel)
            if not current.exists():
                if old_hash is None:
                    files.write(current, fresh.read_bytes())
                    report['added'].append(rel)
                else:
                    report['kept_deleted'].append(rel)          # you deleted it: it stays deleted
                continue
            current_hash = sha(current)
            if (own_file and Path(rel).name == CONVENTION_FILE and old_hash is not None
                    and not same_content(current, old_hash)):
                report['unchanged'].append(rel)          # your edited file is what was followed: no patch for it
                continue
            as_left = rel in waiting and same_content(current, waiting[rel])    # line endings aside (A2C-019)
            still = as_left and not same_content(current, new_hash)             # its patch was not applied
            if rel in waiting and not as_left:
                handled.append(rel)
            if same_content(current, new_hash):                  # line endings alone are no change (A2C-019)
                report['unchanged'].append(rel)
            elif old_hash == new_hash and not still:
                report['unchanged'].append(rel)                  # the generator's output did not change: yours stays
            elif (old_hash is not None and same_content(current, old_hash) and not still
                  and origins.get(rel, {}).get('origin') != 'changed'):
                files.write(current, fresh.read_bytes())         # untouched by you: replaced
                report['replaced'].append(rel)
            else:                                                # changed by you: a patch to review
                before = Path(baseline) / rel if baseline and (Path(baseline) / rel).is_file() else current
                if still and same_content(before, new_hash):
                    before = current                             # the patch still waits, with this baseline too
                if before != current and same_content(before, new_hash):
                    report['unchanged'].append(rel)              # the generator did not change it
                    continue
                label = ('from the old generated file: apply it to your file with '
                         '`git apply --reject a2c-upgrade.patch` (hunks that meet your changes go to .rej files)'
                         if before != current else 'from YOUR file: applying it would discard your changes; '
                         'take only the parts you want')
                # git apply ignores text before the first '---' line of each file's diff
                patches.append(f'A2C {report["to"]} upgrade of {rel}, {label}\n' + ''.join(
                    difflib.unified_diff(_text(before), _text(fresh), f'a/{rel}', f'b/{rel}')))
                report['yours'].append(rel)
                pending[rel] = current_hash
                if still:
                    report['still_pending'].append(rel)
        report['no_longer_generated'] = sorted(set(old) - set(new))
        patch = repo / 'a2c-upgrade.patch'
        if patches:
            files.write(patch, '\n'.join(patches).encode('utf-8'))
            report['patch'] = str(patch)
        elif patch.exists():
            files.keep(patch)
            patch.unlink()
        if report['still_pending']:
            report['notes'].append('not applied since an earlier upgrade, so the patch was written again: '
                                   + ', '.join(report['still_pending']))
        if handled:
            report['notes'].append('counted as handled, because you changed the file after its patch was written: '
                                   + ', '.join(handled))
        files.keep(manifest_path)
        files.keep(project_dir / SCAFFOLD_MARKER)
        built = Path(tmp) / project / MANIFEST                # the convention the regeneration followed
        convention = (json.loads(built.read_text(encoding='utf-8')) if built.is_file() else {}).get('coding_convention')
        write_manifest_from(project_dir, request, new, origins, dispositions, pending, convention)
        _update_marker(project_dir / SCAFFOLD_MARKER, Path(tmp) / project / SCAFFOLD_MARKER)
    return report


def _convention_to_follow(project_dir: Path, recorded: Optional[Dict[str, Any]]) -> Any:
    """What the regeneration follows (ADR 0012): the project's own coding_convention.toml, which its people
    may have edited; the record when the file is gone; none for a project that records none."""
    if not recorded:
        return NONE
    own = project_dir / CONVENTION_FILE
    if not own.is_file():
        return recorded
    try:
        section = tomllib.loads(own.read_text(encoding='utf-8-sig'))
        if parse_convention(section) == parse_convention(recorded):
            return recorded                          # the same rules: the record stays as it was written
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, ConventionError) as error:
        raise UpgradeError(f'{CONVENTION_FILE}: {error}') from None
    return {key: value.isoformat() if isinstance(value, dt.date) else value for key, value in section.items()}


class _PutBack:
    """The files an upgrade writes. When it stops with an error, each one is put back as it was."""

    def __init__(self) -> None:
        self.before: Dict[Path, Optional[bytes]] = {}
        self.folders: List[Path] = []

    def keep(self, path: Path) -> None:
        self.before.setdefault(path, path.read_bytes() if path.is_file() else None)

    def write(self, path: Path, data: bytes) -> None:
        self.keep(path)
        self.folders += reversed([p for p in path.parents if not p.exists()])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def __enter__(self) -> '_PutBack':
        return self

    def __exit__(self, kind, error, trace) -> None:
        if kind is None:
            return
        for path, data in self.before.items():
            if data is not None:
                path.write_bytes(data)
            elif path.is_file():
                path.unlink()
        for folder in reversed(self.folders):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()


def _update_marker(current: Path, fresh: Path) -> None:
    """v1.13.0: P0's marker follows the upgraded request. A scaffold that never finished stays unfinished."""
    if not fresh.is_file():
        return
    if current.is_file() and '"state": "complete"' not in current.read_text(encoding='utf-8'):
        return
    current.parent.mkdir(parents=True, exist_ok=True)
    current.write_bytes(fresh.read_bytes())


def write_manifest_from(project_dir: Path, request: Dict[str, Any], files: Dict[str, str],
                        origins: Optional[Dict[str, Any]] = None,
                        dispositions: Optional[Dict[str, Any]] = None,
                        pending: Optional[Dict[str, str]] = None,
                        convention: Optional[Dict[str, Any]] = None) -> None:
    path = Path(project_dir) / MANIFEST
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {'generator': 'a2c-framework', 'version': a2c_version(), 'request': clean_request(request), 'files': files}
    if convention:
        data['coding_convention'] = convention
    if origins:
        data['origins'] = origins                   # v1.5 (AD-01): kept across upgrades
    if dispositions:
        data['dispositions'] = dispositions         # v1.7: completed / corrected, kept across upgrades
    if pending:
        data['pending'] = pending                   # A2C-070: files whose patch waits, with their hash
    path.write_text(dump_manifest(data), encoding='utf-8')
