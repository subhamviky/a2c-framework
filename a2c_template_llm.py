"""a2c_template_llm.py — A2C/G2C template mode through the E2A LLM boundary.

build_template_llm() returns an E2A SimulatedLLMService whose rules answer
every G2C generator prompt and every A2C SDLC agent prompt with a curated,
deterministic artifact:

  G2C  E2A abstract / A2C abstract / inherited class  -> generator_templates
  A2C  RequirementsAgent  -> specification (Markdown)
       IaCAgent           -> templates/terraform/<cloud>.tf (standalone: this agent does not run)
       CICDAgent          -> templates/ci/delivery.yml (standalone: delivery-standalone.yml)
       CodeGenAgent       -> templates/code/<language>/{observability,nfr,service}
       CodeCriticAgent    -> JSON score from the deterministic NFR pattern check

Nothing else changes: the generators and agents still call
config['llm_service'], so permits, quotas, DLP, critics and idempotency run
exactly as they would in front of a hosted model. Replacing the service with
a real provider adapter switches A2C to model-generated artifacts.
"""
import ast
import functools
import json
import re
from typing import Dict, List, Optional

import generator_templates as T
from a2c_assets import read_template
from a2c_base import MANDATORY_NFRS, nfr_pattern_report
from a2c_convention import parse_convention
from a2c_settings import normalize as normalize_settings, terraform as settings_terraform
from e2a_simulated_llm import SimulatedLLMService, system_contains

CODE_FILES = {'python': {'observability': 'observability.py', 'nfr': 'nfr.py', 'business': 'service.py'},
              'java': {'observability': 'Observability.java', 'nfr': 'NfrSupport.java',
                       'business': 'Service.java'}}


# ------------------------------------------------------------------ naming
def project_slug(name: str) -> str:
    """'SettlementEngine' -> 'settlement-engine' (cloud resource prefix)."""
    s = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '-', name.strip())
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-') or 'service'


def class_prefix(name: str) -> str:
    """'settlement-engine' / 'SettlementEngine' -> 'SettlementEngine'."""
    parts = re.split(r'[^A-Za-z0-9]+', name.strip())
    return ''.join(p[:1].upper() + p[1:] for p in parts if p) or 'App'


def code_artifact_paths(language: str, project_name: str, package_name: str = None,
                        group_id: str = None) -> Dict[str, str]:
    """Where A2C writes code inside a P0 scaffold, so it is part of the build:
    Python under src/<package>/generated/, Java under <group_id>.generated."""
    if language == 'java' and group_id:
        base = f"src/main/java/{group_id.replace('.', '/')}/generated"
        return {'generated_observability': f'{base}/Observability.java',
                'generated_nfr_module': f'{base}/NfrSupport.java'}
    if language == 'python' and package_name:
        base = f'src/{package_name}/generated'
        return {'generated_observability': f'{base}/observability.py',
                'generated_nfr_module': f'{base}/nfr.py',
                'generated_nfr_tests': 'tests/test_nfr_contract.py'}
    return {}


# ----------------------------------------------------------------- helpers
def _system(messages) -> str:
    return '\n'.join(str(m.get('content', '')) for m in messages if m.get('role') == 'system')


def _user(messages) -> str:
    users = [m for m in messages if m.get('role') == 'user']
    return str(users[-1].get('content', '')) if users else ''


def _find(pattern: str, text: str, default: Optional[str] = None) -> Optional[str]:
    m = re.search(pattern, text)
    return m.group(1).strip() if m else default


SETTINGS_PLACEHOLDERS = ('settings_variables', 'settings_env', 'settings_resources', 'settings_secret_arns',
                         'settings_test_variables', 'settings_test_asserts')


def _render(template: str, values: Dict[str, str]) -> str:
    for key, value in values.items():
        template = template.replace('{{' + key + '}}', value)
    return template


def _values(project: str, cloud: str = 'aws', java_package: str = None, port: int = 8080,
            python_package: str = None) -> Dict[str, str]:
    return {'project': project, 'project_slug': project_slug(project),
            'class_prefix': class_prefix(project), 'cloud': cloud,
            'java_package': java_package or 'com.example.generated',
            'port': str(port),
            'lambda_handler': f'{python_package}.lambda_entry.handler' if python_package else 'app.handler',
            # v1.2 (A-3): app settings; empty unless the request declares some
            **{k: '' for k in SETTINGS_PLACEHOLDERS}}


