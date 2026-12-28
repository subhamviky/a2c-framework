"""Generating again never overwrites a file a developer changed (A2C-014)."""
import copy
import json
import logging
import tempfile
from pathlib import Path

from a2c_cli import build
from a2c_concurrency import InMemoryClaimStore
from a2c_upgrade import generated_files, upgrade
from e2a_inherited_class_generator import E2AInheritedClassGenerator
from generator_factory import GeneratorFactory

logging.disable(logging.CRITICAL)
HERE = Path(__file__).parent
ok = 0


def check(name, cond):
    global ok
    assert cond, name
    ok += 1
    print('PASS', name)


def files(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in Path(folder).rglob('*') if p.is_file()}


def folder():
    return Path(tempfile.mkdtemp())


def example(name):
    return json.loads((HERE / 'examples' / 'requests' / f'{name}.json').read_text(encoding='utf-8'))


def g2c(name, out):
    """The request aidlc-build would send, given to G2C directly."""
    request = example(name)
    return {**request['harness'], **request['prompt'], 'tenant_id': 't1', 'output_path': str(out),
            'runtime': request['context']['runtime'], 'platform': 'gcp',
            'agent_name': request['harness']['agents'][0]['name'], 'scaffold': dict(request['context'],
                                                                                    output_path=str(out))}


def generate(request, store=None):
    return GeneratorFactory.create(copy.deepcopy(request)).generate(
        copy.deepcopy(request), {'idempotency_store': store} if store else {})


# ---- G2C called directly, without a lasting store
for name, agent in (('agents-python', 'src/agents_service/agents/order_agent.py'),
                    ('agents-java', None)):
    out = folder()
    request = g2c(name, out)
    first = generate(request)
    check(f'{name}: generated', first['success'] and first['status'] == 'generated')
    root = Path(first['project_root'])
    mine = root / agent if agent else next(root.rglob('agents/OrderAgent.java'))
    untouched = files(out)
    again = generate(request)
    check(f'{name}: an untouched project can be generated again', again['success'] and files(out) == untouched)
    original = mine.read_text(encoding='utf-8')
    mine.write_text(original + '\n// my rule\n', encoding='utf-8')
    before = files(out)
    for label, store in (('without a store', None), ('with a new store', InMemoryClaimStore())):
        refused = generate(request, store)
        check(f'{name}, {label}: a changed file is named, and nothing is written',
              refused['success'] is False and refused['status'] == 'conflict' and mine.name in refused['errors'][0]
              and files(out) == before)
        mine.write_text(original, encoding='utf-8')
        check(f'{name}, {label}: with the change undone, the same request runs', generate(request, store)['success'])
        mine.write_text(original + '\n// my rule\n', encoding='utf-8')
    mine.unlink()
    check(f'{name}: a deleted file is generated again', generate(request)['success']
          and mine.read_text(encoding='utf-8') == original)

# a model's answer differs from run to run: its own untouched file may be replaced, a changed one may not
out = folder()
request = {
    'generator_type': 'e2a_inherited', 'runtime': 'python', 'agent_name': 'Refund', 'abstract_class_source': 'package',
    'package_name': 'e2a_base', 'output_path': str(out), 'tenant_id': 't1'}


class Varying(E2AInheritedClassGenerator):
    runs = 0

    def _template_output(self, request, config=None, **kwargs):
        Varying.runs += 1
        return super()._template_output(request, config, **kwargs) + f'\n# answer {Varying.runs}\n'


Varying().generate(request)
check('another answer of the model replaces an untouched file', Varying().generate(request)['success']
      and '# answer 2' in (out / 'refund.py').read_text(encoding='utf-8'))
(out / 'refund.py').write_text('# mine\n', encoding='utf-8')
check('but not a changed one', Varying().generate(request)['status'] == 'conflict'
      and (out / 'refund.py').read_text(encoding='utf-8') == '# mine\n')
(out / '.a2c' / 'generated.json').unlink()
(out / 'refund.py').write_text('# older\n', encoding='utf-8')
check('a different file without a record is kept too', Varying().generate(request)['status'] == 'conflict')

# Java, an A2C agent: the copies of the abstract classes in <group>.common are guarded too
out, request = folder(), example('java-azure-service')
request = {'generator_type': 'a2c_inherited', 'runtime': 'java', 'agent_name': 'ImageAgent', 'tenant_id': 't1',
           'platform': 'azure', 'output_path': str(out), 'scaffold': dict(request['context'], output_path=str(out))}
first = generate(request)
mine = next(Path(first['project_root']).rglob('common/*.java'))
mine.write_text(mine.read_text(encoding='utf-8') + '// my rule\n', encoding='utf-8')
before = files(first['project_root'])
refused = generate(request)
check('java: a changed copy of an abstract class is named, and the project is not touched',
      first['success'] and refused['status'] == 'conflict' and mine.name in refused['errors'][0]
      and files(first['project_root']) == before)

