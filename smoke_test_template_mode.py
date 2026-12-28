"""Smoke test for A2C v1.1.0 to v1.1.2: G2C Java fix + compile-checking critic, P0 starter
files, the A2C template LLM and the `aidlc-build` CLI (Python and Java).
Needs e2a-framework installed (pip install) or E2A_REFERENCE_PATH set.
Run: python smoke_test_template_mode.py"""
import json
import re
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if os.getenv('E2A_REFERENCE_PATH'):
    sys.path.insert(0, os.environ['E2A_REFERENCE_PATH'])
logging.disable(logging.CRITICAL)

import generator_templates as T                                   # noqa: E402
from a2c_cli import build                                          # noqa: E402
from a2c_template_llm import build_template_llm, class_prefix, project_slug  # noqa: E402
from base_project_bootstrapper import ProjectBootstrapperFactory   # noqa: E402
from generator_critic_agent import GeneratorCriticAgent           # noqa: E402

ok = 0


def check(name, cond):
    global ok
    assert cond, name
    ok += 1
    print('PASS', name)


# ---- naming helpers
check('project_slug', project_slug('HelloLedgerService') == 'hello-ledger-service')
check('class_prefix', class_prefix('hello-ledger-service') == 'HelloLedgerService')

# ---- G2C Java: hooks match between base and subclass; the critic compiles
tmp = Path(tempfile.mkdtemp())
base = tmp / 'E2ABase.java'
base.write_text(T.e2a_abstract('java', 'com.acme.common'))
il = T.import_line('e2a_inherited', 'java', 'path', None, 'com.acme.common')
agent = T.inherited('e2a_inherited', 'java', 'PayAgent', il, package='com.acme.service')
check('java base declares camelCase hooks', 'protected abstract Object buildMessages' in base.read_text())
check('java subclass implements every hook', all(f'Object {h}(' in agent for h in T.java_hooks('e2a_inherited')))
critic = GeneratorCriticAgent({'critic_type': 'e2a_inherited'})
req = {'runtime': 'java', 'agent_name': 'PayAgent', 'abstract_class_path': str(base)}
if shutil.which('javac'):
    report = critic.review(agent, req)
    check('critic: generated java compiles and scores 1.0', report['score'] == 1.0 and 'compiles' in report['passed'])
    broken = agent.replace('protected Object fallback', 'protected Object fallbackX')
    report = critic.review(broken, req)
    check('critic: java that does not compile scores 0.0', report['score'] == 0.0
          and report['missing'][0].startswith('java compile error'))
else:
    print('SKIP java compile checks (no javac on PATH)')

# ---- P0 starters
out = Path(tempfile.mkdtemp())
py = {'source': 'inline', 'runtime': 'python', 'build_tool': 'poetry', 'platform': 'gcp',
      'project_name': 'Demo', 'package_name': 'demo', 'project_type': 'fastapi_microservice',
      'output_path': str(out), 'dependencies': ['uvicorn[standard]>=0.30',
                                                 'e2a-framework @ git+https://github.com/x/e2a.git@v1.1.0']}
r = ProjectBootstrapperFactory.create(py).bootstrap(py)
root = Path(r['project_root'])
check('P0 python: main.py, test, CI, devcontainer, compose',
      all((root / f).is_file() for f in ('src/demo/main.py', 'tests/test_health.py', '.github/workflows/ci.yml',
                                         '.devcontainer/devcontainer.json', 'docker-compose.yml')))
manifest = (root / 'pyproject.toml').read_text()
check('P0 python: constraints and extras kept', '"uvicorn" = { version = ">=0.30", extras = ["standard"] }' in manifest)
check('P0 python: git dependency becomes a Poetry git source',
      '"e2a-framework" = { git = "https://github.com/x/e2a.git", tag = "v1.1.0" }' in manifest)
check('P0 python: fastapi added for a fastapi_microservice', '"fastapi" = ">=0.111"' in manifest)
check('P0 python: Dockerfile installs without the root package and without curl',
      '--no-root' in (root / 'Dockerfile').read_text() and 'curl' not in (root / 'Dockerfile').read_text())
