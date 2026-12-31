"""Generating in a coding convention (A8, A9; ADR 0012): which convention applies, what records it, and what
stays as it was. `python smoke_test_generated_convention.py`; needs e2a-framework installed."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

import yaml

import a2c_request_schema as S
import g2c_v12
from a2c_change import _TEST_CODE
from a2c_cli import build
from a2c_convention import ConventionError, convention_in_use, load_convention, request_section
from a2c_convention_check import TEST_FILE, check_sources
from a2c_upgrade import upgrade

# The fingerprint of examples/requests/agents-python.json without a section (AC-G5). It moves when the E2A pin or
# the P0 request of that example changes: take the new value from the release before the change with only that
# change made. This one is v1.23.0 with the E2A pin moved to v1.29.0 (v1.22.1 gave 109ac6ef... with v1.28.0)
RELEASED_FINGERPRINT = '09f085008e80a1d8d6272a05fba71a16bd7fb8341fb3db96edd37ff1f559e478'
FAILED = []


def check(name, ok):
    print(('PASS ' if ok else 'FAIL ') + name)
    if not ok:
        FAILED.append(name)


ROOT = Path(__file__).resolve().parent
REQUEST = json.loads((ROOT / 'examples/requests/agents-python.json').read_text(encoding='utf-8'))


def requested(section=None):
    request = copy.deepcopy(REQUEST)
    if section is not None:
        request['context']['coding_convention'] = section
    return request


def built(section=None):
    """The project folder of a build into a new folder."""
    report = build(requested(section), Path(tempfile.mkdtemp()))
    assert report['success'], report['errors']
    return Path(report['project_root'])


def record(project, name='manifest.json'):
    return json.loads((project / '.a2c' / name).read_text(encoding='utf-8'))


def toml(project):
    return tomllib.loads((project / 'coding_convention.toml').read_text(encoding='utf-8'))


def check_sources_of(project):
    """The convention check over every Python file of a generated project."""
    convention = load_convention(project)
    sources = {p.relative_to(project).as_posix(): p.read_text(encoding='utf-8') for p in project.rglob('*.py')}
    return [f for path, source in sources.items() if not TEST_FILE.search(path)
            for f in check_sources(path, source, None, convention)[0]]


def rules_stated(project):
    return 'How code is written here' in (project / 'AGENTS.md').read_text(encoding='utf-8')


# AC-G1, AC-G4: a new project without the section
new = built()
check('a new project gets e2a-default, warn', toml(new) == {'profile': 'e2a-default', 'max_parameters': 5,
                                                           'enforcement': 'warn'})
check('the manifest and the marker record it', record(new)['coding_convention'] == {'profile': 'e2a-default'}
      and record(new, 'scaffold.json')['coding_convention'] == {'profile': 'e2a-default'})
check('the request in the manifest is as written', 'coding_convention' not in record(new)['request']['context'])
check('AGENTS.md states the rules', rules_stated(new))

# AC-G7: empty specs that pass their own validator, and the CI runs it
checked = subprocess.run([sys.executable, str(new / 'tools' / 'validate_specs.py')], capture_output=True, text=True)
check('the generated specs pass their validator', checked.returncode == 0 and 'specs OK' in checked.stdout)
steps = yaml.safe_load((new / '.github/workflows/ci.yml').read_text(encoding='utf-8'))['jobs']['test']['steps']
check('the CI runs the validator', steps[-1] == {'run': 'python3 tools/validate_specs.py'})
found = check_sources_of(new)
# AC-G9: no finding, the NFR helper included
check(f'the generated project has no finding: {found}', found == [])

# AC-G7, AC-G8: a typed state, used by the hooks under the parameter names E2A knows
package = new / 'src' / 'agents_service'
state = (package / 'workflow' / 'state.py').read_text(encoding='utf-8')
check('the state module declares the output fields and the tool reads',
      "'intent': " in state and "'get_price': " in state and 'total=False' in state)
hooks = [(package / part).read_text(encoding='utf-8') for part in
         ('agents/order_agent.py', 'agents/router_agent.py', 'workflow/order_workflow.py', 'services/validation.py')]
check('the hooks take the typed state', all('state: OrderWorkflowState' in text and 'state: dict[str, Any]' not in text
                                            for text in hooks))
tested = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests'], cwd=new,
                        capture_output=True, text=True, env={**os.environ, 'PYTHONPATH': str(new / 'src')})
check('the generated tests pass', tested.returncode == 0)
check('the retry settings travel as one frozen dataclass',
      'retry_policy: RetryPolicy | None = None' in (package / 'generated' / 'nfr.py').read_text(encoding='utf-8'))

# AC-G9: each profile's project passes its own check, names in its own pattern
for label, section in (('tables', {'profile': 'custom', 'names': {'table': 'tab_{name}'}}),
                       ('own', {'profile': 'custom', 'names': {'structure': '{name}_record'}})):
    other = built(section)
    found = check_sources_of(other)
    check(f'{label}: no finding: {found}', found == [])
    checked = subprocess.run([sys.executable, str(other / 'tools' / 'validate_specs.py')], capture_output=True)
    check(f'{label}: the renamed validator still runs', checked.returncode == 0)

# AC-G11: a step over several items reports each failed key and finishes the others
several = copy.deepcopy(REQUEST)
several['harness']['workflow']['steps'][1] = {'step': 'pay', 'agent': 'OrderAgent', 'per_item': 'order_ids',
                                              'material': True}
several['harness']['agents'] = [a for a in several['harness']['agents'] if a['name'] != 'StatusAgent']
report = build(several, Path(tempfile.mkdtemp()))
assert report['success'], report['errors']
project = Path(report['project_root'])
run = '''
from agents_service.agents.order_agent import OrderAgent

class Io:
    keys = []
    def call(self, name, payload, idempotency_key=None):
        self.keys.append(idempotency_key)
        kind = 'NOT_COMMITTED' if payload['item'] == 'B' else 'COMMITTED'
        return {'outcome': type('O', (), {'value': kind})(), 'error': 'refused' if kind != 'COMMITTED' else None}

class Ctx:
    idempotency_key = 'r1'

state = {'order_ids': ['A', 'B', 'C']}
io = Io()
OrderAgent._act(OrderAgent.__new__(OrderAgent), state, Ctx(), io)
result = state['order_agent_result']
assert io.keys == ['r1:A', 'r1:B', 'r1:C'], io.keys
assert result['failed_keys'] == ['B'] and result['messages'] == ['B: refused'], result
assert list(result['data']) == ['A', 'B', 'C']

class NoKey:
    idempotency_key = None

for ctx, value in ((NoKey(), ['A']), (Ctx(), 'ABC')):
    try:
        OrderAgent._act(OrderAgent.__new__(OrderAgent), {'order_ids': value}, ctx, Io())
    except ValueError:
        continue
    raise AssertionError(f'called without a key or a list: {value!r}')
assert len(Io.keys) == 3, Io.keys
'''
ran = subprocess.run([sys.executable, '-c', run], capture_output=True, text=True,
                     env={**os.environ, 'PYTHONPATH': str(project / 'src')})
check(f'per_item: each item has its own key, a failure does not stop the others {ran.stderr[-300:]}', ran.returncode == 0)
tested = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests'], cwd=project,
                        capture_output=True, text=True, env={**os.environ, 'PYTHONPATH': str(project / 'src')})
check(f'the per_item project passes its tests {tested.stdout[-400:]}', tested.returncode == 0)
found = check_sources_of(project)
check(f'and the convention check: {found}', found == [])
try:
    g2c_v12.normalize({'agents': [{'name': 'Reader'}],
                       'workflow': {'steps': [{'step': 'pay', 'agent': 'Reader', 'per_item': 'order_ids'}]}})
    refusal = ''
except g2c_v12.HarnessError as error:
    refusal = str(error)
check(f'per_item needs an agent that writes: {refusal}', 'per_item needs' in refusal)

# AC-G10: model mode is told the rules; without a convention the prompt is as before
from a2c_inherited_class_generator import A2CInheritedClassGenerator
from e2a_inherited_class_generator import E2AInheritedClassGenerator

generator = E2AInheritedClassGenerator({})
base_order = {**copy.deepcopy(REQUEST['harness']), 'agent_name': 'OrderAgent', 'runtime': 'python'}
told = generator._build_user_prompt({**base_order, 'coding_convention': {'profile': 'custom', 'names': {'table': 'tab_{name}'}}})
plain_prompt = generator._build_user_prompt({**base_order, 'coding_convention': {'profile': 'none'}})
check('the model prompt states the rules with the project names', 'How code is written here' in told and '`tab_order`' in told)
check('and none adds nothing', 'How code is written here' not in plain_prompt
      and plain_prompt == generator._build_user_prompt(dict(base_order)))

# AC-G12: Node output does not change; a set section gives a warning
with tempfile.TemporaryDirectory() as folder:
    results = []
    for section in (None, {'profile': 'e2a-default'}):
        order = {'agent_name': 'PlainAgent', 'runtime': 'node', 'output_path': str(Path(folder) / str(len(results)))}
        if section:
            order['coding_convention'] = section
        results.append(A2CInheritedClassGenerator({}).generate(order, {}))
    written = [{Path(f).name: Path(f).read_text(encoding='utf-8') for f in r['generated_files']} for r in results]
    check(f"node output is the same {[r.get('errors') for r in results]}", written[0] == written[1] and written[0] != {})
    check('a set section warns for node', any('not followed' in w for w in results[1].get('warnings') or [])
          and not any('not followed' in w for w in results[0].get('warnings') or []))

# a project whose records are gone is still known by its own convention file
for name in ('manifest.json', 'scaffold.json'):
    (new / '.a2c' / name).rename(new / '.a2c' / f'{name}.aside')
check('without records the convention file is followed',
      convention_in_use(None, new).get('profile') == 'e2a-default')
for name in ('manifest.json', 'scaffold.json'):
    (new / '.a2c' / f'{name}.aside').rename(new / '.a2c' / name)

# AC-G2: with none there is no file, rule or record
plain = built({'profile': 'none'})
check('profile none writes no convention file, rules or record',
      not (plain / 'coding_convention.toml').exists() and not rules_stated(plain)
      and 'coding_convention' not in record(plain) and 'coding_convention' not in record(plain, 'scaffold.json'))
check('nor a state module', not (plain / 'src/agents_service/workflow/state.py').exists())
check('nor specs', not (plain / 'specs').exists() and not (plain / 'tools').exists())

# AC-G3: regenerating keeps what the project has
upgrade(plain, build, copy.deepcopy(REQUEST))
check('an upgrade of a project without one adds none', not (plain / 'coding_convention.toml').exists()
      and 'coding_convention' not in record(plain) and not rules_stated(plain))
upgrade(new, build)
check('an upgrade keeps the recorded one', record(new)['coding_convention'] == {'profile': 'e2a-default'}
      and (new / 'coding_convention.toml').is_file() and rules_stated(new))
with tempfile.TemporaryDirectory() as tmp:
    new_folder = convention_in_use(None, Path(tmp) / 'absent')
    (Path(tmp) / 'main.py').write_text('', encoding='utf-8')
    check('an existing folder without a record gets none, a new one the default',
          convention_in_use(None, Path(tmp)) is None and new_folder == {'profile': 'e2a-default'})

# names and limits of the request reach the file
own = {'profile': 'custom', 'max_parameters': 4, 'enforcement': 'block', 'block_from': '2027-02-01',
       'names': {'table': 'tab_{name}', 'java': {'table': '{name}Rows'}}}
custom = toml(built(own))
check('a custom section is written as asked', custom['max_parameters'] == 4 and str(custom['block_from']) == '2027-02-01'
      and custom['names'] == {'table': 'tab_{name}', 'java': {'table': '{name}Rows'}})

# AC-G5: the fingerprint
check('a request without the section has the fingerprint the release before gave it',
      record(built(), 'scaffold.json')['fingerprint'] == RELEASED_FINGERPRINT)
check('a set section is part of the fingerprint',
      record(built({'profile': 'custom', 'names': {'table': 'tab_{name}'}}), 'scaffold.json')['fingerprint'] != RELEASED_FINGERPRINT)

# AC-G6: an invalid section is refused and writes nothing
for bad in ({'profile': 'abc'}, {'max_parameters': 0}, {'profile': 'none', 'max_parameters': 3},
            {'names': {'table': '{nope}'}}):
    output = Path(tempfile.mkdtemp())
    try:
        build(requested(bad), output)
        refused = False
    except ConventionError:
        refused = True
    check(f'refused before any file: {bad}', refused and not any(output.iterdir()))
try:
    request_section({'coding_convention': {'profile': 'none'}}, {'coding_convention': {'profile': 'custom'}})
    check('two different sections are refused', False)
except ConventionError:
    check('two different sections are refused', True)

# the schema accepts what the code accepts
check('the request schema accepts the section', S.validate(requested(own), 'aidlc-build') == [])

# AC-G19: which files the concurrency and provider rules skip
for path in ('tests/test_isolation.py', 'svc/test_x.py', 'x_test.py', 'tests/support/fakes.py', 'src/test/java/ATest.java'):
    check(f'test file: {path}', bool(_TEST_CODE.search(path)))
for path in ('src/svc/agents/order_agent.py', 'src/svc/latest.py', 'src/svc/contest/rules.py', 'src/main/java/A.java',
             'src/svc/ab_test.py', 'src/svc/test_data.py', 'src/svc/test/client.py', 'src/svc/tests/fakes.py'):
    check(f'not a test file: {path}', not _TEST_CODE.search(path))

print(f'\n{len(FAILED)} failed')
sys.exit(1 if FAILED else 0)
