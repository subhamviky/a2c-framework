"""G2C, the generator of agents: rows A2C-015 to 019, 021 to 027, 029 to 031, 033 to 035, 050, 051,
100 to 104 and 109.
Offline: template mode, scripted models and E2A's simulated gateway. No container is built (A2C-030 is
checked on the generated files, laid out as the Dockerfile lays them out)."""
import ast
import copy
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import traceback
from pathlib import Path

import g2c_java12
import g2c_v12
import generator_templates as T
from a2c_cli import E2A_REF, build
from a2c_concurrency import InMemoryArtifactRegistry, InMemoryClaimStore, fingerprint_of
from a2c_generated import changed_since_build
from a2c_upgrade import upgrade
from base_project_bootstrapper import E2A_JAVA_TAGS
from base_generator_agent import SEMANTIC_REVIEW_PROMPT, _strip_fences
from developer_platform_workflow import DeveloperPlatformWorkflow
from e2a_abstract_class_generator import E2AAbstractClassGenerator
from e2a_simulated_llm import SimulatedLLMService
from generator_critic_agent import GeneratorCriticAgent
from generator_factory import GeneratorFactory

logging.disable(logging.CRITICAL)
HERE = Path(__file__).resolve().parent
passed, failures = 0, []


def check(name, ok, detail=''):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name + (f'\n     {str(detail)[:600]}' if not ok and detail != '' else ''))
    if ok:
        passed += 1
    else:
        failures.append(name)


def section(test):
    try:
        test()
    except Exception:                                  # the other rows are still tested
        check(f'{test.__name__} runs to its end', False, traceback.format_exc()[-600:])


def folder():
    return Path(tempfile.mkdtemp())


def example(name='agents-python'):
    return json.loads((HERE / 'examples' / 'requests' / f'{name}.json').read_text(encoding='utf-8'))


def generate(request, **config):
    return GeneratorFactory.create(request).generate(copy.deepcopy(request), config)


def refusal(request, **config):
    """The text of the ValueError that refuses the request, or ''."""
    try:
        generate(request, **config)
    except ValueError as error:
        return str(error)
    return ''


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in Path(root).rglob('*') if p.is_file()}


def agent(out, **extra):
    return {'generator_type': 'e2a_inherited', 'runtime': 'python', 'agent_name': 'DisputeAgent', 'platform': 'aws',
            'tenant_id': 't1', 'output_path': str(out), **extra}


def scaffold(name='Disputes', **extra):
    return {'project_name': name, 'package_name': 'disputes', **extra}


def java(out, **extra):
    return agent(out, runtime='java', scaffold={'project_name': 'Settle', 'group_id': 'com.acme.settle',
                                                'artifact_id': 'settle', 'project_type': 'spring_boot'}, **extra)


def assistant(out, name='RefundAssistant', project='Refunds', **extra):
    return agent(out, generator_type='a2c_inherited', agent_name=name,
                 scaffold={'project_name': project, 'package_name': project.lower()}, **extra)


def pytest(root, *args):
    return subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *(args or ('tests',))],
                          cwd=root, capture_output=True, text=True,
                          env={**os.environ, 'PYTHONPATH': str(Path(root) / 'src')})


class Model:
    """A gateway that replays answers; the last one is repeated. A dict is the whole answer of the gateway."""
    def __init__(self, *answers, review='{"score": 1.0, "missing": []}'):
        self.answers, self.review, self.calls = list(answers), review, 0

    async def process_inference(self, messages, **kwargs):
        if messages[0]['content'] == SEMANTIC_REVIEW_PROMPT:
            return self.review if isinstance(self.review, dict) else {'status': 'SUCCESS', 'text': self.review}
        self.calls += 1
        answer = self.answers[min(self.calls, len(self.answers)) - 1]
        return answer if isinstance(answer, dict) else {'status': 'SUCCESS', 'text': answer}


GOOD = g2c_v12.agent_source(g2c_v12.normalize({'agents': ['DisputeAgent']})['agents'][0], 'app')


# ------------------------------------------------------------------ the project's dependencies
def a2c_015_dependencies():
    out = folder()
    r = generate(agent(out, scaffold=scaffold()))
    root = Path(r['project_root'])
    deps = tomllib.loads((root / 'pyproject.toml').read_text())['tool']['poetry']['dependencies']
    check('A2C-015: a direct G2C call puts E2A in pyproject.toml, at the version of aidlc-build',
          deps.get('e2a-framework') == {'git': 'https://github.com/subhamviky/e2a-framework.git', 'tag': E2A_REF}, deps)
    run = pytest(root)
    check('A2C-015: the generated tests pass', run.returncode == 0, run.stdout[-600:])
    own = 'e2a-framework @ git+https://github.com/subhamviky/e2a-framework.git@v1.21.0'
    r = generate(agent(folder(), scaffold=scaffold(dependencies=['redis>=5', own])))
    text = (Path(r['project_root']) / 'pyproject.toml').read_text()
    check("A2C-015: the request's own E2A version and its other dependencies stay",
          'tag = "v1.21.0"' in text and text.count('e2a-framework') == 2 and '"redis"' in text, text)
    config = folder() / 'scaffold.json'
    config.write_text(json.dumps({'scaffold': {'dependencies': ['redis>=5']}}))
    r = generate(agent(folder(), scaffold=scaffold(source='json', config_path=str(config))))
    text = (Path(r['project_root']) / 'pyproject.toml').read_text() if r.get('project_root') else str(r)
    check('A2C-015: the dependencies of a scaffold file are kept', '"redis"' in text and 'e2a-framework' in text, text)
    root = Path(generate(java(folder()))['project_root'])
    pom, v = (root / 'pom.xml').read_text(), g2c_java12.E2A_JAVA_VERSION
    check('A2C-015: Java gets e2a-core and e2a-test, and its CI and Dockerfile install e2a-java',
          all(f'<artifactId>{a}</artifactId>' in pom for a in ('e2a-core', 'e2a-test')) and f'<version>{v}</version>' in pom
          and all(f'--branch v{E2A_JAVA_TAGS.get(v, v)} ' in (root / f).read_text() for f in ('Dockerfile', '.github/workflows/ci.yml')), pom)


