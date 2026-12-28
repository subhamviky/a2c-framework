"""Carry a change from one job of aidlc-change.yml to the next (v1.20.0, A2C-083).

The workflow has three jobs, so that code a model wrote never runs beside a token that can write:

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

    python -I -m a2c_handoff pack --project svc --folder handoff --result result.json
    python -I -m a2c_handoff apply --project svc --folder handoff --digest <sha256>
    python -I -m a2c_handoff test --project svc
    python -I -m a2c_handoff commit --project svc --folder handoff --digest <sha256> [--allow-infra]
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
    branch = report.get('branch')
    if not report.get('success') or not branch:
        raise HandoffError('aidlc-change did not name its branch')
    commit = _git(repo, 'cat-file', 'commit', f'refs/heads/{branch}')
    if not _COMMIT.fullmatch(commit):
        raise HandoffError(f'{branch} is not one commit as aidlc-change writes it')
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'commit.txt').write_bytes(commit)
    (folder / 'change.patch').write_bytes(_git(
        repo, 'diff', '--binary', '--full-index', '--no-renames', '--no-color', '--no-ext-diff', '--no-textconv',
        '--src-prefix=a/', '--dst-prefix=b/', f'refs/heads/{branch}^', f'refs/heads/{branch}'))
    (folder / 'result.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return digest(folder)


def rebuild(project: Path, folder: Path, expected: str, allow_infra: bool = False,
            developer: Optional[Developer] = None) -> Dict[str, Any]:
    """Make the packed commit again on top of HEAD, in the object store only: no file is written to the
    working tree and nothing of the change runs. Returns {commit, base, branch, subject}."""
    if not re.fullmatch(r'[0-9a-f]{64}', expected or '') or digest(folder) != expected:
        raise HandoffError('the files are not the ones that were proposed (another SHA-256)')
    repo, prefix = _place(project)
    folder = Path(folder).resolve()
    raw = (folder / 'commit.txt').read_bytes()
    found = _COMMIT.fullmatch(raw)
    if not found:
        raise HandoffError('commit.txt is not a commit as aidlc-change writes it')
    head = _git(repo, 'rev-parse', 'HEAD').decode().strip()
    if found['parent'].decode() != head:
        raise HandoffError(f'the change starts from {found["parent"].decode()[:12]}, but {head[:12]} is checked out')
    with tempfile.TemporaryDirectory(prefix='aidlc-handoff-') as tmp:
        index = str(Path(tmp) / 'index')
        _git(repo, 'read-tree', 'HEAD', index=index)
        _git(repo, 'apply', '--cached', '--binary', '--whitespace=nowarn', str(folder / 'change.patch'), index=index)
        tree = _git(repo, 'write-tree', index=index).strip()
    if tree != found['tree']:
        raise HandoffError('the patch does not give the files of the commit')
    for name in _git(repo, 'diff-tree', '-r', '-z', '--no-renames', '--name-only', head, tree.decode()).split(b'\0')[:-1]:
        path = name.decode(errors='surrogateescape')
        rel = path[len(prefix):]
        if not path.startswith(prefix):
            raise HandoffError(f'{path!r} is outside the project')
        if (C.INFRA.search(rel) or C.AGENT_FILES.search(rel)) and not allow_infra:
            raise HandoffError(f'{path!r} needs allow_infra')
    if developer and (found['author'].decode(errors='replace') != developer.ident()
                      or found['committer'].decode(errors='replace') != f'{BOT_NAME} <{BOT_EMAIL}>'):
        raise HandoffError(f'the author of the commit is not {developer.ident()}, who started the run')
    branch = json.loads((folder / 'result.json').read_text(encoding='utf-8')).get('branch')
    named = re.fullmatch(rf'aidlc-change/{re.escape(Path(project).resolve().name)}/(chg-[0-9a-f]{{8}})', str(branch))
    if not named:
        raise HandoffError(f'{branch!r} is not a branch of this project\'s changes')
    commit = _git(repo, 'hash-object', '-t', 'commit', '-w', '--stdin', data=raw).decode().strip()
    _git(repo, 'cat-file', '-e', f'{commit}:{prefix}{(CHANGES / named[1]).as_posix()}.json')     # its change record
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
    args = parser.parse_args(argv)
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
            made = rebuild(project, Path(args.folder), args.digest, args.allow_infra, resolve_developer(Git(project)))
            _git(_place(project)[0], 'update-ref', f'refs/heads/{made["branch"]}', made['commit'], '0' * len(made['commit']))
            _output(**made)
    except (HandoffError, ProvenanceError, OSError, ValueError) as error:
        print(f'::error::{" ".join(str(error).split())}')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
