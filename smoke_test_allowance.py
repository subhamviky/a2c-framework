"""A2C-084: a label is an allowance only when a maintainer set it after the last push. No network: the
answers of GitHub's REST API are recorded here, with the fields the real ones have (read on 28 December 2026
from this repository; logins and numbers changed)."""
import copy
import io
import os
import re
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

import yaml

import a2c_allowance as A

passed = 0
HERE = Path(__file__).resolve().parent
OLD, HEAD = 'a' * 40, 'b' * 40
LABEL = A.LABELS['infra']
APP = {'id': 1236702, 'slug': 'claude', 'name': 'Claude'}


def check(name, ok, detail=''):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else f'\n{detail}'))
    if not ok:
        sys.exit(1)
    passed += 1


def event(kind, minute, login='mia', type_='User', app=None, label=LABEL, **more):
    out = {'id': minute, 'event': kind, 'created_at': f'2026-12-28T10:{minute:02d}:00Z', 'commit_id': None,
           'actor': {'login': login, 'id': 7, 'type': type_}, 'performed_via_github_app': app, **more}
    return {**out, 'label': {'name': label, 'color': 'd73a4a'}} if kind in ('labeled', 'unlabeled') else out


def commit(sha, minute=0):
    """A commit has no actor and no time of its own: only the dates its author wrote into it."""
    who = {'name': 'x', 'email': 'x@example.com', 'date': f'2026-12-28T10:{minute:02d}:00Z'}
    return {'event': 'committed', 'sha': sha, 'author': who, 'committer': who, 'parents': []}


class GitHub:
    def __init__(self, events, pushed=5, author='dev', author_type='User', roles=None, head=HEAD, after=HEAD, broken=None):
        self.events, self.broken, self.asked = events, broken or {}, []
        self.pull = {'number': 41, 'user': {'login': author, 'type': author_type},
                     'head': {'sha': head, 'ref': 'fix/a#b', 'repo': {'full_name': 'acme/orders'}}}
        self.activity = [{'before': OLD, 'after': after, 'ref': 'refs/heads/fix/a#b', 'activity_type': 'push',
                          'timestamp': f'2026-12-28T10:{pushed:02d}:00Z', 'actor': {'login': 'dev'}}]
        self.roles = {'mia': 'write', 'max': 'admin', 'dev': 'admin', 'tom': 'read', 'release-bot': 'write', **(roles or {})}

    def __call__(self, method, path, body=None):
        assert method == 'GET' and body is None, 'the token only reads'
        self.asked.append(path)
        for part, answer in self.broken.items():
            if part in path:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        if path == '/repos/acme/orders/pulls/41':
            return 200, copy.deepcopy(self.pull)
        if '/issues/41/timeline' in path:
            page = int(re.search(r'[&?]page=(\d+)', path).group(1))
            return 200, self.events[(page - 1) * 100:page * 100]
        if path.startswith('/repos/acme/orders/activity?ref=refs%2Fheads%2Ffix%2Fa%23b'):
            return 200, self.activity
        login = path.split('/')[-2]
        return 200, {'permission': self.roles.get(login, 'none'), 'role_name': 'x'}


def ask(github, head=HEAD, number='41', **env):
    return A.answers(['infra'], number, head, {'GITHUB_REPOSITORY': 'acme/orders', **env}, github)['infra']


BEFORE = [commit(OLD, 1), commit(HEAD, 4)]
check('a label that a maintainer set after the last push counts', ask(GitHub(BEFORE + [event('labeled', 9)]))
      == (True, 'set by mia after the last push'))
for name, github, word in (
        ('a bot', GitHub(BEFORE + [event('labeled', 9, 'release-bot', 'Bot')]), 'not a person'),
        ('a bot by its name', GitHub(BEFORE + [event('labeled', 9, 'x[bot]')], roles={'x[bot]': 'write'}), 'not a person'),
        ('an app in the name of a maintainer', GitHub(BEFORE + [event('labeled', 9, app=APP)]), 'by an app in the name of mia'),
        ('the author', GitHub(BEFORE + [event('labeled', 9, 'dev')]), 'who opened the pull request'),
        ('the author in other letters', GitHub(BEFORE + [event('labeled', 9, 'DEV')], roles={'DEV': 'admin'}), 'who opened'),
        ('somebody who may only read', GitHub(BEFORE + [event('labeled', 9, 'tom')]), 'whose role in the repository is read'),
        ('a deleted account', GitHub(BEFORE + [{**event('labeled', 9), 'actor': None}]), 'nobody known')):
    check(f'a label set by {name} gives no allowance', not ask(github)[0] and word in ask(github)[1], ask(github))