# ---- aidlc-build
for name, changed in (('agents-python', 'src/agents_service/agents/order_agent.py'),
                      ('agents-python', 'infra/main.tf'), ('java-azure-service', None)):
    out, request = folder(), example(name)
    if name == 'java-azure-service':
        request['_request_dir'] = str(HERE / 'examples' / 'requests')
    first = build(copy.deepcopy(request), out)
    root = Path(first['project_root'])
    check(f'aidlc-build {name}: runs twice on an untouched project',
          first['success'] and build(copy.deepcopy(request), out)['success'])
    mine = root / changed if changed else next(root.rglob('ImageAgent.java'))
    mine.write_text(mine.read_text(encoding='utf-8') + '\n// my rule\n', encoding='utf-8')
    before = files(out)
    report = build(copy.deepcopy(request), out)
    check(f'aidlc-build {name}: a changed {mine.name} is named, and nothing is written',
          report['success'] is False and report['retryable'] is False and mine.name in report['errors'][0]
          and '--upgrade' in report['next_step'] and files(out) == before)
    if changed:
        upgrade(root, build, request)
        check(f'aidlc-build {name}: --upgrade still works and keeps the change', '// my rule' in mine.read_text())

# A2C-048: the request cannot name another output folder than --output
import os
for part in ('context', 'harness'):
    out, elsewhere, request = folder(), folder(), example('agents-python')
    request[part]['output_path'] = str(elsewhere)
    try:
        build(copy.deepcopy(request), out)
        refused = ''
    except ValueError as error:
        refused = str(error)
    check(f'aidlc-build refuses a {part}.output_path that is not --output, and writes nothing',
          f'{part}.output_path' in refused and not files(out) and not files(elsewhere))
out, request, cwd = folder(), example('agents-python'), os.getcwd()
request['context']['output_path'] = './'
os.chdir(out)
try:
    root = Path(build(copy.deepcopy(request), Path('.'))['project_root'])
    manifest = json.loads((root / '.a2c' / 'manifest.json').read_text(encoding='utf-8'))
    check('the same folder is accepted, and the manifest does not keep it',
          len(manifest['files']) > 20 and 'output_path' not in manifest['request']['context'])
    tf = root / 'infra' / 'main.tf'
    tf.write_text(tf.read_text(encoding='utf-8') + '\n# mine\n', encoding='utf-8')
    check('a changed file stops the next build', build(copy.deepcopy(request), Path('.'))['success'] is False)
    manifest['request']['context']['output_path'] = './'             # as v1.14.5 and earlier wrote it
    (root / '.a2c' / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    os.chdir(root.parent)
    upgrade(root, build)
    after = json.loads((root / '.a2c' / 'manifest.json').read_text(encoding='utf-8'))
    check('an upgrade ignores a saved output_path: the change is kept, and the manifest still lists the files',
          '# mine' in tf.read_text(encoding='utf-8') and after['files'].keys() == manifest['files'].keys())
finally:
    os.chdir(cwd)

# A2C-106: a second build does not take the files a person added for its own
for name, layout in (('agents-python', 'single'), ('agents-java', 'monorepo'), ('declarations-aws', 'monorepo')):
    out, request = folder(), example(name)
    request['context']['repository_layout'] = layout
    request['_request_dir'] = str(HERE / 'examples' / 'requests')              # its contract is a file there
    root = Path(build(copy.deepcopy(request), out)['project_root'])
    stored = root / '.a2c' / 'manifest.json'
    first = json.loads(stored.read_text(encoding='utf-8'))['files']
    check(f'A2C-106 {name}: the first manifest lists every file of the build', len(first) > 20
          and first == generated_files(out, root.name))
    mine = [root / 'NOTES.md', root / 'src' / 'mine.txt', root / 'infra' / 'mine.tf']
    for path in mine:
        path.write_text('mine\n', encoding='utf-8')
    check(f'A2C-106 {name}: a second build records the same files, and not the ones a person added',
          build(copy.deepcopy(request), out)['success'] and json.loads(stored.read_text(encoding='utf-8'))['files'] == first)
    mine[0].write_text('mine, and changed\n', encoding='utf-8')
    check(f'A2C-106 {name}: so a change to such a file stops no later build', build(copy.deepcopy(request), out)['success'])
    report = upgrade(root, lambda upgraded, to: build({**upgraded, '_request_dir': request['_request_dir']}, to))
    check(f'A2C-106 {name}: and an upgrade does not report it', not any('mine' in rel or 'NOTES' in rel for rel in (
        report['no_longer_generated'] + report['yours'])) and all(path.is_file() for path in mine))

# monorepo: the workflows live outside the project folder
out, request = folder(), example('agents-python')
request['context']['repository_layout'] = 'monorepo'
build(copy.deepcopy(request), out)
workflow = next((out / '.github' / 'workflows').glob('*.yml'))
workflow.write_text(workflow.read_text(encoding='utf-8') + '# mine\n', encoding='utf-8')
check('aidlc-build monorepo: a changed workflow at the repository root is kept',
      build(copy.deepcopy(request), out)['success'] is False
      and workflow.read_text(encoding='utf-8').endswith('# mine\n'))

print(f'{ok} checks passed')
