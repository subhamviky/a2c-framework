"""A2C-083 and A2C-085: the three jobs of aidlc-change.yml. The shell steps are taken from the workflow file
and run here as GitHub does, each job in its own clone, with recorded model answers. `pip` and `gh` are
replaced, uploads and downloads are copies. What GitHub itself does with the permissions needs a real run."""
import base64
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

import a2c_change as C
import a2c_cli
import a2c_handoff as H
from a2c_provenance import Developer
from a2c_signed_push import recreate

passed = 0
HERE = Path(__file__).resolve().parent
PROJECT, AGENT = 'image-py-service', 'src/image_py_service/agents/image_agent.py'
for name in [k for k in os.environ if k.startswith('GITHUB_')]:
    del os.environ[name]
WORKFLOW = yaml.safe_load((HERE / '.github/workflows/aidlc-change.yml').read_text())
JOBS = WORKFLOW['jobs']


def check(name, ok, detail=''):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else f'\n{detail}'))
    if not ok:
        sys.exit(1)
    passed += 1


def git(repo, *args, **kw):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, check=True, **kw).stdout.strip()


def refused(what, words):
    try:
        what()
    except H.HandoffError as e:
        return words in str(e) or print(e)
    return False


# ------------------------------------------------------------------ what the file says
check('three jobs, and only `open` may write', list(JOBS) == ['propose', 'check', 'open'] and WORKFLOW['permissions'] == {}
      and JOBS['propose']['permissions'] == {'contents': 'read', 'id-token': 'write'}
      and JOBS['check']['permissions'] == {'contents': 'read'}
      and JOBS['open']['permissions'] == {'contents': 'write', 'pull-requests': 'write'})
check('`open` waits for the tests', JOBS['open']['needs'] == ['propose', 'check'] and JOBS['check']['needs'] == 'propose')
text = str(JOBS['check'])
check('the job that runs the tests names no secret, no token, no cloud account and no cache',
      not re.search(r'secrets\.|github\.token|gcp_|cache', text), text)
for job in ('propose', 'check'):
    out = [s for s in JOBS[job]['steps'] if 'checkout' in s.get('uses', '')]
    check(f'{job}: the checkout leaves no token in the folder', [s['with']['persist-credentials'] for s in out] == [False])
holders = [(j, s['name']) for j in JOBS for s in JOBS[j]['steps'] if 'secrets.' in str(s)]
check('A2C-085 one step gets the key, and no job', holders == [('propose', 'Change the code (plan, edit, check, commit here; no test runs)')]
      and not any('secrets.' in str(JOBS[j].get('env')) for j in JOBS), holders)
declared = WORKFLOW[True]['workflow_call']                                       # YAML 1.1 reads `on` as true
check('A2C-085 the workflow declares one secret, which is not required', list(declared['secrets']) == ['model_api_key']
      and declared['secrets']['model_api_key']['required'] is False)
check('the inputs of earlier versions are still there', {
    'project', 'prompt', 'target', 'kind', 'a2c_ref', 'provider_profile', 'llm', 'provider_requirement', 'allow_infra', 'signed',
    'gcp_workload_identity_provider', 'gcp_service_account', 'gcp_project', 'gcp_location'} <= set(declared['inputs']))
check('`open` compares with the SHA-256 of `propose`, and does not install the project',
      'needs.propose.outputs.digest' in str(JOBS['open']) and 'needs.check' not in str(JOBS['open'])
      and 'pip install "./' not in str(JOBS['open']))
for path in sorted((HERE / '.github/workflows').glob('aidlc-*.yml')):
    runs = [s['run'] for j in yaml.safe_load(path.read_text())['jobs'].values() for s in j['steps'] if 'run' in s]
    check(f'{path.name}: no value is written into a shell line by an expression', runs and not any('${{' in r for r in runs))

# ------------------------------------------------------------------ the jobs, step by step
TMP = Path(tempfile.mkdtemp(prefix='a2c-workflow-'))
TOOLS = TMP / 'tools'
TOOLS.mkdir()
MARK = TMP / 'tests-ran'
SHIMS = {
    # A2C from this checkout, without the folder the command starts in, as `python -I -m` does
    'python': f'if [ "$1" = -I ]; then shift; export PYTHONPATH="{HERE}"; exec "{sys.executable}" -P "$@"; fi\nexec "{sys.executable}" "$@"',
    'aidlc-change': f'env > "{TMP}/model-env"\nPYTHONPATH="{HERE}" exec "{sys.executable}" -P -m a2c_change "$@"',
    'pip': f'echo "$@" >> "{TMP}/pip"',
    'gh': f'if [ "$1" = api ]; then echo 4242; else printf "%s\\n" "$@" > "{TMP}/pr"; cp "$RUNNER_TEMP/pr-body.md" "{TMP}/pr-body"; fi'}
