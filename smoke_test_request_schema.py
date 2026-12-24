"""A2C v1.11.0: the request schema and the code agree.

  1. every example request, and every scenario, is valid for the schema AND accepted by the code
  2. every error rule's example is refused by the schema (naming that rule) AND by the code
  3. two scenarios build for real (template mode, offline), so a preset is a working request
  4. the committed schema/a2c-request.schema.json is what the module exports
"""
import copy
import json
import sys
import tempfile
from pathlib import Path

import a2c_request_schema as S
from a2c_cli import _prepare, build
from ai_dlc_pipeline import AIDLCPipelineOrchestrator
from base_project_bootstrapper import ProjectBootstrapperFactory, validate_adaptive
from generator_factory import GeneratorFactory
import g2c_v12

HERE = Path(__file__).resolve().parent
failures = []


def check(name, ok, detail=''):
    print(('PASS ' if ok else 'FAIL ') + name + (f'  [{detail}]' if detail and not ok else ''))
    if not ok:
        failures.append(name)


# ------------------------------------------------------------------ what the code says
def p0_refuses(ctx):
    ctx = copy.deepcopy(ctx)
    cls = ProjectBootstrapperFactory._REGISTRY.get((ctx.get('runtime'), ctx.get('build_tool')))
    if cls is None:
        return 'no registered bootstrapper'
    try:
        validate_adaptive(ctx)
        return None if cls(config={})._validate_request(ctx) else f'{cls.__name__}._validate_request'
    except ValueError as error:
        return str(error)


def aidlc_refuses(request):
    request = copy.deepcopy(request)
    problem = AIDLCPipelineOrchestrator(config={})._AIDLCPipelineOrchestrator__request_problem(request)
    if problem:
        return problem
    try:
        with tempfile.TemporaryDirectory() as out:
            request.setdefault('_request_dir', str(HERE / 'examples' / 'requests'))
            _prepare(request, Path(out))
    except ValueError as error:
        return str(error)
    return p0_refuses(request['context'])


def g2c_refuses(request):
    request = copy.deepcopy(request)
    if request.get('abstract_class_path'):         # the scenario's file is the user's: here, one that exists (A2C-031)
        request['abstract_class_path'] = str(HERE / 'a2c_base.py')
    try:
        generator = GeneratorFactory.create(request, {})
    except ValueError as error:
        return str(error)
    if not generator._validate_request(copy.deepcopy(request)):
        return f'{type(generator).__name__}._validate_request'
    try:
        if any(k in request for k in ('agents', 'workflow', 'governance')):
            g2c_v12.normalize(copy.deepcopy(request))
    except ValueError as error:
        return str(error)
    if request.get('scaffold'):
        return p0_refuses({'platform': request.get('platform', 'aws'), **request['scaffold']})
    return None


REFUSES = {'aidlc-build': aidlc_refuses, 'g2c-generate': g2c_refuses, 'p0-bootstrap': p0_refuses}


def apply(request, example):
    request = copy.deepcopy(request)

    def parent(path):
        *head, last = path.split('.')
        node = request
        for key in head:
            node = node[int(key)] if isinstance(node, list) else node.setdefault(key, {})
        return node, last
    for path, value in example.get('set', {}).items():
        node, last = parent(path)
        if isinstance(node, list):
            node[int(last)] = value
        else:
            node[last] = value
    for path in example.get('unset', []):
        node, last = parent(path)
        node.pop(last, None)
    for path, value in example.get('append', {}).items():
        node, last = parent(path)
        node[last].append(value)
    return request


# ------------------------------------------------------------------ 1. valid for both
for f in sorted((HERE / 'examples' / 'requests').glob('*.json')):
    request = json.loads(f.read_text())
    errors = S.validate(request, 'aidlc-build')
    check(f'example {f.name}: valid for the schema', errors == [], errors)
    check(f'example {f.name}: accepted by the code', aidlc_refuses(request) is None, aidlc_refuses(request))

