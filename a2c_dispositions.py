"""Dispositions (A2C v1.7): what happened to each generated file you changed.

The manifest says which files A2C generated and with what hash, so it can tell a file changed.
It cannot tell *why*. A disposition records that, per file:

  completed   the generator produced a skeleton or stub and a person finished it (expected work)
  corrected   the generator's output was wrong and a person fixed it (a defect in the generator)

Dispositions live in `.a2c/manifest.json` under `dispositions`, next to `origins`, and survive
`aidlc-build --upgrade`. Each stores the hash of the file when it was classified: if the file
changes again the disposition is stale and the file is unclassified until someone looks again.

  aidlc-provenance report  [--project DIR] [--json] [--require-disposition]
  aidlc-provenance mark    --as completed|corrected --reason TEXT [--project DIR] FILE...

`report` splits the generated files into unchanged / completed / corrected / unclassified /
deleted. A modified file whose first lines say "completed by hand" is shown as a *suggestion*;
the tool never records a disposition on its own. `--require-disposition` exits 1 while any
modified file is unclassified (a CI gate for teams that want the record complete).
"""
import argparse
import getpass
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from a2c_provenance import MANIFEST, _now

__all__ = ['DISPOSITIONS', 'DispositionError', 'classify', 'mark', 'main']

DISPOSITIONS = ('completed', 'corrected')
HINT = 'completed by hand'


class DispositionError(ValueError):
    pass


def _load(project_dir: Path) -> Dict[str, Any]:
    path = Path(project_dir) / MANIFEST
    if not path.is_file():
        raise DispositionError(f'no {MANIFEST} in {project_dir}: not an aidlc-build project')
    return json.loads(path.read_text(encoding='utf-8'))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _hint(path: Path) -> bool:
    try:
        head = '\n'.join(path.read_text(encoding='utf-8', errors='ignore').splitlines()[:20])
    except OSError:
        return False
    return HINT in head.lower()


def classify(project_dir: Path) -> Dict[str, Any]:
    """Every generated file in the manifest, sorted into one bucket. Paths are as the manifest keys
    them: relative to the repository root, which is the project directory's parent."""
    project_dir = Path(project_dir)
    manifest, root = _load(project_dir), project_dir.parent
    recorded = manifest.get('dispositions', {})
    out: Dict[str, Any] = {'unchanged': [], 'completed': [], 'corrected': [], 'unclassified': [],
                           'deleted': [], 'stale': [], 'suggested_completed': []}
    for rel, generated_hash in sorted(manifest.get('files', {}).items()):
        path = root / rel
        if not path.is_file():
            out['deleted'].append(rel)
            continue
        current = _sha(path)
        if current == generated_hash:
            out['unchanged'].append(rel)
            continue
        entry = recorded.get(rel)
        if entry and entry.get('sha256') == current:
            out[entry['disposition']].append(rel)
            continue
        if entry:
            out['stale'].append(rel)          # classified, then changed again
        out['unclassified'].append(rel)
        if _hint(path):
            out['suggested_completed'].append(rel)
    total = len(manifest.get('files', {}))
    out['total'] = total
    out['modified'] = len(out['completed']) + len(out['corrected']) + len(out['unclassified'])
    return out


def mark(project_dir: Path, rel_paths: List[str], disposition: str, reason: str,
         by: Optional[str] = None) -> List[str]:
    if disposition not in DISPOSITIONS:
        raise DispositionError(f'disposition must be one of {DISPOSITIONS}')
    if not reason.strip():
        raise DispositionError('--reason is required: say what was missing or wrong')
    project_dir = Path(project_dir)
    manifest, root = _load(project_dir), project_dir.parent
    files = manifest.get('files', {})
    records = manifest.setdefault('dispositions', {})
    for rel in rel_paths:
        if rel not in files:
            raise DispositionError(f'{rel}: not a generated file (see `files` in {MANIFEST})')
        path = root / rel
        if not path.is_file():
            raise DispositionError(f'{rel}: file is missing')
        if _sha(path) == files[rel]:
            raise DispositionError(f'{rel}: unchanged since generation, nothing to classify')
        records[rel] = {'disposition': disposition, 'reason': reason.strip(), 'by': by or getpass.getuser(),
                        'at': _now(), 'sha256': _sha(path)}
    from a2c_upgrade import dump_manifest      # the request keeps its order
    (project_dir / MANIFEST).write_text(dump_manifest(manifest), encoding='utf-8')
    return list(rel_paths)


def _find_project(start: Path) -> Path:
    start = Path(start).resolve()
    if (start / MANIFEST).is_file():
        return start
    found = sorted(p.parent.parent for p in start.glob(f'*/{MANIFEST}'))
    if len(found) == 1:
        return found[0]
    raise DispositionError('run inside a project (or its repository root with one project); '
                           'otherwise pass --project DIR' if not found else
                           f'several projects here ({", ".join(p.name for p in found)}); pass --project DIR')


def _print(report: Dict[str, Any]) -> None:
    n, mod = report['total'], report['modified']
    print(f"generated files: {n}; unchanged {len(report['unchanged'])}; modified {mod} "
          f"(completed {len(report['completed'])}, corrected {len(report['corrected'])}, "
          f"unclassified {len(report['unclassified'])}); deleted {len(report['deleted'])}")
    for key in ('corrected', 'completed', 'unclassified', 'deleted'):
        for rel in report[key]:
            note = ' (suggested: completed)' if key == 'unclassified' and rel in report['suggested_completed'] else ''
            note += ' [stale: changed since classified]' if rel in report['stale'] else ''
            print(f'  {key:<12} {rel}{note}')
    if n:
        passed = len(report['unchanged']) + len(report['completed'])
        print(f'accepted without correction: {passed}/{n} '
              f'({100 * passed // n}%); corrected: {len(report["corrected"])}')


def build_parser() -> argparse.ArgumentParser:
    """aidlc-provenance's options (v1.12.0: a function, so a2c_request_schema can describe them)."""
    ap = argparse.ArgumentParser(prog='aidlc-provenance', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    rep = sub.add_parser('report', help='split the generated files by what happened to them')
    rep.add_argument('--project', default='.')
    rep.add_argument('--json', action='store_true')
    rep.add_argument('--require-disposition', action='store_true',
                     help='exit 1 while any modified file has no (current) disposition')
    mk = sub.add_parser('mark', help='record why generated files were changed')
    mk.add_argument('files', nargs='+', help='paths as in the manifest (relative to the repository root)')
    mk.add_argument('--as', dest='disposition', required=True, choices=DISPOSITIONS)
    mk.add_argument('--reason', required=True)
    mk.add_argument('--project', default='.')
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    try:
        project = _find_project(Path(args.project))
        if args.cmd == 'mark':
            done = mark(project, args.files, args.disposition, args.reason)
            print(f'marked {len(done)} file(s) as {args.disposition}')
            return 0
        report = classify(project)
    except DispositionError as e:
        print(f'error: {e}', file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True)) if args.json else _print(report)
    return 1 if args.require_disposition and report['unclassified'] else 0


if __name__ == '__main__':
    sys.exit(main())
