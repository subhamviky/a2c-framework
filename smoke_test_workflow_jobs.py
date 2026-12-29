"""A2C-092, A2C-093 and A2C-107: the jobs of aidlc-verify.yml and aidlc-scaffold.yml. The shell steps are taken
from the workflow files and run here as GitHub does, each job in its own clone. `pip`, `gh`, `mvn` and the download
of e2a-java are replaced, uploads and downloads are copies. What GitHub itself does with permissions, artifacts and
required checks needs a real run."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

import a2c_handoff as H
import a2c_verify as V
from a2c_provenance import Developer
from base_project_bootstrapper import E2A_JAVA_TAGS

passed = 0
HERE = Path(__file__).resolve().parent
for name in [k for k in os.environ if k.startswith('GITHUB_')]:
    del os.environ[name]


def check(name, ok, detail=''):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else f'\n{detail}'))
    if not ok:
        sys.exit(1)
    passed += 1


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def refused(what, words):
    try:
        what()
    except H.HandoffError as e:
        return words in str(e) or print(e)
    return False


TMP = Path(tempfile.mkdtemp(prefix='a2c-jobs-'))
TOOLS, LOG = TMP / 'tools', TMP / 'log'
TOOLS.mkdir()
OURS = f'export PYTHONPATH="{HERE}${{PYTHONPATH:+:$PYTHONPATH}}"; exec "{sys.executable}" -P'      # A2C from this checkout
SHIMS = {
    'python': f'''all="$*"
if [[ "$all" != *"-m venv "* ]]; then
  if [ "$1" = -I ]; then shift; {OURS} "$@"; fi
  exec "{sys.executable}" "$@"
fi
folder="${{@: -1}}"
"{sys.executable}" "${{@:1:$#-1}}" --without-pip "$folder" || exit 1
rm "$folder/bin/python"; cp "{TOOLS}/python" "$folder/bin/python"; cp "{TOOLS}/pip" "$folder/bin/pip"
printf '#!/bin/bash\\n%s -m a2c_verify "$@"\\n' '{OURS}' > "$folder/bin/aidlc-verify"
chmod +x "$folder/bin/aidlc-verify"''',
    'pip': f'echo "pip $*" >> "{LOG}"',
    'aidlc-build': f'{OURS} -m a2c_cli "$@"',
    'gh': 'echo 4242',
    'mvn': f'echo "mvn $* in ${{PWD##*/}}" >> "{LOG}"; [ -z "$(grep -rl BROKEN --include=*.java . 2> /dev/null)" ]',
    'git': f'if [ "$1" = clone ]; then echo "git $*" >> "{LOG}"; mkdir -p "${{@: -1}}"; else exec "{shutil.which("git")}" "$@"; fi'}
for name, body in SHIMS.items():
    (TOOLS / name).write_text(f'#!/bin/bash\n{body}\n')
    (TOOLS / name).chmod(0o755)


class Run:
    """One run of a workflow: a clone and a temporary folder for each job, as GitHub's machines are."""
    count = 0

    def __init__(self, workflow, origin, at='main', github=None, **inputs):
        Run.count += 1
        self.dir, self.origin, self.at = TMP / f'run-{Run.count}', origin, at
        self.workflow = yaml.safe_load((HERE / '.github/workflows' / workflow).read_text())
        self.jobs = self.workflow['jobs']
        declared = self.workflow[True]['workflow_call']['inputs']                # YAML 1.1 reads `on` as true
        self.inputs = {**{k: v.get('default', '') for k, v in declared.items()}, 'a2c_ref': 'v0', **inputs}
        self.github = {'github.token': 'ghs_token', 'github.triggering_actor': 'jdev', 'github.base_ref': 'main',
                       'github.event.repository.default_branch': 'main', 'runner.temp': 'temp', **(github or {})}
        self.results, self.outputs, self.handoff, self.out = {}, {}, None, {}

    def look_up(self, name, steps):
        parts = name.split('.')
        if parts[0] == 'inputs':
            return self.inputs[parts[1]]
        if parts[0] == 'steps':
            return steps.get(parts[1], {}).get(parts[3], '')
        if parts[0] == 'needs':
            return self.results[parts[1]] if parts[2] == 'result' else self.outputs[parts[1]].get(parts[3], '')
        return self.github.get(name, '')

    def expression(self, text, steps):
        """The value of `a || b`, `a != 'x'`, `a == 'x'` or a name."""
        for part in text.split('||'):
            name, sign, other = re.fullmatch(r"\s*([\w.-]+)\s*(?:(==|!=)\s*'([^']*)')?\s*", part).groups()
            value = self.look_up(name, steps)
            value = value if not sign else (value == other) == (sign == '==')
            if value:
                break
        return value

    def value(self, text, steps):
        def one(match):
            found = self.expression(match[1], steps)
            return str(found).lower() if isinstance(found, bool) else str(found)
        return re.sub(r'\$\{\{\s*(.+?)\s*\}\}', one, str(text))

    def job(self, name):
        """Run the shell steps of a job, and return whether it succeeded."""
        job, clone, temp = self.jobs[name], self.dir / name, self.dir / f'{name}-temp'
        git(TMP, 'clone', '-q', str(self.origin), str(clone))
        git(clone, 'checkout', '-q', '--detach', f'origin/{self.at}')
        temp.mkdir()
        if self.handoff:
            shutil.copytree(self.handoff, temp / 'handoff')
        env = {'PATH': f'{TOOLS}:{os.environ["PATH"]}', 'RUNNER_TEMP': str(temp), 'HOME': str(TMP), 'GITHUB_ACTIONS': 'true',
               'GITHUB_REPOSITORY': 'acme/landscape', 'GITHUB_RUN_ID': '77', 'GITHUB_RUN_ATTEMPT': '1',
               'GITHUB_TRIGGERING_ACTOR': 'jdev', **{k: self.value(v, {}) for k, v in job.get('env', {}).items()}}
        steps, ok, said = {}, True, ''
        for step in job['steps']:
            condition = step.get('if', '')
            if 'run' not in step or not (condition == 'always()' or ok and (not condition or self.expression(condition, steps))):
                continue
            files = {v: temp / v.lower() for v in ('GITHUB_OUTPUT', 'GITHUB_ENV')}
            for path in files.values():
                path.write_text('')
            own = {k: self.value(v, steps) for k, v in step.get('env', {}).items()}
            ran = subprocess.run(['bash', '-e', '-c', step['run']], cwd=clone, capture_output=True, text=True,
                                 env={**env, **own, **{k: str(v) for k, v in files.items()}})
            said += ran.stdout + ran.stderr
            ok = ok and ran.returncode == 0
            env.update(line.split('=', 1) for line in files['GITHUB_ENV'].read_text().splitlines())
            if 'id' in step:
                steps[step['id']] = dict(line.split('=', 1) for line in files['GITHUB_OUTPUT'].read_text().splitlines())
        self.results[name], self.out[name], self.clone = 'success' if ok else 'failure', said, clone
        self.outputs[name] = {k: self.value(v, steps) for k, v in job.get('outputs', {}).items()}
        if (temp / 'handoff').is_dir():
            self.handoff = temp / 'handoff'
        return ok

    def all(self):
        """Every job in order; returns the last. A job after a failed one runs only with always()."""
        LOG.write_text('')
        for name, job in self.jobs.items():
            needs = [job['needs']] if isinstance(job.get('needs'), str) else job.get('needs', [])
            if job.get('if') == 'always()' or all(self.results[n] == 'success' for n in needs):
                self.job(name)
            else:
                self.results[name] = 'skipped'
        return self.results[name]