def a2c_015_earlier_project():
    """A project that an earlier version scaffolded, without the additions, takes another agent."""
    from base_project_bootstrapper import ProjectBootstrapperFactory
    for stored in (False, True):
        out, store = folder(), InMemoryClaimStore()
        plain = dict(scaffold(), runtime='python', platform='aws', build_tool='poetry', output_path=str(out), tenant_id='t1')
        config = {'idempotency_store': store} if stored else {}
        ProjectBootstrapperFactory.create(plain, config).bootstrap(copy.deepcopy(plain), config)
        (out / scaffold()['project_name'] / '.a2c/generated.json').unlink()       # an earlier P0 kept no record
        before = files(out)
        r = generate(agent(out, scaffold=scaffold()), **config)
        after = files(out)
        check(f'A2C-015: {"with" if stored else "without"} a claim store, an earlier project is no conflict, its files '
              'stay, and a warning names the dependency', r['success'] and all(after[k] == v for k, v in before.items())
              and 'e2a-framework' in str(r['scaffold_result'].get('warnings')), r.get('errors'))
        other = generate(agent(out, agent_name='OtherAgent', scaffold=scaffold(port=9001)), **config)
        check('A2C-015: another scaffold request for that folder is still a conflict', other['status'] == 'scaffold_failed'
              and other['scaffold_result']['status'] == 'conflict', other)


# ------------------------------------------------------------------ the key
def a2c_016_two_projects():
    out, store = folder(), InMemoryClaimStore()
    first, second = (agent(out, scaffold=scaffold(p)) for p in ('FreightDispute', 'Other'))
    a, b = generate(first, idempotency_store=store), generate(second, idempotency_store=store)
    check('A2C-016: one agent name in two projects of a tenant: both are generated',
          (a['status'], b['status']) == ('generated', 'generated') and a['project_root'] != b['project_root'], b.get('errors'))
    check('A2C-016: each is replayed on its own', all(
        generate(q, idempotency_store=store).get('project_root') == r['project_root'] for q, r in ((first, a), (second, b))))
    check('A2C-016: a changed request for one project is a conflict',
          generate(dict(first, domain='freight'), idempotency_store=store)['status'] == 'conflict')
    check('A2C-016: without a project, the key is what it was',
          generate(agent(folder()))['generator_key'] == 'DisputeAgent:e2a_inherited:python:aws')


def a2c_016_earlier_claims():
    old_key = 'DisputeAgent:e2a_inherited:python:aws'

    def earlier(out, project, state='SUCCEEDED'):
        """A store in which v1.17 settled the order for `project`: its key had no project."""
        store = InMemoryClaimStore()
        r = generate(agent(out, scaffold=scaffold(project)), idempotency_store=store)
        record = store._rec.pop(f"t1:g2c:{r['generator_key']}")
        if state == 'SUCCEEDED':
            record['result']['generator_key'] = old_key
        else:
            record.update(state=state, result=None)
        store._rec[f't1:g2c:{old_key}'] = record
        return store, Path(r['project_root'])

    out = folder()
    store, root = earlier(out, 'FreightDispute')
    mine = root / 'src/disputes/agents/dispute_agent.py'
    mine.write_text(mine.read_text() + '\n# my rule\n')
    before, model = files(out), Model(GOOD)
    for attempt in ('first', 'second'):
        r = generate(agent(out, scaffold=scaffold('FreightDispute')), idempotency_store=store, llm_service=model)
        check(f'A2C-016: an order settled by an earlier version is replayed ({attempt} time): no model call, nothing '
              'is written, no conflict with the changed file',
              r['status'] == 'replay' and r['success'] and model.calls == 0 and files(out) == before, r)
    r = generate(agent(out, scaffold=scaffold('Other')), idempotency_store=store)
    check("A2C-016: another project is not blocked by the earlier claim", r['status'] == 'generated', r.get('errors'))
    check("A2C-016: and the earlier claim is untouched", store.state_of('g2c:' + old_key, 't1') == 'SUCCEEDED')
    mine.unlink()
    fresh, _ = earlier(folder(), 'FreightDispute')
    record = fresh._rec[f't1:g2c:{old_key}']
    record['result']['generated_files'] = [str(mine)]
    r = generate(agent(Path(record['result']['project_root']).parent, scaffold=scaffold('FreightDispute')),
                 idempotency_store=fresh)
    check('A2C-016: an earlier claim whose files are gone is recovery_required, as before', r['status'] == 'recovery_required', r)
    for state, status in (('UNKNOWN', 'recovery_required'), ('FAILED_FINAL', 'failed_final')):
        out = folder()
        store, _ = earlier(out, 'FreightDispute', state)
        r = generate(agent(out, scaffold=scaffold('FreightDispute')), idempotency_store=store)
        check(f'A2C-016: an earlier claim in state {state} keeps its meaning', r['status'] == status, r)


# ------------------------------------------------------------------ files somebody changed
def a2c_017_template_mode():
    fields = {'base_class_name': 'BaseFreightAgent', 'abstract_methods': ['_check_tolerance']}
    request = {'generator_type': 'e2a_abstract', 'runtime': 'python', 'tenant_id': 't1', **fields}
    r = generate(dict(request, output_path=str(folder())))
    check('A2C-017: template mode names the fields it did not follow', r['success'] and all(
        f in str(r.get('warnings')) for f in fields), r)
    r = generate(dict(request, output_path=str(folder())), llm_service=Model(T.e2a_abstract('python')))
    check('A2C-017: with a model there is no such warning', r['success'] and not r.get('warnings'))
    r = generate(assistant(folder(), abstract_class_config=fields))
    check('A2C-017: the warning reaches the result of an assistant', r['success']
          and 'BaseFreightAgent' not in str(r) and 'base_class_name' in str(r.get('warnings')), r.get('warnings'))
    prompt = (HERE / 'a2c_assets/prompts/e2ainheritedclassgenerator_system_v1.txt').read_text()
    check('A2C-017: the system prompt names no copied base file and no hook that the request does not list',
          'common/' not in prompt and '_apply_policy' not in prompt)


