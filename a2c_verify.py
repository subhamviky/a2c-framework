"""aidlc-verify: the AI-DLC gate for a pull request, whoever or whatever wrote it.

    aidlc-verify --project reconciliation-service --base origin/main \\
        [--allow-infra] [--allow-regeneration] [--test-command "poetry run pytest -q"] [--report out.json]

`aidlc-change` checks the edits its own model makes. A change written by a person, or by a managed
coding agent (Claude Code, OpenAI Codex, the GitHub Copilot coding agent, Gemini CLI), reaches the
repository as a pull request instead. This gate runs the same checks on that pull request:

  1. Paths     each file changed under the project since the merge base with --base:
               - `.a2c/` (A2C's records) and `.env.example`: only with --allow-regeneration, which a
                 maintainer grants to a pull request an A2C run made (aidlc-build --upgrade, aidlc-change)
               - any other `.env*` file: never
               - declarations (pyproject.toml, pom.xml, lock and requirements files): only with
                 --allow-regeneration (they come from the request: change it and regenerate)
               - Terraform, CI, Dockerfiles, compose files (a2c_change.INFRA): only with --allow-infra
               - CHANGELOG.md and everything else: allowed
  2. Compile   every changed Python file; a Java project with Maven (without Maven, a changed Java file fails)
  3. Conformance  `e2a.conformance` over the project: no finding that the base did not have
               (framework-owned methods, the sealed lifecycle)
  4. Secret scan  E2A's secret patterns over every changed file
  5. Critic    the A2C critic's rules over every changed Python file (no provider SDK, own
               semaphore or rate limiter; the model is called through `_infer()`)
  6. Tests     only with --test-command; otherwise the project's own CI runs them

The gate checks commits. When the project has changes that are not committed, it stops with a message
instead of an answer about something else (exit status 2).

The two allowances are a maintainer's decision for one pull request: in CI they come from inputs
the caller wires to something a coding agent cannot set (a label only maintainers may apply, for
example). Exit status 0 when every check passed, 1 otherwise, 2 on a usage error. The report is
printed as JSON and, under GitHub Actions, written to the job summary.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import a2c_change as C

__all__ = ['path_findings', 'changed_files', 'gate', 'main']

RECORDS = re.compile(r'(^|/)(\.a2c/|\.env\.example$)')
SECRETS_FILES = re.compile(r'(^|/)\.env[^/]*$')
DECLARATIONS = C.DEPENDENCIES


class VerifyError(RuntimeError):
    """The gate cannot run (not a git repository, unknown base, no project, changes not committed)."""


def path_findings(changed: List[Tuple[str, str]], allow_infra: bool, allow_regeneration: bool) -> List[str]:
    """Rule 1 over (status, path relative to the project) pairs; status is git's A/M/D/R letter."""
    out = []
    for status, rel in changed:
        verb = {'D': 'deleted', 'A': 'added'}.get(status[:1], 'changed')
        if RECORDS.search(rel):
            if not allow_regeneration:
                out.append(f'{rel} {verb}: A2C\'s records; only an A2C run (aidlc-build --upgrade, aidlc-change) writes them')
        elif SECRETS_FILES.search(rel):
            out.append(f'{rel} {verb}: environment files are never committed')
        elif DECLARATIONS.search(rel):
            if not allow_regeneration:
                out.append(f'{rel} {verb}: dependencies and versions come from the request; change the request and '
                           'regenerate')
        elif C.INFRA.search(rel) and not allow_infra:
            out.append(f'{rel} {verb}: infrastructure, CI or container file; needs a maintainer\'s allowance')
    return out


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, encoding='utf-8',
                          errors='surrogateescape')
    if proc.returncode != 0:
        raise VerifyError(f"git {' '.join(args)}: {proc.stderr.strip()}")
    return proc.stdout


def changed_files(repo: Path, project_rel: str, base: str) -> Tuple[str, List[Tuple[str, str]]]:
    """(merge base, [(status, path relative to the project)]) of HEAD against `base`."""
    merge_base = _git(repo, 'merge-base', base, 'HEAD').strip()
    # -z: git quotes a name with a special character otherwise, and no rule or file matches the quoted text
    out = _git(repo, 'diff', '--name-status', '--no-renames', '-z', merge_base, 'HEAD', '--', project_rel or '.')
    prefix = f'{project_rel}/' if project_rel else ''
    changed = []
    fields = out.split('\0')
    for status, path in zip(fields[::2], fields[1::2]):
        changed.append((status, path[len(prefix):] if path.startswith(prefix) else path))
    return merge_base, changed


def uncommitted(repo: Path, project_rel: str) -> List[str]:
    """Paths of the project that differ from HEAD or are new. The gate reads the list of changes from the
    commits and the contents from the disk, so its answer is only true when the two agree (A2C-072)."""
    out = _git(repo, 'status', '--porcelain', '--no-renames', '--untracked-files=all', '-z', '--', project_rel or '.')
    paths = []
    for entry in out.split('\0'):
        status, path = entry[:2], entry[3:]
        built = C.BUILD_OUTPUT & set(Path(path).parts) or '.egg-info/' in path
        if path and not (status == '??' and built):              # build output is no part of the change
            paths.append(path)
    return paths