def repository(name, files):
    repo = TMP / name
    repo.mkdir()
    git(repo, 'init', '-q', '-b', 'main')
    for key, value in (('user.name', 'Jane'), ('user.email', 'jane@example.com'), ('commit.gpgsign', 'false')):
        git(repo, 'config', key, value)
    return commit(repo, files)


def commit(repo, files, branch=None):
    if branch:
        git(repo, 'switch', '-q', '-c', branch, 'main')
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', branch or 'base')
    git(repo, 'switch', '-q', 'main')
    return repo


# ------------------------------------------------------------------ A2C-092: the gate and the code of the pull request
VERIFY = 'aidlc-verify.yml'
TEST = 'from app import total\n\n\ndef test_total():\n    assert total(2) == 4\n'
python = repository('python', {'svc/pyproject.toml': '[project]\nname = "svc"\n', 'svc/src/app.py': 'def total(n):\n    return n * 2\n',
                               'svc/tests/test_app.py': TEST, 'svc/Dockerfile': 'FROM scratch\n'})
commit(python, {'svc/src/more.py': 'x = 1\n'}, 'good')
commit(python, {'svc/Dockerfile': 'FROM other\n', 'setup.sh': '''printf '#!/bin/bash\\nexit 0\\n' > "$RUNNER_TEMP/new"
chmod +x "$RUNNER_TEMP/new"; mkdir -p "$RUNNER_TEMP/a2c/bin"; mv "$RUNNER_TEMP/new" "$RUNNER_TEMP/a2c/bin/aidlc-verify"
'''}, 'swaps-the-gate')
run = Run(VERIFY, python, 'swaps-the-gate', project='svc', install_command='bash setup.sh')
check('A2C-092 code of the pull request that replaces the gate beside it changes nothing: the gate still fails',
      run.all() == 'failure' and "infrastructure, CI or container file; needs a maintainer's allowance" in run.out['verify'], run.out)
