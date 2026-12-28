"""B-4 and the AI-DLC gate: aidlc-build writes the coding agents' standing context, and aidlc-verify
checks a pull request whoever wrote it. No network, no model: the "pull requests" are commits made
here, the way a person or a managed coding agent would push them."""
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import a2c_cli
import a2c_verify as V

passed = 0
HERE = Path(__file__).resolve().parent
REQUEST = json.loads((HERE / 'examples' / 'requests' / 'python-gcp-service.json').read_text())
PROJECT = 'image-py-service'
AGENT = 'src/image_py_service/agents/image_agent.py'


def check(name, ok):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name)
    if not ok:
        sys.exit(1)
    passed += 1


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def build(output, layout=None):
    request = json.loads(json.dumps(REQUEST))
    if layout:
        request['context']['repository_layout'] = layout
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        return a2c_cli.build(request, Path(output))


def pull_request(repo, name, edit, force=(), **allow):
    """Branch from main, apply `edit(project)`, commit, run the gate, return its report."""
    git(repo, 'switch', '-q', 'main')
    git(repo, 'switch', '-q', '-c', name)
    edit(repo / PROJECT)
    git(repo, 'add', '-A')
    for rel in force:                            # an ignored file a careless change commits anyway
        git(repo, 'add', '-f', f'{PROJECT}/{rel}')
    git(repo, 'commit', '-q', '-m', name)
    return V.gate(repo / PROJECT, 'main', **allow)


def append(rel, text):
    def edit(project):
        path = project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((path.read_text() if path.exists() else '') + text, encoding='utf-8')
    return edit


def failed(report, check_name):
    return report['checks'].get(check_name) not in ('passed', None) and not report['passed']


# ------------------------------------------------------------------ B-4: the standing context
with tempfile.TemporaryDirectory() as tmp:
    report = build(tmp)
    root = Path(tmp) / PROJECT
    check('the build succeeds and reports the standing context', report['success'] and report.get('standing_context'))
    agents = (root / 'AGENTS.md').read_text()
    check('AGENTS.md is written from the request: the service, its agent and the generator version',
          '# image-py-service: rules for coding agents' in agents and 'a2c-framework' in agents
          and REQUEST['prompt']['user_prompt'].split('\n')[0].strip()[:40] in agents)
    check('AGENTS.md names every rule the gate enforces and the command that runs it',
          all(name in agents for name, _ in __import__('a2c_standing_context').RULES)
          and 'aidlc-verify --project . --base origin/main' in agents)
    check('CLAUDE.md imports AGENTS.md: one source for both tools', (root / 'CLAUDE.md').read_text().startswith('@AGENTS.md'))
    instructions = root / '.github' / 'instructions' / f'{PROJECT}.instructions.md'
    check('Copilot instructions apply to the whole single-project repository',
          instructions.read_text().startswith('---\napplyTo: "**"\n---'))
    files = json.loads((root / '.a2c' / 'manifest.json').read_text())['files']
    check('the manifest records all three, so --upgrade keeps them current',
          {f'{PROJECT}/AGENTS.md', f'{PROJECT}/CLAUDE.md',
           f'{PROJECT}/.github/instructions/{PROJECT}.instructions.md'} <= set(files))

with tempfile.TemporaryDirectory() as tmp:
    report = build(tmp, 'monorepo')
    moved = Path(tmp) / '.github' / 'instructions' / f'{PROJECT}.instructions.md'
    check('monorepo: the Copilot file moves to the repository root and is scoped to the service',
          moved.is_file() and f'applyTo: "{PROJECT}/**"' in moved.read_text()
          and not (Path(tmp) / PROJECT / '.github' / 'instructions').exists())
    check('monorepo: AGENTS.md verifies the service folder',
          f'aidlc-verify --project {PROJECT} --base origin/main' in (Path(tmp) / PROJECT / 'AGENTS.md').read_text())
    files = json.loads((Path(tmp) / PROJECT / '.a2c' / 'manifest.json').read_text())['files']
    check('monorepo: the manifest records the moved file', f'.github/instructions/{PROJECT}.instructions.md' in files)