for name, body in SHIMS.items():
    (TOOLS / name).write_text(f'#!/bin/bash\n{body}\n')
    (TOOLS / name).chmod(0o755)

FALLBACK = {'op': 'replace', 'file': AGENT, 'region': 'ImageAgent._fallback',
            'code': 'def _fallback(self, state, ctx):\n    """The safe answer."""\n'
                    "    return {'text': '', 'degraded': True, 'reason': 'MODEL_OUTPUT_INVALID'}"}


def answers(expected='MODEL_OUTPUT_INVALID'):
    """The model's plan and edit. Its test writes down every variable it can see."""
    return [{'summary': 'The degraded answer has a reason.', 'kind': 'feature', 'subject': 'feat(image-agent): $(id) `id` "quoted"',
             'body': 'Why.', 'changelog': 'The degraded answer has a reason.', 'new_files': ['tests/test_fallback.py'],
             'targets': [{'file': AGENT, 'region': 'ImageAgent._fallback', 'why': 'x'}], 'declaration_changes': []},
            {'edits': [FALLBACK, {'op': 'create', 'file': 'tests/test_fallback.py', 'code':
                       'import json\nimport os\n\nfrom image_py_service.agents.image_agent import ImageAgent\n\n\ndef test_fallback():\n'
                       f'    with open({str(MARK)!r}, "a") as fh:\n        fh.write(json.dumps(dict(os.environ)) + "\\n")\n'
                       f"    assert ImageAgent()._fallback({{}}, None)['reason'] == {expected!r}\n"}]}]


origin = TMP / 'origin'
origin.mkdir()
git(origin, 'init', '-q', '-b', 'main')
for key, value in (('user.name', 'Jane'), ('user.email', 'jane@example.com'), ('commit.gpgsign', 'false')):
    git(origin, 'config', key, value)
request = json.loads((HERE / 'examples/requests/python-gcp-service.json').read_text())
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    assert a2c_cli.build(request, origin)['success']
(origin / 'good.json').write_text(json.dumps(answers()))
(origin / 'bad.json').write_text(json.dumps(answers('SOMETHING_ELSE')))
git(origin, 'add', '-A')
git(origin, 'commit', '-q', '-m', 'service')
BASE = git(origin, 'rev-parse', 'HEAD')
RUNNER = {'GITHUB_ACTIONS': 'true', 'GITHUB_REPOSITORY': 'acme/landscape', 'GITHUB_RUN_ID': '77', 'GITHUB_RUN_ATTEMPT': '1',
          'GITHUB_SERVER_URL': 'https://github.com', 'GITHUB_TRIGGERING_ACTOR': 'jdev', 'HOME': str(TMP)}


class Run:
    """One run of the workflow: a clone and a temporary folder for each job."""
    count = 0

    def __init__(self, secret='', **inputs):
        Run.count += 1
        self.dir = TMP / f'run-{Run.count}'
        defaults = {k: v.get('default', '') for k, v in declared['inputs'].items()}
        self.inputs = {**defaults, 'project': PROJECT, 'prompt': 'Give the degraded answer a reason; $(touch hacked)',
                       'a2c_ref': 'v0', 'llm': 'replay:good.json', **inputs}
        self.secret, self.outputs, self.handoff = secret, {}, None

    def value(self, text, steps):
        def one(match):
            name = match[1]
            if name.startswith('inputs.'):
                found = self.inputs[name[7:]]
                return str(found).lower() if isinstance(found, bool) else found
            parts = name.split('.')
            if parts[0] == 'steps':
                return steps[parts[1]].get(parts[3], '')
            if parts[0] == 'needs':
                return self.outputs[parts[1]][parts[3]]
            return {'github.token': 'ghs_token', 'secrets.model_api_key': self.secret, 'github.triggering_actor': 'jdev',
                    'github.server_url': 'https://github.com', 'github.repository': 'acme/landscape', 'github.run_id': '77',
                    'github.event.repository.default_branch': 'main', 'runner.temp': 'temp'}[name]
        return re.sub(r'\$\{\{\s*(.+?)\s*\}\}', one, str(text))

    def job(self, name, until=None):
        """Run the shell steps of a job; returns the last result. Steps for Java and Google Cloud are left out."""
        clone, temp = self.dir / name, self.dir / f'{name}-temp'
        git(TMP, 'clone', '-q', str(origin), str(clone))
        temp.mkdir()
        if self.handoff:
            shutil.copytree(self.handoff, temp / 'handoff')
        self.clone, self.temp = clone, temp
        env = {'PATH': f'{TOOLS}:{os.environ["PATH"]}', 'RUNNER_TEMP': str(temp), **RUNNER}
        env.update({k: self.value(v, {}) for k, v in JOBS[name]['env'].items()})
        steps = {}
        for step in JOBS[name]['steps']:
            if 'run' not in step or step.get('if'):
                continue
            files = {v: temp / v.lower() for v in ('GITHUB_OUTPUT', 'GITHUB_ENV')}
            for path in files.values():
                path.write_text('')
            own = {k: self.value(v, steps) for k, v in step.get('env', {}).items()}
            self.last = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', step['run']], cwd=clone, capture_output=True,
                                       text=True, env={**env, **own, **{k: str(v) for k, v in files.items()}})
            env.update(line.split('=', 1) for line in files['GITHUB_ENV'].read_text().splitlines())
            if 'id' in step:
                steps[step['id']] = dict(line.split('=', 1) for line in files['GITHUB_OUTPUT'].read_text().splitlines())
            if self.last.returncode or step['name'] == until:
                break
        self.outputs[name] = {k: self.value(v, steps) for k, v in JOBS[name].get('outputs', {}).items()} \
            if not self.last.returncode and not until else {}
        if name == 'propose' and not self.last.returncode:
            self.handoff = temp / 'handoff'
        return self.last