check('P0 python: the venv is built at the path it runs from (/app/.venv), so its scripts find their interpreter',
      'WORKDIR /build' not in (root / 'Dockerfile').read_text()
      and 'COPY --from=builder /app/.venv /app/.venv' in (root / 'Dockerfile').read_text())
check('P0 python: no hard-coded author', 'authors = []' in manifest and '@' not in manifest.split('authors')[1].split('\n')[0])
custom = dict(py, project_name='Custom', package_name='custom', authors=['Ada Lovelace <ada@example.org>'], port=8100,
              include_paths=['policies', 'knowledge'], platform='aws')
r = ProjectBootstrapperFactory.create(custom).bootstrap(custom)
croot = Path(r['project_root'])
docker = (croot / 'Dockerfile').read_text()
check('P0 python: authors come from the request', 'authors = ["Ada Lovelace <ada@example.org>"]' in (croot / 'pyproject.toml').read_text())
check('P0 python: one port for EXPOSE, health check and uvicorn',
      'EXPOSE 8100' in docker and 'localhost:8100/health' in docker and '"--port", "8100"' in docker and '8000' not in docker)
check('P0 python: .env.example and make run use the requested port (A2C-004)',
      'APP_PORT=8100' in (croot / '.env.example').read_text().splitlines()
      and '--port 8100' in (croot / 'Makefile').read_text())
check('P0 python: no generated file still names the default port (A2C-004)',
      not [str(f) for f in croot.rglob('*') if f.is_file() and '8000' in f.read_text(encoding='utf-8')])
check('P0 python: without a port, .env.example and make run keep 8000',
      'APP_PORT=8000' in (root / '.env.example').read_text().splitlines()
      and '--port 8000' in (root / 'Makefile').read_text())
check('P0 python: include_paths are copied into the image',
      'COPY policies/ /app/policies/' in docker and 'COPY knowledge/ /app/knowledge/' in docker)
check('P0 python on aws: lambda_entry.py with Mangum, and mangum is a dependency',
      'Mangum(app' in (croot / 'src/custom/lambda_entry.py').read_text()
      and '"mangum"' in (croot / 'pyproject.toml').read_text())
jv = {'source': 'inline', 'runtime': 'java', 'build_tool': 'maven', 'platform': 'azure',
      'project_name': 'Ledger', 'group_id': 'com.acme', 'artifact_id': 'ledger', 'project_type': 'spring_boot',
      'output_path': str(out), 'dependencies': ['web', 'actuator']}
r = ProjectBootstrapperFactory.create(jv).bootstrap(jv)
root = Path(r['project_root'])
check('P0 java: Application, tests, CI, devcontainer',
      all((root / f).is_file() for f in ('src/main/java/com/acme/Application.java',
                                         'src/test/java/com/acme/ApplicationTests.java',
                                         'src/test/java/com/acme/HealthEndpointTests.java',
                                         '.github/workflows/ci.yml', '.devcontainer/devcontainer.json')))
skip = dict(py, project_name='NoStarter', package_name='nostarter', include_starter=False)
r = ProjectBootstrapperFactory.create(skip).bootstrap(skip)
check('P0: include_starter=False keeps the v1.0 output', not (Path(r['project_root']) / 'src/nostarter/main.py').exists())

# ---- v1.13.1 (A2C-005): one port in every Java file
def java_files(project_name, **changes):
    result = ProjectBootstrapperFactory.create(jv).bootstrap(dict(jv, project_name=project_name, **changes))
    folder = Path(result['project_root'])
    return {f.relative_to(folder).as_posix(): f.read_text(encoding='utf-8') for f in folder.rglob('*') if f.is_file()}


files = java_files('PortDemo', port=9090)
check('P0 java: the requested port is in application.yml, docker-compose, the dev container and the Dockerfile',
      '  port: 9090\n' in files['src/main/resources/application.yml'] and '"9090:9090"' in files['docker-compose.yml']
      and json.loads(files['.devcontainer/devcontainer.json'])['forwardPorts'] == [9090]
      and 'EXPOSE 9090' in files['Dockerfile'])
left = [f for f, text in files.items() if '8080' in text]
check(f'P0 java: no generated file still says 8080 {left}', not left)
files = java_files('PortDefault')
check('P0 java: without a port it is still 8080', '  port: 8080\n' in files['src/main/resources/application.yml']
      and '"8080:8080"' in files['docker-compose.yml'])