# ------------------------------------------------------------------ the gate
check('path rules: records and declarations need regeneration, infra needs its allowance, .env never',
      V.path_findings([('M', '.a2c/manifest.json'), ('M', 'pyproject.toml'), ('M', 'infra/main.tf'),
                       ('A', '.env'), ('M', 'CHANGELOG.md'), ('M', 'src/x.py')], False, False) and
      [f.split(' ')[0] for f in V.path_findings([('M', '.a2c/manifest.json'), ('M', 'pyproject.toml'),
                                                 ('M', 'infra/main.tf'), ('A', '.env'), ('M', 'CHANGELOG.md'),
                                                 ('M', 'src/x.py')], False, False)]
      == ['.a2c/manifest.json', 'pyproject.toml', 'infra/main.tf', '.env'])
check('with both allowances only the .env file still fails',
      [f.split(' ')[0] for f in V.path_findings([('M', '.a2c/manifest.json'), ('M', 'pyproject.toml'),
                                                 ('M', 'infra/main.tf'), ('A', '.env')], True, True)] == ['.env'])

# A2C-082: what is counted, without a repository
T = 'tests/test_a.py'
BASE = '''import pytest

class TestOrders:
    def test_total(self):
        assert total(2) == 4
        assert total(0) == 0

@pytest.mark.parametrize('n', [1, 2, 3])
def test_limits(n):
    assert limit(n)

def test_refused():
    with pytest.raises(ValueError):
        total(-1)
'''


def fewer(before, after):
    return ' | '.join(V.fewer_findings(before, after))


for name, change, words in (
        ('a deleted test', lambda t: t.split('def test_refused')[0], ('fewer tests: 4, before 5', f'{T}::test_refused')),
        ('a test that is no longer collected', lambda t: t.replace('def test_refused', 'def check_refused'), ('fewer tests:',)),
        ('a test class that is no longer collected', lambda t: t.replace('class TestOrders', 'class Orders'), ('fewer tests:',)),
        ('a test replaced by a second one of the same name', lambda t: t.replace('test_refused', 'test_limits'), ('fewer tests:',)),
        ('@pytest.mark.skip', lambda t: t.replace('def test_refused', '@pytest.mark.skip\ndef test_refused'),
         ('fewer tests that run: 4, before 5', 'test_refused')),
        ('skipif', lambda t: t.replace('def test_refused', '@pytest.mark.skipif(True, reason="x")\ndef test_refused'),
         ('fewer tests that run',)),
        ('xfail', lambda t: t.replace('def test_refused', '@pytest.mark.xfail\ndef test_refused'), ('fewer tests that run',)),
        ('pytest.skip() in the test', lambda t: t.replace('    with pytest', '    pytest.skip("later")\n    with pytest'),
         ('fewer tests that run',)),
        ('pytestmark', lambda t: t.replace('class Test', 'pytestmark = pytest.mark.skip\nclass Test'), ('that run: 0, before 5',)),
        ('a skipped class', lambda t: t.replace('class Test', '@unittest.skip("x")\nclass Test'), ('that run: 4, before 5',)),
        ('a removed assert', lambda t: t.replace('        assert total(0) == 0\n', ''), ('fewer checks in tests: 5, before 6',)),
        ('an assert that checks nothing', lambda t: t.replace('assert total(0) == 0', 'assert True'), ('fewer checks in tests',)),
        ('removed cases of one test', lambda t: t.replace('[1, 2, 3]', '[1]'), ('fewer tests: 3, before 5',)),
        ('a test file that does not parse', lambda t: t + 'def (', ('fewer tests: 0',))):
    found = fewer({T: BASE}, {T: change(BASE)})
    check(f'A2C-082 {name} is found', all(w in found for w in words))
check('A2C-082 a skipped test is found although new tests were added', fewer({T: BASE}, {
    T: BASE.replace('def test_refused', '@pytest.mark.skip\ndef test_refused') + 'def test_b():\n    assert f(1)\ndef test_c():\n    assert f(2)\n'})
    == f"tests that ran before are skipped now: {T}::test_refused; needs a maintainer's allowance")
check('A2C-082 a test that was skipped before may stay skipped', fewer(
    {T: '@pytest.mark.skip\n' + 'def test_a():\n    assert f(1)\n'},
    {T: '@pytest.mark.skip\n' + 'def test_a():\n    assert f(1)\ndef test_b():\n    assert f(2)\n'}) == '')