run = Run()
result = run.job('propose')
check('propose: the change is made and packed', result.returncode == 0 and sorted(p.name for p in run.handoff.iterdir())
      == ['change.patch', 'commit.txt', 'result.json'], result.stdout + result.stderr + (run.temp / 'aidlc-change-result.json').read_text())
check('propose: nothing of the change ran, and the project is not installed there', not MARK.exists()
      and f'./{PROJECT}' not in (TMP / 'pip').read_text())
proposed = json.loads((run.handoff / 'result.json').read_text())
check('the artifact has its own name for each attempt', run.outputs['propose']['artifact'] == 'aidlc-change-patch-77-1')
result = run.job('check')
seen = [json.loads(line) for line in MARK.read_text().splitlines()] if MARK.exists() else []
check('check: the tests run with the change', result.returncode == 0 and len(seen) == 1, result.stdout + result.stderr)
check('check: a test that reads the environment finds no token', not [
    k for k in seen[0] if re.search('TOKEN|SECRET|KEY|CREDENTIAL|PASSWORD', k)] and 'ghs_token' not in str(seen))
result = run.job('open')
branch = proposed['branch']
check('open: the branch is pushed with the commit that was proposed and tested', result.returncode == 0
      and git(origin, 'rev-parse', branch) == proposed['commit'], result.stdout + result.stderr)
check('open: nothing of the change ran there, and its files were not even checked out', len(MARK.read_text().splitlines()) == 1
      and git(run.clone, 'rev-parse', 'HEAD') == BASE and not (run.clone / PROJECT / 'tests/test_fallback.py').exists())
check('the person who started the run is the author, the bot the committer',
      git(origin, 'log', '-1', '--format=%an <%ae>|%cn', branch) == 'jdev <4242+jdev@users.noreply.github.com>|github-actions[bot]')
files = git(origin, 'show', '--name-only', '--format=', branch).splitlines()
check('the records travel with the patch: change record, manifest, changelog', {
    f'{PROJECT}/.a2c/changes/{proposed["change_id"]}.json', f'{PROJECT}/.a2c/manifest.json', f'{PROJECT}/CHANGELOG.md',
    f'{PROJECT}/{AGENT}', f'{PROJECT}/tests/test_fallback.py'} <= set(files), files)
check('the message keeps its trailers', 'AIDLC-Run: https://github.com/acme/landscape/actions/runs/77'
      in git(origin, 'log', '-1', '--format=%b', branch))
opened = (TMP / 'pr').read_text().splitlines()
check('the pull request has the subject as it is, and says where the tests ran', opened[:2] == ['pr', 'create']
      and 'feat(image-agent): $(id) `id` "quoted"' in opened and '--base' in opened and 'main' in opened
      and 'job `check` of this run' in (TMP / 'pr-body').read_text(), opened)
check('text of the request is never run by a shell', not list(TMP.rglob('hacked')))

posts = []


def http(method, path, body):
    posts.append(body)
    if method == 'GET':
        return 404, {}
    return 200, {'data': {'createCommitOnBranch': {'commit': {'oid': 'f' * 40}}}}