again = 'remove the label and set it again'
for name, github in (
        ('a new commit', GitHub([commit(OLD, 1), event('labeled', 3), commit(HEAD, 4)])),
        ('a new commit with an old date, which GitHub sorts before the label',
         GitHub([commit(OLD, 1), commit(HEAD, 2), event('labeled', 3)], pushed=5)),
        ('a push in the same second', GitHub(BEFORE + [event('labeled', 5)], pushed=5)),
        ('a force-push', GitHub([commit(HEAD, 1), event('labeled', 3), event('head_ref_force_pushed', 5, 'dev', commit_id=HEAD)])),
        ('a force-push the activity does not show', GitHub(BEFORE + [event('labeled', 7), event('head_ref_force_pushed', 8, 'dev')])),
        ('another base branch', GitHub(BEFORE + [event('labeled', 7), event('base_ref_changed', 8, 'dev')]))):
    check(f'a label set before {name} gives no allowance', ask(github)[0] is False and again in ask(github)[1], ask(github))
check('a label that was removed gives no allowance',
      ask(GitHub(BEFORE + [event('labeled', 7), event('unlabeled', 8)])) == (False, 'the label is not on the pull request'))
stale = [commit(OLD, 1), event('labeled', 3), commit(HEAD, 4)]
check('removed and set again after the push, it counts', ask(GitHub(stale + [event('unlabeled', 7), event('labeled', 8)]))[0])
check('set again by the author, it does not', not ask(GitHub(stale + [event('unlabeled', 7), event('labeled', 8, 'dev')]))[0])
check('another label says nothing about this one', not ask(GitHub(BEFORE + [event('labeled', 9, label='aidlc:regeneration')]))[0])
check('talk after the label does not matter', ask(GitHub(BEFORE + [event('labeled', 9), event('commented', 11, 'dev')]))[0])
check('a pull request that a workflow opened: the person who started it may allow it',
      ask(GitHub(BEFORE + [event('labeled', 9, 'dev')], author='github-actions[bot]', author_type='Bot'))[0])

many = [event('commented', 6, 'dev') for _ in range(150)]
check('the timeline is read to its end', ask(GitHub(BEFORE + many + [event('labeled', 9)]))[0]
      and not ask(GitHub(BEFORE + [event('labeled', 6)] + many + [event('unlabeled', 9)]))[0])

denied = (403, {'message': 'Resource not accessible by integration'})
for name, broken in (('the pull request', {'/pulls/': denied}), ('the timeline', {'/timeline': denied}),
                     ('a later page of the timeline', {'page=2': (502, {})}), ('the last push', {'/activity': (404, {})}),
                     ('the role', {'/permission': denied}), ('anything (no connection)', {'/timeline': OSError('x')}),
                     ('an answer that is no JSON', {'/timeline': ValueError('x')}),
                     ('a timeline of another form', {'/timeline': (200, {'message': 'x'})}),
                     ('an empty activity', {'/activity': (200, [])})):
    granted, why = ask(GitHub(BEFORE + [event('commented', 6)] * 120 + [event('labeled', 9)], broken=broken))
    check(f'closed when it cannot read: {name}', granted is False and why)
check('the message names the permission', 'pull-requests: read' in ask(GitHub(BEFORE, broken={'/timeline': denied}))[1])
right = BEFORE + [event('labeled', 9)]
check('closed when the run checks an older commit than the pull request has', 'now' in ask(GitHub(right), head=OLD)[1])
check('closed when the timeline does not show the commit yet', 'yet' in ask(GitHub([commit(OLD), event('labeled', 9)]))[1])
check('closed when the activity shows another push', 'is not bbbb' in ask(GitHub(right, after=OLD))[1])
check('closed when it is not known if an app set it', not ask(GitHub(BEFORE + [
    {k: v for k, v in event('labeled', 9).items() if k != 'performed_via_github_app'}]))[0])
check('closed outside a pull request', ask(GitHub(right), number='') == (False, 'this run is not for a pull request'))

check('AIDLC_MAINTAINERS: only the named ones', ask(GitHub(right), AIDLC_MAINTAINERS='max, MIA')[0]
      and 'AIDLC_MAINTAINERS' in ask(GitHub(right), AIDLC_MAINTAINERS='max')[1])
check('AIDLC_MAINTAINERS does not replace the role in the repository',
      not ask(GitHub(BEFORE + [event('labeled', 9, 'tom')]), AIDLC_MAINTAINERS='tom')[0])
