"""aidlc-verify: the AI-DLC gate for a pull request, whoever or whatever wrote it.

    aidlc-verify --project reconciliation-service --base origin/main \\
        [--allow-infra] [--allow-regeneration] [--allow-fewer-tests] [--test-command "poetry run pytest -q"] \\
        [--report out.json] [--no-project-code]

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
               - rule and settings files of coding agents (a2c_change.AGENT_FILES: AGENTS.md, .claude/,
                 .mcp.json ...): only with --allow-infra, or as A2C wrote them (the hash in the manifest)
               - CHANGELOG.md and everything else: allowed
               In the rest of the repository, the pipeline files (a2c_change.PIPELINE) and the files of
               coding agents follow the same rule (v1.20.0, A2C-081). Nothing else is checked there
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
  8. Convention  only for a project with coding_convention.toml: the changed Python functions against it
               (a2c_convention_check). With enforcement "warn" findings are reported and do not fail. Java is
               not checked yet

Maven and the test command run code of the pull request, and that code could change the gate beside it. With
--no-project-code the gate only reads files: Java is not compiled here, and --test-command is refused. The GitHub
workflow aidlc-verify.yml does so, and compiles and tests in another job (v1.21.0, A2C-092).

The gate checks commits. When the project has changes that are not committed, it stops with a message
instead of an answer about something else (exit status 2).

The three allowances are a maintainer's decision for one pull request. A label alone does not prove it,
because whoever may edit the pull request can set one: the GitHub workflow aidlc-verify.yml asks GitHub who
set the label and when (a2c_allowance). With another CI, pass an option only when a maintainer decided so.
The gate runs inside the repository it checks, so it cannot protect itself: a pull request can bring a
workflow that does not call it. Protect the pipeline files with CODEOWNERS and a ruleset.
Exit status 0 when every check passed, 1 otherwise, 2 on a usage error. The report is printed as JSON
and, under GitHub Actions, written to the job summary.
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
from typing import Any, Collection, Dict, List, Optional, Set, Tuple

import a2c_change as C
import a2c_change_java as J
from a2c_convention_check import CheckError, check_branch
from a2c_generated import _shas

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


def path_findings(changed: List[Tuple[str, str]], allow_infra: bool, allow_regeneration: bool,
                  as_generated: Collection[str] = ()) -> List[str]:
    """Rule 1 over (status, path relative to the project) pairs; status is git's A/M/D/R letter.
    `as_generated` names the files that are exactly as A2C wrote them."""
    out = []
    for status, rel in changed:
        verb = {'D': 'deleted', 'A': 'added'}.get(status[:1], 'changed')
        if RECORDS.search(rel):
            if not allow_regeneration:
                out.append(f'{rel} {verb}: A2C\'s records; only an A2C run (aidlc-build --upgrade, aidlc-change) writes them')
        elif SECRETS_FILES.search(rel):
            out.append(f'{rel} {verb}: environment files are never committed')
        elif C.AGENT_FILES.search(rel):
            if not allow_infra and rel not in as_generated:
                out.append(f'{rel} {verb}: rules or settings of a coding agent; needs a maintainer\'s allowance')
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
    prefix = f'{project_rel}/' if project_rel else ''
    return merge_base, [(status, path[len(prefix):] if path.startswith(prefix) else path)
                        for status, path in _changes(repo, merge_base, project_rel or '.')]


def _changes(repo: Path, merge_base: str, under: str = '.') -> List[Tuple[str, str]]:
    # -z: git quotes a name with a special character otherwise, and no rule or file matches the quoted text
    fields = _git(repo, 'diff', '--name-status', '--no-renames', '-z', merge_base, 'HEAD', '--', under).split('\0')
    return list(zip(fields[::2], fields[1::2]))


def protected_elsewhere(repo: Path, project_rel: str, merge_base: str) -> List[Tuple[str, str]]:
    """[(status, path from the repository root)] of the changed pipeline and agent files outside the project
    (A2C-081). Only what the pull request changed: the files other services have do not matter."""
    if not project_rel:
        return []
    return [(status, path) for status, path in _changes(repo, merge_base)
            if path != project_rel and not path.startswith(f'{project_rel}/')
            and (C.PIPELINE.search(path) or C.AGENT_FILES.search(path))]


def as_generated(repo: Path, project_rel: str, merge_base: str, paths: List[str], allow_regeneration: bool) -> Set[str]:
    """Those of `paths` (from the repository root) that are in HEAD as A2C wrote them: a manifest of the
    repository has their hash. Unless a maintainer allowed the regeneration, only a manifest of the project
    counts, and not one that the pull request changes: the gate does not protect manifests elsewhere."""
    if not paths:
        return set()
    changed = set() if allow_regeneration else {path for _, path in _changes(repo, merge_base)}
    known: Dict[str, str] = {}
    for manifest in _git(repo, 'ls-tree', '-r', '-z', '--name-only', 'HEAD').split('\0'):
        folder, _, name = manifest.rpartition('.a2c/manifest.json')
        if name or (folder and not folder.endswith('/')) or not manifest or manifest in changed:
            continue
        if project_rel and not allow_regeneration and not folder.startswith(f'{project_rel}/'):
            continue
        try:
            data = json.loads(_git(repo, 'show', f'HEAD:{manifest}'))
            project, files = data['request']['context']['project_name'], dict(data['files'])
        except (ValueError, KeyError, TypeError):
            continue
        above = folder[:-1].rpartition('/')[0]
        copilot = f'.github/instructions/{project}.instructions.md'          # a monorepo has it above the service
        for rel, sha in files.items():
            if rel.startswith(f'{project}/'):
                known[folder + rel[len(project) + 1:]] = sha
            elif rel == copilot and folder:
                known[f'{above}/{rel}' if above else rel] = sha
    present = {path for path in paths if path in known}
    regular = {entry.partition('\t')[2] for entry in _git(repo, 'ls-tree', '-r', '-z', 'HEAD').split('\0')
               if entry.startswith('100')} if present else set()               # a link is not the file
    return {path for path in present & regular if known[path] in _shas(_bytes(repo, f'HEAD:{path}'))}


def _bytes(repo: Path, name: str) -> bytes:
    return subprocess.run(['git', '-C', str(repo), 'show', name], capture_output=True, check=True).stdout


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
         allow_fewer_tests: bool = False, run_code: bool = True) -> Dict[str, Any]:
    if test_command and not run_code:
        raise VerifyError('a test command runs code of the project: leave out either the command or --no-project-code')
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
    prefix = f'{project_rel}/' if project_rel else ''
    elsewhere = protected_elsewhere(repo, project_rel, merge_base)
    agent_files = [path for path in [prefix + p for _, p in changed] + [p for _, p in elsewhere] if C.AGENT_FILES.search(path)]
    written = as_generated(repo, project_rel, merge_base, agent_files, allow_regeneration)
    if elsewhere:
        report['changed_outside_project'] = [f'{s} {p}' for s, p in elsewhere]
    paths = path_findings(changed, allow_infra, allow_regeneration,
                          {p[len(prefix):] for p in written if p.startswith(prefix)})
    paths += [f'{p} (outside the project): a pipeline file, or rules or settings of a coding agent; needs a '
              "maintainer's allowance" for _, p in elsewhere if not allow_infra and p not in written]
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
                          ['bash', '-c', test_command] if test_command else None, run_code=run_code)
    convention = None
    if not unread:
        try:
            convention = check_branch(project, merge_base, untracked=False)
        except CheckError as error:
            raise VerifyError(f'convention check: {error}') from None
    checks = {'paths': 'passed' if not paths else paths,
              'fewer_tests': f"allowed by a maintainer: {'; '.join(fewer)}" if fewer and allow_fewer_tests
              else fewer or 'passed', **result['checks']}
    if not test_command:
        checks['tests'] = ("not run here: the project's own CI runs them" + (' (pass --test-command to run them)' if run_code else
                           ', or another job of this workflow'))
    failures = [f'paths: {p}' for p in paths] + ([] if allow_fewer_tests else fewer) + result['failures']
    if convention:                                  # no coding_convention.toml: the report is as before
        found = convention['findings']
        checks['convention'] = ('passed' if not found else found if not convention['passed']
                                else f"warning only, {len(found)} finding(s): {'; '.join(found)}")
        if not convention['passed']:
            failures += [f'convention: {finding}' for finding in found]
        if convention['exemptions']:
            report['convention_exemptions'] = convention['exemptions']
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
    parser.add_argument('--allow-infra', action='store_true', help="a maintainer's allowance for infrastructure and CI files and for the rule files of "
                             'coding agents')
    parser.add_argument('--allow-regeneration', action='store_true',
                        help="a maintainer's allowance for A2C's records and declarations: a pull request an A2C run "
                             '(aidlc-build --upgrade, aidlc-change) made')
    parser.add_argument('--allow-fewer-tests', action='store_true',
                        help="a maintainer's allowance for fewer tests, checks or evaluation cases than before")
    parser.add_argument('--test-command', default='', help='run the project tests with this shell command')
    parser.add_argument('--no-project-code', action='store_true',
                        help='start nothing of the project, so do not compile Java either: another job does it')
    parser.add_argument('--report', default='', help='also write the JSON report to this file')
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        report = gate(Path(args.project), args.base, args.allow_infra, args.allow_regeneration,
                      args.test_command or None, args.report or None, args.allow_fewer_tests, not args.no_project_code)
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