# ---- v1.12.3 (A2C-003): a name is a name, never a path
def refused(request, **changes):
    box = Path(tempfile.mkdtemp())
    result = ProjectBootstrapperFactory.create(request).bootstrap(dict(request, output_path=str(box / 'out'), **changes))
    return result['success'] is False and bool(result['errors']) and list(box.iterdir()) == []


BAD_NAMES = ['../escape', '..', '.', '', 'a/b', 'a\\b', 'x/../../y', '/tmp/a2c-escape', 'demo\n', 'my project', None, 7]
for label, base in (('python', py), ('java', jv)):
    bad = [n for n in BAD_NAMES if not refused(base, project_name=n)]
    check(f'P0 {label}: a project_name that is not a plain name is refused before any folder is created {bad}', not bad)
bad = [n for n in ('../../../escape', '/tmp/a2c-escape', 'a/b', 'a.b', '') if not refused(py, package_name=n)]
check(f'P0 python: a package_name that is not a plain name is refused before any folder is created {bad}', not bad)
box = Path(tempfile.mkdtemp())
(box / 'out').mkdir()
(box / 'elsewhere').mkdir()
(box / 'out' / 'Linked').symlink_to(box / 'elsewhere', target_is_directory=True)
r = ProjectBootstrapperFactory.create(py).bootstrap(dict(py, project_name='Linked', output_path=str(box / 'out')))
check('P0: a project folder that resolves outside the output folder is refused',
      r['success'] is False and list((box / 'elsewhere').iterdir()) == [])
r = ProjectBootstrapperFactory.create(py).bootstrap(dict(py, project_name='ledger-Service_2', output_path=str(box / 'out')))
check('P0: letters, digits, "-" and "_" stay allowed', r['success'] and (box / 'out/ledger-Service_2/pyproject.toml').is_file())

# ---- template LLM routes every role
llm = build_template_llm()
check('template LLM registers G2C and A2C rules',
      {'g2c:e2a_inherited', 'a2c:iac', 'a2c:cicd', 'a2c:critic', 'a2c:codegen'} <= set(llm.rule_names()))

# ---- aidlc-build: Python and Java
for name, request in (
        ('python', {'tenant_id': 't1',
                    'context': {'source': 'inline', 'project_name': 'py-svc', 'package_name': 'py_svc',
                                'runtime': 'python', 'build_tool': 'poetry', 'platform': 'gcp',
                                'project_type': 'fastapi_microservice'},
                    'harness': {'generator_type': 'e2a_inherited', 'agent_name': 'DemoAgent',
                                'abstract_class_source': 'package', 'package_name': 'e2a_base'},
                    'prompt': {'user_prompt': 'demo'},
                    'a2c_sdlc': {'enabled': True, 'project_type': 'FastAPI Microservice',
                                 'target_cloud': 'gcp', 'mandatory_nfrs': ['Audit']}}),
        ('java', {'tenant_id': 't1',
                  'context': {'source': 'inline', 'project_name': 'java-svc', 'runtime': 'java',
                              'build_tool': 'maven', 'platform': 'azure', 'project_type': 'spring_boot',
                              'group_id': 'com.acme.demo', 'artifact_id': 'java-svc',
                              'dependencies': ['web', 'actuator']},
                  'harness': {'generator_type': 'e2a_inherited', 'agent_name': 'DemoAgent',
                              'abstract_class_source': 'generate'},
                  'prompt': {'user_prompt': 'demo'},
                  'a2c_sdlc': {'enabled': True, 'project_type': 'Spring Boot',
                               'target_cloud': 'azure', 'mandatory_nfrs': ['Audit']}})):
    workdir = Path(tempfile.mkdtemp())
    report = build(json.loads(json.dumps(request)), workdir)
    check(f'aidlc-build {name}: E2A_VERIFIED with critic 1.0',
          report['success'] and report['phase_reached'] == 'E2A_VERIFIED' and report['critic_score'] == 1.0)
    root = Path(report['project_root'])
    check(f'aidlc-build {name}: infra, tests, delivery workflow, spec, build report',
          all((root / f).is_file() for f in ('infra/main.tf', '.github/workflows/a2c-ci.yml',
                                             'docs/a2c/spec.md', 'docs/aidlc/build-report.json'))
          and any((root / 'infra' / 'tests').glob('*.tftest.hcl')))
    check(f'aidlc-build {name}: simulated LLM usage recorded', report['llm_usage']['calls'] >= 7)
    tf = (root / 'infra' / 'main.tf').read_text()
    port = '8000' if name == 'python' else '8080'
    check(f'aidlc-build {name}: Terraform container_port equals the Dockerfile port ({port})',
          f'default     = {port}' in tf and f'EXPOSE {port}' in (root / 'Dockerfile').read_text())
    delivery = (root / '.github' / 'workflows' / 'a2c-ci.yml').read_text()
    check(f'v1.6.2 aidlc-build {name}: the image scanner is pinned to a tag that exists (trivy-action tags carry a v)',
          re.search(r'aquasecurity/trivy-action@v\d+\.\d+\.\d+\b', delivery) is not None)