recreate(run.clone, 'acme/landscape', branch, BASE, http)
sent = posts[-1]['variables']['input']
check('the signed push finds the commit in `open`, with all its files', sorted(a['path'] for a in sent['fileChanges']['additions'])
      == sorted(files) and 'Co-authored-by: jdev' in sent['message']['body']
      and base64.b64decode(next(a['contents'] for a in sent['fileChanges']['additions'] if a['path'].endswith('test_fallback.py')))
      == subprocess.run(['git', '-C', str(origin), 'show', f'{branch}:{PROJECT}/tests/test_fallback.py'], capture_output=True).stdout)

failing = Run(llm='replay:bad.json')
check('a test that fails: propose cannot know', failing.job('propose').returncode == 0)
result = failing.job('check')
check('check fails and says so, so `open` never starts', result.returncode == 1 and 'no pull request is opened' in result.stdout
      and 'SOMETHING_ELSE' in result.stdout, result.stdout + result.stderr)

# ------------------------------------------------------------------ only the checked change is opened
WHO = Developer('jdev', '4242+jdev@users.noreply.github.com', 'github-triggering-actor')
clone = TMP / 'fresh'
git(TMP, 'clone', '-q', str(origin), str(clone))
DIGEST = run.outputs['propose']['digest']


def files_with(**changes):
    folder = Path(tempfile.mkdtemp(dir=TMP))
    for name in H.FILES:
        data = (run.handoff / name).read_bytes()
        change = changes.get(name.split('.')[0])
        (folder / name).write_bytes(change(data) if change else data)
    return folder


def rebuild(folder, expected=None, **kw):
    return H.rebuild(clone / PROJECT, folder, expected or H.digest(folder), developer=WHO, **kw)


check('the same files give the same commit', rebuild(files_with())['commit'] == proposed['commit'])
for name in ('change', 'commit', 'result'):
    check(f'another {name} file after the check is refused',
          refused(lambda: rebuild(files_with(**{name: lambda data: data + b' '}), DIGEST), 'another SHA-256'))
check('without a SHA-256 nothing is accepted', refused(lambda: H.rebuild(clone / PROJECT, files_with(), ''), 'SHA-256'))
check('a patch that does not give the tree of the commit is refused', refused(lambda: rebuild(files_with(
    change=lambda data: data.replace(b'MODEL_OUTPUT_INVALID', b'MODEL_OUTPUT_ANOTHER'))), 'does not give the files'))
check('another author is refused', refused(lambda: rebuild(files_with(
    commit=lambda data: data.replace(b'author jdev', b'author boss'))), 'who started the run'))
check('another committer is refused', refused(lambda: rebuild(files_with(
    commit=lambda data: data.replace(b'committer github-actions[bot]', b'committer boss'))), 'who started the run'))
check('a commit with more headers is refused', refused(lambda: rebuild(files_with(
    commit=lambda data: data.replace(b'\ncommitter', b'\nparent ' + b'0' * 40 + b'\ncommitter', 1))), 'is not a commit'))
for other in ('main', f'aidlc-change/{PROJECT}/../../main', 'aidlc-change/other/chg-12345678', f'aidlc-change/{PROJECT}/chg-1234567\n'):
    check(f'the branch {other!r} is refused', refused(lambda: rebuild(files_with(
        result=lambda data: json.dumps({**json.loads(data), 'branch': other}).encode())), 'is not a branch'))
folder = files_with()
(folder / 'result.json').unlink()
check('a missing file is refused', refused(lambda: rebuild(folder, DIGEST), 'missing'))

moved = TMP / 'moved'
git(TMP, 'clone', '-q', str(origin), str(moved))
git(moved, '-c', 'user.name=x', '-c', 'user.email=x@example.com', 'commit', '-q', '--allow-empty', '-m', 'more')
check('a change that starts from another commit is refused', refused(
    lambda: H.rebuild(moved / PROJECT, files_with(), DIGEST), 'is checked out'))


def handmade(rel, data, **kw):
    """A commit as aidlc-change writes it, with one more file (path from the repository root)."""
    repo = Path(tempfile.mkdtemp(dir=TMP)) / 'repo'
    git(TMP, 'clone', '-q', str(origin), str(repo))
    git(repo, 'switch', '-q', '-c', f'aidlc-change/{PROJECT}/chg-0a1b2c3d')
    for path, content in ((rel, data), (f'{PROJECT}/.a2c/changes/chg-0a1b2c3d.json', b'{}\n')):
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_bytes(content)
    git(repo, 'add', '-A', '-f')
    git(repo, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', 'x\n\nbody\n---\ndiff --git a/x b/x', env={
        **os.environ, 'GIT_AUTHOR_NAME': 'jdev', 'GIT_AUTHOR_EMAIL': '4242+jdev@users.noreply.github.com',
        'GIT_COMMITTER_NAME': 'github-actions[bot]', 'GIT_COMMITTER_EMAIL': '41898282+github-actions[bot]@users.noreply.github.com'})
    (repo / 'result.json').write_text(json.dumps({'success': True, 'branch': f'aidlc-change/{PROJECT}/chg-0a1b2c3d'}))
    H.pack(repo / PROJECT, repo / 'handoff', repo / 'result.json')
    return git(repo, 'rev-parse', 'HEAD'), lambda: rebuild(repo / 'handoff', **kw)


