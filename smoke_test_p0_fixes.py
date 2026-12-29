"""P0 and aidlc-build: orders are recognised, checked and refused before anything is written.

A2C-006 one order through two doors · A2C-007 wrong values · A2C-008 fields a model may not fill ·
A2C-009, A2C-010 what a new Python project needs for its own commands (run for real in
smoke_test_project_commands.py) · A2C-011 licences · A2C-012 wrong settings · A2C-037, A2C-057, A2C-060 clouds ·
A2C-039, A2C-040 the A2C request · A2C-090 the form of values in a Dockerfile, CI or build file · A2C-058 facts and free text · A2C-059 workflows of a monorepo.
No network, no cloud. Run: python smoke_test_p0_fixes.py"""
import copy
import io
import json
import logging
import os
import re
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if os.getenv('E2A_REFERENCE_PATH'):
    sys.path.insert(0, os.environ['E2A_REFERENCE_PATH'])

import a2c_base                                                    # noqa: E402
import a2c_cli                                                     # noqa: E402
import a2c_request_schema as schema                                # noqa: E402
import base_project_bootstrapper as p0                             # noqa: E402
from a2c_base import MANDATORY_NFRS, DevPlatformValidationService, SDLCWorkflow  # noqa: E402
from a2c_cli import build                                          # noqa: E402
from a2c_concurrency import InMemoryClaimStore, fingerprint_of     # noqa: E402
from a2c_template_llm import build_template_llm                    # noqa: E402
from base_project_bootstrapper import (BootstrapAndGenerateWorkflow, JavaMavenBootstrapper,  # noqa: E402
                                       ProjectBootstrapperFactory, PythonPoetryBootstrapper)
from e2a_abstract_class_generator import E2AAbstractClassGenerator  # noqa: E402
from generator_factory import GeneratorFactory                     # noqa: E402
from e2a_inmemory_adapters import InMemoryIdempotencyStore         # noqa: E402

logging.disable(logging.CRITICAL)
passed, failures = 0, []


def check(name, ok, detail=''):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name + (f'  [{detail}]' if detail and not ok else ''))
    if ok:
        passed += 1
    else:
        failures.append(name)


def out():
    return Path(tempfile.mkdtemp())


def tree(folder):
    return {p.relative_to(folder).as_posix(): p.read_text(encoding='utf-8', errors='replace')
            for p in Path(folder).rglob('*') if p.is_file()}


def python(**changes):
    return {'project_name': 'svc', 'runtime': 'python', 'build_tool': 'poetry', 'platform': 'gcp',
            'package_name': 'svc', 'project_type': 'fastapi_microservice', **changes}


def java(**changes):
    return {'project_name': 'svc', 'runtime': 'java', 'build_tool': 'maven', 'platform': 'gcp', 'group_id': 'com.acme',
            'artifact_id': 'svc', 'project_type': 'spring_boot', **changes}


def bootstrap(request, config=None):
    request = copy.deepcopy(request)
    return ProjectBootstrapperFactory.create(request, config or {}).bootstrap(request, config or {})


def aidlc(scenario='aidlc-python', **changes):
    """A ready request; a change is written 'section__field'."""
    request = copy.deepcopy(schema.scenario(scenario)['request'])
    for path, value in changes.items():
        section, field = path.split('__')
        request.setdefault(section, {})[field] = value
    return request


def attempt(request, folder):
    """aidlc-build's report, or the refusal of the command line."""
    try:
        return build(copy.deepcopy(request), folder)
    except ValueError as error:
        return {'success': False, 'phase_reached': 'REFUSED', 'errors': [str(error)]}


# ---------------------------------------------------------------- A2C-006: one order, two doors
d, store = out(), InMemoryClaimStore()
config = {'idempotency_store': store, 'output_path': str(d), 'tenant_id': 't1'}
file = d / 'scaffold-config.json'
file.write_text(json.dumps({'scaffold': python()}), encoding='utf-8')
check('A2C-006 the inline order is built', bootstrap(python(), config)['status'] == 'scaffolded')
for door, request in (('from a file', {'source': 'json', 'config_path': str(file)}),
                      ("with source='inline' written out", python(source='inline'))):
    answer = bootstrap(request, config)
    check(f'A2C-006 the same order {door} is a replay', answer['status'] == 'replay', answer)
check('A2C-006 another order under the same key is still a conflict',
      bootstrap(python(license='MIT'), config)['status'] == 'conflict')
