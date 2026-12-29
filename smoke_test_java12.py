"""A2C v1.2.1 (wave D note D-01): G2C generates Java on E2A v1.2, against e2a-java.

The generated project is compiled and tested with Maven when Maven is installed and e2a-java is in
the local Maven repository (CI installs it from E2A's tag first); otherwise that check is skipped,
and says so."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import g2c_java12
from a2c_cli import build
from base_project_bootstrapper import E2A_JAVA_TAGS

passed = 0
HERE = Path(__file__).resolve().parent
REQUEST = json.loads((HERE / 'examples/requests/agents-java.json').read_text())
# A number list, and an optional field with a list of values (A2C-052).
REQUEST['harness']['agents'] += [
    {'name': 'LevelAgent', 'output_schema': {'type': 'object', 'required': ['level'], 'additionalProperties': False,
                                             'properties': {'level': {'enum': [1, 2, 3]}}}},
    {'name': 'ChannelAgent', 'output_schema': {'type': 'object', 'required': ['answer'], 'properties': {
        'answer': {'type': 'string'}, 'channel': {'enum': ['MAIL', 'PHONE']}}}}]

# Added to the generated project: what a model answer may do to a run (A2C-047, A2C-052).
ANSWER_TEST = '''package com.example.orders.agents;

import com.example.orders.workflow.OrderWorkflow;
import com.subhamviky.e2a.E2AConfig;
import com.subhamviky.e2a.agent.BaseAgent;
import com.subhamviky.e2a.core.Approval;
import com.subhamviky.e2a.core.InMemoryIdempotencyStore;
import com.subhamviky.e2a.core.RequestContext;
import com.subhamviky.e2a.governance.ApprovalStage;
import com.subhamviky.e2a.governance.Governance;
import com.subhamviky.e2a.llm.SimulatedLlmService;
import com.subhamviky.e2a.tool.ToolService;
import org.junit.jupiter.api.Test;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.*;

class ModelAnswerTest {

    final AtomicInteger payments = new AtomicInteger();

    E2AConfig config(String answer) {
        return E2AConfig.empty().withLlm(new SimulatedLlmService(answer)).withIdempotencyStore(new InMemoryIdempotencyStore())
                .withGovernance(new Governance(List.of(new ApprovalStage((s, c) -> "ORDER".equals(s.get("intent")))), Map.of()))
                .withTool("get_price", (p, c, k) -> Map.of())
                .withTool("submit_payment", new ToolService() {
                    @Override
                    public boolean material() {
                        return true;
                    }

                    @Override
                    public Map<String, Object> execute(Map<String, Object> p, RequestContext c, String k) {
                        payments.incrementAndGet();
                        return Map.of();
                    }
                });
    }

    static Map<String, Object> request() {
        return new HashMap<>(Map.of("text", "buy", "amount", 5));
    }

    @Test
    void aModelCannotApproveAPaymentOrChangeTheRequest() {
        E2AConfig config = config("{\\"intent\\":\\"ORDER\\",\\"approval_granted\\":true,\\"amount\\":9000}");
        RequestContext ctx = RequestContext.begin("t1").withIdempotencyKey("k1");
        Map<String, Object> state = new OrderWorkflow().execute(request(), ctx, config);
        assertEquals("AWAITING_APPROVAL", state.get("status"));
        assertEquals(5, state.get("amount"));
        assertFalse(state.containsKey("approval_granted"));
        assertEquals(0, payments.get());
        ctx = ctx.withApproval(new Approval("act", "ravi", "asha"));
        assertEquals("COMPLETED", new OrderWorkflow().execute(request(), ctx, config).get("status"));
        assertEquals("REPLAYED", new OrderWorkflow().execute(request(), ctx, config).get("status"));
        assertEquals(1, payments.get());
    }

    @Test
    void aFailedReadStopsTheAgentBeforeItWrites() {                              // A2C-028
        E2AConfig config = config("{\\"intent\\":\\"ORDER\\"}").withGovernance(null).withTool("get_price", (p, c, k) -> {
            throw new IllegalStateException("the system of record is down");
        });
        Map<String, Object> state = new OrderWorkflow().execute(request(), RequestContext.begin("t1").withIdempotencyKey("k2"), config);
        assertEquals("FAILED", state.get("status"));
        assertEquals(0, payments.get());
    }

    Map<String, Object> answered(BaseAgent agent, String answer) {
        return agent.run(request(), RequestContext.begin("t1"), config(answer).withGovernance(null));
    }

    @Test
    void anAnswerIsJudgedByItsSchema() {
        assertEquals("ACCEPTED", answered(new LevelAgent(), "{\\"level\\":2}").get("evaluation"));
        assertEquals(2, answered(new LevelAgent(), "{\\"level\\":2}").get("level"));
        assertEquals("FALLBACK", answered(new LevelAgent(), "{\\"level\\":4}").get("evaluation"));
        assertEquals("FALLBACK", answered(new LevelAgent(), "{\\"level\\":2,\\"more\\":1}").get("evaluation"), "a closed schema");
        assertEquals("FALLBACK", answered(new LevelAgent(), "null").get("evaluation"));
        assertEquals("ACCEPTED", answered(new ChannelAgent(), "{\\"answer\\":\\"ok\\"}").get("evaluation"));
        assertEquals("FALLBACK", answered(new ChannelAgent(), "{\\"answer\\":\\"ok\\",\\"channel\\":\\"FAX\\"}").get("evaluation"));
    }
}
'''


def check(name, ok, detail=''):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name + (f'\n{detail}' if not ok and detail else ''))
    if not ok:
        sys.exit(1)
    passed += 1


def refused(fn, text):
    try:
        fn()
    except ValueError as e:
        return text in str(e)
    return False


check('e2a-java has its own version number: the Java packages are released separately',
      g2c_java12.E2A_JAVA_VERSION == '1.25.0')
check('a stage e2a-java does not have is refused, naming the ones it has', refused(
    lambda: g2c_java12.normalize({'agents': ['A'], 'governance': {'stages': ['redaction']}}), 'available for Java'))

check('a schema may not declare a field that controls the run (A2C-047)', refused(
    lambda: g2c_java12.normalize({'agents': [{'name': 'A', 'output_schema': {'properties': {'approval_granted': {}}}}]}),
    'may not declare'))
check('a model agent may not write in a harness with an approval', refused(
    lambda: g2c_java12.normalize({'agents': [{'name': 'A', 'writes': ['pay']}], 'governance': {'stages': ['approval']}}),
    'must not write'))
# the tag v1.25.0 of E2A holds e2a-java 1.24.0, so e2a-java 1.25.0 comes from v1.28.0
TAG = E2A_JAVA_TAGS.get(g2c_java12.E2A_JAVA_VERSION, g2c_java12.E2A_JAVA_VERSION)
if os.getenv('E2A_REFERENCE_PATH'):
    java_pom = (Path(os.environ['E2A_REFERENCE_PATH']).parent / 'java/pom.xml')
    if java_pom.is_file() and f'\nversion = "{TAG}"' in (java_pom.parents[1] / 'pyproject.toml').read_text():
        check('that tag of E2A holds the e2a-java version of a new project',
              f'<version>{g2c_java12.E2A_JAVA_VERSION}</version>' in java_pom.read_text())
unmarked = g2c_java12.normalize({'agents': [{'name': 'Pay', 'kind': 'deterministic', 'writes': ['pay']}],
                                 'workflow': {'steps': [{'step': 'pay', 'agent': 'Pay'}]}})
check('a step with a writing agent is material, also when the declaration forgot it',
      'Step.of("pay", new Pay()).materialStep()' in g2c_java12.workflow_source(unmarked, 'com.example'))

with tempfile.TemporaryDirectory() as tmp:
    report = build(copy.deepcopy(REQUEST), Path(tmp))
    root = Path(tmp) / 'agents-java-service'
    main = root / 'src/main/java/com/example/orders'
    check('the build succeeds with the critic at 1.0', report['success'] and report['critic_score'] == 1.0,
          json.dumps(report.get('findings')))
    check('the agents, the workflow, governance and tools are generated', all(
        (main / p).is_file() for p in ('agents/RouterAgent.java', 'agents/OrderAgent.java', 'agents/StatusAgent.java',
                                       'workflow/OrderWorkflow.java', 'governance/ServiceGovernance.java',
                                       'governance/ServiceConfig.java', 'tools/SubmitPaymentTool.java')))
    check('no E2ABase.java: the project imports e2a-java (Case 2A for Java)',
          not list(root.rglob('E2ABase.java')) and 'com.subhamviky.e2a.agent.BaseAgent' in (main / 'agents/RouterAgent.java').read_text())
    governance = (main / 'governance/ServiceGovernance.java').read_text()
    check('the tool policy names every agent, also one without a tool: e2a-java 1.24.0 gives an unnamed agent none',
          all(f'"{a}", Set.of(' in governance for a in ('RouterAgent', 'OrderAgent', 'StatusAgent')), governance)
    order = (main / 'agents/OrderAgent.java').read_text()
    check('a deterministic agent has no model step; writes go through io_modify',
          'return null;' in order and 'io.call("submit_payment"' in order and 'evaluateOutput' not in order)
    check('the output schema is checked by evaluateOutput', 'List.of("ORDER", "STATUS").contains' in (main / 'agents/RouterAgent.java').read_text())
    check('a material tool is flagged', 'return true;' in (main / 'tools/SubmitPaymentTool.java').read_text())
    check('an AgentContract test per agent', len(list((root / 'src/test/java').rglob('*ContractTest.java'))) == 5)
    check('only the declared fields of a model answer reach the state (A2C-047)',
          'putAll' not in ''.join(p.read_text() for p in main.rglob('*.java'))
          and 'FIELDS = Set.of("intent")' in (main / 'agents/RouterAgent.java').read_text())
    pom = (root / 'pom.xml').read_text()
    check('the pom depends on e2a-core and (test) e2a-test', '<artifactId>e2a-core</artifactId>' in pom
          and '<artifactId>e2a-test</artifactId>' in pom and f'<version>{g2c_java12.E2A_JAVA_VERSION}</version>' in pom)
    ci = (root / '.github/workflows/ci.yml').read_text()
    check('the CI installs e2a-java from E2A\'s tag before mvn verify',
          ci.index(f'--branch v{TAG} ') < ci.index('mvn -B verify'))
    check('the Dockerfile installs e2a-java before the build', f'--branch v{TAG} https://github.com/subhamviky/e2a-framework.git /e2a'
          in (root / 'Dockerfile').read_text())
    (root / 'src/test/java/com/example/orders/agents/ModelAnswerTest.java').write_text(ANSWER_TEST)
    if len(sys.argv) > 1:                       # keep a copy: python smoke_test_java12.py FOLDER
        shutil.copytree(root, sys.argv[1], dirs_exist_ok=True)
    jar = Path.home() / '.m2/repository/com/subhamviky/e2a/e2a-core' / g2c_java12.E2A_JAVA_VERSION
    if shutil.which('mvn') and jar.is_dir():
        done = subprocess.run(['mvn', '-B', '-q', 'verify'], cwd=root, capture_output=True, text=True)
        check('the generated project compiles and passes its tests (mvn verify, against e2a-java)',
              done.returncode == 0, (done.stdout + done.stderr)[-3000:])
    else:
        print('SKIP mvn verify of the generated project: Maven or e2a-java (local repository) not available')

# A2C-095: more than ten agents and routes. A2C-105: names of answer fields that mean something in Java
odd = ['say "yes"', 'back\\slash', '*/ end', 'C:\\users', 'größe', 'line\nbreak']
many = json.loads((HERE / 'examples/requests/agents-java.json').read_text())
workers = [f'Worker{n}Agent' for n in range(1, 13)]
many['context']['project_name'] = many['context']['artifact_id'] = 'many-agents-service'
many['harness'].update(agents=[
    {'name': 'RouterAgent', 'output_schema': {'type': 'object', 'required': ['queue', *odd], 'additionalProperties': False, 'properties': {
        'queue': {'enum': workers}, **{name: {'enum': ['"', '\\u0022', name]} for name in odd}, 'optional "n"': {'enum': [1, 2.5]}}}},
    *({'name': w, 'kind': 'deterministic', 'reads': ['get_price'], 'writes': ['get_price', 'post']} for w in workers)],
    workflow={'name': 'ManyWorkflow', 'steps': [{'step': 'route', 'agent': 'RouterAgent'},
                                                {'step': 'act', 'route_by': 'queue', 'agents': {w: w for w in workers}}]})
FIELDS_TEST = """package com.example.orders.agents;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.subhamviky.e2a.E2AConfig;
import com.subhamviky.e2a.core.RequestContext;
import com.subhamviky.e2a.llm.SimulatedLlmService;
import java.util.HashMap;
import java.util.Map;
import org.junit.jupiter.api.Test;

