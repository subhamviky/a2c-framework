"""P0 without a store: a folder is a finished project only if its marker says so (A2C-001, A2C-002).

`.a2c/scaffold.json` is written first with state `writing` and set to `complete` once every file is there."""
import json
import logging
import shutil
import tempfile
from pathlib import Path

from a2c_cli import build as aidlc_build
from a2c_concurrency import InMemoryClaimStore
from a2c_upgrade import upgrade
from base_project_bootstrapper import JavaMavenBootstrapper, PythonPoetryBootstrapper

logging.disable(logging.INFO)
ok = 0


def check(name, cond):
    global ok
    assert cond, name
    ok += 1
    print('PASS', name)


def out():
    return Path(tempfile.mkdtemp())


def python(folder, **changes):
    return {'project_name': 'svc', 'runtime': 'python', 'build_tool': 'poetry', 'platform': 'gcp',
            'package_name': 'svc', 'output_path': str(folder), **changes}


def java(folder, **changes):
    return {'project_name': 'svc', 'runtime': 'java', 'build_tool': 'maven', 'platform': 'gcp', 'group_id': 'com.acme',
            'artifact_id': 'svc', 'project_type': 'spring_boot', 'output_path': str(folder), **changes}


def files(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}


def marker(folder):
    return folder / 'svc' / '.a2c' / 'scaffold.json'


# ---- A2C-001: a run that failed after it started writing is never reported as finished
for label, Boot, request in (('python', PythonPoetryBootstrapper, python), ('java', JavaMavenBootstrapper, java)):
    class Crash(Boot):
        def _generate_readme_scaffold(self, *args, **kwargs):
            raise RuntimeError('disk full')
    d = out()
    first = Crash().bootstrap(request(d))
    before = files(d)
    again = Boot().bootstrap(request(d))
    check(f'{label}: after a half-written run the next one says recovery_required, not success',
          first['success'] is False and before and again['success'] is False
          and again['status'] == 'recovery_required' and 'svc' in again['errors'][0])
    check(f'{label}: and it writes nothing', files(d) == before)
    rebuild = Boot()
    rebuild.idempotency = False
    check(f'{label}: a deliberate re-scaffold finishes the project',
          rebuild.bootstrap(request(d))['status'] == 'scaffolded' and Boot().bootstrap(request(d))['status'] == 'replay')


class BadOutput(PythonPoetryBootstrapper):
    def _validate_output(self, result, config=None, **kwargs):
        return False


d = out()
BadOutput().bootstrap(python(d))
check('output that failed validation is not a finished project',
      PythonPoetryBootstrapper().bootstrap(python(d))['status'] == 'recovery_required')

# ---- A2C-002: another request is a conflict, never a replay
for label, store in (('without a store', None), ('with a store', InMemoryClaimStore())):
    d, config = out(), {'idempotency_store': store} if store else {}
    PythonPoetryBootstrapper().bootstrap(python(d), config)
    before = files(d)
    other = PythonPoetryBootstrapper().bootstrap(python(d, platform='aws'), config)
    check(f'{label}: the same name for another platform is a conflict and writes nothing',
          other['success'] is False and other['status'] == 'conflict' and files(d) == before
          and 'svc:python:poetry:gcp' in other['errors'][0])
    elsewhere = out()
    check(f'{label}: the refused request still works in another output folder',
          PythonPoetryBootstrapper().bootstrap(python(elsewhere, platform='aws'), config)['status'] == 'scaffolded')
d = out()
PythonPoetryBootstrapper().bootstrap(python(d))
check('another runtime is a conflict', JavaMavenBootstrapper().bootstrap(java(d))['status'] == 'conflict')
check('the same key with a different request is a conflict',
      PythonPoetryBootstrapper().bootstrap(python(d, port=9000))['status'] == 'conflict')

# with a store, a deliberate re-scaffold can change the folder after the first claim was settled
class Again(PythonPoetryBootstrapper):
    idempotency = False