own = [event('labeled', 9, 'dev')]
sole = {'AIDLC_SOLE_MAINTAINER': 'Dev'}
check('AIDLC_SOLE_MAINTAINER: the only maintainer may allow an own pull request', ask(GitHub(BEFORE + own), **sole)[0])
for name, github in (('before the last push', GitHub([commit(OLD, 1), event('labeled', 3, 'dev'), commit(HEAD, 4)])),
                     ('by an app in their name', GitHub(BEFORE + [event('labeled', 9, 'dev', app=APP)])),
                     ('without the role of an administrator', GitHub(BEFORE + own, roles={'dev': 'write'})),
                     ('by another author', GitHub(BEFORE + [event('labeled', 9, 'mia')], author='mia'))):
    check(f'AIDLC_SOLE_MAINTAINER does not help a label set {name}', not ask(github, **sole)[0])

# ------------------------------------------------------------------ the workflow
workflow = yaml.safe_load((HERE / '.github/workflows/aidlc-verify.yml').read_text())
job = workflow['jobs']['verify']
check('the token of the workflow only reads', workflow['permissions'] == {'contents': 'read', 'pull-requests': 'read'}
      and 'permissions' not in job)
steps = {s.get('id') or s['name']: s for s in job['steps'] if 'name' in s}
gate, reader = steps['Verify the pull request'], steps['allowances']
check('the gate takes its allowances from the answer, not from the inputs of the caller', all(
    gate['env'][f'ALLOW_{n.upper().replace("-", "_")}'] == f'${{{{ steps.allowances.outputs.{n} }}}}' for n in A.LABELS)
    and not any(k.startswith('ALLOW_') for k in job['env']))
check('the token is given to the step that asks, and to no other', [
    s.get('name') for s in job['steps'] if 'github.token' in str(s)] == [reader['name']] and 'github.token' not in str(job['env']))
check('the allowances are read where nothing of the pull request runs', '--no-project-code' in gate['run']
      and not any(word in str(job) for word in ('install_command', 'test_command', 'mvn')))


def shell(step, tmp, **env):
    """Run a step of the workflow as GitHub does, with a program in place of A2C's."""
    fake = Path(tmp) / 'a2c' / 'bin'
    fake.mkdir(parents=True, exist_ok=True)
    for name in ('python', 'aidlc-verify'):
        (fake / name).write_text('#!/bin/bash\necho "$@"\n')
        (fake / name).chmod(0o755)
    return subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', step['run']], cwd=tmp, capture_output=True, text=True,
                          env={'PATH': os.environ['PATH'], 'RUNNER_TEMP': str(tmp), **env})


with tempfile.TemporaryDirectory() as tmp:
    ran = shell(reader, tmp, PULL='41', HEAD=HEAD, ASK_INFRA='true', ASK_REGENERATION='false', ASK_FEWER_TESTS='true')
    check('the step asks for what the caller names, away from the files of the pull request',
          ran.stdout.split() == ['-I', '-m', 'a2c_allowance', '--pull', '41', '--head', HEAD, '--want', 'infra',
                                 '--want', 'fewer-tests'], ran)
    subprocess.run(['git', 'init', '-q', '-b', 'main', tmp], check=True)
    git = ['git', '-C', tmp, '-c', 'user.name=x', '-c', 'user.email=x@example.com']
    subprocess.run([*git, 'commit', '-q', '--allow-empty', '-m', 'x'], check=True)
    subprocess.run([*git, 'remote', 'add', 'origin', tmp], check=True)
    ran = shell(gate, tmp, BASE='main', PROJECT='svc', ALLOW_INFRA='false', ALLOW_REGENERATION='true', ALLOW_FEWER_TESTS='')
    check('only a granted allowance reaches the gate', '--allow-regeneration' in ran.stdout
          and '--allow-infra' not in ran.stdout and '--allow-fewer-tests' not in ran.stdout, ran)

    out, saved = io.StringIO(), dict(os.environ)
    os.environ.update(GITHUB_REPOSITORY='acme/orders', GITHUB_TOKEN='t', GITHUB_OUTPUT=f'{tmp}/out', GITHUB_STEP_SUMMARY=f'{tmp}/sum')
    try:
        with redirect_stdout(out):
            code = A.main(['--pull', '41', '--head', HEAD, '--want', 'infra', '--want', 'regeneration'], http=GitHub(right))
    finally:
        os.environ.clear()
        os.environ.update(saved)
    check('the command writes the answer for the next step, and says why', code == 0
          and Path(tmp, 'out').read_text() == 'infra=true\nregeneration=false\n'
          and '::warning::aidlc:regeneration gives no allowance: the label is not on the pull request' in out.getvalue()
          and 'set by mia' in Path(tmp, 'sum').read_text())

print(f'\n{passed} checks passed')