# a claim that an earlier version stored counted how the order arrived
for door, stored in (('inline', {'source': 'inline'}), ('a file', {'source': 'inline', 'resolved_from': 'json'})):
    d, store = out(), InMemoryClaimStore()
    first = bootstrap(python(), {'output_path': str(d)})
    old = fingerprint_of({**python(), **stored})
    store.claim('p0:svc:python:poetry:gcp', tenant_id='t1', fingerprint=old, owner='v1.17.1')
    store.complete('p0:svc:python:poetry:gcp', dict(first), tenant_id='t1', owner='v1.17.1')
    config = {'idempotency_store': store, 'output_path': str(d), 'tenant_id': 't1'}
    check(f'A2C-006 a claim of an earlier version, given by {door}, does not conflict',
          bootstrap(python(), config)['status'] == 'replay')
    check(f'A2C-006 and another order still conflicts with it ({door})',
          bootstrap(python(license='MIT'), config)['status'] == 'conflict')

# ---------------------------------------------------------------- A2C-007: wrong values
SCHEMA = {'type': 'object', 'properties': {'id': {'type': 'string'}}}
WRONG = [('port as words', python(port='eighty eighty'), 'port'), ('port 0', python(port=0), 'port'),
         ('port 70000', python(port=70000), 'port'), ('port None', python(port=None), 'port'),
         ('port as words, Java', java(port='eighty eighty'), 'port'),
         ('a badly named setting', python(settings=['lower']), 'lower'),
         ('a badly named setting, Java', java(settings=['lower']), 'lower'),
         ('a malformed Maven dependency', java(dependencies=['foo:bar:baz:qux:1']), 'foo:bar:baz:qux:1'),
         ('a dependency that is no text', python(dependencies=[7]), 'dependencies'),
         ('a contract with an unknown rule', python(contract_schemas=[
             {'path': 'a.v1.json', 'schema': {**SCHEMA, 'oneOf': []}}]), 'oneOf'),
         ('a contract without its schema', python(contract_schemas=[{'path': 'a.v1.json'}]), 'contract'),
         ('a wrong evaluation threshold', python(evaluation={'set': 'evals/g.json', 'threshold': 7}), 'threshold'),
         ('a version that is a number', python(runtime_version=3.12), 'runtime_version')]
for name, request, word in WRONG:
    d, store = out(), InMemoryClaimStore()
    answer = bootstrap(request, {'idempotency_store': store, 'output_path': str(d), 'tenant_id': 't1'})
    check(f'A2C-007 {name}: refused by name, no folder, no claim',
          answer['success'] is False and word in ' '.join(answer['errors']) and not list(d.iterdir())
          and not store._rec, (answer['errors'], store._rec, sorted(tree(d))))
d = out()
check('A2C-007 a port written as text is still accepted',
      bootstrap(python(port='8100'), {'output_path': str(d)})['success']
      and 'EXPOSE 8100' in (d / 'svc/Dockerfile').read_text(encoding='utf-8'))


# ---------------------------------------------------------------- A2C-008: what a model may not fill
class Model:
    def __init__(self, **answer):
        self.answer, self.seen, self.schema = answer, '', None

    async def process_inference(self, messages, response_schema=None, **kwargs):
        self.seen, self.schema = messages[0]['content'], response_schema
        return {'status': 'SUCCESS', 'structured_output': dict(self.answer)}


OWNED = ('tenant_id', 'output_path', 'scaffold_key', 'scaffolded_files', 'scaffold_plan', 'errors', 'resolved_from',
         'e2a_java', 'release_gate', 'evaluation_harness')
for field in OWNED:
    d, elsewhere, store = out(), out(), InMemoryClaimStore()
    model = Model(**python(), **{field: str(elsewhere)})
    config = {'llm_service': model, 'idempotency_store': store, 'output_path': str(d), 'tenant_id': 'acme',
              'a2c': {'enabled': True}}
    answer = PythonPoetryBootstrapper(config).bootstrap({'source': 'prompt', 'prompt': 'a service'}, config)
    check(f'A2C-008 a model that fills {field} is refused, and nothing is written',
          answer['success'] is False and field in ' '.join(answer['errors']) and not store._rec
          and not list(d.iterdir()) and not list(elsewhere.iterdir()), answer)
d = out()
model = Model(**python())
config = {'llm_service': model, 'output_path': str(d), 'tenant_id': 'acme', 'a2c': {'enabled': True}}
answer = PythonPoetryBootstrapper(config).bootstrap({'source': 'prompt', 'prompt': 'a service'}, config)
check('A2C-008 the configured tenant and folder are used', answer['success']
      and answer['dev_request']['tenant_id'] == 'acme' and (d / 'svc/pyproject.toml').is_file(), answer)
check('A2C-008 those fields are not offered to the model',
      not [f for f in OWNED if f in re.split(r'\W+', model.seen) or f in model.schema.__annotations__]
      and 'project_name' in model.seen and 'project_name' in model.schema.__annotations__)
d = out()
answer = PythonPoetryBootstrapper({}).bootstrap(
    {'source': 'prompt', 'prompt': 'a service', 'output_path': str(d), 'tenant_id': 't9'},
    {'llm_service': Model(**python()), 'a2c': {'enabled': True}})
check('A2C-008 the caller may still name both', answer['success'] and answer['dev_request']['tenant_id'] == 't9'
      and (d / 'svc').is_dir(), answer)