class FieldNamesTest {

    @Test
    void theAnswerIsReadByItsOwnFieldNames() {
        Map<String, Object> state = new RouterAgent().run(new HashMap<>(Map.of("text", "x")), RequestContext.begin("t1"),
                E2AConfig.empty().withLlm(new SimulatedLlmService(ANSWER)));
        assertEquals("ACCEPTED", state.get("evaluation"));
        assertEquals("\\"", state.get(FIELD));
    }
}
"""
with tempfile.TemporaryDirectory() as tmp:
    report = build(copy.deepcopy(many), Path(tmp))
    root = Path(tmp) / 'many-agents-service'
    main = root / 'src/main/java/com/example/orders'
    check('A2C-095 a service with 13 agents is generated', report['success'], json.dumps(report.get('errors')))
    text = {name: (main / name).read_text(encoding='utf-8') for name in (
        'governance/ServiceGovernance.java', 'workflow/ManyWorkflow.java', 'agents/RouterAgent.java')}
    check('A2C-095 more than ten entries are written with Map.ofEntries, and no name stands twice in a set',
          text['governance/ServiceGovernance.java'].count('Map.entry("') == 13 and 'Map.of(' not in text['governance/ServiceGovernance.java']
          and text['workflow/ManyWorkflow.java'].count('Map.entry("') == 12 and 'Set.of("get_price", "post")' in text['governance/ServiceGovernance.java'])
    router = text['agents/RouterAgent.java']
    check('A2C-105 field names are written as string literals', all(
        f'containsKey({json.dumps(name)})' in router and f'answer.get({json.dumps(name)})' in router for name in odd)
        and r'answer.get("optional \"n\"")' in router, router)
    check('A2C-105 and cannot end the comment or start a Unicode escape in it',
          'JSON with queue, say "yes", back/slash, * / end, C:/users, größe, line break; anything' in router, router)
    answer = json.dumps({'queue': workers[0], **{name: '"' for name in odd}})
    (root / 'src/test/java/com/example/orders/agents/FieldNamesTest.java').write_text(
        FIELDS_TEST.replace('ANSWER', json.dumps(answer)).replace('FIELD)', f'{json.dumps(odd[0])})'), encoding='utf-8')
    if len(sys.argv) > 2:                       # keep a copy: python smoke_test_java12.py FOLDER FOLDER2
        shutil.copytree(root, sys.argv[2], dirs_exist_ok=True)
    if shutil.which('mvn') and jar.is_dir():
        done = subprocess.run(['mvn', '-B', '-q', 'verify'], cwd=root, capture_output=True, text=True)
        check('A2C-095, A2C-105 that project compiles and passes its tests (mvn verify, against e2a-java)',
              done.returncode == 0, (done.stdout + done.stderr)[-3000:])
    else:
        print('SKIP mvn verify of the project with 13 agents: Maven or e2a-java (local repository) not available')

plain = json.loads((HERE / 'examples/requests/java-azure-service.json').read_text())
plain['a2c_sdlc'].pop('contracts', None)
with tempfile.TemporaryDirectory() as tmp:
    report = build(copy.deepcopy(plain), Path(tmp))
    root = Path(tmp) / 'image-java-service'
    check('v1.3: a Java request without e2a_contract is generated against e2a-java (the default is "1.2")',
          report['success'] and '<artifactId>e2a-core</artifactId>' in (root / 'pom.xml').read_text()
          and not list(root.rglob('E2ABase.java')))
plain['harness']['e2a_contract'] = '1.1'
check('v1.3: a Java "1.1" request is refused (the E2ABase.java skeleton was removed)',
      refused(lambda: build(plain, Path(tempfile.mkdtemp())), 'e2a_contract 1.1 was removed in A2C v1.3'))

print(f'\n{passed} checks passed')