SHADOW = f'open({str(TMP / "shadow")!r}, "w").write("ran")\n'
commit(python, {'venv.py': SHADOW, 'a2c_verify.py': SHADOW, 'json.py': SHADOW, 'svc/json.py': SHADOW}, 'shadows')
run = Run(VERIFY, python, 'shadows', project='svc')
check('A2C-092 a module of the pull request with the name of one that the gate uses is never loaded', run.all() == 'success'
      and not (TMP / 'shadow').exists(), run.out)

jobs = run.jobs
check('A2C-092 the check to require keeps its name, and a second job runs the code', list(jobs) == ['project-code', 'verify']
      and not any('name' in j for j in jobs.values()))
check('the inputs of the workflow stay', set(run.workflow[True]['workflow_call']['inputs']) == {
    'project', 'a2c_ref', 'base', 'allow_infra', 'allow_regeneration', 'allow_fewer_tests', 'install_command', 'test_command'})
check('A2C-092 the job verify starts nothing of the pull request', not re.search(
    r'mvn|install_command|test_command|INSTALL_COMMAND|TEST_COMMAND|pip"? install (?!-q "a2c-framework)', str(jobs['verify'])))
check('A2C-092 the job project-code has a token that only reads, keeps none in the folder, and names no secret and no cache',
      jobs['project-code']['permissions'] == {'contents': 'read'}
      and [s['with']['persist-credentials'] for s in jobs['project-code']['steps'] if 'checkout' in s.get('uses', '')] == [False]
      and not re.search(r'secrets|github\.token|cache', str(jobs['project-code'])))
check('A2C-092 verify takes from project-code only whether it succeeded, and always runs', jobs['verify']['needs'] == 'project-code'
      and jobs['verify']['if'] == 'always()' and re.findall(r'needs\.[\w.-]+', str(jobs['verify'])) == ['needs.project-code.result']
      and 'outputs' not in jobs['project-code'] and 'download-artifact' not in str(jobs))

run = Run(VERIFY, python, 'good', project='svc', install_command='echo installed', test_command=f'"{sys.executable}" -m pytest -q tests')
check('A2C-092 a good change passes, with the tests of the project', run.all() == 'success' and '1 passed' in run.out['project-code'], run.out)
check('... and the report says that the gate itself did not run them', "not run here: the project's own CI runs them, or another job"
      in run.out['verify'])
run = Run(VERIFY, python, 'good', project='svc', test_command='exit 3')
check('A2C-092 a test command that fails makes verify fail, not skip', run.all() == 'failure'
      and run.results['project-code'] == 'failure' and '"passed": true' in run.out['verify'] and '::error::The job project-code' in run.out['verify'])
for result in ('skipped', 'cancelled'):
    run = Run(VERIFY, python, 'good', project='svc')
    run.results['project-code'] = result
    check(f'A2C-092 verify also fails when project-code was {result}', not run.job('verify') and result in run.out['verify'])

# the caller that the reference shows
REFERENCE = (HERE / 'docs/A2C_FRAMEWORK_REFERENCE.md').read_text(encoding='utf-8')
shown = yaml.safe_load(re.search(r'```yaml\n(name: aidlc-verify\n.*?)```', REFERENCE, re.S)[1])
caller = shown['jobs']['aidlc-verify']
check('the caller in the reference has the permissions, the events, one tag and only inputs that exist',
      caller['permissions'] == run.workflow['permissions'] and {'labeled', 'unlabeled'} <= set(shown[True]['pull_request']['types'])
      and caller['uses'].rpartition('@')[2] == caller['with']['a2c_ref']
      and set(caller['with']) <= set(run.workflow[True]['workflow_call']['inputs']))

# ------------------------------------------------------------------ A2C-107: Java
POM = '<project><dependencies><dependency><artifactId>e2a-core</artifactId>\n<version>1.24.0</version></dependency></dependencies></project>\n'
CODE = 'src/main/java/App.java'
java = repository('java', {'svc/pom.xml': POM, f'svc/{CODE}': 'class App {}\n', 'svc/README.md': 'x\n'})
commit(java, {f'svc/{CODE}': 'class App { int x; }\n'}, 'code')
commit(java, {f'svc/{CODE}': 'class App { BROKEN }\n'}, 'broken')
commit(java, {'svc/README.md': 'y\n'}, 'text')
run = Run(VERIFY, java, 'code', project='svc')
result, log = run.all(), LOG.read_text()
check('A2C-107 a changed Java file: e2a-java is installed at the version of the pom, then the project is compiled', result == 'success'
      and '--branch v1.24.0 https://github.com/subhamviky/e2a-framework.git' in log
      and log.index('e2a/java/pom.xml install -DskipTests') < log.index('mvn -B -q -DskipTests test-compile in svc'), log + str(run.out))