# A2C-080: per cloud, the Terraform backend, its -backend-config arguments and the repository variables
# that the deploy job needs: {variable: (what it is, the name Terraform reads, or None)}
_STATE = {'TF_STATE_BUCKET': ('bucket of the Terraform state', None)}
DEPLOY = {
    'aws': ('s3', ('bucket=$TF_STATE_BUCKET', 'key={slug}/dev/terraform.tfstate', 'region=$TF_STATE_REGION'),
            {**_STATE, 'TF_STATE_REGION': ('region of that bucket', None),
             'JWT_ISSUER': ("https address of the callers' token issuer", 'TF_VAR_jwt_issuer'),
             'JWT_AUDIENCE': ('accepted audiences as a list: ["client-id"]', 'TF_VAR_jwt_audience')}),
    'gcp': ('gcs', ('bucket=$TF_STATE_BUCKET', 'prefix={slug}/dev'),
            {**_STATE, 'GCP_PROJECT_ID': ('project to deploy to', 'TF_VAR_project_id')}),
    'azure': ('azurerm', ('storage_account_name=$TF_STATE_STORAGE_ACCOUNT', 'container_name=$TF_STATE_CONTAINER',
                          'key={slug}/dev/terraform.tfstate'),
              {'TF_STATE_STORAGE_ACCOUNT': ('storage account of the Terraform state', None),
               'TF_STATE_CONTAINER': ('blob container of the Terraform state', None),
               'AZURE_SUBSCRIPTION_ID': ('subscription to deploy to', 'TF_VAR_subscription_id')}),
}


def _deploy_values(project: str, cloud: str) -> Dict[str, str]:
    backend, arguments, variables = DEPLOY[cloud]
    width = max(map(len, variables))
    return {
        'state_backend': backend, 'deploy_names': ' '.join(variables),
        'deploy_variables': ''.join(f'#   {name.ljust(width)}  {what}\n' for name, (what, _) in variables.items()),
        'deploy_check_env': ''.join(f'          {name}: ${{{{ vars.{name} }}}}\n' for name in variables),
        'deploy_env': ''.join(f'          {read or name}: ${{{{ vars.{name} }}}}\n'
                              for name, (_, read) in variables.items()),
        'state_init': ' \\\n'.join(f'            -backend-config="{a.format(slug=project_slug(project))}"'
                                  for a in arguments) + '\n'}


def _facts(messages) -> Dict[str, object]:
    """v1.18.0 (A2C-058): the declared project, cloud and NFRs, from the agent's own instruction. The user's
    text is in another message, so a sentence such as 'Project: ...' in it is never taken for a fact."""
    return json.loads(_find(r'(?m)^Declared facts: (\{.*\})$', _system(messages), '{}'))


def _java_package(user: str) -> Optional[str]:
    """The line that aidlc-build writes last in the context, not one in the user's own text above it."""
    lines = re.findall(r'(?m)^Java package: (\S+)(?=\Z|\n\nSpecification:\n|\n\nThe previous version failed review)', user)
    return lines[-1] if lines else None


def _nfrs_from(text: str) -> List[str]:
    """NFR names listed after 'Mandatory NFRs:' or 'Required NFRs:'."""
    raw = _find(r'(?:Mandatory|Required) NFRs:\s*(.+)', text, '')
    if raw.startswith('['):
        try:
            return [str(n) for n in ast.literal_eval(raw)]
        except (ValueError, SyntaxError):
            pass
    return [n.strip() for n in raw.split(',') if n.strip()]


# ------------------------------------------------------------- G2C rules
def _g2c_e2a_abstract(messages, ctx):
    runtime = _find(r'for runtime (\w+)', _user(messages), 'python')
    return T.e2a_abstract(runtime)


def _g2c_a2c_abstract(messages, ctx):
    runtime = _find(r'for runtime (\w+)', _user(messages), 'python')
    return T.a2c_abstract(runtime)


def _g2c_inherited(kind):
    def respond(messages, ctx):
        user = _user(messages)
        declaration = _find(r'Agent declaration: (\{.*\})', user)
        if declaration and _find(r'for runtime (\w+)', user, 'python') == 'java':   # D-01: e2a-java
            import g2c_java12
            return g2c_java12.agent_source(json.loads(declaration), _find(r'Java package: (\S+)', user, 'com.example'))
        if declaration:                         # v1.2 (G-3): the E2A v1.2 contract, from the declaration
            import g2c_v12
            return g2c_v12.agent_source(json.loads(declaration), '')
        agent = _find(r'Generate class (\w+)', user, 'GeneratedAgent')
        runtime = _find(r'for runtime (\w+)', user, 'python')
        import_line = _find(r'Import line: (.+)', user, '')
        package = _find(r'Java package: (\S+)', user)
        # G2C writes this line after the user's text, so the last one counts
        nfrs = _nfrs_from(user[max(user.rfind('Mandatory NFRs:'), 0):]) if kind == 'a2c_inherited' else None
        return T.inherited(kind, runtime, agent, import_line, nfrs, package=package)
    return respond


