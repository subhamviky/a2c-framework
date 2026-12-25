"""aidlc-verify: the AI-DLC gate for a pull request, whoever or whatever wrote it.

    aidlc-verify --project reconciliation-service --base origin/main \\
        [--allow-infra] [--allow-regeneration] [--allow-fewer-tests] [--test-command "poetry run pytest -q"] \\
        [--report out.json]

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
  2. Fewer tests  the changed test and evaluation files together, before and after: fewer tests, fewer tests
               that run (a skip or xfail counts as not run), fewer checks in them, or fewer evaluation files,
               cases or expectations fail without --allow-fewer-tests. So does a Python test that ran before
               and is skipped now, whatever was added. A renamed or moved test counts the same.
               It counts and does not judge: an empty check still counts, so review stays
  3. Compile   every changed Python file; a Java project with Maven (without Maven, a changed Java file fails)
  4. Conformance  `e2a.conformance` over the project: no finding that the base did not have
               (framework-owned methods, the sealed lifecycle)
  5. Secret scan  E2A's secret patterns over every changed file
  6. Critic    the A2C critic's rules over every changed Python file (no provider SDK, own
               semaphore or rate limiter; the model is called through `_infer()`)
  7. Tests     only with --test-command; otherwise the project's own CI runs them

The gate checks commits. When the project has changes that are not committed, it stops with a message
instead of an answer about something else (exit status 2).

The three allowances are a maintainer's decision for one pull request: in CI they come from inputs
the caller wires to something a coding agent cannot set (a label only maintainers may apply, for
example). Exit status 0 when every check passed, 1 otherwise, 2 on a usage error. The report is
printed as JSON and, under GitHub Actions, written to the job summary.
"""
import argparse
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import a2c_change as C
import a2c_change_java as J

__all__ = ['path_findings', 'changed_files', 'fewer_findings', 'gate', 'main']

RECORDS = re.compile(r'(^|/)(\.a2c/|\.env\.example$)')
SECRETS_FILES = re.compile(r'(^|/)\.env[^/]*$')
DECLARATIONS = C.DEPENDENCIES
# v1.19.0 (A2C-082): what counts as a test or an evaluation file. pytest collects these names by default
PYTHON_TEST = re.compile(r'(^|/)(test_[^/]*|[^/]*_test)\.py$')
PYTHON_HELPER = re.compile(r'(^|/)tests?/([^/]+/)*[^/]+\.py$')         # an assert may move into a helper
JAVA_TEST = re.compile(r'(^|/)src/test/.*\.java$')
EVALS = re.compile(r'(^|/)evals/(?!.*\.md$)')
_SKIPS = {'skip', 'skipif', 'skipIf', 'skipUnless', 'xfail'}
_SKIP_CALLS = {'skip', 'xfail', 'importorskip', 'skipTest', 'SkipTest'}
_JAVA_TEST = re.compile(r'@(?:Test|ParameterizedTest|RepeatedTest|TestFactory|TestTemplate)\b')
_JAVA_SKIP = re.compile(r'@(?:Disabled\w*|Ignore)\b')
_JAVA_CHECK = re.compile(r'\b(?:assert\w*|verify\w*|andExpect\w*|expect\w*|fail)\s*\(')
# what a case says about itself or gives to the service; everything else in it is an expectation
_NOT_EXPECTED = {'id', 'note', 'input', 'simulated', 'description', 'name'}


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


def _last(node: ast.AST) -> str:
    """pytest.mark.skipif(...) -> skipif"""
    node = node.func if isinstance(node, ast.Call) else node
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ''


def _marks(node: ast.AST) -> List[str]:
    return [_last(d) for d in getattr(node, 'decorator_list', [])]


def _skips(body: List[ast.stmt]) -> bool:
    """`pytestmark = pytest.mark.skip`, or a call or raise that skips, directly in a module or a class."""
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        marks = isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'pytestmark' for t in node.targets)
        for part in ast.walk(node):
            if marks and isinstance(part, ast.Attribute) and part.attr in _SKIPS:
                return True
            if isinstance(part, ast.Call) and _last(part) in _SKIP_CALLS:
                return True
    return False