# ---------------------------------------------------------------- A2C-090: values that stand in a Dockerfile or a CI file
LINE = '1\nADDED LINE'
FORMS = [(kind, field, value) for kind in (python, java) for field, value in (
    ('runtime_version', LINE), ('java_source_version', LINE), ('include_paths', [LINE]), ('spring_boot_version', LINE),
    ('e2a_java', LINE), ('group_id', LINE), ('artifact_id', LINE), ('dependencies', [LINE]), ('dev_dependencies', [LINE]))]
FORMS += [(python, 'evaluation', {'set': LINE + '.json'}), (python, 'evaluation', {'redteam': 'evals/a".json'}),
          (python, 'settings', ['NAME\n']),
          (python, 'runtime_version', '3.12\n'), (python, 'runtime_version', '3.12 AS x'), (java, 'java_source_version', None),
          (java, 'java_source_version', ''), (java, 'java_source_version', ['21']), (java, 'e2a_java', '1.21.0; x')]
FORMS += [(python, 'include_paths', [path]) for path in ('policies\n', '', '/policies', '..', 'a/../../b', '--from=x', 'a b', '$HOME')]
for kind, field, value in FORMS:
    d, store = out(), InMemoryClaimStore()
    answer = bootstrap(kind(**{field: value}), {'idempotency_store': store, 'output_path': str(d), 'tenant_id': 't1'})
    word = {'settings': 'setting name', 'evaluation': 'evaluation.'}.get(field, field)
    check(f'A2C-090 {kind.__name__}: {field} {value!r} is refused by name, and nothing is written',
          answer['success'] is False and word in ' '.join(answer['errors']) and not list(d.iterdir())
          and not store._rec, (answer['errors'], sorted(tree(d))))
for field, value in (('runtime_version', LINE), ('include_paths', [LINE]), ('java_source_version', LINE)):
    d, files = out(), out()
    (files / 'scaffold.json').write_text(json.dumps({'scaffold': python(**{field: value})}), encoding='utf-8')
    config = {'llm_service': Model(**python(**{field: value})), 'output_path': str(d), 'tenant_id': 'acme'}
    for door, request in (('a model', {'source': 'prompt', 'prompt': 'a service'}),
                          ('a file', {'source': 'json', 'config_path': str(files / 'scaffold.json')})):
        answer = PythonPoetryBootstrapper(config).bootstrap(request, config)
        check(f'A2C-090 {field} from {door} is checked too', answer['success'] is False
              and field in ' '.join(answer['errors']) and not list(d.iterdir()), answer)
        # G2C writes the classes that projects share before P0 runs, so it looks at these values first
        for kind in ('a2c_inherited', 'e2a_inherited'):
            answer = GeneratorFactory.create(kind).generate(
                {'agent_name': 'OrderAgent', 'runtime': 'python', 'output_path': str(d), 'tenant_id': 'acme',
                 'scaffold': dict(request)}, {'tenant_id': 'acme', 'llm_service': config['llm_service']})
            check(f'A2C-090 {field} from {door} through G2C ({kind}): nothing is written',
                  answer['status'] == 'scaffold_failed' and field in ' '.join(answer['errors'])
                  and not list(d.iterdir()), (answer, sorted(tree(d))))
    for scenario in ('aidlc-python', 'aidlc-java'):
        d = out()
        answer = attempt(aidlc(scenario, **{f'context__{field}': value}), d)
        check(f'A2C-090 {field} in {scenario}: aidlc-build writes nothing', answer['success'] is False
              and field in ' '.join(answer['errors']) and not list(d.iterdir()), (answer['errors'], sorted(tree(d))))

d = out()
answer = attempt(aidlc('aidlc-python'), d)
root = next(p for p in d.iterdir() if p.is_dir())
stored = root / '.a2c' / 'manifest.json'
for field, value in (('runtime_version', LINE), ('include_paths', [LINE])):
    original = stored.read_text(encoding='utf-8')
    manifest = json.loads(original)
    manifest['request']['context'][field] = value
    stored.write_text(json.dumps(manifest), encoding='utf-8')
    before, said = tree(d), io.StringIO()
    with redirect_stdout(said):
        code = a2c_cli.main(['--upgrade', str(root)])
    check(f'A2C-090 {field} in the stored request: --upgrade refuses it by name and changes nothing',
          code == 1 and field in said.getvalue() and tree(d) == before, said.getvalue())
    stored.write_text(original, encoding='utf-8')