# ------------------------------------------------------------- A2C rules
def _a2c_spec(messages, ctx):
    user, facts = _user(messages), _facts(messages)
    project = facts.get('project') or _find(r'Project: ([^;\n]+)', user, 'the service')
    context = _find(r'Project context: (.+)', user, '')
    nfrs = list(dict.fromkeys((facts.get('mandatory_nfrs') or _nfrs_from(user)) + MANDATORY_NFRS))
    rows = '\n'.join(f'| {n} | {_MECHANISM.get(n, "Enforced in the NFR module and verified by tests")} |'
                     for n in nfrs)
    return f"""# {project} — specification (A2C RequirementsAgent)

## Context
{context}

## Clean Architecture layer map
| Layer | Responsibility | Location |
|---|---|---|
| Data model | Request/response DTOs and events | models / domain |
| Interface contract | Ports for stores, queues and tools | services (interfaces) |
| Service layer | Domain logic behind one public entry point | services |
| Exposure layer | HTTP routes and queue handlers | routers / controller |

## Mandatory NFRs and their enforcing mechanism
| NFR | Mechanism |
|---|---|
{rows}

## E2A class mapping
| E2A class | Use in this service |
|---|---|
| BaseAgent / BaseWorkflow | Agentic steps, when the service reasons with a model |
| BaseToolService | Every outbound integration (REST or MCP) |
| BaseIdempotencyStore | Claim per request_id before any material effect |
| BaseObservability | Structured logs, traces, metrics, SLO evidence |
"""


_MECHANISM = {
    'Idempotency': 'Atomic claim per (tenant, request_id) before the material effect; replay returns the stored result',
    'Observability': 'JSON logs with correlation id, operation timing, counters, p95 SLO check',
    'CircuitBreaker': 'Breaker per dependency; open circuit fails fast',
    'RetryWithBackoff': 'Bounded retries with jittered exponential backoff and a retry budget',
    'HealthCheck': 'Liveness endpoint used by the container platform',
    'GracefulShutdown': 'SIGTERM stops intake and drains in-flight work',
    'TransactionalOutbox': 'State change and outbound event committed in one transaction; a sweeper publishes',
    'SagaCompensation': 'Each saga step has an idempotent compensating action',
    'Audit': 'Every material decision is recorded with its evidence',
    'DeadLetterQueue': 'Poison messages move to a DLQ after bounded redelivery',
}


def _a2c_iac(messages, ctx):
    system = _system(messages)
    project = _find(r'Generate Terraform for (.+?) on (?:\w+):', system, 'service')
    cloud = _find(r'Generate Terraform for .+? on (\w+):', system, '').lower()
    if cloud not in ('aws', 'gcp', 'azure'):
        raise ValueError(f'there is no Terraform template for the cloud {cloud!r}')
    language = _find(r'(?m)^Language: (\w+)$', system, 'python').capitalize()
    if cloud == 'aws' and language != 'Python':
        raise ValueError(f'a {language} service on aws is not available yet: the AWS template runs a Python Lambda function, '
                         'not a container. Use gcp or azure, or standalone and your own Terraform')
    port = int(_find(r'Service port: (\d+)', system, '8080'))           # v1.1.2: the P0 port
    package = _find(r'Python package: (\w+)', system)
    settings = normalize_settings(json.loads(_find(r'App settings: (\[.*\])', system, '[]')))
    values = dict(_values(project, cloud, port=port, python_package=package), **settings_terraform(cloud, settings))
    return _render(read_template(f'terraform/{cloud}.tf'), values)


def _a2c_cicd(messages, ctx):
    user, facts = _user(messages), _facts(messages)
    project = facts.get('project') or _find(r'Project: ([^;\n]+)', user, 'service')
    cloud = facts.get('cloud') or _find(r'Cloud: (\w+)', user, 'aws')
    template = 'ci/delivery-standalone.yml' if cloud == 'standalone' else 'ci/delivery.yml'
    values = _values(project, cloud)
    if cloud != 'standalone':
        if cloud.lower() not in DEPLOY:
            raise ValueError(f'there is no delivery workflow for the cloud {cloud!r}')
        values.update(_deploy_values(project, cloud.lower()))
    return _render(read_template(template), values)