def _cases(function: ast.AST) -> int:
    """How often @pytest.mark.parametrize runs the test, as far as the lists are written out."""
    times = 1
    for mark in getattr(function, 'decorator_list', []):
        if isinstance(mark, ast.Call) and _last(mark) == 'parametrize':
            values = mark.args[1] if len(mark.args) > 1 else next((k.value for k in mark.keywords if k.arg == 'argvalues'), None)
            if isinstance(values, (ast.List, ast.Tuple, ast.Set)):
                times *= len(values.elts)
    return times


def _checks(tree: ast.AST) -> int:
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            count += not isinstance(node.test, ast.Constant)            # `assert True` checks nothing
        elif isinstance(node, ast.Call):
            count += _last(node).startswith('assert') or _last(node) in ('raises', 'warns', 'fail')
    return count


def _python_tests(text: str, collected: bool) -> Tuple[Dict[str, int], Dict[str, int], int]:
    """({test: cases}, the same without the skipped ones, checks) of one file."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return {}, {}, 0
    tests, skipped, functions = {}, set(), {}

    def visit(body, prefix, skip):
        skip = skip or _skips(body)
        for node in body:
            if isinstance(node, ast.ClassDef) and (node.name.startswith('Test') or node.bases):
                visit(node.body, f'{prefix}{node.name}::', skip or bool(_SKIPS & set(_marks(node))))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test'):
                name = prefix + node.name                        # a second definition replaces the first
                tests[name], functions[name] = _cases(node), node
                calls = any(isinstance(n, ast.Call) and _last(n) in _SKIP_CALLS for n in ast.walk(node))
                (skipped.add if skip or calls or _SKIPS & set(_marks(node)) else skipped.discard)(name)
            elif isinstance(node, (ast.If, ast.Try, ast.With)):
                visit(node.body + getattr(node, 'orelse', []), prefix, skip)

    if collected:
        visit(tree.body, '', False)
    # three tests with one assert each are worth as much as one test with three cases
    checks = _checks(tree) + sum((tests[n] - 1) * _checks(f) for n, f in functions.items())
    return tests, {n: c for n, c in tests.items() if n not in skipped}, checks


def _java_tests(text: str) -> Tuple[int, int, int]:
    code = J.mask(text)
    tests, first = len(_JAVA_TEST.findall(code)), re.search(r'\bclass\b', code)
    skips = [m.start() for m in _JAVA_SKIP.finditer(code)]
    whole = first and any(at < first.start() for at in skips)
    return tests, 0 if whole else max(tests - len(skips), 0), len(_JAVA_CHECK.findall(code))


def _leaves(value: Any) -> int:
    if isinstance(value, dict):
        return sum(_leaves(v) for v in value.values())
    return sum(_leaves(v) for v in value) if isinstance(value, list) else 1


def _evaluation(rel: str, text: str) -> Tuple[int, int]:
    """(cases, expectations) of an evaluation file: a list of cases, or groups of them. In another data
    file each line counts as a case."""
    if rel.endswith(('.jsonl', '.csv', '.yaml', '.yml')):
        return sum(bool(line.strip()) for line in text.splitlines()), 0
    if not rel.endswith('.json'):
        return 0, 0
    try:
        data = json.loads(text)
    except ValueError:
        return 0, 0
    groups = list(data.values()) if isinstance(data, dict) else [data]
    cases = [case for group in groups if isinstance(group, list) for case in group]
    return len(cases), sum(_leaves(v) for case in cases if isinstance(case, dict)
                           for key, v in case.items() if key not in _NOT_EXPECTED)


def _count(files: Dict[str, str]) -> Tuple[Dict[str, int], Dict[str, List[str]]]:
    """What the test and evaluation files hold together, and the names of the Python tests."""
    total = dict.fromkeys(('tests', 'tests that run', 'checks in tests', 'evaluation files', 'evaluation cases',
                           'expectations in evaluation cases'), 0)
    names: Dict[str, List[str]] = {'tests': [], 'tests that run': []}
    for rel, text in files.items():
        if PYTHON_TEST.search(rel) or PYTHON_HELPER.search(rel):
            tests, running, checks = _python_tests(text, bool(PYTHON_TEST.search(rel)))
            for key, found in (('tests', tests), ('tests that run', running)):
                total[key] += sum(found.values())
                names[key] += [f'{rel}::{name}' for name in found]
            total['checks in tests'] += checks
        elif JAVA_TEST.search(rel):
            for key, n in zip(('tests', 'tests that run', 'checks in tests'), _java_tests(text)):
                total[key] += n
        elif EVALS.search(rel):
            cases, expected = _evaluation(rel, text)
            total['evaluation files'] += 1
            total['evaluation cases'] += cases
            total['expectations in evaluation cases'] += expected
    return total, names


def fewer_findings(before: Dict[str, str], after: Dict[str, str]) -> List[str]:
    """Rule 2 over {path: text} of the changed files, before and after (A2C-082). The sums are compared, so a
    test may be renamed, moved to another file or split. A Python test that keeps its name and is skipped now
    is also named when new tests make up for it in the sum."""
    (old, old_names), (new, new_names) = _count(before), _count(after)
    out = []
    for key, n in old.items():
        if new[key] >= n:
            continue
        gone = [name for name in old_names.get(key, []) if name not in new_names[key]]
        out.append(f'fewer {key}: {new[key]}, before {n}' + (f' (no longer there: {", ".join(gone[:10])}'
                                                             f'{", ..." if len(gone) > 10 else ""})' if gone else '')
                   + "; needs a maintainer's allowance")
    skipped = [name for name in old_names['tests that run']
               if name in new_names['tests'] and name not in new_names['tests that run']]
    if skipped and new['tests that run'] >= old['tests that run']:
        out.append(f'tests that ran before are skipped now: {", ".join(skipped[:10])}{", ..." if len(skipped) > 10 else ""}'
                   "; needs a maintainer's allowance")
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


def _texts(repo: Path, project_rel: str, revision: str, paths: List[str]) -> Dict[str, str]:
    """The test and evaluation files among `paths`, as they are in `revision`."""
    prefix = f'{project_rel}/' if project_rel else ''
    return {p: _git(repo, 'show', f'{revision}:{prefix}{p}').lstrip('\ufeff') for p in paths
            if any(rule.search(p) for rule in (PYTHON_TEST, PYTHON_HELPER, JAVA_TEST, EVALS))}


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
         test_command: Optional[str] = None, report_file: Optional[Path] = None,
         allow_fewer_tests: bool = False) -> Dict[str, Any]:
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
                              'allowances': {'infra': allow_infra, 'regeneration': allow_regeneration,
                                             'fewer_tests': allow_fewer_tests}}
    paths = path_findings(changed, allow_infra, allow_regeneration)
    present = [p for s, p in changed if not s.startswith('D')]
    unread = [p for p in present if not (project / p).is_file()]     # never skip what cannot be read
    paths += [f'{p}: not a readable file here, so it was not checked' for p in unread]
    fewer = fewer_findings(_texts(repo, project_rel, merge_base, [p for s, p in changed if not s.startswith('A')]),
                           _texts(repo, project_rel, 'HEAD', present))
    # a broken link would also stop the conformance check, so the other checks wait until it is gone
    if unread:
        result = {'checks': {'others': 'not run, because a changed file cannot be read'}, 'failures': []}
    else:
        result = C.verify(project, present, _baseline_conformance(repo, project_rel, merge_base),
                          ['bash', '-c', test_command] if test_command else None)
    checks = {'paths': 'passed' if not paths else paths,
              'fewer_tests': f"allowed by a maintainer: {'; '.join(fewer)}" if fewer and allow_fewer_tests
              else fewer or 'passed', **result['checks']}
    if not test_command:
        checks['tests'] = "not run here: the project's own CI runs them (pass --test-command to run them)"
    failures = [f'paths: {p}' for p in paths] + ([] if allow_fewer_tests else fewer) + result['failures']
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
    parser.add_argument('--allow-fewer-tests', action='store_true',
                        help="a maintainer's allowance for fewer tests, checks or evaluation cases than before")
    parser.add_argument('--test-command', default='', help='run the project tests with this shell command')
    parser.add_argument('--report', default='', help='also write the JSON report to this file')
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        report = gate(Path(args.project), args.base, args.allow_infra, args.allow_regeneration,
                      args.test_command or None, args.report or None, args.allow_fewer_tests)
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