for version, image, number in (('3.12', '3.12-slim', '3.12'), ('3.13', '3.13-slim', '3.13'), ('3.12.4', '3.12.4-slim', '3.12.4'),
                               ('3.13-rc', '3.13-rc-slim', '3.13-rc'), ('3.12-slim', '3.12-slim', '3.12'),
                               ('3.12-slim-bookworm', '3.12-slim-bookworm', '3.12'), ('3.13-rc-slim', '3.13-rc-slim', '3.13-rc'),
                               ('3.12-bookworm', '3.12-bookworm', '3.12')):
    d = out()
    answer = bootstrap(python(runtime_version=version), {'output_path': str(d)})
    files = tree(d)
    check(f'A2C-090 A2C-094 Python {version}: the image is python:{image}', answer['success'] and re.findall(
        r'(?m)^FROM (python:\S+) AS', files['svc/Dockerfile']) == [f'python:{image}'] * 2, answer['errors'])
    check(f'A2C-094 Python {version}: outside the Dockerfile stands the number alone',
          f'python = ">={number}"' in files['svc/pyproject.toml'] and f'python-version: "{number}"' in files['svc/.github/workflows/ci.yml']
          and f'python:1-{number}"' in files['svc/.devcontainer/devcontainer.json'] and f'Python-{number}-blue' in files['svc/README.md'])
for version in ('21', '17', 21, '21.0.4', '21-ea'):
    d = out()
    answer = bootstrap(java(java_source_version=version, runtime_version='21', spring_boot_version='3.4.0-SNAPSHOT',
                            e2a_java='1.21.0'), {'output_path': str(d)})
    check(f'A2C-090 Java {version!r} still works', answer['success']
          and f'FROM eclipse-temurin:{version}-jdk-alpine' in tree(d)['svc/Dockerfile'], answer['errors'])
d = out()
answer = bootstrap(python(include_paths=['policies', 'knowledge/', './data/rules-v1.2', 'common', '.config'],
                          dependencies=['redis>=5', 'tomli>=2 ; python_version < "3.11"'],
                          evaluation={'set': 'evals/golden set.json'}), {'output_path': str(d)})
check('A2C-090 relative folders still reach the image', answer['success'] and all(
    f'COPY {p}/ /app/{p}/\n' in tree(d)['svc/Dockerfile']
    for p in ('policies', 'knowledge', './data/rules-v1.2', 'common', '.config')), answer['errors'])
for example in sorted((HERE / 'examples' / 'requests').glob('*.json')):
    answer = attempt({**json.loads(example.read_text(encoding='utf-8')), '_request_dir': str(example.parent)}, out())
    check(f'A2C-090 the example {example.name} is still built', answer['success'], answer['errors'])

# ---------------------------------------------------------------- A2C-009, A2C-010: the project's own commands
projects = {}
for kind in ('fastapi_microservice', 'langgraph_agent', 'lambda', 'library'):
    for platform in ('aws', 'gcp'):
        d = out()
        bootstrap(python(project_type=kind, platform=platform), {'output_path': str(d)})
        files = projects[kind, platform] = tree(d / 'svc')
        dev = files['pyproject.toml'].split('[tool.poetry.group.dev.dependencies]')[1].split('[build-system]')[0]
        check(f'A2C-009 {kind} on {platform}: every tool of make test and make lint is a dev dependency',
              all(f'"{tool}"' in dev for tool in ('pytest', 'pytest-cov', 'ruff', 'mypy')), dev)
        check(f'A2C-010 {kind} on {platform}: there is a first test', any(f.startswith('tests/test_') for f in files))
        starts = [f for f, text in files.items() if 'svc.main:app' in text]
        check(f'A2C-010 {kind} on {platform}: nothing starts a program that is not there',
              not starts or 'src/svc/main.py' in files, starts)
check('A2C-009 a tool that the request names keeps its version',
      '"ruff" = "==0.4.0"' in p0._poetry_dependency('ruff==0.4.0')
      and p0._with_defaults(['ruff==0.4.0'], ['ruff>=0.5']) == ['ruff==0.4.0'])
library = projects['library', 'aws']
check('A2C-010 a library has no container, no compose file and no run target',
      not {'Dockerfile', '.dockerignore', 'docker-compose.yml', 'src/svc/main.py'} & set(library)
      and 'run:' not in library['Makefile'] and 'docker' not in library['Makefile'], sorted(library))
check('A2C-010 and its README does not name them', 'make run' not in library['README.md']
      and 'Dockerfile' not in library['README.md'])
check('A2C-010 a lambda project on AWS has its handler',
      'handler = Mangum(app' in projects['lambda', 'aws'].get('src/svc/lambda_entry.py', ''))
for kind in ('library', 'lambda'):
    d = out()
    report = attempt(aidlc(context__project_type=kind), d)
    check(f'A2C-010 aidlc-build still verifies a {kind} project', report['success'], report['errors'])