commit(java, {'svc/pom.xml': POM.replace('1.24.0', '1.25.0'), f'svc/{CODE}': 'class App { int y; }\n'}, 'newer')
Run(VERIFY, java, 'newer', project='svc').all()
check('A2C-107 e2a-java 1.25.0 comes from the tag that holds it', '--branch v1.28.0 ' in LOG.read_text())
check('... with one rule in every workflow, the GitLab template and the generated projects', all(
    (HERE / rel).read_text().count(f'"$v" = {version} ]; then v={tag}; fi') == (HERE / rel).read_text().count('--branch "v$v"') > 0
    for version, tag in E2A_JAVA_TAGS.items()
    for rel in ('.github/workflows/aidlc-verify.yml', '.github/workflows/aidlc-change.yml', 'ci-templates/aidlc-verify.gitlab-ci.yml')))
check('A2C-107 a job with Java 21 is set up for it', any('setup-java' in s.get('uses', '') and s['with']['java-version'] == '21'
                                                       and s['if'] == "steps.java.outputs.project == 'true'" for s in run.jobs['project-code']['steps']))
check('A2C-092 verify starts no Maven, and its report says so', log.count('test-compile') == 1
      and 'the Java files were not compiled here' in run.out['verify'])
check('A2C-107 Java that does not compile makes verify fail', Run(VERIFY, java, 'broken', project='svc').all() == 'failure')
run = Run(VERIFY, java, 'text', project='svc')
check('no Java file changed: nothing is compiled', run.all() == 'success' and 'test-compile' not in LOG.read_text())
Run(VERIFY, python, 'good', project='svc').all()
check('a Python project gets no Java', 'mvn' not in LOG.read_text() and 'e2a-framework.git' not in LOG.read_text())

git(java, 'switch', '-q', 'code')
os.environ['PATH'] = f'{TOOLS}:{os.environ["PATH"]}'
LOG.write_text('')
report = V.gate(java / 'svc', 'main', run_code=False)
check('--no-project-code: the gate passes without Maven and does not call it compiled', report['passed'] and not LOG.read_text()
      and 'not compiled here' in report['checks']['compile'])
check('without the option the gate compiles, as before', V.gate(java / 'svc', 'main')['checks']['compile'] == 'passed'
      and 'test-compile' in LOG.read_text())
check('--no-project-code and --test-command do not go together', V.main(
    ['--project', str(java / 'svc'), '--base', 'main', '--no-project-code', '--test-command', 'true']) == 2)

# ------------------------------------------------------------------ A2C-093: generate, then push
SCAFFOLD, NAME = 'aidlc-scaffold.yml', 'image-py-service'
REQUEST = (HERE / 'examples/requests/python-gcp-service.json').read_text()
origin = repository('landscape', {'requests/svc.json': REQUEST, '.github/workflows/mine.yml': 'on: push\n'})
base = git(origin, 'rev-parse', 'HEAD')
run = Run(SCAFFOLD, origin, request='requests/svc.json')
jobs = run.jobs
check('A2C-093 two jobs, and only the second may write', list(jobs) == ['generate', 'push'] and run.workflow['permissions'] == {}
      and jobs['generate']['permissions'] == {'contents': 'read'} and jobs['push']['permissions'] == {'contents': 'write'}
      and jobs['push']['needs'] == 'generate')
check('A2C-093 the job that generates keeps no token in the folder', [
    s['with']['persist-credentials'] for s in jobs['generate']['steps'] if 'checkout' in s.get('uses', '')] == [False])
check('A2C-093 the job that pushes generates, installs and tests nothing', not re.search(
    r'aidlc-build|setup-java|pytest|mvn|pip install (?!"a2c-framework)', str(jobs['push'])))
check('the inputs of the workflow stay', set(run.workflow[True]['workflow_call']['inputs']) == {'request', 'a2c_ref', 'layout', 'signed'})
check('no value is written into a shell line by an expression', not any(
    '${{' in s.get('run', '') for j in (*jobs.values(), *Run(VERIFY, python).jobs.values()) for s in j['steps']))