def a2c_018_unfinished_build():
    for layout, name in (('single', 'infra/main.tf'), ('monorepo', '../.github/workflows/agents-service-a2c-ci.yml')):
        out, request = folder(), example()
        request['context']['repository_layout'] = layout
        root = Path(build(copy.deepcopy(request), out)['project_root'])
        (root / '.a2c/manifest.json').unlink()                         # as after a build that did not finish
        if layout == 'single':
            check('A2C-018: an untouched unfinished project is built again', build(copy.deepcopy(request), out)['success'])
            (root / '.a2c/manifest.json').unlink()
        mine = root / name
        mine.write_text(mine.read_text() + '\n# mine\n')
        before = files(out)
        report = build(copy.deepcopy(request), out)
        check(f'A2C-018 {layout}: a changed {mine.name} is named, and nothing is written', report['success'] is False
              and mine.name in str(report['errors']) and '..' not in str(report['errors']) and files(out) == before, report['errors'])
        check(f'A2C-018 {layout}: the next step does not name --upgrade, which needs a finished build',
              '--upgrade' not in report.get('next_step', '--upgrade'))
        mine.unlink()
        build(copy.deepcopy(request), out)
        check(f'A2C-018 {layout}: the deleted file is generated again', mine.is_file())


def a2c_019_line_endings():
    def crlf(path):
        path.write_bytes(path.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
    out, request = folder(), example()
    root = Path(build(copy.deepcopy(request), out)['project_root'])
    for path in root.rglob('*'):
        if path.is_file() and '.a2c' not in path.parts:
            crlf(path)
    check('A2C-019: CRLF alone is no change', changed_since_build(out, 'agents-service') == [])
    check('A2C-019: aidlc-build runs on a CRLF checkout', build(copy.deepcopy(request), out)['success'])
    readme, tf = root / 'README.md', root / 'infra/main.tf'
    crlf(readme)
    manifest = json.loads((root / '.a2c/manifest.json').read_text())
    import a2c_generated
    old = b'an older generated text\r\n'                                # what an older version wrote, with CRLF
    readme.write_bytes(old)
    manifest['files']['agents-service/README.md'] = a2c_generated._sha(old.replace(b'\r\n', b'\n'))
    (root / '.a2c/manifest.json').write_text(json.dumps(manifest))
    report = upgrade(root, build)
    check('A2C-019: --upgrade replaces an untouched CRLF file and asks for no review',
          'agents-service/README.md' in report['replaced'] and report['yours'] == [], report)
    crlf(tf)
    tf.write_bytes(tf.read_bytes() + b'# mine\r\n')
    check('A2C-019: a real change in a CRLF file is still found', changed_since_build(out, 'agents-service') == ['agents-service/infra/main.tf'])
    out = folder()
    request = agent(out, scaffold=scaffold())
    mine = Path(generate(request)['project_root']) / 'src/disputes/agents/dispute_agent.py'
    crlf(mine)
    check('A2C-019: direct G2C runs on a CRLF file', generate(request)['success'])
    picture = out / 'picture.bin'
    picture.write_bytes(b'\0\r\n')
    check('A2C-019: bytes that are no text are compared as they are',
          not a2c_generated.same_content(picture, a2c_generated._sha(b'\0\n')))


def a2c_023_before_the_model():
    for kind, request in (('agent', agent(folder(), scaffold=scaffold())), ('single file', agent(folder()))):
        model = Model(GOOD)
        written = Path(generate(request, llm_service=model)['generated_files'][0])
        mine = next(written.parent.glob('dispute_agent.py'), written)
        mine.write_text(mine.read_text() + '\n# mine\n')
        r = generate(request, llm_service=model)
        check(f'A2C-023 {kind}: a changed file is a conflict without a model call',
              r['status'] == 'conflict' and mine.name in r['errors'][0] and model.calls == 1, (model.calls, r))
    out = folder()
    (out / 'dispute_agent.py').write_text('# written before there was a record\n')
    model = Model(GOOD)
    r = generate(agent(out), llm_service=model)
    check('A2C-023: a file without a record can only be judged after the call, and is kept',
          r['status'] == 'conflict' and model.calls == 1 and (out / 'dispute_agent.py').read_text().startswith('# written'))


def a2c_029_foundation_copies():
    out, request = folder(), None
    request = assistant(out)
    root = Path(generate(request)['project_root'])
    check('A2C-029: an untouched project is generated again', generate(request)['success'])
    mine = root / 'common/e2a_base.py'
    original = mine.read_text()
    mine.write_text(original + '\n# mine\n')
    before = files(root)
    for config in ({}, {'idempotency_store': InMemoryClaimStore()}):
        r = generate(request, **config)
        check("A2C-029: a changed copy of the foundation is named, and the project is not touched",
              r['status'] == 'conflict' and 'common/e2a_base.py' in r['errors'][0] and files(root) == before, r)
        mine.write_text(original)
        check('A2C-029: with the change undone, the same order runs', generate(request, **config)['success'])
        mine.write_text(original + '\n# mine\n')
    mine.unlink()
    check('A2C-029: a deleted copy is written again', generate(request)['success'] and mine.is_file())
    for kind, name in (('e2a_abstract', 'e2a_base.py'), ('a2c_abstract', 'a2c_base.py')):
        out = folder()
        request = {'generator_type': kind, 'runtime': 'python', 'output_path': str(out), 'tenant_id': 't1'}
        generate(request, idempotency_store=InMemoryClaimStore())
        shared = out / name
        text = shared.read_text() + '\n# mine\n'
        check(f'A2C-029 {name}: an untouched shared file can be ordered again with an empty store',
              generate(request, idempotency_store=InMemoryClaimStore())['success'])
        shared.write_text(text)
        store = InMemoryClaimStore()
        r = generate(request, idempotency_store=store)
        check(f'A2C-029 {name}: a changed shared file is kept, and named',
              r['status'] == 'conflict' and name in r['errors'][0] and shared.read_text() == text, r)
    out, store = folder(), InMemoryClaimStore()
    generate(assistant(out), idempotency_store=InMemoryClaimStore())
    shared = out / 'common/a2c_base.py'
    original = shared.read_text()
    shared.write_text(original + '\n# mine\n')
    r = generate(assistant(out), idempotency_store=store)
    shared.write_text(original)
    check('A2C-029: the claim of an order that met a changed foundation stays free',
          r['status'] == 'conflict' and generate(assistant(out), idempotency_store=store)['success'], r)


def a2c_030_container():
    """No container engine here: the COPY lines of the Dockerfile are carried out into a folder."""
    out = folder()
    root = Path(generate(assistant(out))['project_root'])
    dockerfile = (root / 'Dockerfile').read_text()
    app = folder()
    for source, target in re.findall(r'^COPY (?!--from)(\S+)/ /app/(\S+)/$', dockerfile, re.M):
        shutil.copytree(root / source, app / target, dirs_exist_ok=True)
    path = re.search(r'PYTHONPATH="([^"]+)"', dockerfile).group(1).replace('/app', str(app))
    run = subprocess.run([sys.executable, '-c', 'import refunds.agents.refund_assistant as m; print(m.RefundAssistant)'],
                         cwd=folder(), env={**os.environ, 'PYTHONPATH': path}, capture_output=True, text=True)
    check('A2C-030: with the files and the path of the Dockerfile, the assistant is imported', run.returncode == 0
          and 'RefundAssistant' in run.stdout, run.stderr[-400:])
    check('A2C-030: E2A, which common/a2c_base.py imports, is a dependency of the project',
          'e2a-framework' in (root / 'pyproject.toml').read_text())
    plain = Path(generate(agent(folder(), scaffold=scaffold()))['project_root'], 'Dockerfile').read_text()
    check('A2C-030: a project without common/ keeps its Dockerfile', 'common' not in plain and 'PYTHONPATH="/app/src"' in plain)


def a2c_031_missing_foundation():
    out = folder()
    for key in ('abstract_class_path', 'e2a_abstract_class_path'):
        request = assistant(out, abstract_class_source='path', abstract_class_path=str(HERE / 'a2c_base.py'))
        request[key] = str(out / 'nowhere.py')
        check(f'A2C-031: a {key} without a file is refused by name, before anything is written',
              'nowhere.py' in refusal(request) and files(out) == {})
    check('A2C-031: an existing file is accepted', generate(assistant(
        out, abstract_class_source='path', abstract_class_path=str(HERE / 'a2c_base.py')))['success'])


# ------------------------------------------------------------------ the answers of the model
def a2c_021_scores():
    for score, ok in (('45', False), ('1.01', False), ('-0.5', False), ('NaN', False), ('1', True), ('0.9', True)):
        r = generate(agent(folder(), critic_model_id='c'), llm_service=Model(
            GOOD, review='{"score": %s, "missing": ["wrong categories"]}' % score))
        semantic = r['critic_report']['semantic']
        check(f'A2C-021: a review with score {score} {"passes" if ok else "does not pass, and its findings are kept"}',
              r['success'] is ok and 'wrong categories' in semantic['missing'] and (ok or semantic['score'] == 0.0), r['critic_report'])


def gateway(answer):
    llm = SimulatedLLMService()
    llm.add_rule('all', lambda messages: True, lambda messages, context: answer)
    return llm


def a2c_022_truncated():
    cut = GOOD[:GOOD.index('    def _fallback')]
    ast.parse(cut)                                                      # it looks complete
    for name, model in (('E2A gateway', gateway({'text': cut, 'stop_reason': 'max_tokens'})),
                        ('truncated review', Model(GOOD, review={'status': 'SUCCESS', 'text': '{"score": 1.0', 'truncated': True}))):
        out, store = folder(), InMemoryClaimStore()
        request = agent(out, critic_model_id='c') if 'review' in name else agent(out)
        r = generate(request, llm_service=model, idempotency_store=store)
        check(f'A2C-022 {name}: a cut answer writes nothing, stays retryable and names the setting',
              r['success'] is False and r.get('retryable') is True and 'max_output_tokens' in str(r['errors'])
              and files(out) == {} and store.state_of('g2c:' + r['generator_key'], 't1') == 'FAILED_RETRYABLE', r)
        check(f'A2C-022 {name}: the same order runs once the limit is raised',
              generate(request, llm_service=Model(GOOD), idempotency_store=store)['success'])


def a2c_024_sentences():
    fenced = f'```python\n{GOOD}```'
    for name, answer in (('before', f'Here is your agent:\n\n{fenced}'), ('after', f'{fenced}\n\nHope this helps!'),
                         ('before and after', f'Here:\n{fenced}\nDone.'), ('around nothing', fenced)):
        model = Model(answer)
        r = generate(agent(folder()), llm_service=model)
        check(f'A2C-024: text {name} the code is left out', r['success'] and model.calls == 1
              and Path(r['generated_files'][0]).read_text() == GOOD, r.get('errors'))
    code = '"""Use it so:\n\n```python\nrun()\n```\n"""\nx = 1'
    check('A2C-024: an example in a docstring is not taken for the answer', _strip_fences(code) == code)
    two = 'First:\n```\na\n```\nthen:\n```\nb\n```\nend'
    check('A2C-024: with two blocks nothing is guessed', _strip_fences(two) == two)


def a2c_025_refusal():
    refused = gateway({'text': 'I cannot help with that.', 'stop_reason': 'refusal', 'metadata': {'refusal_category': 'policy'}})
    for request in (agent(folder()), assistant(folder())):
        store = InMemoryClaimStore()
        r = generate(request, llm_service=refused, idempotency_store=store)
        check(f'A2C-025 {request["generator_type"]}: a refusal has its own status, its reason, and is not retryable',
              r['status'] == 'model_refused' and r.get('retryable') is False and 'I cannot help with that.' in str(r['errors'])
              and 'policy' in str(r['errors']), r)
    out, store = folder(), InMemoryClaimStore()
    generate(agent(out, user_prompt='a'), llm_service=refused, idempotency_store=store)
    check('A2C-025: the request in other words is not blocked',
          generate(agent(out, user_prompt='b'), llm_service=Model(GOOD), idempotency_store=store)['success'])


def a2c_026_critic():
    critic = GeneratorCriticAgent({'critic_type': 'e2a_inherited'})
    request = {'runtime': 'python', 'agent_name': 'DisputeAgent', 'e2a_contract': '1.2'}

    def review(source):
        return critic.review(source, request)
    check('A2C-026: the clean agent scores 1.0', review(GOOD)['score'] == 1.0)
    for line in ('from google import genai', 'import google.genai as g', 'import litellm', 'import boto3', 'from openai import OpenAI',
                 'from asyncio import Semaphore\nLIMIT = Semaphore(4)', 'import threading as t\nLIMIT = t.BoundedSemaphore(4)'):
        check(f'A2C-026: found: {line!r}', len(review(f'{line}\n{GOOD}')['findings']) == 1, review(f'{line}\n{GOOD}'))
    for line in ('# no RateLimiter here', 'NOTE = "the RateLimiter is in the gateway"', '"""import openai is not allowed"""'):
        check(f'A2C-026: a mention costs nothing: {line!r}', review(f'{GOOD}\n{line}\n')['score'] == 1.0, review(f'{GOOD}\n{line}\n'))
    by_def = review(GOOD + '\n    def run(self, state, config=None, **kw):\n        return state\n')
    by_name = review(GOOD + '\n    run = lambda self, state, config=None, **kw: state\n')
    check('A2C-026: run assigned as a lambda counts like a def', by_name['score'] == by_def['score'] < 0.75, by_name)
    check('A2C-026: object is no base class', 'base class' in review(GOOD.replace('(BaseAgent)', '(object)'))['missing'])
    check('A2C-026: a file that is no generated class may use the cloud SDK for storage, not for a model',
          critic.concurrency_findings('import boto3\ns3 = boto3.client("s3")\n') == []
          and len(critic.concurrency_findings('import boto3\nm = boto3.client("bedrock-runtime")\n')) == 1)


# ------------------------------------------------------------------ the request
def a2c_027_hyphen():
    r = generate(agent(folder(), scaffold={'project_name': 'freight-dispute'}))
    check('A2C-027: a hyphen in the project name, without a package_name', r['success'] and any(
        '/freight-dispute/src/freight_dispute/agents/' in f for f in r['generated_files']), r.get('errors'))


def declared(out, **harness):
    h = {k: copy.deepcopy(v) for k, v in example()['harness'].items() if k in ('agents', 'workflow', 'governance')}
    return {**agent(out, scaffold=scaffold()), 'agent_name': 'RouterAgent', **h, **harness}


def a2c_033_routes():
    def step(**change):
        out = folder()
        request = declared(out)
        request['workflow']['steps'][1].update(change)
        return refusal(request), files(out)
    text, written = step(route_by='reasn')
    check('A2C-033: a route by a field that no agent returns is refused, with the known fields',
          'reasn' in text and 'intent' in text and written == {}, text)
    text, written = step(agents={'ORDER': 'OrderAgent', 'PRIZE': 'StatusAgent'})
    check("A2C-033: a value that is not in the schema's list is refused", 'PRIZE' in text and written == {}, text)
    out = folder()
    root = Path(generate(declared(out))['project_root'])
    test = 'tests/test_workflow.py'
    run = pytest(root, test)
    check('A2C-033: the generated workflow test passes', run.returncode == 0, run.stdout[-600:])
    source = root / 'src/disputes/workflow/order_workflow.py'
    good = source.read_text()
    for old, new in (("by='intent'", "by='reasn'"), ("'ORDER':", "'PRIZE':")):
        source.write_text(good.replace(old, new))
        check(f'A2C-033: and it fails for a workflow with {new}', pytest(root, test).returncode == 1)
    # what cannot be checked is accepted, and its generated test passes
    steps = [{'step': 'act', 'route_by': 'channel', 'agents': {'MAIL': 'StatusAgent', 'PHONE': 'RouterAgent'}}]
    rule = {'agents': [{'name': 'RouterAgent', 'kind': 'deterministic'}, 'StatusAgent']}
    routed = [{'step': 'rules', 'agent': 'RouterAgent'}, {'step': 'act', 'route_by': 'queue', 'agents': {'a b': 'StatusAgent'}}]
    free = {'agents': [{'name': 'RouterAgent', 'output_schema': {'type': 'object', 'properties': {'intent': {'type': 'string'}}}},
                       'StatusAgent']}
    text = [{'step': 'route', 'agent': 'RouterAgent'}, {'step': 'act', 'route_by': 'intent', 'agents': {'GO': 'StatusAgent'}}]
    for name, request in (('a field of the request', declared(folder(), workflow={'name': 'W', 'steps': steps})),
                          ('a field set by code', declared(folder(), workflow={'name': 'W', 'steps': routed}, **rule)),
                          ('an optional field without a list', declared(folder(), workflow={'name': 'W', 'steps': text}, **free))):
        r = generate(request)
        run = pytest(r['project_root'], test)
        check(f'A2C-033: a route by {name} is generated, and its test passes', run.returncode == 0, run.stdout[-800:])
    levels = {'agents': [{'name': 'A', 'output_schema': {'type': 'object', 'properties': {'level': {'enum': [1, 2]}}}}, 'B'],
              'workflow': {'steps': [{'step': 'a', 'agent': 'A'}, {'step': 'b', 'route_by': 'level', 'agents': {'1': 'B', '2': 'B'}}]}}
    try:
        g2c_v12.normalize(levels)
        python = True
    except ValueError:
        python = False
    check('A2C-033: a number is looked up as text in Java, and never found in Python',
          bool(g2c_java12.normalize(levels)) and not python)


def a2c_034_up_front():
    for name, change in (('an agent declared twice', {'agents': ['RouterAgent', 'RouterAgent']}),
                         ('an unknown agent in a step', {'workflow': {'name': 'W', 'steps': [{'step': 's', 'agent': 'Nobody'}]}}),
                         ('an agent_name that is not declared', {'agent_name': 'Nobody'})):
        out, store = folder(), InMemoryClaimStore()
        check(f'A2C-034: {name} is refused, no file is written and no claim is taken',
              refusal(declared(out, **change), idempotency_store=store) != '' and files(out) == {} and store._rec == {})


def a2c_050_names():
    bad = ('Order Workflow', '3ds_check', '../../escaped/Wf', 'a"b', 'Wf\n', '')
    for value in bad:
        for what, change in (
                ('workflow', {'workflow': {'name': value, 'steps': [{'step': 's', 'agent': 'RouterAgent'}]}}),
                ('read tool', {'agents': [{'name': 'RouterAgent', 'reads': [value]}], 'workflow': None}),
                ('write tool', {'agents': [{'name': 'RouterAgent', 'writes': [value]}], 'workflow': None}),
                ('step', {'workflow': {'name': 'Wf', 'steps': [{'step': value, 'agent': 'RouterAgent'}]}}),
                ('agent', {'agents': [{'name': value}], 'agent_name': value, 'workflow': None})):
            for runtime in ('python', 'java'):
                out = folder()
                box = out / 'a/b/c'
                request = declared(box, **change)
                if runtime == 'java':
                    request = {**request, **{k: v for k, v in java(box).items() if k in ('runtime', 'scaffold')},
                               'governance': None}
                check(f'A2C-050: {runtime}: {what} name {value!r} is refused before anything is written',
                      refusal(request) != '' and files(out) == {})
    for runtime in ('python', 'java', 'node', 'go'):
        for value in ('../escaped/Evil', 'My Agent', '3Agent', 'None', ''):
            out = folder()
            request = agent(out / 'a', generator_type='a2c_inherited', agent_name=value, runtime=runtime)
            check(f'A2C-050: an A2C assistant for {runtime} cannot be called {value!r}', refusal(request) != '' and files(out) == {})
    # names with a hyphen or a dot are mapped to a class name; two names must not become one class
    r = generate(declared(folder(), agents=[{'name': 'RouterAgent', 'kind': 'deterministic',
                                             'reads': ['get-price', 'orders.get'], 'writes': ['pay.now']}],
                          workflow=None))
    run = pytest(r['project_root'])
    check('A2C-050: tools with a hyphen or a dot still work, and the generated tests pass', run.returncode == 0, run.stdout[-600:])
    out = folder()
    check('A2C-050: two tools that become the same class are refused', 'GetPrice' in refusal(declared(
        out, agents=[{'name': 'RouterAgent', 'reads': ['get-price', 'get_price']}], workflow=None)) and files(out) == {})
    out = folder()
    schema = {'type': 'object', 'properties': {'not a name': {'type': 'string'}}}
    r = generate(declared(out, agents=[{'name': 'RouterAgent', 'output_schema': schema}], workflow=None))
    run = pytest(r['project_root'])
    check('A2C-050: an answer field that is no Python name gets a safe one, and the generated tests pass (A2C-055)',
          run.returncode == 0, run.stdout[-600:])
    out, real = folder(), g2c_v12.files
    g2c_v12.files = lambda *a: {**real(*a), 'src/app/broken.py': 'def (:\n'}
    try:
        text = refusal(declared(out))
    finally:
        g2c_v12.files = real
    check('A2C-050: a declaration that gives invalid Python anywhere is refused before anything is written',
          'valid Python' in text and 'broken.py' in text and files(out) == {}, text)
    out = folder()
    try:
        E2AAbstractClassGenerator()._write_file(out / 'in', '../out.py', 'x')
        inside = False
    except ValueError:
        inside = True
    check('A2C-050: the writer refuses a path outside its root', inside and files(out) == {})
    source = g2c_java12.workflow_source(g2c_java12.normalize({'agents': ['A'], 'workflow': {'steps': [
        {'step': 's', 'route_by': 'x"y', 'agents': {'a"b': 'A'}}]}}), 'com.acme')
    check('A2C-050: Java route values are written as string literals', r'"x\"y"' in source and r'"a\"b"' in source, source)


def a2c_051_no_project():
    for runtime in ('python', 'java'):
        for name, change in (('several agents', {'workflow': None, 'governance': None}), ('a workflow', {'agents': ['RouterAgent'], 'governance': None,
                             'workflow': {'name': 'W', 'steps': [{'step': 's', 'agent': 'RouterAgent'}]}}),
                             ('governance', {'agents': ['RouterAgent'], 'workflow': None, 'governance': {'stages': ['approval']}})):
            out, store = folder(), InMemoryClaimStore()
            request = declared(out, runtime=runtime, **change)
            del request['scaffold']
            check(f'A2C-051: {runtime}: {name} without a scaffold: refused, and the scaffold is named',
                  'scaffold' in refusal(request, idempotency_store=store) and files(out) == {} and store._rec == {})
        r = generate(agent(folder(), runtime=runtime))
        check(f'A2C-051: {runtime}: one agent without a scaffold still works', r['success'] and len(r['generated_files']) == 1)


# ------------------------------------------------------------------ taking back
def a2c_035_compensate():
    out, store = folder(), InMemoryClaimStore()
    wf = DeveloperPlatformWorkflow({'idempotency_store': store})
    one, two, three = (assistant(out, f'{n}Assistant', n) for n in ('One', 'Two', 'Three'))
    r1, r2 = wf.generate(one), wf.generate(two)
    shared = [Path(r1['abstract_class_path']), Path(r1['e2a_abstract_class_path'])]
    check('A2C-035: a file with another user is kept', wf.compensate(two, r2)['removed'] is False and all(p.is_file() for p in shared))
    done = wf.compensate(one, r1)
    check('A2C-035: the last one, its creator, removes both files', len(done['removed_paths']) == 2 and not any(p.exists() for p in shared), done)
    r3 = wf.generate(three)
    check('A2C-035: the next order generates the foundation again', r3['success'] and all(p.is_file() for p in shared), r3.get('errors'))
    wf.compensate(three, r3)
    again = wf.generate(three)
    check('A2C-035: the same order can be ordered again too', again['success'] and all(p.is_file() for p in shared), again)

    shared[0].write_text(shared[0].read_text() + '\n# mine\n')
    done = wf.compensate(three, again)
    check('A2C-035: a file that somebody changed is kept and reported', shared[0].is_file() and list(done['kept']) == [str(shared[0])]
          and not shared[1].exists(), done)
    r = wf.generate(assistant(out, 'FourAssistant', 'Four'))
    check('A2C-035: the next order takes the changed file and generates the other', r['success'] and '# mine' in shared[0].read_text()
          and shared[1].is_file() and '# mine' in (Path(r['project_root']) / 'common/a2c_base.py').read_text(), r.get('errors'))

    out = folder()                                            # section 17.2 stays: only the creator removes
    wf = DeveloperPlatformWorkflow({'idempotency_store': InMemoryClaimStore()})
    a, b = assistant(out, 'AAssistant', 'Aa'), assistant(out, 'BAssistant', 'Bb')
    ra, rb = wf.generate(a), wf.generate(b)
    check('A2C-035: when the creator leaves first, nobody removes the files, and orders go on',
          not wf.compensate(a, ra)['removed'] and not wf.compensate(b, rb)['removed']
          and Path(ra['abstract_class_path']).is_file() and wf.generate(assistant(out, 'CAssistant', 'Cc'))['success'])

    class Bare:                                               # E2A's contract: claim, complete, fail
        def __init__(self):
            store = InMemoryClaimStore()
            self.claim, self.complete, self.fail = store.claim, store.complete, store.fail
    out = folder()
    wf = DeveloperPlatformWorkflow(artifact_registry=InMemoryArtifactRegistry())
    r = wf.generate(one | {'output_path': str(out)}, {'idempotency_store': Bare()})
    done = wf.compensate(one | {'output_path': str(out)}, r)
    check('A2C-035: a store that cannot free a claim keeps the files, and later orders work',
          done['removed'] is False and len(done['kept']) == 2 and wf.generate(
              two | {'output_path': str(out)}, wf._used_config)['success'], done)


# ------------------------------------------------------------------ A2C-100 to A2C-109
def a2c_100_same_order():
    """How an order arrives is not part of it; a claim of v1.20 or earlier still answers."""
    def doors(out, project='Disputes'):
        plain = agent(out, scaffold=scaffold(project))
        (out / 'scaffold.json').write_text(json.dumps({'scaffold': scaffold(project)}))
        (out / 'request.json').write_text(json.dumps({'generator': {k: v for k, v in plain.items() if k != 'scaffold'},
                                                      'scaffold': scaffold(project)}))
        return {'inline': plain, "with source 'inline'": agent(out, source='inline', scaffold=scaffold(project, source='inline')),
                'with a scaffold file': agent(out, scaffold={'source': 'json', 'config_path': str(out / 'scaffold.json')}),
                'from a file': {'generator_type': 'e2a_inherited', 'source': 'json', 'config_path': str(out / 'request.json')}}
    out, store = folder(), InMemoryClaimStore()
    built = {name: generate(request, idempotency_store=store) for name, request in doors(out).items()}
    check('A2C-100: one order through four doors is built once',
          [r['status'] for r in built.values()] == ['generated'] + ['replay'] * 3, {k: (v['status'], v.get('errors')) for k, v in built.items()})
    check('A2C-100: a changed order is still a conflict',
          generate(agent(out, scaffold=scaffold(license='MIT')), idempotency_store=store)['status'] == 'conflict')
    (out / 'scaffold.json').write_text(json.dumps({'scaffold': scaffold(license='MIT')}))
    check('A2C-100: and so is a changed scaffold file',
          generate(doors_file(out), idempotency_store=store)['status'] == 'conflict')

    for name in doors(folder()):
        out, store = folder(), InMemoryClaimStore()
        request = doors(out)[name]
        r = generate(request, idempotency_store=store)
        stored = dict(request)                          # what v1.20 put into the fingerprint
        if 'config_path' in stored:
            stored = {**doors(out)['inline'], 'source': 'inline', 'resolved_from': 'json'}
        stored.update(e2a_contract='1.2', abstract_class_source='package', package_name='e2a')
        key = f"t1:g2c:{r['generator_key']}"
        store._rec[key]['fp'] = fingerprint_of(stored)
        if 'config_path' in request.get('scaffold', {}):         # ... and into the key
            old = key.replace(':Disputes', ':DisputeAgentService')
            store._rec[old] = store._rec.pop(key)
        before, model = files(out), Model(GOOD)
        r = generate(request, idempotency_store=store, llm_service=model)
        check(f'A2C-100: an order {name} that an earlier version finished is replayed, not built again',
              r['status'] == 'replay' and model.calls == 0 and files(out) == before, (r['status'], r.get('errors')))
        if name == "with source 'inline'":
            r = generate(doors(out)['inline'], idempotency_store=store)
            check('A2C-100: also when it now comes through another door', r['status'] == 'replay', r.get('errors'))
        other = generate(dict(request, domain='freight'), idempotency_store=store)
        check(f'A2C-100: another order {name} is a conflict or a build of its own, never that replay',
              other['status'] != 'replay', other['status'])


def doors_file(out):
    return agent(out, scaffold={'source': 'json', 'config_path': str(out / 'scaffold.json')})


def a2c_101_answer_model():
    schema = {'type': 'object', 'required': ['intent'], 'properties': {'intent': {'enum': ['A', 'B']}}}
    out = folder()
    r = generate(agent(out / 'app', agents=[{'name': 'DisputeAgent', 'output_schema': schema}]))
    check('A2C-101: without a scaffold, the model of the answer is written beside the agent',
          r['success'] and sorted(files(out)) == ['app/.a2c/generated.json', 'app/dispute_agent.py', 'app/dispute_agent_output.py']
          and len(r['generated_files']) == 2, (r.get('errors'), sorted(files(out))))
    run = subprocess.run([sys.executable, '-c', 'from app.dispute_agent import DisputeAgent; print(DisputeAgent.agent_name)'],
                         cwd=out, capture_output=True, text=True, env={**os.environ, 'PYTHONPATH': os.pathsep.join(sys.path)})
    check('A2C-101: and the agent can be imported', run.stdout.strip() == 'DisputeAgent', run.stderr[-400:])
    mine = out / 'app/dispute_agent_output.py'
    mine.write_text(mine.read_text() + '\n# mine\n')
    r = generate(agent(out / 'app', agents=[{'name': 'DisputeAgent', 'output_schema': schema}]))
    check('A2C-101: a changed model is kept, as every changed file', r['status'] == 'conflict' and '# mine' in mine.read_text(), r)
    out = folder()
    check('A2C-101: a schema that cannot be written is refused before anything is written', 'oneOf' in refusal(agent(out, agents=[
        {'name': 'DisputeAgent', 'output_schema': {**schema, 'oneOf': []}}])) and files(out) == {})


def a2c_102_base_class():
    review = lambda t: GeneratorCriticAgent({'critic_type': 'e2a_inherited'}).review(t, {
        'agent_name': 'DisputeAgent', 'runtime': 'python', 'e2a_contract': '1.2'})
    for what, source in (('no base class', GOOD.replace('(BaseAgent)', '')), ('a dict as its base', GOOD.replace('(BaseAgent)', '(dict)')),
                         ('a base of its own that has none', 'class Mine:\n    pass\n\n\n' + GOOD.replace('(BaseAgent)', '(Mine)'))):
        out, model = folder(), Model(source)
        r = generate(agent(out), llm_service=model)
        check(f'A2C-102: a class with {what} is not written, and the model is told why', r['status'] == 'critic_threshold_not_met'
              and model.calls == 3 and files(out) == {} and 'base class' in r['errors'][0], r)
    for what, source in (('an alias', GOOD.replace('import BaseAgent', 'import BaseAgent as Base').replace('(BaseAgent)', '(Base)')),
                         ('the module', GOOD.replace('from e2a import BaseAgent', 'import e2a').replace('(BaseAgent)', '(e2a.BaseAgent)')),
                         ('a class between', GOOD.replace('class DisputeAgent(BaseAgent)', 'class Mine(BaseAgent):\n    pass\n\n\nclass DisputeAgent(Mine)'))):
        report = review(source)
        check(f'A2C-102: {what} is a base class', report['findings'] == [] and report['score'] == 1.0, report)
    text = g2c_java12.agent_source(g2c_java12.normalize({'agents': ['DisputeAgent']})['agents'][0], 'com.acme')
    java_review = lambda t: GeneratorCriticAgent({'critic_type': 'e2a_inherited'}).review(t, {
        'agent_name': 'DisputeAgent', 'runtime': 'java', 'e2a_contract': '1.2'})
    check('A2C-102: Java too', java_review(text)['findings'] == [] and java_review(text.replace(' extends BaseAgent', ''))['findings'])
    a2c = lambda t: GeneratorCriticAgent({'critic_type': 'a2c_inherited'}).review(t, {'agent_name': 'Team', 'runtime': 'python'})
    text = T.inherited('a2c_inherited', 'python', 'Team', 'from common.a2c_base import SDLCAssistantAgent', [])
    check('A2C-102: an A2C assistant must extend SDLCAssistantAgent', a2c(text)['findings'] == []
          and 'extends SDLCAssistantAgent' in a2c(text.replace('import SDLCAssistantAgent', 'import BaseAgent').replace(
              '(SDLCAssistantAgent)', '(BaseAgent)'))['findings'])


def a2c_103_every_value():
    def text(steps, agents):
        out = folder()
        return refusal(declared(out, agents=agents, workflow={'name': 'W', 'steps': steps})), files(out)
    model = lambda name, *values: {'name': name, 'output_schema': {'type': 'object', 'properties': {'intent': {'enum': list(values)}}}}
    route = lambda *values: {'step': 'act', 'route_by': 'intent', 'agents': {v: 'StatusAgent' for v in values}}
    first = {'step': 'route', 'agent': 'RouterAgent'}
    said, written = text([first, route('A')], [model('RouterAgent', 'A', 'B', 'C'), 'StatusAgent'])
    check('A2C-103: values without a route are refused by name, and nothing is written',
          "['B', 'C']" in said and 'intent' in said and written == {}, said)
    check('A2C-103: with a route for each value it is generated',
          text([first, route('A', 'B', 'C')], [model('RouterAgent', 'A', 'B', 'C'), 'StatusAgent'])[0] == '')
    later = {'step': 'again', 'agent': 'SecondAgent'}
    check('A2C-103: only the values that can arrive count: a later agent answers again',
          text([first, later, route('A')], [model('RouterAgent', 'A', 'B'), model('SecondAgent', 'A'), 'StatusAgent'])[0] == '')
    check('A2C-103: after a deterministic agent your code may have changed the value',
          text([first, later, route('A')], [model('RouterAgent', 'A', 'B'), {'name': 'SecondAgent', 'kind': 'deterministic'},
                                            'StatusAgent'])[0] == '')
    try:
        g2c_java12.normalize({'agents': [model('RouterAgent', 1, 2), 'StatusAgent'], 'workflow': {'steps': [first, route('1')]}})
        said = ''
    except ValueError as error:
        said = str(error)
    check('A2C-103: Java too, where a number is looked up as text', '[2]' in said, said)


def a2c_104_project_name():
    def built(out, sc, **extra):
        (out / 's.json').write_text(json.dumps({'scaffold': {'project_name': 'FromFile', 'platform': 'gcp', **sc}}))
        r = generate({**{k: v for k, v in agent(out).items() if k != 'platform'},
                      'scaffold': {'source': 'json', 'config_path': str(out / 's.json')}, **extra})
        return r, Path(r.get('project_root') or '/none').name
    out = folder()
    r, name = built(out, {})
    check('A2C-104: the project name of the scaffold file is used, for the key too', name == 'FromFile'
          and r['generator_key'].endswith(':FromFile') and (out / 'FromFile/src/from_file/agents/dispute_agent.py').is_file(), r)
    check('A2C-104: so is its platform', not (out / 'FromFile/src/from_file/lambda_entry.py').exists()
          and 'GCP_PROJECT_ID' in (out / 'FromFile/.env.example').read_text())
    out = folder()
    r, name = built(out, {'package_name': 'mine'}, platform='aws')
    check('A2C-104: an argument wins over the file', 'AWS_REGION' in (out / name / '.env.example').read_text(), r)
    out = folder()
    (out / 's.json').write_text('{}')
    r = generate(agent(out, scaffold={'source': 'json', 'config_path': str(out / 's.json'), 'project_name': 'Mine'}))
    check('A2C-104: a name in the request wins', Path(r['project_root']).name == 'Mine')
    out = folder()
    (out / 's.json').write_text('{}')
    r = generate(agent(out, scaffold={'source': 'json', 'config_path': str(out / 's.json')}))
    check('A2C-104: without any name the default stays', Path(r['project_root']).name == 'DisputeAgentService')
    r = generate(agent(folder(), scaffold={'source': 'json', 'config_path': '/no/such.json'}))
    check('A2C-104: a file that is not there is still reported', r['status'] == 'scaffold_failed' and 'such.json' in r['errors'][0], r)


def a2c_109_ignored():
    for name, change in (('agents', {'agents': ['RefundAssistant', 'Other']}),
                         ('agents', {'agents': [{'name': 'RefundAssistant', 'reads': ['get_price']}]}),
                         ('workflow', {'workflow': {'name': 'W', 'steps': [{'step': 's', 'agent': 'RefundAssistant'}]}}),
                         ('governance', {'governance': {'stages': ['approval']}})):
        out, store = folder(), InMemoryClaimStore()
        text = refusal(assistant(out, **change), idempotency_store=store)
        check(f'A2C-109: a2c_inherited refuses {change} and names the generator for it',
              name in text and "'e2a_inherited'" in text and files(out) == {} and store._rec == {}, text)
    check('A2C-109: a list with only its own name loses nothing', generate(assistant(folder(), agents=['RefundAssistant']))['success'])
    base = {'generator_type': 'a2c_abstract', 'runtime': 'python', 'tenant_id': 't1'}
    for name, change in (('a path to no file', {'abstract_class_path': '/no/e2a_base.py'}),
                         ('a source path to no file', {'abstract_class_path': '/no/e2a_base.py', 'abstract_class_source': 'path'}),
                         ('a source path without a path', {'abstract_class_source': 'path'})):
        out = folder()
        text = refusal({**base, 'output_path': str(out), **change})
        check(f'A2C-109: a2c_abstract refuses {name}', 'abstract_class_path' in text and files(out) == {}, text)


for test in [v for k, v in list(globals().items()) if k.startswith(('a2c_0', 'a2c_1'))]:
    section(test)
print(f'\n{len(failures)} failed, {passed} checks passed')
sys.exit(1 if failures else 0)
