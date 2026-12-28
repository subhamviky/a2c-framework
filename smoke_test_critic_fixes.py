"""The A2C critic and the generated observability module (A2C-038, 043, 044, 045, 046).

An unknown requirement is named as not checked; a score outside 0 to 1 and Python that does not
compile never pass; a misspelled order is refused; the log says why an operation failed and every
job has its own correlation id. The model is a scripted test double, no network.
Run: python smoke_test_critic_fixes.py"""
import importlib.util
import io
import json
import logging
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import a2c_cli                                                                      # noqa: E402
from a2c_base import (MANDATORY_NFRS, CodeCriticAgent, SDLCAgentChain, SDLCWorkflow,
                      nfr_pattern_report)                                           # noqa: E402
from a2c_template_llm import build_template_llm                                     # noqa: E402
from e2a_inmemory_adapters import InMemoryIdempotencyStore                          # noqa: E402
from e2a_simulated_llm import SimulatedRule, system_contains                        # noqa: E402

logging.disable(logging.ERROR)
passed = 0


def check(name, ok, detail=''):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name + (f'\n{detail}' if not ok and detail else ''))
    if not ok:
        sys.exit(1)
    passed += 1


ROLES = {'critic': 'senior architect', 'nfr': 'ONLY the NFR module', 'observability': 'ONLY the observability module'}


def model(**answers):
    """Template mode, with the answers of some roles replaced; the last answer of a role repeats."""
    llm = build_template_llm()
    for role, texts in answers.items():
        queue = list(texts)
        llm._rules.insert(0, SimulatedRule(role, system_contains(ROLES[role]),
                                           lambda m, ctx, q=queue: q.pop(0) if len(q) > 1 else q[0]))
    return llm


def run(llm, root, language='python', nfrs=(), **config):
    cfg = {'llm_service': llm, 'idempotency_store': InMemoryIdempotencyStore(), **config}
    return SDLCWorkflow(config=cfg).execute(
        {'project_name': 'Svc', 'project_type': 'FastAPI Microservice', 'mandatory_nfrs': list(nfrs),
         'context': f'Mandatory NFRs: {[*MANDATORY_NFRS, *nfrs]}', 'target_cloud': 'aws', 'language': language, 'tenant_id': 't1', 'project_root': str(root)}, cfg)


def files(root):
    return [p for p in Path(root).rglob('*') if p.is_file()]


# ---- A2C-038: a requirement without a pattern is named, not passed over in silence
report = nfr_pattern_report('x = 1', ['Audit', 'Encryption', 'HealthCheck'])
check('the pattern report names what it did not check',
      report.get('not_checked') == ['Audit', 'Encryption'] and report['missing'] == ['HealthCheck'])
with tempfile.TemporaryDirectory() as tmp:
    r = run(model(), tmp, nfrs=['Audit'])
    check('the critic report names an unknown requirement as not checked',
          r['status'] == 'GENERATED' and r['critic_report'].get('not_checked') == ['Audit']
          and 'Audit' not in r['critic_report']['passed'], json.dumps(r.get('critic_report')))
with tempfile.TemporaryDirectory() as tmp:
    request = json.loads((HERE / 'examples' / 'requests' / 'python-gcp-service.json').read_text(encoding='utf-8'))
    request['a2c_sdlc']['mandatory_nfrs'] = ['Audit', 'Idempotency']
    (Path(tmp) / 'request.json').write_text(json.dumps(request))
    out = io.StringIO()
    with redirect_stdout(out):
        code = a2c_cli.main(['--request', f'{tmp}/request.json', '--output', f'{tmp}/out'])
    saved = json.loads(next(Path(tmp, 'out').rglob('build-report.json')).read_text(encoding='utf-8'))
    logging.disable(logging.ERROR)
    check('aidlc-build says so in its output and in the build report',
          code == 0 and json.loads(out.getvalue()).get('nfrs_not_checked') == ['Audit']
          and saved.get('nfrs_not_checked') == ['Audit'])

# ---- A2C-044: only a score from 0 to 1 is a score
for score in ('40', '1.01', '-0.5', 'NaN', 'Infinity', 'true', '"high"', 'null'):
    with tempfile.TemporaryDirectory() as tmp:
        r = run(model(critic=[f'{{"score": {score}, "missing": ["x"]}}']), tmp)
        check(f'a review score of {score} does not pass, and nothing is written',
              r['status'] == 'CRITIC_THRESHOLD_NOT_MET' and r['critic_report']['score'] == 0.0 and not files(tmp),
              json.dumps(r.get('critic_report')))
for answer in ('[1.0]', '{"score": 1.0, "missing": null}', '{"score": 1, "missing": []}'):
    state = {'generated_nfr_module': 'import retry', 'mandatory_nfrs': ['RetryWithBackoff']}
    try:
        score = CodeCriticAgent()._evaluate_output({'text': answer}, state, None)
    except (AttributeError, TypeError) as error:
        score = repr(error)
    check(f'the review {answer} is read without an error', score == (0.0 if answer.startswith('[') else 1.0))

