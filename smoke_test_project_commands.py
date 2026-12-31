"""A2C-009, A2C-010, A2C-097: a new Python project of every type installs, and its own commands pass.

For each documented project_type, P0 writes the project; then `poetry install`, the commands of its CI workflow,
`make test` and `make lint` run in it. Needs Poetry, make and the package index, so it has its own CI step
(after `pipx install "poetry>=2.0,<3"`). Then the commands of
`make lint` (ruff, and mypy --strict) check everything that aidlc-build and G2C can generate. Run: python smoke_test_project_commands.py"""
import copy
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from a2c_cli import build                                          # noqa: E402
from a2c_request_schema import PYTHON_PROJECT_TYPES                # noqa: E402
from base_project_bootstrapper import ADAPTIVE_CORE, ProjectBootstrapperFactory   # noqa: E402
from developer_platform_workflow import DeveloperPlatformWorkflow  # noqa: E402

logging.disable(logging.CRITICAL)
passed, failures = 0, []


def check(name, ok, detail=''):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name + (f'\n{detail}' if detail and not ok else ''), flush=True)
    if ok:
        passed += 1
    else:
        failures.append(name)


def run(command, folder):
    env = {k: v for k, v in os.environ.items() if k not in ('VIRTUAL_ENV', 'PYTHONPATH', 'PYTHONHOME')}
    env['POETRY_VIRTUALENVS_IN_PROJECT'] = 'true'
    done = subprocess.run(command, shell=True, cwd=folder, env=env, capture_output=True, text=True, timeout=900)
    return done.returncode == 0, (done.stdout + done.stderr)[-1500:]


for kind in [*PYTHON_PROJECT_TYPES, 'langgraph_agent']:
    out = Path(tempfile.mkdtemp())
    request = {'project_name': f'{kind}-demo', 'package_name': f'{kind}_demo', 'runtime': 'python',
               'build_tool': 'poetry', 'platform': 'aws', 'project_type': kind, 'output_path': str(out)}
    result = ProjectBootstrapperFactory.create(request).bootstrap(request)
    root = Path(result['project_root'])
    workflow = (root / '.github/workflows/ci.yml').read_text(encoding='utf-8')
    commands = [c for c in re.findall(r'(?m)^      - run: (.+)$', workflow) if not c.startswith('pipx')]
    check(f'{kind}: the CI workflow installs, tests and checks the specs', len(commands) == 3, commands)
    for command in [*commands, 'make test', 'make lint']:
        check(f'{kind}: {command}', *run(command, root))
    if (root / 'Dockerfile').is_file():
        check(f'{kind}: the program that the container starts can be imported', *run(
            f'PYTHONPATH=src poetry run python -c "from {kind}_demo.main import app"', root))
        check(f'{kind}: so can the Lambda handler', *run(
            f'PYTHONPATH=src poetry run python -c "from {kind}_demo.lambda_entry import handler"', root))

# ---- A2C-097: the code of A2C and G2C, not only of P0
REQUESTS = HERE / 'examples' / 'requests'
FULL = json.loads((REQUESTS / 'agents-python.json').read_text(encoding='utf-8'))
FULL['_request_dir'] = str(REQUESTS)
FULL['a2c_sdlc'].update(settings=[{'name': 'TABLE_NAME', 'default': 'payments'}, {'name': 'LEDGER_URL'}, {'name': 'TOKEN', 'secret': True}],
                        contracts=['../contracts/payment-event.v1.schema.json'], evaluation={'set': 'evals/a.json', 'redteam': 'evals/r.json'})


def variant(name, version='3.12', contract=None, settings=None, adaptive=False, **harness):
    request = copy.deepcopy(FULL)
    request['context'].update(project_name=name, package_name=name.replace('-', '_'), runtime_version=version, adaptive=adaptive)
    request['harness'].update(harness)
    if contract:
        folder = Path(tempfile.mkdtemp())
        (folder / 'odd-names.v1.json').write_text(json.dumps(contract), encoding='utf-8')
        request['a2c_sdlc']['contracts'].append(str(folder / 'odd-names.v1.json'))
    if not request['harness'].get('workflow'):
        del request['a2c_sdlc']['evaluation']           # the example cases need a workflow
    if settings is not None:
        request['a2c_sdlc']['settings'] = settings
    return request


