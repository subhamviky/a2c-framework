"""Which files did a generator write, and has anybody changed them since? (v1.14.0, A2C-014)

G2C records the SHA-256 of every file it writes in `<project>/.a2c/generated.json`; aidlc-build's
manifest holds the same for the whole project. A file on disk whose hash is in neither was changed
by a person (or written before v1.14.0, which cannot be told apart), so it is never overwritten.
To have a file generated again on purpose, delete it first.
A2C records the files it writes in the same way (A2C-018), and line endings alone are no change:
Git on Windows checks text out with CRLF (A2C-019)."""
import hashlib
import json
import posixpath
import threading
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set

RECORD = Path('.a2c') / 'generated.json'
MANIFEST = Path('.a2c') / 'manifest.json'
_RECORDING = threading.Lock()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _shas(data: bytes) -> Set[str]:
    """The hash of these bytes, and of the same text with the line endings of the other systems."""
    if b'\0' in data:                 # not a text
        return {_sha(data)}
    lf = data.replace(b'\r\n', b'\n')
    return {_sha(data), _sha(lf), _sha(lf.replace(b'\n', b'\r\n'))}


def same_content(path: Path, sha: Optional[str]) -> bool:
    """Is this the file with that recorded hash, whatever its line endings?"""
    return sha in _shas(Path(path).read_bytes())


def inside(root: Path, rel: str) -> Path:
    """The path of `rel` under `root`. A name in a request must never lead out of the folder."""
    path = (Path(root) / rel).resolve()
    if Path(root).resolve() not in path.parents:
        raise ValueError(f'{rel!r} is outside the output folder: nothing is written there')
    return path


def as_written(text: str) -> str:
    """The generators end every file with a newline."""
    return text if text.endswith('\n') else text + '\n'


def _hashes(path: Path) -> Dict[str, str]:
    try:
        files = json.loads(path.read_text(encoding='utf-8'))['files']
        return {str(k): str(v) for k, v in files.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def changed_targets(root: Path, outputs: Dict[str, Optional[str]]) -> List[str]:
    """The files of `outputs` ({path relative to root: new text}) that writing would lose changes in.
    With None for a text that is not known yet, only a recorded hash can tell: a file without a record
    is not reported (A2C-023)."""
    root = Path(root)
    record, manifest = _hashes(root / RECORD), _hashes(root / MANIFEST)
    changed = []
    for rel, text in outputs.items():
        path = inside(root, rel)
        if not path.is_file():
            continue
        known: Set[str] = {record.get(rel), manifest.get(f'{root.resolve().name}/{rel}')} - {None}
        if text is not None:
            known |= {_sha(text.encode('utf-8')), _sha(as_written(text).encode('utf-8'))}
        if known and not known & _shas(path.read_bytes()):
            changed.append(rel)
    return sorted(changed)


def record_outputs(root: Path, rels: Iterable[str]) -> None:
    """Remember the files just written."""
    root = Path(root)
    path = root / RECORD
    with _RECORDING:                  # a shared foundation is recorded by several orders at once
        files = _hashes(path)
        files.update({rel: _sha((root / rel).read_bytes()) for rel in rels})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'files': dict(sorted(files.items()))}, indent=2) + '\n', encoding='utf-8')


def as_generated(path: Path) -> bool:
    """Is this file recorded by a generator, and still what it wrote? False without a record."""
    path = Path(path).resolve()
    for root in path.parents:
        sha = _hashes(root / RECORD).get(path.relative_to(root).as_posix())
        if sha:
            return same_content(path, sha)
    return False


def recorded_files(output: Path, project: str) -> Dict[str, Set[str]]:
    """{path relative to the output folder: its hashes} from the manifest and the record of `project`."""
    root = Path(output) / project
    known: Dict[str, Set[str]] = {rel: {sha} for rel, sha in _hashes(root / MANIFEST).items()}
    for rel, sha in _hashes(root / RECORD).items():
        known.setdefault(posixpath.normpath(f'{project}/{rel}'), set()).add(sha)      # '../': a monorepo's workflows
    return known


def changed_since_build(output: Path, project: str) -> List[str]:
    """Files of an earlier aidlc-build of `project` in `output` that were changed since. A deleted
    file is not one: it is generated again. The manifest is written at the end of a build that
    succeeded, so the record of the files as they were written is read too (A2C-018)."""
    output = Path(output)
    return sorted(rel for rel, shas in recorded_files(output, project).items()
                  if (output / rel).is_file() and not shas & _shas((output / rel).read_bytes()))


def refusal(changed: List[str]) -> str:
    return (f'nothing was written, because these files were changed after they were generated (or have no record): '
            f'{", ".join(changed)}. Delete a file to have it generated again')