class AgainCrash(Again):
    def _generate_readme_scaffold(self, *args, **kwargs):
        raise RuntimeError('disk full')


for name, Boot, platform, status in (('was rebuilt for another platform', Again, 'aws', 'conflict'),
                                     ('was left half-written by a rebuild', AgainCrash, 'gcp', 'recovery_required')):
    box, config = out(), {'idempotency_store': InMemoryClaimStore()}
    PythonPoetryBootstrapper().bootstrap(python(box), config)
    check('with a store: the stored answer is replayed while the folder is unchanged',
          PythonPoetryBootstrapper().bootstrap(python(box), config)['status'] == 'replay')
    Boot().bootstrap(python(box, platform=platform), config)
    stale = PythonPoetryBootstrapper().bootstrap(python(box), config)
    check(f'with a store: no stored success for a folder that {name}',
          stale['success'] is False and stale['status'] == status)

# ---- the same request is still a replay
same = PythonPoetryBootstrapper().bootstrap(python(d), {'a2c': {'enabled': True}})
check('the same request replays, with the A2C hand-off', same['status'] == 'replay' and same['success']
      and same['dev_request']['project_name'] == 'svc' and 'warnings' not in same)
moved = out()
shutil.copytree(d / 'svc', moved / 'svc')
check('a checkout in another folder, by another tenant, replays too',
      PythonPoetryBootstrapper().bootstrap(python(moved, tenant_id='t2'))['status'] == 'replay')
(d / 'svc' / 'README.md').write_text('mine\n', encoding='utf-8')
check('and your edits do not matter', PythonPoetryBootstrapper().bootstrap(python(d))['status'] == 'replay')
check('the marker holds no path of this machine', str(d) not in marker(d).read_text(encoding='utf-8'))

# ---- a project from before v1.13.0 has no marker
marker(d).unlink()
old = PythonPoetryBootstrapper().bootstrap(python(d))
check('a project without a marker replays, with a warning', old['status'] == 'replay' and old['success']
      and 'no .a2c/scaffold.json' in old['warnings'][0])
check('and gets no marker, because nobody checked it', not marker(d).exists())
marker(d).parent.mkdir(exist_ok=True)
for text in ('{"state": ', '[]', '{}'):
    marker(d).write_text(text, encoding='utf-8')
    check(f'a marker that cannot be read is not a finished project: {text}',
          PythonPoetryBootstrapper().bootstrap(python(d))['status'] == 'recovery_required')


# ---- --upgrade keeps the marker in step with the request
def build(request, output):
    return PythonPoetryBootstrapper().bootstrap(dict(request['context'], output_path=str(output)))


d = out()
request = {'context': {k: v for k, v in python(d).items() if k != 'output_path'}}
build(request, d)
(d / 'svc' / '.a2c' / 'manifest.json').write_text(json.dumps({'request': request, 'files': {}}), encoding='utf-8')
request['context']['port'] = 9000
upgrade(d / 'svc', build, request)
check('after an upgrade with a changed request, that request replays',
      PythonPoetryBootstrapper().bootstrap(python(d, port=9000))['status'] == 'replay')

# ---- aidlc-build: the same request can run again; a changed one is refused with the reason
d = out()
example = json.loads((Path(__file__).parent / 'examples/requests/python-gcp-service.json').read_text(encoding='utf-8'))
check('aidlc-build: the same request runs twice',
      all(aidlc_build(json.loads(json.dumps(example)), d)['success'] for _ in range(2)))
example['context']['platform'] = example['a2c_sdlc']['target_cloud'] = 'aws'       # v1.18.0: one cloud per build
report = aidlc_build(example, d)
check('aidlc-build: another platform in the same folder is refused, with the reason, and is not retryable',
      report['success'] is False and 'different request' in ' '.join(report['errors']) and report['retryable'] is False)

print(f'{ok} checks passed')