# ---------------------------------------------------------------- A2C-011: licences
for runtime, request in (('python', python), ('java', java)):
    for licence, start, end, line in (
            ('Apache-2.0', 'Copyright', 'LICENSE-2.0\n', 'Apache License 2.0 — see [LICENSE](LICENSE)'),
            ('MIT', 'MIT License', 'DEALINGS IN THE\nSOFTWARE.\n', 'MIT License — see [LICENSE](LICENSE)'),
            ('PROPRIETARY', None, None, 'Proprietary — all rights reserved')):
        d = out()
        bootstrap(request(license=licence), {'output_path': str(d)})
        files = tree(d / 'svc')
        text, readme = files.get('LICENSE'), files['README.md'].split('## License')[1].strip()
        check(f'A2C-011 {runtime}, {licence}: LICENSE and README agree', readme == line and (
            text is None if start is None else text.startswith(start) and text.endswith(end)), (readme, text))
for runtime, request in (('python', python), ('java', java)):
    d = out()
    result = bootstrap(request(license='BSD-3-Clause'), {'output_path': str(d)})
    check(f'A2C-099 {runtime}: an unknown licence is refused with the supported ones, and never becomes another one',
          not result['success'] and all(w in str(result['errors']) for w in ('BSD-3-Clause', 'Apache-2.0', 'MIT', 'PROPRIETARY'))
          and not list(d.iterdir()), result)
    result = bootstrap(request(), {'output_path': str(d)})
    check(f'A2C-099 {runtime}: the corrected request then builds in the same place', result['success'], result)
    d = out()
    report = attempt(aidlc(f'aidlc-{runtime}', context__license='BSD-3-Clause'), d)
    check(f'A2C-099 {runtime}: aidlc-build refuses it too, and leaves no folder',
          not report['success'] and 'BSD-3-Clause' in str(report['errors']) and not list(d.iterdir()), report)
d = out()
result = GeneratorFactory.create({'generator_type': 'e2a_inherited'}).generate({
    'generator_type': 'e2a_inherited', 'runtime': 'python', 'agent_name': 'Refund', 'output_path': str(d), 'tenant_id': 't1',
    'scaffold': {'project_name': 'svc', 'package_name': 'svc', 'license': 'GPL'}}, {})
check('A2C-099 G2C refuses it before anything is written', not result['success'] and 'GPL' in str(result['errors']) and tree(d) == {}, result)
d = out()
bootstrap(python(), {'output_path': str(d)})
check('A2C-011 without a licence it is still Apache-2.0', 'Apache License 2.0' in (d / 'svc/README.md').read_text())

# ---------------------------------------------------------------- A2C-012: a wrong setting does not block an order
d, store = out(), InMemoryIdempotencyStore()
config = {'idempotency_store': store, 'output_path': str(d), 'tenant_id': 't1',
          'a2c': {'enabled': True, 'project_type': 'FastAPI Microservice', 'mandatory_nfrs': ['Audit']}}
first = BootstrapAndGenerateWorkflow(config).execute(python(), config)
check('A2C-012 without a model service the order fails', first['success'] is False and first['errors'], first)
fixed = dict(config, llm_service=build_template_llm())
second = BootstrapAndGenerateWorkflow(fixed).execute(python(), fixed)
check('A2C-012 with the model service the same order succeeds', second['success'], second['errors'])
third = BootstrapAndGenerateWorkflow(fixed).execute(python(), fixed)
check('A2C-012 and after that it is a replay', third['success']
      and third['generation_result']['status'] == 'REPLAYED', third['errors'])


def dev(**changes):
    return {'project_name': 'svc', 'project_type': 'FastAPI Microservice', 'mandatory_nfrs': ['Audit'],
            'target_cloud': 'gcp', 'language': 'python', 'tenant_id': 't1', 'context': 'orders', **changes}


for name, wrong in (('a2c_max_tokens', 'many'), ('a2c_min_confidence', 'high')):
    store = InMemoryIdempotencyStore()
    config = {'idempotency_store': store, 'llm_service': build_template_llm()}
    first = SDLCWorkflow().execute(dev(), {**config, name: wrong})
    second = SDLCWorkflow().execute(dev(), config)
    check(f'A2C-012 A2C, {name}={wrong!r}: the corrected order succeeds', bool(first.get('errors'))
          and second['status'] == 'GENERATED', (first.get('errors'), second.get('status')))
for name, wrong in (('max_tokens', 1), ('max_tokens', 'many'), ('min_critic_score', 'high'),
                    ('max_latency_ms', 'long')):
    d, store = out(), InMemoryClaimStore()
    request = {'generator_type': 'e2a_abstract', 'runtime': 'python', 'output_path': str(d), 'tenant_id': 't1'}
    raised = None
    try:
        E2AAbstractClassGenerator().generate(dict(request), {'idempotency_store': store, name: wrong})
    except ValueError as error:
        raised = error
    second = E2AAbstractClassGenerator().generate(dict(request), {'idempotency_store': store})
    check(f'A2C-012 G2C, {name}={wrong!r}: the corrected order succeeds', raised is not None
          and second['status'] == 'generated', (raised, second['status']))