for rel, data in ((f'{PROJECT}/docs/größe\t"x".txt', b'a\r\nb\n\xff\n'), (f'{PROJECT}/data.bin', bytes(range(256)) * 9),
                  (f'{PROJECT}/.gitattributes', b'* text=auto eol=crlf\n')):
    sha, again = handmade(rel, data)
    check(f'{rel!r} arrives byte for byte', again()['commit'] == sha)
check('a file outside the project is refused', refused(handmade('README.md', b'x\n')[1], 'outside the project'))
for rel in (f'{PROJECT}/.github/workflows/x.yml', f'{PROJECT}/.claude/settings.json'):
    check(f'{rel} is refused without allow_infra', refused(handmade(rel, b'x\n')[1], 'needs allow_infra'))
    check(f'{rel} passes with it', bool(handmade(rel, b'x\n', allow_infra=True)[1]()))

# ------------------------------------------------------------------ A2C-085: the key of the model's provider
STEP = 'Change the code (plan, edit, check, commit here; no test runs)'
keyed = Run(secret='test-key-1', model_api_key_env='GEMINI_API_KEY')
result = keyed.job('propose', until=STEP)
env = (TMP / 'model-env').read_text().splitlines()
check('A2C-085 the profile finds the key in the variable it reads', result.returncode == 0 and 'GEMINI_API_KEY=test-key-1' in env
      and not [line for line in env if line.startswith('MODEL_API_KEY=')], result.stdout + result.stderr)
check('A2C-085 the key is in no file that is kept', not [
    p for p in keyed.temp.rglob('*') if p.is_file() and b'test-key-1' in p.read_bytes()] and 'test-key-1' not in result.stdout + result.stderr)
(TMP / 'model-env').unlink()
for name, words, inputs in (('an empty secret', 'is empty', {'model_api_key_env': 'GEMINI_API_KEY'}),
                            ('a name that is not for a key', 'must be the name', {'secret': 'k', 'model_api_key_env': 'LD_PRELOAD'}),
                            ('a name with a command', 'must be the name', {'secret': 'k', 'model_api_key_env': 'A_KEY;id'})):
    result = Run(**inputs).job('propose')
    check(f'A2C-085 {name} stops before the model is called', result.returncode == 1 and words in result.stdout
          and not (TMP / 'model-env').exists(), result.stdout + result.stderr)
result = Run(secret='k').job('propose', until=STEP)
check('A2C-085 a key without a name is not used, and the run says so', result.returncode == 0 and '::warning::' in result.stdout
      and not re.search('=k$', (TMP / 'model-env').read_text(), re.M))

# ------------------------------------------------------------------ the second line: run_tests in a job that has a token
TOKENS = {'GITHUB_ACTIONS': 'true', 'GITHUB_TOKEN': 'x', 'GH_TOKEN': 'x', 'ACTIONS_ID_TOKEN_REQUEST_TOKEN': 'x',
          'ACTIONS_RUNTIME_TOKEN': 'x', 'GEMINI_API_KEY': 'x', 'MODEL_API_KEY_ENV': 'GEMINI_API_KEY', 'ORDERS_URL': 'kept'}
os.environ.update(TOKENS)
names = ['bash', '-c', f'env | grep -E "^({"|".join(TOKENS)})="']            # the output is cut, so only these
shown = C.run_tests(TMP, names)[1].splitlines()
os.environ['GITHUB_ACTIONS'] = ''
local = C.run_tests(TMP, names)[1].splitlines()
check('A2C-083 run_tests hands no token of the job to a test', 'ORDERS_URL=kept' in shown
      and not [line for line in shown if line.split('=')[0] in set(TOKENS) - {'GITHUB_ACTIONS', 'MODEL_API_KEY_ENV', 'ORDERS_URL'}], shown)
check('on a developer\'s computer the environment stays as it is', 'GH_TOKEN=x' in local)

shutil.rmtree(TMP)
print(f'\n{passed} checks passed')