def _baseline_conformance(repo: Path, project_rel: str, merge_base: str) -> List[str]:
    with tempfile.TemporaryDirectory(prefix='aidlc-verify-') as tmp:
        tree = Path(tmp) / 'base'
        _git(repo, 'worktree', 'add', '--detach', str(tree), merge_base)
        try:
            project = tree / project_rel if project_rel else tree
            return C._conformance(project) if project.is_dir() else []
        finally:
            _git(repo, 'worktree', 'remove', '--force', str(tree))


def gate(project: Path, base: str, allow_infra: bool = False, allow_regeneration: bool = False,
         test_command: Optional[str] = None, report_file: Optional[Path] = None) -> Dict[str, Any]:
    project = Path(project).resolve()
    if not project.is_dir():
        raise VerifyError(f'{project}: no such project folder')
    repo = Path(_git(project, 'rev-parse', '--show-toplevel').strip())
    project_rel = project.relative_to(repo).as_posix() if project != repo else ''
    own = Path(report_file).resolve() if report_file else None       # the report of an earlier run
    pending = [p for p in uncommitted(repo, project_rel) if repo / p != own]
    if pending:
        raise VerifyError(f'{len(pending)} changed file(s) are not committed: {", ".join(pending[:10])}'
                          f'{", ..." if len(pending) > 10 else ""}. The gate checks commits: commit your work (or '
                          'remove or ignore these files), then run it again')
    merge_base, changed = changed_files(repo, project_rel, base)
    report: Dict[str, Any] = {'project': project_rel or '.', 'base': base, 'merge_base': merge_base[:12],
                              'changed': [f'{s} {p}' for s, p in changed],
                              'allowances': {'infra': allow_infra, 'regeneration': allow_regeneration}}
    paths = path_findings(changed, allow_infra, allow_regeneration)
    present = [p for s, p in changed if not s.startswith('D')]
    unread = [p for p in present if not (project / p).is_file()]     # never skip what cannot be read
    paths += [f'{p}: not a readable file here, so it was not checked' for p in unread]
    # a broken link would also stop the conformance check, so the other checks wait until it is gone
    if unread:
        result = {'checks': {'others': 'not run, because a changed file cannot be read'}, 'failures': []}
    else:
        result = C.verify(project, present, _baseline_conformance(repo, project_rel, merge_base),
                          ['bash', '-c', test_command] if test_command else None)
    checks = {'paths': 'passed' if not paths else paths, **result['checks']}
    if not test_command:
        checks['tests'] = "not run here: the project's own CI runs them (pass --test-command to run them)"
    failures = [f'paths: {p}' for p in paths] + result['failures']
    report.update(passed=not failures, checks=checks, failures=failures)
    return report


def _summary(report: Dict[str, Any]) -> str:
    lines = [f"## aidlc-verify: {'passed' if report['passed'] else 'FAILED'}", '',
             f"Project `{report['project']}` against `{report['base']}` (merge base {report['merge_base']}), "
             f"{len(report['changed'])} changed file(s).", '', '| Check | Result |', '|---|---|']
    for name, value in report.get('checks', {}).items():
        text = value if isinstance(value, str) else '; '.join(str(v) for v in value)
        lines.append(f"| {name} | {text.replace('|', '/')[:400]} |")
    return '\n'.join(lines) + '\n'


def build_parser() -> argparse.ArgumentParser:
    """aidlc-verify's options (v1.12.0: a function, so a2c_request_schema can describe them)."""
    parser = argparse.ArgumentParser(prog='aidlc-verify', description=__doc__.split('\n')[0])
    parser.add_argument('--project', required=True, help='the service folder (the repository root for a single project)')
    parser.add_argument('--base', default='origin/main', help='the branch the pull request merges into')
    parser.add_argument('--allow-infra', action='store_true', help="a maintainer's allowance for infrastructure files")
    parser.add_argument('--allow-regeneration', action='store_true',
                        help="a maintainer's allowance for A2C's records and declarations: a pull request an A2C run "
                             '(aidlc-build --upgrade, aidlc-change) made')
    parser.add_argument('--test-command', default='', help='run the project tests with this shell command')
    parser.add_argument('--report', default='', help='also write the JSON report to this file')
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        report = gate(Path(args.project), args.base, args.allow_infra, args.allow_regeneration,
                      args.test_command or None, args.report or None)
    except VerifyError as error:
        print(json.dumps({'passed': False, 'error': str(error)}, indent=2))
        return 2
    text = json.dumps(report, indent=2)
    print(text)
    if args.report:
        Path(args.report).write_text(text + '\n', encoding='utf-8')
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8', errors='backslashreplace') as fh:
            fh.write(_summary(report))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