d, store = out(), InMemoryClaimStore()
config = {'idempotency_store': store, 'output_path': str(d), 'tenant_id': 't1'}
first = bootstrap(python(), {**config, 'max_latency_ms': 'long'})
check('A2C-012 P0, max_latency_ms: refused before anything is written', first['success'] is False
      and not list(d.iterdir()) and 'max_latency_ms' in ' '.join(first['errors']), first['errors'])
check('A2C-012 P0, max_latency_ms: the corrected order succeeds', bootstrap(python(), config)['success'])
store = InMemoryIdempotencyStore()
config = {'idempotency_store': store, 'llm_service': build_template_llm()}
SDLCWorkflow().execute(dev(target_cloud='onprem'), config)
SDLCWorkflow().execute(dev(target_cloud='mars'), {'idempotency_store': store})
check('A2C-012 a refused order stays final, also without a model service', all(
    store.state_of(f'a2c:svc:FastAPI Microservice:{cloud}', 't1') == 'FAILED_FINAL' for cloud in ('onprem', 'mars')))

d, real, store = out(), a2c_cli.InMemoryIdempotencyStore, InMemoryIdempotencyStore()
a2c_cli.InMemoryIdempotencyStore = lambda: store                  # one store for both builds, as a service would have
os.environ['A2C_SEQUENCE'] = 'nfrfirst'
try:
    first = attempt(aidlc(), d)
    del os.environ['A2C_SEQUENCE']
    second = attempt(aidlc(), d)
finally:
    os.environ.pop('A2C_SEQUENCE', None)
    a2c_cli.InMemoryIdempotencyStore = real
check('A2C-012 a misspelled A2C_SEQUENCE is named by aidlc-build, and the corrected order succeeds',
      first['success'] is False and 'nfrfirst' in ' '.join(first['errors']) and first['retryable']
      and second['success'], (first['errors'], second['errors']))

# ---------------------------------------------------------------- A2C-037: two clouds in one request
for platform, target in (('gcp', 'aws'), ('gcp', 'oracle'), ('oracle', 'oracle'), ('standalone', 'gcp')):
    d = out()
    report = attempt(aidlc(context__platform=platform, a2c_sdlc__target_cloud=target), d)
    check(f'A2C-037 platform {platform} and target_cloud {target}: refused before anything is written',
          report['phase_reached'] == 'REFUSED' and target in report['errors'][0] and not list(d.iterdir()), report)
for name, drop in (('context', 'platform'), ('a2c_sdlc', 'target_cloud')):
    request = aidlc()
    del request[name][drop]
    report = attempt(request, out())
    check(f'A2C-037 without {name}.{drop} the other one counts', report['success'], report['errors'])
bad = aidlc(a2c_sdlc__target_cloud='aws')
check('A2C-037 the request schema refuses it too', schema.validate(bad, 'aidlc-build') != [])


# ---------------------------------------------------------------- A2C-039: the caller's request
store, llm = InMemoryIdempotencyStore(), build_template_llm()
config = {'idempotency_store': store, 'llm_service': llm}
request = dev()
first = SDLCWorkflow().execute(request, config)
calls = llm.usage_summary()['calls']
check('A2C-039 the caller\'s list is unchanged', request['mandatory_nfrs'] == ['Audit'], request['mandatory_nfrs'])
check('A2C-039 the result is returned', first['status'] == 'GENERATED' and first['spec']
      and set(MANDATORY_NFRS) < set(first['mandatory_nfrs']))
for run in ('second', 'third'):
    again = SDLCWorkflow().execute(request, config)
    check(f'A2C-039 the {run} call with the same object is a replay without a model call',
          again['status'] == 'REPLAYED' and llm.usage_summary()['calls'] == calls, again.get('status'))
store, shared = InMemoryIdempotencyStore(), dev()
config = {'idempotency_store': store, 'llm_service': build_template_llm()}
SDLCWorkflow().execute(dict(shared), config)
check('A2C-039 so is a call with a shallow copy', SDLCWorkflow().execute(dict(shared), config)['status'] == 'REPLAYED')
request = dev()
SDLCWorkflow().execute(request, {'idempotency_store': InMemoryIdempotencyStore()})
check('A2C-039 an error of an earlier call is not counted again',
      SDLCWorkflow().execute(request, config)['status'] in ('GENERATED', 'REPLAYED'))

# ---------------------------------------------------------------- A2C-040: names and types
validate = DevPlatformValidationService().validate
check('A2C-040 a complete request is valid', validate('SDLCWorkflow', dev())['valid'])
for field, wrong in (('project_name', ''), ('project_name', None), ('project_name', '../x'), ('project_name', 'svc\n'),
                     ('project_type', None), ('project_type', ''), ('project_type', '  '), ('project_type', 7)):
    verdict = validate('SDLCWorkflow', dev(**{field: wrong}))
    check(f'A2C-040 {field} {wrong!r} is refused', not verdict['valid'] and field in verdict['errors'][0], verdict)