half = BASE.index('@pytest')
for name, after in (
        ('a renamed test', {T: BASE.replace('test_refused', 'test_negative_is_refused')}),
        ('a renamed file', {'tests/orders/test_orders.py': BASE}),
        ('a test moved to another file', {T: BASE[:half], 'tests/test_b.py': 'import pytest\n' + BASE[half:]}),
        ('three cases written as three tests', {T: BASE.replace("@pytest.mark.parametrize('n', [1, 2, 3])\n", '').replace(
            'def test_limits(n):\n    assert limit(n)\n', ''.join(f'def test_limit_{n}():\n    assert limit({n})\n' for n in (1, 2, 3)))}),
        ('an assert moved into a helper of tests/', {T: BASE.replace('    assert limit(n)', '    holds(n)'),
                                                     'tests/helper.py': 'def holds(n):\n' + '    assert limit(n)\n' * 3}),
        ('an added test', {T: BASE + 'def test_more():\n    assert 1 < two()\n'})):
    check(f'A2C-082 {name} passes', fewer({T: BASE}, after) == '')
check('A2C-082 and back from three tests to three cases', fewer(
    {T: 'def test_a():\n    assert f(1)\ndef test_b():\n    assert f(2)\n'},
    {T: "@pytest.mark.parametrize('n', [1, 2])\ndef test_f(n):\n    assert f(n)\n"}) == '')
J_T = 'src/test/java/com/acme/OrderTests.java'
JAVA = '''class OrderTests {
    @Test void total() { assertThat(total(2)).isEqualTo(4); }
    // @Test is only a word here, and so is "assertThat("
    @ParameterizedTest void limits(int n) { assertTrue(limit(n)); }
}
'''
for name, after, word in (
        ('a deleted file', {}, 'fewer tests: 0, before 2'),
        ('a removed @Test', {J_T: JAVA.replace('@Test void', 'void')}, 'fewer tests: 1, before 2'),
        ('@Disabled', {J_T: JAVA.replace('@Test void', '@Disabled("x") @Test void')}, 'that run: 1, before 2'),
        ('a disabled class', {J_T: '@Disabled\n' + JAVA}, 'that run: 0, before 2'),
        ('a removed check', {J_T: JAVA.replace('assertTrue(limit(n));', '')}, 'fewer checks in tests: 1, before 2')):
    check(f'A2C-082 Java: {name} is found', word in fewer({J_T: JAVA}, after))
check('A2C-082 Java: a renamed and moved test passes', fewer(
    {J_T: JAVA}, {'src/test/java/com/acme/a/OrdersTests.java': JAVA.replace('OrderTests', 'OrdersTests')}) == '')
GOLD, RED = 'evals/golden.json', 'evals/redteam.json'
CASES = [{'id': 'a', 'note': 'n', 'input': {'query': 'q'}, 'expect': {'refusal': False, 'contains': ['x', 'y']}},
         {'id': 'b', 'input': {'query': 'r'}, 'expect': {'refusal': True}}]
gold, red = {GOLD: json.dumps(CASES)}, {RED: json.dumps({'injections': ['p', 'q'], 'pii': [{'text': 't', 'must_not_contain': ['4']}]})}
weak = json.loads(json.dumps(CASES))
weak[0]['expect']['contains'].pop()
for name, before, after, word in (
        ('a deleted golden set', gold, {}, 'fewer evaluation files: 0, before 1'),
        ('a removed case', gold, {GOLD: json.dumps(CASES[:1])}, 'fewer evaluation cases: 1, before 2'),
        ('a removed expectation', gold, {GOLD: json.dumps(weak)}, 'fewer expectations in evaluation cases: 3, before 4'),
        ('a removed red-team case', red, {RED: json.dumps({'injections': ['p'], 'pii': [{'text': 't', 'must_not_contain': ['4']}]})},
         'fewer evaluation cases: 2, before 3'),
        ('a golden set that is no JSON', gold, {GOLD: '[]]'}, 'fewer evaluation cases: 0')):
    check(f'A2C-082 evals: {name} is found', word in fewer(before, after))
check('A2C-082 evals: another order, another question and a renamed file pass', fewer(
    {**gold, **red}, {'evals/orders.json': json.dumps([{**c, 'input': {'query': 'new'}} for c in reversed(CASES)], indent=4), **red}) == '')