TEXT, NODE = {'type': 'string'}, {'$ref': '#/$defs/node'}
ODD = {'type': 'object', 'properties': {
    'list': {'type': 'array', 'items': {'type': 'string', 'minLength': 1}}, 'date': {'type': 'string', 'format': 'date'}, 'Literal': {'enum': ['a']},
    'Field': TEXT, 'BaseModel': TEXT, 'ConfigDict': TEXT, 'Any': TEXT, 'Annotated': TEXT, 'TypeAdapter': TEXT, 'from': TEXT, 'tree': NODE,
    'price': {'type': 'string', 'format': 'decimal', 'pattern': '^1'}, 'nodes': {'type': 'array', 'items': NODE}},
    '$defs': {'node': {'type': 'object', 'properties': {'up': NODE, 'children': {'type': 'array', 'items': NODE}}}}}
one = {'agents': [{'name': 'ZuluAgent', 'reads': ['get_order'], 'writes': ['post']}], 'workflow': None, 'governance': None}
lots = {'agents': [{'name': f'Step{n}Agent', 'kind': 'deterministic'} for n in (10, 9, 2, 1)] + ['AlphaAgent'], 'workflow': {
    'name': 'LongWorkflow', 'steps': [{'step': 'a', 'agent': 'Step10Agent'}]}}


def lint(name, root):
    """The commands of `make lint`, with the tools that the first project installed."""
    makefile = (root / 'Makefile').read_text(encoding='utf-8')
    commands = re.findall(r'(?m)^\tpoetry run ((?:ruff|mypy) .+)$', makefile)
    check(f'{name}: make lint calls ruff and mypy', [c.split()[0] for c in commands] == ['ruff', 'mypy'], commands)
    for command in commands:
        check(f'{name}: {command}', *run(f'PATH="{tools}:$PATH" {command}', root))


tools = None
for request in (variant('full-demo'), variant('eleven-demo', '3.11', ODD, [], **one), variant('many-demo', **lots),
                variant('adaptive-demo', adaptive=True)):
    out = Path(tempfile.mkdtemp())
    report = build(request, out)
    root, name = Path(report['project_root']), request['context']['project_name']
    check(f'{name}: aidlc-build succeeds', report['success'], report['errors'])
    if tools is None:                           # one installation serves the others
        check(f'{name}: poetry install', *run('poetry install --no-interaction', root))
        check(f'{name}: pytest', *run('poetry run pytest -q', root))
        check(f'{name}: make lint', *run('make lint', root))
        tools = root / '.venv' / 'bin'
        toml = (root / 'pyproject.toml').read_text(encoding='utf-8')
        check('mypy stays strict for the own code, and only libraries without types are excepted', 'strict = true' in toml
              and 'ignore_errors' not in toml and re.findall(r'(?m)^module = (.+)$', toml) == [
                  '["e2a", "e2a.*", "e2a_base", "e2a_simulated_llm", "boto3"]'], toml)
        # an error in the project's own code is still found
        own = root / 'src/full_demo/agents/order_agent.py'
        text = own.read_text(encoding='utf-8')
        own.write_text(text + '\n\ndef wrong(n: int) -> str:\n    return n\n', encoding='utf-8')
        check('... so an error in an agent fails', not run('make lint', root)[0])
        own.write_text(text, encoding='utf-8')
    lint(name, root)

# ordered from G2C and from P0, without aidlc-build
for name, order in (('one-agent', {'generator_type': 'e2a_inherited'}),
                    ('assistant', {'generator_type': 'a2c_inherited', 'mandatory_nfrs': ['Audit']}),
                    ('assistant-plain', {'generator_type': 'a2c_inherited'})):
    result = DeveloperPlatformWorkflow().generate({
        'runtime': 'python', 'agent_name': 'RefundAgent', 'output_path': tempfile.mkdtemp(), **order,
        'scaffold': {'project_name': name, 'platform': 'gcp', 'project_type': 'fastapi_microservice'}})
    lint(f'G2C {name}', Path(result['project_root']))
request = {'project_name': 'own-gate', 'package_name': 'own_gate', 'runtime': 'python', 'build_tool': 'poetry', 'platform': 'gcp',
           'project_type': 'fastapi_microservice', 'output_path': tempfile.mkdtemp(), 'dependencies': [ADAPTIVE_CORE],
           'evaluation': {'set': 'evals/a.json', 'redteam': 'evals/r.json'}}
lint('P0 with a release gate to fill', Path(ProjectBootstrapperFactory.create(request).bootstrap(request)['project_root']))

print(f'\n{passed} checks passed, {len(failures)} failed')
sys.exit(1 if failures else 0)