# ADR 0012: in a project with a convention the retry settings travel as one frozen dataclass, not as seven parameters
_RETRY_POLICY = (
    ('import signal\nimport time\nfrom collections.abc import Callable\n',
     'import signal\nimport time\nfrom collections.abc import Callable\nfrom dataclasses import dataclass\n'),
    ('# the newer form def name[T](...)',
     '@dataclass(frozen=True)\nclass RetryPolicy:\n'
     '    """How call_with_resilience retries. Retrying is opt-in: `idempotent` says repeating the action is safe."""\n'
     '    budget: RetryBudget | None = None\n    retries: int = 3\n    base_delay: float = 0.05\n'
     '    idempotent: bool = False\n    sleep: Callable[[float], None] = time.sleep\n\n\n'
     '# the newer form def name[T](...)'),
    ("""                         budget: RetryBudget | None = None, retries: int = 3,
                         base_delay: float = 0.05, *, idempotent: bool = False,
                         sleep: Callable[[float], None] = time.sleep) -> T:""",
     """                         policy: RetryPolicy | None = None) -> T:"""),
    ('    Safe by contract:', '    The retry policy holds the settings. Safe by contract:'),
    ('    budget = budget or RetryBudget()\n', '    policy = policy or RetryPolicy()\n    budget = policy.budget or RetryBudget()\n'),
    ('if not idempotent or not is_retryable(error) or attempt > retries \\',
     'if not policy.idempotent or not is_retryable(error) or attempt > policy.retries \\'),
    ('sleep(base_delay * ', 'policy.sleep(policy.base_delay * '),
)


def _with_retry_policy(module: str, parameter: str) -> str:
    for old, new in _RETRY_POLICY:
        if module.count(old) != 1:
            raise ValueError(f'the NFR template no longer holds {old!r} once')
        module = module.replace(old, new)
    # the parameter is named by the project's convention; the lines above call it `policy`
    return re.sub(r'(?<!`)\bpolicy\b(?=\.|:| = | or )', parameter, module)


def _a2c_code(messages, ctx, convention: Optional[dict] = None):
    system, user = _system(messages), _user(messages)
    language = _find(r'generating production-ready (\w+) code', system, 'python').lower()
    language = language if language in CODE_FILES else 'python'
    project = _find(r'named (.+?) for \w+\.', system, 'Service')
    cloud = _find(r'named .+? for (\w+)\.', system, 'aws')
    if 'ONLY the observability module' in system:
        mode = 'observability'
    elif 'ONLY the NFR module' in system:
        mode = 'nfr'
    else:
        mode = 'business'
    package = _java_package(user)
    template = read_template(f'code/{language}/{CODE_FILES[language][mode]}.tmpl')
    if convention and language == 'python' and mode == 'nfr':
        parameter = parse_convention(convention).render('structure', 'retry_policy')
        template = _with_retry_policy(template, parameter)
    return _render(template, _values(project, cloud, package))


def _a2c_critic(messages, ctx):
    user = _user(messages)
    nfrs = _nfrs_from(user) or list(MANDATORY_NFRS)
    code = user.split('Code:', 1)[1] if 'Code:' in user else ''
    report = nfr_pattern_report(code, nfrs)
    return json.dumps({'score': report['score'], 'missing': report['missing'],
                       'passed': report['passed']})


# ------------------------------------------------------------------ factory
def build_template_llm(config: Dict = None, convention: Optional[dict] = None) -> SimulatedLLMService:
    """The A2C template-mode LLM: deterministic G2C and A2C artifacts. convention: the project has a coding
    convention (ADR 0012)."""
    llm = SimulatedLLMService(config=config)
    (llm
     .add_rule('g2c:e2a_abstract', system_contains('E2A Architecture Framework base abstract'),
               _g2c_e2a_abstract)
     .add_rule('g2c:a2c_abstract', system_contains('Generate the A2C base abstract class'),
               _g2c_a2c_abstract)
     .add_rule('g2c:e2a_inherited', system_contains('Generate an inherited E2A agent'),
               _g2c_inherited('e2a_inherited'))
     .add_rule('g2c:a2c_inherited', system_contains('Generate an inherited A2C agent'),
               _g2c_inherited('a2c_inherited'))
     .add_rule('a2c:requirements', system_contains('requirements architect'), _a2c_spec)
     .add_rule('a2c:iac', system_contains('cloud infrastructure engineer'), _a2c_iac)
     .add_rule('a2c:cicd', system_contains('CI/CD engineer'), _a2c_cicd)
     .add_rule('a2c:critic', system_contains('You are a senior architect'), _a2c_critic)
     .add_rule('a2c:codegen', system_contains('generating production-ready'),
               functools.partial(_a2c_code, convention=convention)))
    return llm