# ---- aidlc-build on AWS: the Lambda handler points at the generated entry module
aws_request = {'tenant_id': 't1',
               'context': {'source': 'inline', 'project_name': 'aws-svc', 'package_name': 'aws_svc',
                           'runtime': 'python', 'build_tool': 'poetry', 'platform': 'aws',
                           'project_type': 'fastapi_microservice'},
               'harness': {'generator_type': 'e2a_inherited', 'agent_name': 'DemoAgent',
                           'abstract_class_source': 'package', 'package_name': 'e2a_base'},
               'prompt': {'user_prompt': 'demo'},
               'a2c_sdlc': {'enabled': True, 'project_type': 'FastAPI Microservice',
                            'target_cloud': 'aws', 'mandatory_nfrs': ['Audit']}}
report = build(json.loads(json.dumps(aws_request)), Path(tempfile.mkdtemp()))
aws_root = Path(report['project_root'])
check('aidlc-build aws: lambda_handler default is the generated lambda_entry.handler',
      report['success'] and 'default     = "aws_svc.lambda_entry.handler"' in (aws_root / 'infra/main.tf').read_text()
      and (aws_root / 'src/aws_svc/lambda_entry.py').is_file())
check('A2C gcp template: max instances is a variable',
      'max_instance_count = var.max_instances' in __import__('a2c_assets').read_template('terraform/gcp.tf'))
# the plans are checked by terraform test in CI (job "declarations"); here only that each part is there
gcp = re.sub(r' +', ' ', __import__('a2c_assets').read_template('terraform/gcp.tf'))
check('A2C-078 gcp: dead letters have a subscription, Pub/Sub may move them, and an alert watches them',
      all(part in gcp for part in ('resource "google_pubsub_subscription" "dlq"', 'topic = google_pubsub_topic.dlq.id',
                                   'resource "google_monitoring_alert_policy" "dead_letters"', 'ttl = ""'))
      and re.search(r'topic = google_pubsub_topic.dlq.id\n role = "roles/pubsub.publisher"\n member = local.pubsub_agent', gcp)
      and re.search(r'subscription = google_pubsub_subscription.events.id\n role = "roles/pubsub.subscriber"\n '
                    r'member = local.pubsub_agent', gcp))
aws = re.sub(r' +', ' ', __import__('a2c_assets').read_template('terraform/aws.tf'))
check('A2C-079 aws: the visibility timeout is six times the timeout of the function',
      'visibility_timeout_seconds = 6 * local.lambda_timeout_seconds' in aws
      and '\n timeout = local.lambda_timeout_seconds' in aws)

# ---- A2C-077: every route on AWS asks for a login (the refusals themselves are proved by terraform test in CI)
def blocks(text, kind):
    """{address: text} of the resources of one kind."""
    return dict(re.findall(rf'(?ms)^resource "{kind}" "(\w+)" {{\n(.*?)^}}$', text))


def routes_without_login(text):
    return [name for name, body in blocks(text, 'aws_apigatewayv2_route').items()
            if 'authorization_type = var.local_tests_without_login ? "NONE" : "JWT"' not in body
            or 'authorizer_id = var.local_tests_without_login ? null : aws_apigatewayv2_authorizer.jwt.id' not in body]