# ---- A2C-045: Python that does not compile never passes
BROKEN = 'import tenacity, pybreaker\nclaim(\ndef idempotent_retry_circuit(:\n    pass\n'
with tempfile.TemporaryDirectory() as tmp:
    r = run(model(nfr=[BROKEN], critic=['{"score": 1.0, "missing": []}']), tmp)
    check('a syntax error in the NFR module does not pass and is named',
          r['status'] == 'CRITIC_THRESHOLD_NOT_MET' and r['critic_report']['score'] == 0.0 and not files(tmp)
          and any('generated_nfr_module: Python syntax error' in m for m in r['critic_report']['missing']),
          json.dumps(r.get('critic_report')))
with tempfile.TemporaryDirectory() as tmp:
    good = run(model(), tmp)['generated_observability']
for text, name in ((BROKEN, 'a syntax error'), ('return 1\n' + good, 'code that parses but does not compile')):
    with tempfile.TemporaryDirectory() as tmp:
        llm = model(observability=[text, good], critic=['{"score": 1.0, "missing": []}'])
        r = run(llm, tmp)
        check(f'{name} in the observability module: that module is generated again, then the run passes',
              r['status'] == 'GENERATED' and r['critic_report']['regenerations'] == 1
              and sum(c['rule'] == 'observability' for c in llm.calls) == 2, json.dumps(r.get('critic_report')))
java = nfr_pattern_report('public class S { // retry\n  Retry retry = Retry.of("x"); }', ['RetryWithBackoff'], 'java')
check('Java keeps the text search', java['method'] == 'pattern' and java['score'] == 1.0)
check('a future import in the second module is not an error of the joined text',
      CodeCriticAgent()._evaluate_output({'text': '{"score": 1.0}'}, {
          'generated_observability': 'x = 1', 'mandatory_nfrs': ['RetryWithBackoff'],
          'generated_nfr_module': 'from __future__ import annotations\nimport retry'}, None) == 1.0)

# ---- A2C-046: a misspelled order is refused before the first model call
with tempfile.TemporaryDirectory() as tmp:
    llm = model()
    r = run(llm, tmp, a2c_sequence='nfrfirst')
    check('an unknown a2c_sequence is refused before the first model call',
          llm.calls == [] and r.get('status') != 'GENERATED' and not files(tmp)
          and any('nfrfirst' in e and 'topology' in e for e in r['errors']), json.dumps(r.get('errors')))
    try:
        SDLCAgentChain({}).run({}, {'a2c_sequence': 'nfr-first'})
        refused = False
    except ValueError:
        refused = True
    check('the chain on its own refuses it too', refused)
    llm = model()
    check('both known orders still run', run(llm, tmp + '/a', a2c_sequence='topology')['status'] == 'GENERATED'
          and len(llm.calls) == 5 and run(model(), tmp + '/b', a2c_sequence='nfr_first')['status'] == 'GENERATED')
    store, cfg = InMemoryIdempotencyStore(), {}
    r = run(model(), tmp + '/c', a2c_sequence='nfrfirst', idempotency_store=store)
    r = run(model(), tmp + '/c', idempotency_store=store)
    check('the same request runs once the setting is right', r['status'] == 'GENERATED', json.dumps(r.get('errors')))

# ---- A2C-043: the generated observability module
logging.disable(logging.NOTSET)
with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / 'observability.py').write_text(good, encoding='utf-8')
    spec = importlib.util.spec_from_file_location('generated_observability', Path(tmp) / 'observability.py')
    obs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obs)
out = io.StringIO()
handler = logging.StreamHandler(out)
handler.setFormatter(obs.JsonFormatter())
obs.logger.handlers, obs.logger.propagate = [handler], False
obs.logger.setLevel('INFO')
try:
    with obs.traced('post') as first:
        with obs.traced('ledger') as inner:
            raise RuntimeError('ledger slow')
except RuntimeError:
    pass
lines = [json.loads(line) for line in out.getvalue().splitlines()]
errors = [line for line in lines if line['message'] == 'operation failed']
check('a failed operation is logged with the type and the text of the error',
      len(errors) == 2 and all(e.get('error') == {'type': 'RuntimeError', 'message': 'ledger slow'} for e in errors))
check('nested operations share one correlation id, also in every log line',
      first == inner and {line['correlation_id'] for line in lines} == {first})
with obs.traced('post') as second:
    pass
check('the next job gets its own id, and none is left behind', second != first and obs.correlation_id.get() == '')
token = obs.correlation_id.set('from-the-request')
with obs.traced('post') as given:
    pass
check('an id that the request brought is kept', given == obs.correlation_id.get() == 'from-the-request')
obs.correlation_id.reset(token)
LIMIT = getattr(obs, 'MAX_SAMPLES', 1000)
for n in range(LIMIT + 500):
    obs.metrics.observe('many', float(n))
check('the latency samples are bounded, and the newest ones count',
      len(obs.metrics.latencies_ms['many']) == LIMIT and obs.metrics.p95('many') > LIMIT)

# ---- template mode has no container for AWS, so Java there is refused also without aidlc-build
root = Path(tempfile.mkdtemp())
state = run(build_template_llm(), root, language='java')
check('SDLCWorkflow called directly: Java on AWS is refused, not given the Terraform of a Python function',
      state['status'] == 'AGENT_FAILED' and 'Java service on aws' in str(state['errors']) and files(root) == [], state.get('errors'))
check('Python on AWS still works', run(build_template_llm(), Path(tempfile.mkdtemp()))['status'] == 'GENERATED')

print(f'\n{passed} checks passed')
