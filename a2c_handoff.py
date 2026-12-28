"""Carry a commit from one job of a workflow to the next (v1.20.0, A2C-083; aidlc-scaffold.yml since v1.21.0).

aidlc-change.yml has three jobs, so that code a model wrote never runs beside a token that can write:

  propose  the model writes the change; nothing of it runs. `pack` puts the commit into a folder:
             change.patch  the difference, with the records in .a2c/
             commit.txt    the commit: its tree, parent, author and message
             result.json   what aidlc-change reported
           and prints one SHA-256 over the three files
  check    `apply` makes the commit again, `test` runs the project's tests. This job has no secret and a
           token that only reads
  open     `commit` makes the same commit and its branch, and runs nothing of it. Then the workflow pushes

`apply` and `commit` take the SHA-256 from the job propose, not from the job check: the tests could write
another one. They refuse files with another SHA-256, a commit that does not start from the checked-out
one, and a patch that does not give exactly the tree of the commit. So the commit that is opened is the
one that was tested. `commit` also refuses another author than the person who started the run, another
branch than the one of this change, and a file outside the project.

aidlc-scaffold.yml has two (A2C-093): `generate` runs aidlc-build with a token that only reads, and `push` makes
the same commit with `commit --scaffold` and pushes it. A scaffold may only add files: its folder, which must not
exist yet, and its own workflows and Copilot instructions at the repository root.

    python -I -m a2c_handoff pack --project svc --folder handoff --result result.json
    python -I -m a2c_handoff apply --project svc --folder handoff --digest <sha256>
    python -I -m a2c_handoff test --project svc
    python -I -m a2c_handoff commit --project svc --folder handoff --digest <sha256> [--allow-infra]
    python -I -m a2c_handoff commit --scaffold --project svc --folder handoff --digest <sha256>
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import a2c_change as C
from a2c_layout import GENERATED
from a2c_provenance import BOT_EMAIL, BOT_NAME, CHANGES, Developer, Git, ProvenanceError, resolve_developer

__all__ = ['HandoffError', 'pack', 'digest', 'rebuild', 'main']

FILES = ('change.patch', 'commit.txt', 'result.json')
_COMMIT = re.compile(rb'tree (?P<tree>[0-9a-f]{40,64})\nparent (?P<parent>[0-9a-f]{40,64})\n'
                     rb'author (?P<author>[^\n]*>) \d+ [+-]\d{4}\ncommitter (?P<committer>[^\n]*>) \d+ [+-]\d{4}\n\n(?P<message>.+)', re.S)


class HandoffError(RuntimeError):
    """The files are not the change that was proposed."""


def _git(repo: Path, *args: str, data: Optional[bytes] = None, index: Optional[str] = None) -> bytes:
    proc = subprocess.run(['git', '-C', str(repo), *args], input=data, capture_output=True,
                          env={**os.environ, **({'GIT_INDEX_FILE': index} if index else {})})
    if proc.returncode != 0:
        raise HandoffError(f"git {args[0]}: {proc.stderr.decode(errors='replace').strip()}")
    return proc.stdout


def _place(project: Path) -> Tuple[Path, str]:
    """(the repository, the project's path in it, with a slash at the end)."""
    project = Path(project).resolve()
    repo = Path(_git(project, 'rev-parse', '--show-toplevel').decode().strip())
    return repo, '' if project == repo else f'{project.relative_to(repo).as_posix()}/'


def _new_place(project: Path) -> Tuple[Path, str]:
    """The same for a folder at the root of the repository that does not exist yet."""
    project = Path(project).resolve()
    repo, above = _place(project.parent)
    if above or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*', project.name):
        raise HandoffError(f'{project.name!r} is not the name of a new project at the root of the repository')
    return repo, f'{project.name}/'


def digest(folder: Path) -> str:
    """One SHA-256 over the three files and their names."""
    out = hashlib.sha256()
    for name in FILES:
        path = Path(folder) / name
        if path.is_symlink() or not path.is_file():
            raise HandoffError(f'{name} is missing')
        out.update(f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {name}\n'.encode())
    return out.hexdigest()


def pack(project: Path, folder: Path, result: Path) -> str:
    """Write the commit of an aidlc-change run into `folder`; returns the SHA-256."""
    repo, _ = _place(project)
    report = json.loads(Path(result).read_text(encoding='utf-8'))
    branch = report.get('branch') or (report.get('provenance') or {}).get('branch')       # aidlc-change, aidlc-build
    if not report.get('success') or not branch:
        raise HandoffError('the run did not name its branch')
    commit = _git(repo, 'cat-file', 'commit', f'refs/heads/{branch}')
    if not _COMMIT.fullmatch(commit):
        raise HandoffError(f'{branch} is not one commit as A2C writes it')
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'commit.txt').write_bytes(commit)
    (folder / 'change.patch').write_bytes(_git(
        repo, 'diff', '--binary', '--full-index', '--no-renames', '--no-color', '--no-ext-diff', '--no-textconv',
        '--src-prefix=a/', '--dst-prefix=b/', f'refs/heads/{branch}^', f'refs/heads/{branch}'))
    (folder / 'result.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return digest(folder)


def rebuild(project: Path, folder: Path, expected: str, allow_infra: bool = False,
            developer: Optional[Developer] = None, scaffold: bool = False) -> Dict[str, Any]:
    """Make the packed commit again on top of HEAD, in the object store only: no file is written to the
    working tree and nothing of the change runs. Returns {commit, base, branch, subject}."""
    if not re.fullmatch(r'[0-9a-f]{64}', expected or '') or digest(folder) != expected:
        raise HandoffError('the files are not the ones that were proposed (another SHA-256)')
    repo, prefix = _new_place(project) if scaffold else _place(project)
    folder = Path(folder).resolve()
    raw = (folder / 'commit.txt').read_bytes()
    found = _COMMIT.fullmatch(raw)
    if not found:
        raise HandoffError('commit.txt is not a commit as A2C writes it')
    head = _git(repo, 'rev-parse', 'HEAD').decode().strip()
    if found['parent'].decode() != head:
        raise HandoffError(f'the change starts from {found["parent"].decode()[:12]}, but {head[:12]} is checked out')
    with tempfile.TemporaryDirectory(prefix='aidlc-handoff-') as tmp:
        index = str(Path(tmp) / 'index')
        _git(repo, 'read-tree', 'HEAD', index=index)
        _git(repo, 'apply', '--cached', '--binary', '--whitespace=nowarn', str(folder / 'change.patch'), index=index)
        tree = _git(repo, 'write-tree', index=index).strip()
    if scaffold and _git(repo, 'ls-tree', head, '--', prefix):
        raise HandoffError(f'{prefix} exists already: a scaffold makes a new project')
    if tree != found['tree']:
        raise HandoffError('the patch does not give the files of the commit')
    name = Path(project).resolve().name
    at_root = {f'.github/workflows/{name}-{f}' for f in GENERATED} | {f'.github/instructions/{name}.instructions.md'}
    fields = _git(repo, 'diff-tree', '-r', '-z', '--no-renames', '--name-status', head, tree.decode()).split(b'\0')
    for status, raw_path in zip(fields[::2], fields[1::2]):
        path = raw_path.decode(errors='surrogateescape')
        rel = path[len(prefix):]
        if scaffold and status != b'A':
            raise HandoffError(f'{path!r} is there already: a scaffold only adds files')
        if not path.startswith(prefix) and not (scaffold and path in at_root):
            raise HandoffError(f'{path!r} is outside the project')
        if (C.INFRA.search(rel) or C.AGENT_FILES.search(rel)) and not (allow_infra or scaffold):
            raise HandoffError(f'{path!r} needs allow_infra')
    if developer and (found['author'].decode(errors='replace') != developer.ident()
                      or found['committer'].decode(errors='replace') != f'{BOT_NAME} <{BOT_EMAIL}>'):
        raise HandoffError(f'the author of the commit is not {developer.ident()}, who started the run')
    report = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
    report = report.get('provenance') or {} if scaffold else report
    branch = str(report.get('branch'))
    change = str(report.get('change_id')) if scaffold else branch.rpartition('/')[2]
    if not re.fullmatch(r'chg-[0-9a-f]{8}', change) or branch != (f'aidlc/{name}' if scaffold else f'aidlc-change/{name}/{change}'):
        raise HandoffError(f'{branch!r} is not a branch of this project\'s changes')
    commit = _git(repo, 'hash-object', '-t', 'commit', '-w', '--stdin', data=raw).decode().strip()
    _git(repo, 'cat-file', '-e', f'{commit}:{prefix}{(CHANGES / change).as_posix()}.json')     # its change record
    return {'commit': commit, 'base': head, 'branch': branch,
            'subject': found['message'].decode(errors='replace').splitlines()[0].strip()}


def _output(**values: str) -> None:
    lines = ''.join(f'{key}={value}\n' for key, value in values.items())
    print(lines, end='')
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as fh:
            fh.write(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='a2c_handoff', description=__doc__.split('\n')[0])
    parser.add_argument('step', choices=['pack', 'apply', 'test', 'commit'])
    parser.add_argument('--project', required=True, help='the project folder')
    parser.add_argument('--folder', default='', help='the folder with the three files')
    parser.add_argument('--result', default='', help='pack: what aidlc-change printed')
    parser.add_argument('--digest', default='', help='apply, commit: the SHA-256 that pack printed')
    parser.add_argument('--allow-infra', action='store_true', help='apply, commit: as for aidlc-change')
    parser.add_argument('--scaffold', action='store_true', help='commit: a new project that aidlc-build made')
    args = parser.parse_args(argv)
    if args.scaffold and args.step != 'commit':
        parser.error('--scaffold goes with commit')
    project = Path(args.project)
    try:
        if args.step == 'pack':
            _output(digest=pack(project, Path(args.folder), Path(args.result)))
        elif args.step == 'apply':
            made = rebuild(project, Path(args.folder), args.digest, args.allow_infra)
            _git(_place(project)[0], 'switch', '-q', '--detach', made['commit'])
            print(f'{made["commit"]} is checked out')
        elif args.step == 'test':
            ok, out = C.run_tests(project.resolve(), C._test_command(project.resolve(), None))
            print(out)
            if ok is False:
                print('::error::The project\'s tests fail with this change (or already failed before it), so no pull '
                      'request is opened. The patch is in the artifact of this run')
                return 1
        else:
            repo = (_new_place if args.scaffold else _place)(project)[0]
            made = rebuild(project, Path(args.folder), args.digest, args.allow_infra, resolve_developer(Git(repo)), args.scaffold)
            _git(repo, 'update-ref', f'refs/heads/{made["branch"]}', made['commit'], '0' * len(made['commit']))
            _output(**made)
    except (HandoffError, ProvenanceError, OSError, ValueError) as error:
        print(f'::error::{" ".join(str(error).split())}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