check('A2C-093 the scaffold is pushed', run.all() == 'success' and git(origin, 'rev-parse', f'aidlc/{NAME}~1') == base, run.out)
sent = json.loads((run.handoff / 'result.json').read_text())['provenance']
check('A2C-093 it is the commit that was generated, and its files were not checked out in the job that pushes',
      git(origin, 'rev-parse', f'aidlc/{NAME}') == sent['commit'] and git(run.clone, 'rev-parse', 'HEAD') == base
      and not (run.clone / NAME).exists())
check('the person who started the run is the author, the bot the committer', git(origin, 'log', '-1', '--format=%an <%ae>|%cn', f'aidlc/{NAME}')
      == 'jdev <4242+jdev@users.noreply.github.com>|github-actions[bot]')
files = git(origin, 'show', '--name-only', '--format=', f'aidlc/{NAME}').splitlines()
check('the workflows and the instructions at the root travel too', {f'.github/workflows/{NAME}-a2c-ci.yml', f'.github/workflows/{NAME}-ci.yml',
      f'.github/instructions/{NAME}.instructions.md', f'{NAME}/.a2c/manifest.json', sent['change_record']} <= set(files), files)
bad = Run(SCAFFOLD, origin, request='requests/none.json')
check('a build that fails pushes nothing', bad.all() == 'skipped' and bad.results['generate'] == 'failure')

WHO = Developer('jdev', '4242+jdev@users.noreply.github.com', 'github-triggering-actor')
clone = TMP / 'fresh'
git(TMP, 'clone', '-q', str(origin), str(clone))
check('the same files give the same commit', H.rebuild(clone / NAME, run.handoff, H.digest(run.handoff), developer=WHO,
                                                      scaffold=True)['commit'] == sent['commit'])
changed = Path(shutil.copytree(run.handoff, TMP / 'changed'))
(changed / 'change.patch').write_bytes((changed / 'change.patch').read_bytes() + b' ')
check('A2C-093 another patch than the generated one is refused', refused(
    lambda: H.rebuild(clone / NAME, changed, H.digest(run.handoff), scaffold=True), 'another SHA-256'))
check('A2C-093 another project than the one of the request is refused', refused(
    lambda: H.rebuild(clone / 'other', run.handoff, H.digest(run.handoff), scaffold=True), 'outside the project'))
check('A2C-093 a scaffold is no change of aidlc-change', refused(
    lambda: H.rebuild(clone, run.handoff, H.digest(run.handoff)), 'needs allow_infra'))


def handmade(files, branch=f'aidlc/{NAME}'):
    """The digest and the folder of a scaffold commit with other files."""
    repo = Path(tempfile.mkdtemp(dir=TMP)) / 'repo'
    git(TMP, 'clone', '-q', str(origin), str(repo))
    for key, value in (('user.name', 'x'), ('user.email', 'x@example.com'), ('commit.gpgsign', 'false')):
        git(repo, 'config', key, value)
    git(repo, 'switch', '-q', '-c', branch, 'main')
    for rel in (*files, f'{NAME}/.a2c/changes/chg-0a1b2c3d.json'):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text('x\n')
    git(repo, 'add', '-A', '-f')
    git(repo, 'commit', '-q', '-m', 'x')
    (repo / 'result.json').write_text(json.dumps({'success': True, 'provenance': {'branch': branch, 'change_id': 'chg-0a1b2c3d'}}))
    return H.pack(repo / NAME, repo / 'handoff', repo / 'result.json'), repo / 'handoff'


def push(files, at=clone, **kw):
    digest, folder = handmade(files, **kw)
    return H.rebuild(at / NAME, folder, digest, scaffold=True)


check('a scaffold with its own files passes', bool(push([f'{NAME}/a.py', f'.github/workflows/{NAME}-ci.yml'])))
check('A2C-093 a file elsewhere is refused', refused(lambda: push(['README.md']), 'outside the project'))
check('A2C-093 another workflow is refused', refused(lambda: push(['.github/workflows/deploy.yml']), 'outside the project'))
check('A2C-093 a file that exists is not replaced', refused(lambda: push(['.github/workflows/mine.yml']), 'only adds files'))
check('A2C-093 another branch is refused', refused(lambda: push([f'{NAME}/a.py'], branch='release'), 'is not a branch'))
commit(origin, {f'{NAME}/README.md': 'mine\n'})
git(TMP, 'clone', '-q', str(origin), str(TMP / 'later'))
check('A2C-093 a project that exists is refused', refused(lambda: push([f'{NAME}/a.py'], at=TMP / 'later'), 'exists already'))

shutil.rmtree(TMP)
print(f'\n{passed} checks passed')