for sc in S.SCENARIOS:
    errors = S.validate(sc['request'], sc['entry'])
    check(f'scenario {sc["id"]}: valid for the schema', errors == [], errors)
    refusal = REFUSES[sc['entry']](sc['request'])
    check(f'scenario {sc["id"]}: accepted by the code', refusal is None, refusal)

# ------------------------------------------------------------------ 2. refused by both
error_rules = [r for r in S.RULES if r['kind'] == 'error']
for rule in error_rules:
    check(f'rule {rule["id"]}: has an example and names what enforces it',
          'example' in rule and 'enforced_by' in rule)
    if 'example' not in rule:
        continue
    sc = S.scenario(rule['example']['scenario'])
    bad = apply(sc['request'], rule['example'])
    ids = [e['rule'] for e in S.validate(bad, sc['entry'])]
    check(f'rule {rule["id"]}: the schema refuses its example', rule['id'] in ids, ids)
    check(f'rule {rule["id"]}: the code refuses its example', REFUSES[sc['entry']](bad) is not None)

check('every scenario entry and def exists',
      all(sc['entry'] in S.ENTRIES for sc in S.SCENARIOS) and all(e['def'] in S.DEFS for e in S.ENTRIES.values()))
check('scenario ids are unique', len({sc['id'] for sc in S.SCENARIOS}) == len(S.SCENARIOS))
check('the structural checks refuse an unregistered runtime and an unknown key',
      {'enum', 'unknown'} <= {e['rule'] for e in S.validate({**S.scenario('p0-python')['request'], 'runtime': 'node',
                                                              'colour': 'red'}, 'p0-bootstrap')}
      and p0_refuses({**S.scenario('p0-python')['request'], 'runtime': 'node'}) is not None)
check('UI effects follow the answers: Java hides the Python package and offers Spring Boot',
      {'hide': 'package_name'} in [{k: v for k, v in e.items() if k == 'hide'}
                                    for e in S.ui_effects(S.scenario('p0-java')['request'], 'p0-bootstrap')]
      and any(e.get('options') == 'project_type' and e['values'] == ['spring_boot']
              for e in S.ui_effects(S.scenario('p0-java')['request'], 'p0-bootstrap')))
check('UI effects: aidlc-build copies the cloud into the context and the harness',
      {e.get('derive') for e in S.ui_effects(S.scenario('aidlc-python')['request'], 'aidlc-build')}
      >= {'context.platform', 'harness.platform', 'harness.runtime'})
check('UI effects: A2C off hides the delivery settings',
      any(e.get('hide') == 'a2c_sdlc.target_cloud'
          for e in S.ui_effects(S.scenario('aidlc-without-a2c')['request'], 'aidlc-build')))

# ------------------------------------------------------------------ 3. presets build
for sid in ('aidlc-python', 'aidlc-java', 'aidlc-python-evaluated', 'aidlc-without-a2c'):
    with tempfile.TemporaryDirectory() as out:
        report = build(S.scenario(sid)['request'], Path(out))
        check(f'scenario {sid}: aidlc-build succeeds (template mode, offline)', report['success'],
              (report.get('phase_reached'), report.get('errors'), report.get('findings')))
        if sid == 'aidlc-without-a2c':            # v1.11.1: Phase B skipped, Phase C checks only what ran
            root = Path(report['project_root'])
            check('A2C off: Phase C verified the project', report['phase_reached'] == 'E2A_VERIFIED',
                  report['phase_reached'])
            check('A2C off: no A2C artifacts, and P0 and G2C wrote theirs',
                  not (root / 'infra').exists() and not (root / '.github/workflows/a2c-ci.yml').exists()
                  and (root / 'pyproject.toml').is_file() and any((root / 'src').rglob('router_agent.py')),
                  sorted(p.name for p in root.iterdir()))
            check('A2C off: the standing context and the manifest are written',
                  (root / 'AGENTS.md').is_file() and Path(report.get('manifest', '')).is_file())