def variables(text):
    return dict(re.findall(r'(?ms)^variable "(\w+)" {\n(.*?)^}$', text))


aws_tf = re.sub(r' +', ' ', (aws_root / 'infra/main.tf').read_text())
check('A2C-077 aws: every route asks for a token', blocks(aws_tf, 'aws_apigatewayv2_route')
      and not routes_without_login(aws_tf))
check('A2C-077 aws: this check finds a route without a login', routes_without_login(
    aws_tf + '\nresource "aws_apigatewayv2_route" "open" {\n route_key = "GET /open"\n}\n') == ['open'])
check('A2C-077 aws: issuer and audience have no default and are checked', all(
    'default' not in variables(aws_tf).get(name, 'default') and 'validation {' in variables(aws_tf)[name]
    for name in ('jwt_issuer', 'jwt_audience')))
issuer_rule = re.compile(json.loads('"' + re.search(r'regex\("(.+?)", var.jwt_issuer', aws_tf).group(1) + '"'))
check('A2C-077 aws: the rule for the issuer', all(issuer_rule.search(good) for good in (
          'https://login.example.com', 'https://cognito-idp.eu-west-1.amazonaws.com/eu-west-1_x'))
      and not any(issuer_rule.search(bad) for bad in ('', ' ', 'https://', 'http://login.example.com', 'login.example.com',
                                                      'https://a b.example.com', 'https://login.example.com?x=1')))
check('A2C-077 aws: the exception for local tests is off, and only for the environment "local"',
      'default = false' in variables(aws_tf)['local_tests_without_login']
      and 'condition = !var.local_tests_without_login || var.environment == "local"' in aws_tf)
aws_tests = (aws_root / 'infra/tests/aws.tftest.hcl').read_text()
check('A2C-077 aws: terraform test covers the route, both refusals and the exception',
      'aws_apigatewayv2_route.proxy.authorization_type == "JWT"' in aws_tests and all(
          f'expect_failures = [{address}]' in aws_tests
          for address in ('var.jwt_issuer', 'var.jwt_audience', 'aws_apigatewayv2_route.proxy')) and '{{' not in aws_tests)


# ---- A2C-080: the state is remote, the deploy job stops without it, and the rollback claims nothing
def step(workflow, name):
    """The shell script of one step."""
    body = workflow.split(f'- name: {name}', 1)[1].split('        run: |\n', 1)[1]
    lines = []
    for line in body.split('\n'):
        if line.strip() and not line.startswith(' ' * 10):
            break
        lines.append(line[10:])
    return '\n'.join(lines)


