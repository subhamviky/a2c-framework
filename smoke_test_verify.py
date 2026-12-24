"""B-4 and the AI-DLC gate: aidlc-build writes the coding agents' standing context, and aidlc-verify
checks a pull request whoever wrote it. No network, no model: the "pull requests" are commits made
here, the way a person or a managed coding agent would push them."""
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
