"""One broken gateway rule fails G2C's quality gate, whatever the score (A2C-020)."""
import copy
import logging
import tempfile
from pathlib import Path

import generator_templates as T
from a2c_concurrency import InMemoryClaimStore
from generator_critic_agent import GeneratorCriticAgent
from generator_factory import GeneratorFactory

logging.disable(logging.CRITICAL)
ok = 0


def check(name, cond):
    global ok
    assert cond, name
    ok += 1
    print('PASS', name)


class Model:
    """Replays answers; the last one is repeated."""
    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    async def process_inference(self, messages, **kwargs):
        self.prompts.append(messages[-1]['content'])
        return {'status': 'SUCCESS', 'text': self.answers[min(len(self.prompts), len(self.answers)) - 1]}


def request(kind='e2a_inherited', runtime='python', **extra):
    return {'generator_type': kind, 'runtime': runtime, 'agent_name': 'Refund', 'tenant_id': 't1',
            'output_path': str(Path(tempfile.mkdtemp()) / 'out'), **extra}


def run(req, *answers, **config):
    model, store = Model(*answers), InMemoryClaimStore()
    result = GeneratorFactory.create(req).generate(copy.deepcopy(req), {'llm_service': model, 'idempotency_store': store,
                                                                        **config})
    return result, model, store


def template(kind, runtime='python'):
    req = request(kind, runtime)
    result = GeneratorFactory.create(req).generate(copy.deepcopy(req), {})
    return Path(result['generated_files'][-1]).read_text(encoding='utf-8')


GOOD = template('e2a_inherited')
FAULTS = {
    'vendor import': 'import openai\n' + GOOD,
    'direct vendor call': GOOD + '\n\nasync def ask(client):\n    return await client.chat.completions.create(model="m")\n',
    'direct bedrock client': GOOD + '\n\ndef ask(session):\n    return session.client("bedrock-runtime")\n',
    'own semaphore': 'import asyncio\n' + GOOD + '\n\nLIMIT = asyncio.Semaphore(4)\n',
    'own rate limiter': GOOD + '\n\nLIMIT = RateLimiter(10)\n',
    '_validate_state': GOOD + '\n\ndef _validate_state(state):\n    return state\n',
}
for name, source in FAULTS.items():
    req = request()
    result, model, store = run(req, source, GOOD)
    check(f'{name}: a second attempt is made, and it is told why',
          result['success'] and len(model.prompts) == 2 and result['critic_report']['attempts'] == 2
          and GeneratorCriticAgent().concurrency_findings(source)[0] in model.prompts[1])
    req = request()
    result, model, store = run(req, source)
    check(f'{name}: after three attempts nothing is written, and the error names the rule',
          result['status'] == 'critic_threshold_not_met' and len(model.prompts) == 3
          and not Path(req['output_path']).exists() and 'gateway rule' in result['errors'][0]
          and GeneratorCriticAgent().concurrency_findings(source)[0] in result['errors'][0])

result, model, _ = run(request(), FAULTS['vendor import'], min_critic_score=0.5)
check('a lower min_critic_score does not let a gateway finding pass', not result['success'])
result, model, _ = run(request(), GOOD)
check('clean code passes at the first attempt', result['success'] and len(model.prompts) == 1)
result, model, _ = run(request('e2a_abstract'), 'import openai\n' + T.e2a_abstract('python'))
check('the rule holds for the abstract classes too', not result['success'] and len(model.prompts) == 3)

# a rule that is only mentioned is not broken: this would now fail the gate, not just cost points
critic = GeneratorCriticAgent()
MENTIONS = {
    'python': '"""No RateLimiter here.\n\nimport openai is not allowed.\n"""\n# asyncio.Semaphore belongs to the gateway\n'
              'class A:\n    """Never call invoke_model( yourself."""\n    x = 1  # bedrock-runtime\n',
    'java': '/** No RateLimiter here. */\nclass A { // bedrock-runtime\n  String u = "http://x"; /* TokenBucket */ }\n',
    'node': '// no RateLimiter\nclass A { u = "http://x"; /* bedrock-runtime */ }\n',
    'go': '// no RateLimiter\ntype A struct { /* bedrock-runtime */ }\n',
}
for runtime, source in MENTIONS.items():
    check(f'{runtime}: a comment about a rule is not a finding', critic.concurrency_findings(source, runtime) == [])
for runtime, source in {
        'python': 'x = 1  # fine\ny = "a # b"; L = RateLimiter(1)\nc = s.client("bedrock-runtime")\n',
        'java': 'class A { String u = "http://x"; RateLimiter r; String s = "bedrock-runtime"; }\n'}.items():
    check(f'{runtime}: code and strings beside a comment sign are still read',
          len(critic.concurrency_findings(source, runtime)) == 2)
check('source that cannot be read as Python is checked as plain text',
      len(critic.concurrency_findings('def broken(:\n  "unclosed\nimport openai\n')) == 1)
for kind, runtime in (('e2a_abstract', 'python'), ('a2c_abstract', 'python'), ('e2a_abstract', 'java'),
                      ('e2a_abstract', 'node'), ('e2a_abstract', 'go'), ('a2c_inherited', 'python')):
    check(f'{kind} {runtime}: our own template breaks no gateway rule',
          critic.concurrency_findings(template(kind, runtime), runtime) == [])

print(f'{ok} checks passed')