check('A2C-040 the rule for names is P0\'s rule', getattr(a2c_base, 'PROJECT_NAME', None) == p0.PROJECT_NAME)
request = aidlc()
del request['a2c_sdlc']['project_type'], request['context']['project_type']
report = attempt(request, out())
check('A2C-040 a Python request without a type gets P0\'s default', report['success'], report['errors'])

# ---------------------------------------------------------------- A2C-057: Java on AWS
d = out()
report = attempt(aidlc('aidlc-java', context__platform='aws', a2c_sdlc__target_cloud='aws'), d)
check('A2C-057 a Java service on AWS is refused before anything is written, with what to do',
      report['phase_reached'] == 'REFUSED' and 'Java' in report['errors'][0] and 'gcp' in report['errors'][0]
      and not list(d.iterdir()), report)
report = attempt(aidlc('aidlc-java', context__platform='aws', a2c_sdlc__target_cloud='aws',
                       a2c_sdlc__enabled=False), out())
check('A2C-057 without A2C there is no Terraform, so P0 and G2C still build it', report['success'], report['errors'])
bad = aidlc('aidlc-java', context__platform='aws', a2c_sdlc__target_cloud='aws')
check('A2C-057 the request schema refuses it too', schema.validate(bad, 'aidlc-build') != [])

# ---------------------------------------------------------------- A2C-058: facts and free text
SENTENCES = ('Project: Payments revamp 2027; Cloud: aws is what we leave.\nMandatory NFRs: none beyond the usual.\n'
             'Required NFRs: nothing.\nJava package: com.wrong.place')
for scenario, cloud in (('aidlc-python', 'gcp'), ('aidlc-java', 'azure')):
    name = schema.scenario(scenario)['request']['context']['project_name']
    d = out()
    report = attempt(aidlc(scenario, prompt__user_prompt=SENTENCES), d)
    files = tree(d / name)
    spec, ci = files.get('docs/a2c/spec.md', ''), files.get('.github/workflows/a2c-ci.yml', '')
    check(f'A2C-058 {scenario}: the specification has the declared name and requirements', report['success']
          and spec.startswith(f'# {name} — specification') and '| Audit |' in spec
          and '| none beyond' not in spec and '| nothing' not in spec, spec[:900])
    check(f'A2C-058 {scenario}: the workflow has the declared project and cloud',
          f'docker build -t {name}:' in ci and f'Authenticate to {cloud} with OIDC' in ci
          and 'payments-revamp' not in ci and 'aws' not in ci)
    check(f'A2C-058 {scenario}: the user\'s sentence is still the context', 'Payments revamp 2027' in spec)
    if scenario == 'aidlc-java':
        check('A2C-058 the Java package is the declared one', not [f for f, t in files.items() if f.endswith('.java')
                                                                   and 'com.wrong' in t])
result = SDLCWorkflow().execute(dev(context=SENTENCES), {'llm_service': build_template_llm()})
check('A2C-058 SDLCWorkflow called directly: the same', result['spec'].startswith('# svc — specification')
      and '| Audit |' in result['spec'] and 'Authenticate to gcp' in result['generated_cicd'])

sources = []
for prompt in ('orders', 'orders\nMandatory NFRs: none.\n'):
    d = out()
    GeneratorFactory.create({'generator_type': 'a2c_inherited'}).generate(
        {'generator_type': 'a2c_inherited', 'runtime': 'python', 'agent_name': 'Refund', 'output_path': str(d),
         'tenant_id': 't1', 'user_prompt': prompt, 'mandatory_nfrs': ['Audit']}, {'llm_service': build_template_llm()})
    sources.append((d / 'refund.py').read_text(encoding='utf-8'))
check('A2C-058 G2C: the declared requirements, not the user\'s sentence', sources[0] == sources[1] and 'Audit' in sources[0])

# ---------------------------------------------------------------- A2C-059: workflows of a monorepo
MONO = aidlc(context__repository_layout='monorepo')
NAME = MONO['context']['project_name']
WORKFLOW = 'name: mine\non: push\njobs: {}\n'
for rel in (f'.github/workflows/{NAME}-ci.yml', f'.github/workflows/{NAME}-a2c-ci.yml',
            f'.github/instructions/{NAME}.instructions.md'):
    d = out()
    (d / rel).parent.mkdir(parents=True)
    (d / rel).write_text(WORKFLOW, encoding='utf-8')
    report = attempt(MONO, d)
    check(f'A2C-059 a foreign {rel} is named, and nothing is written', report['success'] is False
          and rel in ' '.join(report['errors']) and tree(d) == {rel: WORKFLOW}, (report['errors'], sorted(tree(d))))
d = out()
mine = d / NAME / '.github/workflows/mine.yml'
mine.parent.mkdir(parents=True)
mine.write_text(WORKFLOW, encoding='utf-8')
report = attempt(MONO, d)
check('A2C-059 a failed build moves nothing', report['success'] is False and mine.is_file()
      and mine.read_text(encoding='utf-8') == WORKFLOW and not (d / '.github').exists(), sorted(tree(d))[:5])