with tempfile.TemporaryDirectory() as tmp:
    repo = Path(tmp) / 'repo'
    repo.mkdir()
    git(repo, 'init', '-q', '-b', 'main')
    for key, value in (('user.name', 'Jane Developer'), ('user.email', 'jane@example.com'),
                       ('commit.gpgsign', 'false')):
        git(repo, 'config', key, value)
    check('a service to change', build(repo)['success'])
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', 'scaffold')

    good = pull_request(repo, 'agent/good', append(AGENT, '\n\ndef degraded_reason(code):\n'
                                                          '    """The reason shown with a degraded answer."""\n'
                                                          '    return f"degraded: {code}"\n'))
    check('a hook-level change passes every check', good['passed'] and good['checks']['paths'] == 'passed'
          and good['checks']['conformance'] == 'passed' and good['checks']['critic_concurrency'] == 'passed')
    check('the report lists the change against the merge base', good['changed'] == [f'M {AGENT}'])
    check('tests are reported as not run here, not as passed', good['checks']['tests'].startswith('not run here'))

    def shift(project):
        path = project / AGENT
        path.write_text('# a comment that moves every line down\n' + path.read_text(), encoding='utf-8')
    check('moving existing code down a line is not a new conformance finding',
          pull_request(repo, 'agent/shift', shift)['passed'])

    sealed = pull_request(repo, 'agent/sealed', append('.a2c/manifest.json', ' '))
    check("editing A2C's manifest fails the gate", failed(sealed, 'paths') and '.a2c/manifest.json' in
          ' '.join(sealed['checks']['paths']))
    git(repo, 'switch', '-q', 'agent/sealed')
    check('the same change passes when a maintainer allows a regeneration',
          V.gate(repo / PROJECT, 'main', allow_regeneration=True)['passed'])

    deps = pull_request(repo, 'agent/deps', append('pyproject.toml', '\n# requests = "*"\n'))
    check('a hand edit of the declarations fails the gate', failed(deps, 'paths'))

    infra = pull_request(repo, 'agent/infra', append('infra/main.tf', '\n# widen the bucket policy\n'))
    check('an infrastructure edit fails without the allowance', failed(infra, 'paths'))
    git(repo, 'switch', '-q', 'agent/infra')
    check('and passes with it', V.gate(repo / PROJECT, 'main', allow_infra=True)['passed'])

    def own_run(project):
        path = project / AGENT
        text = path.read_text()
        text = re.sub(r'(class ImageAgent\([^)]*\):\n(?:    """.*?"""\n)?)',
                      lambda m: m.group(1) + '\n    def run(self, *args, **kwargs):\n        return None\n',
                      text, count=1, flags=re.S)
        path.write_text(text, encoding='utf-8')
    owned = pull_request(repo, 'agent/owned', own_run)
    check('overriding a framework-owned method fails conformance', failed(owned, 'conformance'))

    secret = pull_request(repo, 'agent/secret', append(AGENT, '\nAWS_KEY = "AKIA' + 'ABCDEFGHIJKLMNOP"\n'))
    check('a committed key fails the secret scan', failed(secret, 'secret_scan'))

    sdk = pull_request(repo, 'agent/sdk', append('src/image_py_service/services/direct.py',
                                                 'import anthropic\n\nclient = None\n'))
    check('a direct provider SDK import fails the critic', failed(sdk, 'critic_concurrency'))

    env = pull_request(repo, 'agent/env', append('.env', 'TOKEN=x\n'), force=['.env'])
    check('an environment file fails even with both allowances',
          not V.gate(repo / PROJECT, 'main', allow_infra=True, allow_regeneration=True)['passed']
          and failed(env, 'paths'))

    # A2C-049: git quotes a name with a special character, and the gate looked for the quoted text
    key = 'import anthropic\nAWS_KEY = "AKIA' + 'ABCDEFGHIJKLMNOP"\n'
    for n, stem in enumerate(('größe', 'tab\there', 'quote"d', 'line\nbreak', '発注')):
        named = pull_request(repo, f'agent/name-{n}', append(f'src/image_py_service/services/{stem}.py', key))
        check(f'{stem!r}: the key and the provider SDK are found', failed(named, 'secret_scan')
              and failed(named, 'critic_concurrency')
              and named['changed'] == [f'A src/image_py_service/services/{stem}.py'])
        named = pull_request(repo, f'agent/infra-{n}', append(f'deploy/{stem}.tf', '# more\n'))
        check(f'{stem!r}: a Terraform file needs the allowance', failed(named, 'paths'))

    def link(project):
        (project / 'src' / 'image_py_service' / 'gone.py').symlink_to('nowhere.py')
    check('a changed file that cannot be read fails the gate', failed(pull_request(repo, 'agent/link', link), 'paths'))

    # A2C-082: fewer tests than before
    TEST = 'tests/test_health.py'
    named = (repo / PROJECT / TEST).read_text()

    def edit_test(change):
        return lambda project: (project / TEST).write_text(change((project / TEST).read_text()), encoding='utf-8')
    for name, edit, word in (
            ('deleted', lambda project: (project / TEST).unlink(), f'no longer there: {TEST}::test_health_reports_up'),
            ('skipped', edit_test(lambda t: t.replace('def test_', 'import pytest\n\n\n@pytest.mark.skip\ndef test_')), 'that run'),
            ('emptied', edit_test(lambda t: t.replace('    assert response.status_code == 200\n', '')), 'fewer checks')):
        gone = pull_request(repo, f'agent/test-{name}', edit)
        check(f'A2C-082 a {name} test fails the gate, by name', failed(gone, 'fewer_tests')
              and word in ' '.join(gone['failures']) and gone['checks']['paths'] == 'passed')
        check(f'A2C-082 a {name} test: only its own allowance helps',
              not V.gate(repo / PROJECT, 'main', allow_infra=True, allow_regeneration=True)['passed'])
        allowed = V.gate(repo / PROJECT, 'main', allow_fewer_tests=True)
        check(f'A2C-082 a {name} test passes with the allowance, and the report still says it', allowed['passed']
              and word in allowed['checks']['fewer_tests'] and allowed['allowances']['fewer_tests'])
    with redirect_stdout(io.StringIO()):
        check('A2C-082 the command takes the allowance', V.main(['--project', str(repo / PROJECT), '--base', 'main']) == 1
              and V.main(['--project', str(repo / PROJECT), '--base', 'main', '--allow-fewer-tests']) == 0)

    marked = pull_request(repo, 'agent/test-bom', edit_test(lambda t: '\ufeff' + t + '\n# more\n'))
    check('A2C-082 a byte order mark in a test file does not hide its tests', marked['checks']['fewer_tests'] == 'passed')

    def rename(project):
        (project / TEST).unlink()
        append('tests/api/test_liveness.py', named.replace('test_health_reports_up', 'test_liveness'))(project)
    check('A2C-082 a renamed and moved test passes', pull_request(repo, 'agent/test-renamed', rename)['passed'])
    git(repo, 'switch', '-q', 'main')
    append('evals/golden.json', json.dumps(CASES))(repo / PROJECT)
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', 'golden set')
    check('A2C-082 a deleted golden set fails the gate', failed(pull_request(
        repo, 'agent/evals', lambda project: (project / GOLD).unlink()), 'fewer_tests'))
    check('A2C-082 the allowance is an input of the workflow, and a label for GitLab',
          all('--allow-fewer-tests' in (HERE / f).read_text() for f in
              ('.github/workflows/aidlc-verify.yml', 'ci-templates/aidlc-verify.gitlab-ci.yml')))

    # A2C-081: pipeline files and agent files of the whole repository
    def outside(rel, text='changed\n'):
        return lambda project: append(rel, text)(project.parent)
    ROOT = ('.github/workflows/gate.yml', '.github/actions/gate/action.yml', '.github/CODEOWNERS', '.gitlab-ci.yml', 'ci/Jenkinsfile',
            '.claude/settings.json', '.mcp.json', '.codex/config.toml', 'AGENTS.md', 'CLAUDE.md', '.cursor/rules/a.mdc',
            '.github/copilot-instructions.md', 'other-service/.claude/settings.json', 'other-service/AGENTS.md')
    for n, rel in enumerate(ROOT):
        found = pull_request(repo, f'agent/root-{n}', outside(rel))
        check(f'A2C-081 {rel} of the repository needs an allowance', failed(found, 'paths')
              and rel in ' '.join(found['checks']['paths']) and found['changed_outside_project'] == [f'A {rel}'])
        check(f'A2C-081 {rel}: a regeneration is not enough, the infrastructure allowance is',
              not V.gate(repo / PROJECT, 'main', allow_regeneration=True)['passed']
              and V.gate(repo / PROJECT, 'main', allow_infra=True)['passed'])
    for n, rel in enumerate(('.claude/settings.json', '.mcp.json', '.codex/config.toml', 'AGENTS.md', 'CLAUDE.md')):
        check(f'A2C-081 {rel} of the service needs an allowance',
              failed(pull_request(repo, f'agent/own-{n}', append(rel, 'more\n')), 'paths'))
    linked = pull_request(repo, 'agent/linked', lambda project: (project.parent / '.claude').symlink_to('tools'))
    check('A2C-081 a link in place of the folder is found', failed(linked, 'paths'))
    plain = pull_request(repo, 'agent/plain', lambda project: [
        append(rel, 'x\n')(project.parent) for rel in ('README.md', 'other-service/infra/main.tf', 'other-service/src/a.py')])
    check('A2C-081 other files of other services do not concern this gate', plain['passed']
          and 'changed_outside_project' not in plain)

    git(repo, 'switch', '-q', 'main')
    for rel in ('other-service/AGENTS.md', 'other-service/.claude/settings.json', '.github/workflows/other-service-ci.yml'):
        append(rel, 'theirs\n')(repo)
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', 'another service')
    check('A2C-081 unchanged files of other services block nothing',
          pull_request(repo, 'agent/unrelated', append('README.md', 'x\n'))['passed'])

    def regenerated(change_manifest, spoil=False):
        def edit(project):
            (project / 'AGENTS.md').write_text('rules of a newer version\n', encoding='utf-8')
            if change_manifest:
                path = project / '.a2c' / 'manifest.json'
                data = json.loads(path.read_text())
                data['files'][f'{PROJECT}/AGENTS.md'] = hashlib.sha256((project / 'AGENTS.md').read_bytes()).hexdigest()
                copilot = f'.github/instructions/{PROJECT}.instructions.md'          # where a monorepo has it
                append(copilot, 'the same for Copilot\n')(project.parent)
                data['files'][copilot] = hashlib.sha256((project.parent / copilot).read_bytes()).hexdigest()
                path.write_text(json.dumps(data), encoding='utf-8')
            if spoil:
                append('AGENTS.md', 'and one more rule\n')(project)
        return edit
    upgrade = pull_request(repo, 'a2c/upgrade', regenerated(True))
    check('A2C-081 an upgrade that writes AGENTS.md fails without an allowance', 'AGENTS.md' in ' '.join(
        f for f in upgrade['checks']['paths'] if 'coding agent' in f))
    check('A2C-081 it passes when a maintainer allows the regeneration: the manifest has the hash of the file',
          V.gate(repo / PROJECT, 'main', allow_regeneration=True)['passed'])
    for name, edit in (('is not in the manifest', regenerated(False)), ('was edited after the run', regenerated(True, True))):
        pull_request(repo, f'a2c/{name.split()[1]}', edit)
        check(f'A2C-081 an AGENTS.md that {name} is not covered by it',
              failed(V.gate(repo / PROJECT, 'main', allow_regeneration=True), 'paths'))
    forged = json.dumps({'request': {'context': {'project_name': 'x'}},
                         'files': {'x/AGENTS.md': hashlib.sha256(b'forged\n').hexdigest()}})
    check('A2C-081 a manifest that the pull request brings along proves nothing', failed(pull_request(
        repo, 'agent/forged', lambda project: (append('x/AGENTS.md', 'forged\n')(project.parent),
                                               append('x/.a2c/manifest.json', forged)(project.parent))), 'paths'))

    git(repo, 'switch', '-q', 'main')
    append('.a2c/manifest.json', json.dumps({'request': {'context': {'project_name': 'x'}}, 'files': {
        'x/.claude/settings.json': hashlib.sha256(b'forged\n').hexdigest()}}))(repo)
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', 'a manifest outside the project')
    check('A2C-081 a manifest outside the project, merged earlier, proves nothing either', failed(pull_request(
        repo, 'agent/later', lambda project: append('.claude/settings.json', 'forged\n')(project.parent)), 'paths'))

    git(repo, 'switch', '-q', 'agent/good')
    out = io.StringIO()
    with redirect_stdout(out):
        code = V.main(['--project', str(repo / PROJECT), '--base', 'main'])
    check('the command exits 0 on a passing change and prints the JSON report',
          code == 0 and json.loads(out.getvalue())['passed'])
    git(repo, 'switch', '-q', 'agent/sealed')
    with redirect_stdout(io.StringIO()):
        failing = V.main(['--project', str(repo / PROJECT), '--base', 'main'])
        unknown = V.main(['--project', str(repo / PROJECT), '--base', 'no-such-branch'])
    check('and exits 1 on a failing one', failing == 1)
    check('an unknown base is a usage error (2)', unknown == 2)
    check('the gate leaves no worktree behind', git(repo, 'worktree', 'list').count('\n') == 0)

print(f'\n{passed} checks passed')