def run_step(script, folder, **env):
    done = subprocess.run(['bash', '--noprofile', '--norc', '-eo', 'pipefail', '-c', script], cwd=folder,
                          env={'PATH': os.environ['PATH'], **env}, capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


ROLLBACK = 'Rollback (placeholder, it rolls nothing back)'
CHECK = 'The settings are there, and the state is not lost with this runner'
for cloud, backend, settings in (
        ('aws', 's3', ('TF_STATE_BUCKET', 'TF_STATE_REGION', 'JWT_ISSUER', 'JWT_AUDIENCE')),
        ('gcp', 'gcs', ('TF_STATE_BUCKET', 'GCP_PROJECT_ID')),
        ('azure', 'azurerm', ('TF_STATE_STORAGE_ACCOUNT', 'TF_STATE_CONTAINER', 'AZURE_SUBSCRIPTION_ID'))):
    request = json.loads(json.dumps(aws_request))
    request['context'].update(platform=cloud, project_name=f'state-{cloud}')
    request['a2c_sdlc']['target_cloud'] = cloud
    report = build(request, Path(tempfile.mkdtemp()))
    root = Path(report['project_root'])
    flow, infra = (root / '.github/workflows/a2c-ci.yml').read_text(), root / 'infra'
    check(f'A2C-080 {cloud}: a remote backend without values in the file', report['success'] and re.search(
        rf'(?m)^  backend "{backend}" {{', (infra / 'main.tf').read_text()) and '{{' not in flow.replace('${{', ''))
    main = re.sub(r' +', ' ', (infra / 'main.tf').read_text())
    if cloud == 'azure':
        opened = variables(main).get('public_without_login', '')
        check('A2C-091 azure: the service has no public address unless public_without_login is set', re.findall(
            r'external_enabled = (.+)', main) == ['var.public_without_login'] and 'type = bool' in opened and 'default = false' in opened)
        tests = (infra / 'tests/azure.tftest.hcl').read_text()
        check('A2C-091 azure: terraform test covers both', all(
            f'condition     = {no}azurerm_container_app.app.ingress[0].external_enabled' in tests for no in ('', '!')) and '{{' not in tests)
    if cloud == 'gcp':
        check('A2C-091 gcp: Cloud Run asks for a login, because nobody is made an anonymous caller', not re.search(
            r'allUsers|allAuthenticatedUsers|invoker_iam_disabled|no-invoker-iam-check', main))
    everything = dict.fromkeys(settings, 'x')
    check(f'A2C-080 {cloud}: the deploy job goes on when everything is set', run_step(step(flow, CHECK), infra, **everything)[0] == 0)
    for name in settings:
        code, said = run_step(step(flow, CHECK), infra, **{**everything, name: ''})
        check(f'A2C-080 {cloud}: the deploy job stops without {name}, and names it',
              code == 1 and f'first: {name}\n' in said and f'{name}: ${{{{ vars.{name} }}}}' in flow)
    main = (infra / 'main.tf').read_text()
    (infra / 'main.tf').write_text(main.replace(f'backend "{backend}"', '# none'))
    code, said = run_step(step(flow, CHECK), infra, **everything)
    check(f'A2C-080 {cloud}: a main.tf without a backend (yours, after an upgrade) is not deployed', code == 1 and backend in said)
    fake = infra / 'bin'
    fake.mkdir()
    (fake / 'terraform').write_text('#!/bin/sh\necho "terraform $*"\n')
    (fake / 'terraform').chmod(0o755)
    code, said = run_step(step(flow, 'Deploy'), infra, **{**everything, 'PATH': f'{fake}:{os.environ["PATH"]}'})
    init = said.split('\n')[0]
    check(f'A2C-080 {cloud}: init gets the place of the state, one per project and environment', code == 0
          and init.startswith('terraform init -input=false -backend-config=') and f'state-{cloud}/dev' in init
          and all('=x' in part for part in init.split('-backend-config=')[1:] if f'state-{cloud}' not in part)
          and 'terraform apply -auto-approve -input=false -lock-timeout=5m' in said)
    code, said = run_step(step(flow, ROLLBACK), infra)
    check(f'A2C-080 {cloud}: the rollback step says that nothing was rolled back', code == 1 and 'nothing was rolled back' in said)
    check(f'A2C-080 {cloud}: the tests need no state', 'terraform init -backend=false -input=false' in flow)
standalone = __import__('a2c_assets').read_template('ci/delivery-standalone.yml')
code, said = run_step(step(standalone, ROLLBACK), HERE)
check('A2C-080 standalone: the same rollback step, and no Terraform', code == 1 and 'nothing was rolled back' in said
      and 'TF_STATE' not in standalone)

# ---- Phase C has teeth: a planted secret fails the build
workdir = Path(tempfile.mkdtemp())
planted = workdir / 'leaky-svc'
(planted / 'src').mkdir(parents=True)
(planted / 'src' / 'settings.py').write_text('API = "sk-ant-' + 'a' * 30 + '"\n')
request = {'tenant_id': 't1',
           'context': {'source': 'inline', 'project_name': 'leaky-svc', 'package_name': 'leaky_svc',
                       'runtime': 'python', 'build_tool': 'poetry', 'platform': 'aws',
                       'project_type': 'fastapi_microservice'},
           'harness': {'generator_type': 'e2a_inherited', 'agent_name': 'LeakAgent',
                       'abstract_class_source': 'package', 'package_name': 'e2a_base'},
           'prompt': {'user_prompt': 'demo'},
           'a2c_sdlc': {'enabled': True, 'project_type': 'FastAPI Microservice', 'target_cloud': 'aws'}}
report = build(request, workdir)
check('Phase C: a secret in the project fails verification',
      not report['success'] and any('secret scan' in f for f in report['findings']))

print(f'\n{ok} checks passed')