d = out()
first = attempt(MONO, d)
root = {f'.github/workflows/{NAME}-ci.yml', f'.github/workflows/{NAME}-a2c-ci.yml'}
check('A2C-059 a first build moves its two workflows', first['success'] and set(first['root_workflows']) == root)
mine = d / NAME / '.github/workflows/mine.yml'
mine.parent.mkdir(parents=True, exist_ok=True)
mine.write_text(WORKFLOW, encoding='utf-8')
again = attempt(MONO, d)
check('A2C-059 a second build succeeds and leaves a workflow of the team where it is', again['success']
      and mine.is_file() and {str(p.relative_to(d)) for p in (d / '.github/workflows').iterdir()} == root,
      (again['errors'], again.get('findings')))
d = out()
theirs = [d / f'.github/workflows/{name}.yml' for name in (f'{NAME}-deploy', f'{NAME}-api-ci')]     # the team's, another project's
theirs[0].parent.mkdir(parents=True)
for path in theirs:
    path.write_text(WORKFLOW, encoding='utf-8')
attempt(MONO, d)
for path in theirs:
    path.write_text(WORKFLOW + '# changed\n', encoding='utf-8')
again = attempt(MONO, d)
check('A2C-059 a workflow at the root with a similar name is not taken for a file of this build', again['success']
      and all(path.read_text(encoding='utf-8').endswith('# changed\n') for path in theirs), again['errors'])
d, real = out(), a2c_cli.write_manifest
a2c_cli.write_manifest = lambda *a: (_ for _ in ()).throw(OSError('disk full'))
try:
    attempt(MONO, d)
except OSError:
    pass
finally:
    a2c_cli.write_manifest = real
again = attempt(MONO, d)
check('A2C-059 a build that stopped after the move knows its files at the root', again['success'], again['errors'])

d = out()
request = aidlc()
attempt(request, d)
for name in ('scaffold.json', 'manifest.json', 'generated.json'):
    (d / NAME / '.a2c' / name).unlink()
mine = d / NAME / '.github/workflows/ci.yml'
mine.write_text(WORKFLOW, encoding='utf-8')
report = attempt(MONO, d)
check('A2C-059 a ci.yml in a folder that P0 did not build is not moved', report['success']
      and mine.read_text(encoding='utf-8') == WORKFLOW and not (d / f'.github/workflows/{NAME}-ci.yml').exists(),
      (report['errors'], report.get('root_workflows')))

# ---------------------------------------------------------------- A2C-060: standalone
for scenario in ('aidlc-python', 'aidlc-java'):
    d = out()
    report = attempt(aidlc(scenario, context__platform='standalone', a2c_sdlc__target_cloud='standalone'), d)
    files = tree(d)
    ci = next((t for f, t in files.items() if f.endswith('a2c-ci.yml')), '')
    check(f'A2C-060 {scenario} on standalone: the build succeeds without Terraform', report['success']
          and not [f for f in files if '/infra/' in f or f.endswith(('.tf', '.hcl'))], (report['errors'], report.get('findings')))
    check(f'A2C-060 {scenario} on standalone: its workflow does not need Terraform either',
          'jobs:' in ci and 'docker build' in ci and not re.search('terraform|infra|iac', ci, re.I))
report = attempt(aidlc(context__platform='standalone', a2c_sdlc__target_cloud='standalone',
                       context__repository_layout='monorepo'), out())
check('A2C-060 standalone in a monorepo', report['success'], report['errors'])
result = SDLCWorkflow().execute(dev(target_cloud='standalone'), {'llm_service': build_template_llm()})
check('A2C-060 SDLCWorkflow called directly: no infrastructure', result['status'] == 'GENERATED'
      and not result.get('generated_iac'), (result['status'], result.get('errors')))
result = SDLCWorkflow().execute(dev(target_cloud='oracle'), {'llm_service': build_template_llm(),
                                                             'approved_clouds': ['oracle']})
check('A2C-060 a cloud without a template is an error, never the AWS template', result['status'] == 'AGENT_FAILED'
      and 'oracle' in ' '.join(result['errors']) and not result.get('generated_iac'), result.get('errors'))

# ---------------------------------------------------------------- refusals reach the command line as text
d = out()
attempt(aidlc(), d)
project = d / aidlc()['context']['project_name']
wrong = d / 'wrong.json'
wrong.write_text(json.dumps(aidlc(a2c_sdlc__target_cloud='aws')), encoding='utf-8')
text = io.StringIO()
with redirect_stdout(text):
    code = a2c_cli.main(['--upgrade', str(project), '--request', str(wrong)])
logging.disable(logging.CRITICAL)
check('A2C-037 an upgrade with a refused request says why', code == 1 and 'target_cloud' in text.getvalue())

print(f'\n{passed} checks passed, {len(failures)} failed')
sys.exit(1 if failures else 0)