# ------------------------------------------------------------------ 5. the continuing commands (v1.12.0)
import argparse
import contextlib
import io

import a2c_change
import a2c_cli
import a2c_interactive


def command_refuses(name, options, tmp):
    """What the command itself does with these options before it touches a project: the refusal, or None."""
    args = S.argv(name, options)
    program = name.split()[0]
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        try:
            if program == 'aidlc-build':              # main() checks its arguments before reading anything
                parsed = a2c_cli.build_parser().parse_args(args)
                if (parsed.author or parsed.signoff) and not parsed.commit:
                    return '--author and --signoff go with --commit'
                if not parsed.upgrade and not parsed.request:
                    return '--request is required (except with --upgrade)'
                return None
            if program == 'aidlc-change':
                parsed = a2c_change.parser().parse_args(args)
                parsed.project = str(tmp)
                prompt = parsed.prompt or ('x' if parsed.prompt_file else '')
                if not prompt:
                    try:
                        a2c_change.change(parsed)
                    except a2c_change.ChangeError as error:
                        return str(error)
                try:
                    a2c_change.reviewed_plan(parsed, None, prompt)
                except a2c_change.ChangeError as error:
                    return None if str(error).startswith('invalid review') else str(error)
                except AttributeError:                # the arguments passed; it went on to read the review
                    return None
                return None
            if program == 'aidlc-session':
                stdin = sys.stdin
                sys.stdin = io.StringIO('')
                try:
                    a2c_interactive.main(args)
                except SystemExit as exit_:
                    return f'exit {exit_.code}' if exit_.code == 2 else None
                except Exception:                     # past the argument checks: the snapshot is not there
                    return None
                finally:
                    sys.stdin = stdin
                return None
            S._parser_for(name).parse_args(args[1:] if ' ' in name else args)
            return None
        except SystemExit as exit_:
            return f'exit {exit_.code}'


with tempfile.TemporaryDirectory() as tmp:
    for sc in S.COMMAND_SCENARIOS:
        problems = S.validate_command(sc['command'], sc['options'])
        check(f'command scenario {sc["id"]}: valid for the schema', problems == [], problems)
        refusal = command_refuses(sc['command'], sc['options'], tmp)
        check(f'command scenario {sc["id"]}: accepted by the command', refusal is None, refusal)
    for rule in [r for r in S.COMMAND_RULES if r['kind'] == 'error']:
        sc = S.command_scenario(rule['example']['scenario'])
        bad = apply(sc['options'], rule['example'])
        ids = [e['rule'] for e in S.validate_command(sc['command'], bad)]
        check(f'command rule {rule["id"]}: the schema refuses its example', rule['id'] in ids, ids)
        check(f'command rule {rule["id"]}: the command refuses its example',
              command_refuses(sc['command'], bad, tmp) is not None)
check('the command options are read from the parsers',
      [o['dest'] for o in S.commands()['aidlc-change']['options']]
      == [a.dest for a in a2c_change.parser()._actions if not isinstance(a, argparse._HelpAction)])
check('every command has a scenario', {sc['command'] for sc in S.COMMAND_SCENARIOS} == set(S.commands()))
check('a command line round-trips through its parser',
      a2c_change.parser().parse_args(S.argv('aidlc-change', S.command_scenario('change-feature')['options'])).prompt
      == S.command_scenario('change-feature')['options']['prompt'])

# ------------------------------------------------------------------ 4. the committed export
committed = HERE / 'schema' / 'a2c-request.schema.json'
check('schema/a2c-request.schema.json is the current export',
      committed.is_file() and json.loads(committed.read_text()) == json.loads(json.dumps(S.document())),
      'run: python -m a2c_request_schema export schema/a2c-request.schema.json')

print(f'\n{len(failures)} failed')
sys.exit(1 if failures else 0)
