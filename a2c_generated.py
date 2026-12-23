"""Which files did a generator write, and has anybody changed them since? (v1.14.0, A2C-014)

G2C records the SHA-256 of every file it writes in `<project>/.a2c/generated.json`; aidlc-build's
manifest holds the same for the whole project. A file on disk whose hash is in neither was changed
by a person (or written before v1.14.0, which cannot be told apart), so it is never overwritten.
To have a file generated again on purpose, delete it first."""
import hashlib
import json
from pathlib import Path
from typing import Dict, Iterable, List, Set

RECORD = Path('.a2c') / 'generated.json'
MANIFEST = Path('.a2c') / 'manifest.json'


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def as_written(text: str) -> str:
    """The generators end every file with a newline."""
    return text if text.endswith('\n') else text + '\n'


def _hashes(path: Path) -> Dict[str, str]:
    try:
        files = json.loads(path.read_text(encoding='utf-8'))['files']
        return {str(k): str(v) for k, v in files.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def changed_targets(root: Path, outputs: Dict[str, str]) -> List[str]:
    """The files of `outputs` ({path relative to root: new text}) that writing would lose changes in."""
    root = Path(root)
    record, manifest = _hashes(root / RECORD), _hashes(root / MANIFEST)
    changed = []
    for rel, text in outputs.items():
        path = root / rel
        if not path.is_file():
            continue
        data = path.read_bytes()
        known: Set[str] = {_sha(as_written(text).encode('utf-8')), record.get(rel, ''),
                           manifest.get(f'{root.resolve().name}/{rel}', '')}
        if _sha(data) not in known:
            changed.append(rel)
    return sorted(changed)


def record_outputs(root: Path, rels: Iterable[str]) -> None:
    """Remember the files just written."""
    root = Path(root)
    files = _hashes(root / RECORD)
    files.update({rel: _sha((root / rel).read_bytes()) for rel in rels})
    path = root / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'files': dict(sorted(files.items()))}, indent=2) + '\n', encoding='utf-8')


def changed_since_build(output: Path, project: str) -> List[str]:
    """Files of an earlier aidlc-build of `project` in `output` that were changed since. A deleted
    file is not one: it is generated again."""
    output = Path(output)
    return sorted(rel for rel, sha in _hashes(output / project / MANIFEST).items()
                  if (output / rel).is_file() and _sha((output / rel).read_bytes()) != sha)


def refusal(changed: List[str]) -> str:
    return (f'nothing was written, because these files were changed after they were generated (or have no record): '
            f'{", ".join(changed)}. Delete a file to have it generated again')
