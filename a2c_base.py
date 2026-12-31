"""a2c_base.py — A2C (Architecture-to-Code) reference classes, built on E2A.

E2A governs how agentic systems are built; A2C uses E2A-governed agents to
generate production-grade service code, Terraform and CI/CD with mandatory
NFRs injected before any model call (A2C Framework Reference).

Requires e2a-framework/reference/e2a_base.py on sys.path (it is the single
source of truth for the E2A classes and is deliberately not copied here).

Classes
  DevRequest                    TypedDict — A2C input/output contract
  GovernanceViolationError      unapproved cloud or agent
  SDLCAssistantAgent(BaseAgent) A2C base agent: NFR injection, cloud check,
                                generation_key; used alone it generates the
                                service code in one call (prototype pattern)
  RequirementsAgent, CodeGenAgent, IaCAgent, CICDAgent
                                specialists (extend SDLCAssistantAgent)
  CodeCriticAgent(BaseAgent)    quality gate: model review AND a deterministic
                                NFR-pattern check of the code (min of both)
  SDLCAgentChain                the workflow node sequence (run() like an agent)
  SDLCWorkflow(BaseWorkflow)    execute(dev_request, config) -> DevRequest
  DevPlatformValidationService  _validate_<agent_name> validators (runs before)
  LocalArtifactWriter           conditional file writes (project + path key)
  CodeGenTool, IaCGenTool, CICDGenTool, TerraformValidateTool
                                BaseToolService subclasses for remote writes

Invariants: run() and execute() are never overridden; no agent defines
_validate_state; every completion goes through config['llm_service']; no
agent keeps its own semaphore, rate limiter or provider SDK; class generation
(G2C) never produces IaC/CI-CD — SDLCWorkflow must be run explicitly.
"""
import copy
import datetime as dt
import hashlib
import importlib
import json
import logging
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, TypedDict

from e2a_base import (BaseAgent, BaseToolService, BaseValidationService, BaseWorkflow,
                      ConfigKey, Deadline, NFRViolationError, PhysicalOutcome, ValidationResult,
                      register_config_key, resolve_config)

MANDATORY_NFRS = ['Idempotency', 'Observability', 'CircuitBreaker',
                  'RetryWithBackoff', 'HealthCheck', 'GracefulShutdown']
APPROVED_CLOUDS = ['aws', 'gcp', 'azure', 'standalone']
PROJECT_NAME = r'^[A-Za-z][A-Za-z0-9_-]*$'      # P0's rule: a project name becomes a folder and part of the key

def _to_bool(v: Any) -> bool:
    return str(v).strip().lower() in ('1', 'true', 'yes', 'on')


# A2C keys in the central E2A registry (kwargs > config > env > default via
# resolve_config). Code generation is slower and larger than agent calls, so
# A2C passes its own min_confidence / max_latency / max_tokens to each agent.
for _spec in (
    ConfigKey('a2c_min_confidence', 'A2C_MIN_CONFIDENCE', 0.75, float, 'A2C',
              'SDLCAgentChain — agent fallback and CodeCriticAgent threshold'),
    ConfigKey('a2c_max_latency', 'A2C_MAX_LATENCY', 30.0, float, 'A2C',
              'SDLCAgentChain — per-agent latency SLO (seconds)'),
    ConfigKey('a2c_max_tokens', 'A2C_MAX_TOKENS', 32000, int, 'A2C',
              'SDLCAgentChain — per-agent token budget'),
    ConfigKey('a2c_max_regenerations', 'A2C_MAX_REGENERATIONS', 2, int, 'A2C',
              'SDLCAgentChain — NFR-module regenerations after a failed review'),
    ConfigKey('a2c_sequence', 'A2C_SEQUENCE', 'nfr_first', str, 'A2C',
              "SDLCAgentChain — 'nfr_first' (default) or 'topology'"),
    ConfigKey('a2c_write_artifacts', 'A2C_WRITE_ARTIFACTS', True, _to_bool, 'A2C',
              'SDLCAgentChain — write artifacts into dev_request.project_root'),
    ConfigKey('critic_model_id', 'CRITIC_MODEL_ID', None, str, 'A2C',
              'SDLCAgentChain — model for CodeCriticAgent (cheaper)'),
):
    register_config_key(_spec)

A2C_KEYS = ('a2c_min_confidence', 'a2c_max_latency', 'a2c_max_tokens', 'a2c_max_regenerations',
            'a2c_sequence', 'a2c_write_artifacts', 'critic_model_id')


class ConfigurationError(ValueError):
    """A setting is wrong, not the request (v1.18.0, A2C-012): the same request may run again once it is
    corrected, so E2A's is_retryable() settles the claim retryable."""
    retryable = True


def a2c_settings(config: Any = None) -> Dict[str, Any]:
    settings = {}
    numbers = {'a2c_min_confidence': float, 'a2c_max_latency': float, 'a2c_max_tokens': int, 'a2c_max_regenerations': int}
    for k in A2C_KEYS:
        try:
            settings[k] = resolve_config(k, config)
            if k in numbers:
                settings[k] = numbers[k](settings[k])
        except (TypeError, ValueError) as error:
            raise ConfigurationError(f'the setting {k} is not usable: {error}') from error
    return settings

# Code patterns per NFR; matched against code with comments removed, so an
# NFR mentioned only in a comment does not count.
NFR_PATTERNS = {
    'Idempotency': r'idempot|request_id|conditional[_ ]?write|put_if_version|claim\(',
    'Observability': r'structlog|opentelemetry|otel|logging\.getLogger|logger\.',
    'CircuitBreaker': r'circuit|breaker|pybreaker|resilience4j',
    'RetryWithBackoff': r'retry|backoff|tenacity',
    'HealthCheck': r'/health|healthcheck|actuator',
    'GracefulShutdown': r'sigterm|signal\.|graceful|shutdown',
}


class GovernanceViolationError(NFRViolationError):
    """A request outside the approved clouds or agents. The same request fails the same way every
    time, so it says it is not retryable: E2A v1.9.1's is_retryable() settles it final (A2C O-2)."""
    retryable = False


class DevRequest(TypedDict, total=False):
    # ── Developer / P0 hand-off ─────────────────────────────────────────────
    project_name: str
    project_type: str          # 'FastAPI Microservice' | 'Spring Boot' | 'LangGraph Agent'
    mandatory_nfrs: List[str]  # requested; A2C adds the missing mandatory ones
    context: str
    target_cloud: str          # 'aws' | 'gcp' | 'azure' | 'standalone'
    language: str              # 'python' | 'java'
    tenant_id: str             # required by SDLCWorkflow.execute()
    coding_convention: Dict[str, Any]   # the project's names and limits (ADR 0012); absent without one
    project_root: str          # P0 workspace; artifacts are written here
    # ── Written by A2C ──────────────────────────────────────────────────────
    generation_key: str        # business key project_name:project_type:target_cloud
    spec: str                  # RequirementsAgent
    generated_observability: str
    generated_nfr_module: str
    generated_nfr_tests: str   # Python only: deterministic NFR contract tests (v1.7.0)
    generated_code: str        # CodeGenAgent business mode (not run by either order since v1.2)
    generated_iac: str         # IaCAgent
    generated_cicd: str        # CICDAgent
    critic_report: Dict[str, Any]
    artifacts: Dict[str, str]  # relative path -> sha256 of what was written
    agent_scores: Dict[str, float]
    status: str
    trace_id: str
    request_id: str
    errors: List[str]


def strip_comments(code: str) -> str:
    code = re.sub(r'(?m)#.*$', '', code or '')
    code = re.sub(r'(?m)//.*$', '', code)
    code = re.sub(r'/\*.*?\*/', '', code, flags=re.S)
    return re.sub(r'(?s)("""|\'\'\').*?\1', '', code)


def python_code_terms(code: str) -> Optional[str]:
    """v1.6.0 (EV-01 2.3, A2C O-1): what Python code does, from its syntax tree: imported modules,
    names, dotted attributes, calls (as "name("), function, class, parameter and keyword names, and
    string constants that are paths ("/health"). Comments, docstrings and other strings (log
    messages, prompts) are not code and are left out. None when the code is not Python."""
    import ast
    try:
        tree = ast.parse(code or '')
    except (SyntaxError, ValueError):
        return None
    terms: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            terms.append(node.id)
        elif isinstance(node, ast.Attribute):
            terms.append(ast.unparse(node))
        elif isinstance(node, ast.Call):
            terms.append(ast.unparse(node.func) + '(')
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            terms.append(node.name)
        elif isinstance(node, ast.alias):
            terms += [node.name] + ([node.asname] if node.asname else [])
        elif isinstance(node, ast.ImportFrom) and node.module:
            terms.append(node.module)
        elif isinstance(node, ast.arg):
            terms.append(node.arg)
        elif isinstance(node, ast.keyword) and node.arg:
            terms.append(node.arg)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith('/'):
            terms.append(node.value)
    return '\n'.join(terms).lower()


def python_syntax_error(code: str) -> Optional[str]:
    """Why Python code does not compile, or None. The code is compiled, never run."""
    try:
        compile(code or '', '<generated>', 'exec', dont_inherit=True)
    except SyntaxError as error:
        return f'Python syntax error: {error.msg}, line {error.lineno}'
    except ValueError as error:                      # a null byte, in older Python versions
        return f'Python syntax error: {error}'
    return None


def nfr_pattern_report(code: str, nfrs: List[str], language: Optional[str] = None) -> Dict[str, Any]:
    """Deterministic check: which requested NFRs appear as code. Python is read from its syntax
    tree (v1.6.0), so an NFR named only in a comment, docstring or log message does not count;
    other languages use the patterns with comments removed. With language 'python', code that does
    not compile scores 0.0 (A2C-045). An NFR that has no pattern is not part of the score and is
    named in `not_checked` (A2C-038)."""
    not_checked = [n for n in nfrs if n not in NFR_PATTERNS]
    broken = python_syntax_error(code) if str(language or '').lower() == 'python' else None
    if broken:
        return {'score': 0.0, 'passed': [], 'missing': [broken], 'method': 'ast', 'not_checked': not_checked}
    terms = python_code_terms(code)
    method = 'ast' if terms is not None else 'pattern'
    body = terms if terms is not None else strip_comments(code).lower()
    known = [n for n in nfrs if n in NFR_PATTERNS]
    found = [n for n in known if re.search(NFR_PATTERNS[n], body, re.I)]
    missing = [n for n in known if n not in found]
    score = (len(found) / len(known)) if known else 1.0
    return {'score': round(score, 4), 'passed': found, 'missing': missing, 'method': method,
            'not_checked': not_checked}


def _text(response: Any) -> str:
    if isinstance(response, dict):
        return str(response.get('text') or response.get('response') or '')
    return str(response or '')


def _strip_fences(t: str) -> str:
    t = (t or '').strip()
    if t.startswith('```'):
        t = t.split('\n', 1)[1] if '\n' in t else ''
        if t.rstrip().endswith('```'):
            t = t.rstrip()[:-3]
    return t.strip()


# A credential written as text in Terraform. `secret = "name"` is not here: a cloud reference names a secret that way.
_SECRET_KEY = r'(?:password|passwd|client_secret|secret_key|secret_string|secret_data|api_key|access_key|auth_token)'
_LITERAL_SECRET = re.compile(
    rf'(?i)\w*{_SECRET_KEY}["\']?\s*[=:]\s*["\'][^"\'$]{{4,}}["\']'
    rf'|variable\s+"\w*{_SECRET_KEY}"\s*\{{[^}}]*?\bdefault\s*=\s*"[^"$]{{4,}}"')


def literal_secrets(text: Optional[str]) -> List[str]:
    """Kinds of secret written as text in a generated artifact; never the value."""
    from e2a.release import SECRET_PATTERNS
    # E2A's 'literal secret' also matches a reference by name; _LITERAL_SECRET covers the values
    found = [name for name, pattern in SECRET_PATTERNS if name != 'literal secret' and pattern.search(text or '')]
    return found + (['a password or key as a literal value'] if _LITERAL_SECRET.search(text or '') else [])


# ═══════════════════════════════════════════════════════════════════ agents
def _standalone(state: Dict[str, Any]) -> bool:
    """No cloud, so no Terraform (A2C-060)."""
    return str(state.get('target_cloud', '')).lower() == 'standalone'


def _convention_modules() -> Optional[Tuple[Any, Any]]:
    """(a2c_convention, a2c_convention_check), or None where this file was copied into a project that does not
    install a2c-framework."""
    try:
        return importlib.import_module('a2c_convention'), importlib.import_module('a2c_convention_check')
    except ImportError:
        logging.warning('coding_convention is set but a2c-framework is not installed: it is not followed')
        return None


def _rules(state: Dict[str, Any]) -> str:
    """The convention as a model is told it, on lines of its own; '' without one."""
    if not state.get('coding_convention') or not (modules := _convention_modules()):
        return ''
    told = modules[0].rules_prompt(state['coding_convention'], str(state.get('language', 'python')).lower())
    return f'\n{told}' if told else ''


def _convention_report(state: Dict[str, Any], fields: Tuple[str, ...]) -> Dict[str, Any]:
    """What the checker of aidlc-verify says about the generated Python; {} without a convention."""
    section = state.get('coding_convention')
    if not section or str(state.get('language', 'python')).lower() != 'python' or not (modules := _convention_modules()):
        return {}
    convention = modules[0].parse_convention(section)
    findings, exemptions = modules[1].check_generated({k: state[k] for k in fields if state.get(k)}, convention)
    return {'convention': findings, 'convention_blocks': convention.blocks(dt.date.today()),
            'convention_exemptions': exemptions}


class SDLCAssistantAgent(BaseAgent):
    """A2C base agent. run() is inherited from BaseAgent and never overridden;
    input validation is _validate_sdlc_assistant_agent on the validation
    service. Used alone it generates the service code in one model call."""
    agent_name = 'SDLCAssistantAgent'
    artifact_field = 'generated_code'

    def _apply_policy(self, state: Dict[str, Any], ctx: Any) -> None:
        # 1. inject missing mandatory NFRs
        nfrs = state.get('mandatory_nfrs') or []
        injected = [n for n in MANDATORY_NFRS if n not in nfrs]
        state['mandatory_nfrs'] = [*nfrs, *injected]        # a new list: the old one is the caller's
        if injected:
            logging.info(f'[{self.agent_name}] A2C policy injection: {injected}')
        # 2. approved cloud (an application setting, config['approved_clouds']). No approved_agents
        #    check since v1.2.2: it read a registry key whose default is [], and E2A v1.2's
        #    governance stages and tool_policy are where agents are allowed (design notes C-01, V13-01)
        approved = ctx.setting('approved_clouds', APPROVED_CLOUDS)
        if str(state.get('target_cloud', '')).lower() not in approved:
            raise GovernanceViolationError(f"Cloud {state.get('target_cloud')} not approved")
        # 3. business dedup key (the technical key is the workflow's claim)
        state['generation_key'] = (f"{state.get('project_name')}:{state.get('project_type')}"
                                   f":{state.get('target_cloud')}")

    def _system_prompt(self, state: Dict[str, Any]) -> str:
        lang, cloud = state.get('language', 'python'), state.get('target_cloud', 'aws')
        return (f'You are a Principal Cloud Architect generating production-ready {lang} code. '
                f'Generate a {state.get("project_type")} named {state.get("project_name")} for {cloud}. '
                'Mandatory architecture requirements:\n'
                '1. Clean Architecture: data model, interface contract, service layer, exposure layer.\n'
                f'2. All NFRs structurally implemented: {", ".join(state.get("mandatory_nfrs", []))}.\n'
                '3. NFRs appear as code (decorators, middleware, classes), not as comments.\n'
                '4. Structured JSON logging, OpenTelemetry tracing, a /health endpoint.\n'
                '5. E2A template method: one public entry point, protected domain methods, '
                'private infrastructure helpers.\n'
                '6. Model calls only through the injected llm_service; no semaphore, rate limiter '
                'or provider SDK.' + _rules(state) + '\nReturn only source code.')

    @staticmethod
    def _declared(state: Dict[str, Any]) -> str:
        """What the request declares, on one line of its own: never mixed with the user's text (A2C-058)."""
        return 'Declared facts: ' + json.dumps({
            'project': state.get('project_name'), 'cloud': state.get('target_cloud'),
            'mandatory_nfrs': list(state.get('mandatory_nfrs', []))})

    def _build_messages(self, state: Dict[str, Any], ctx: Any) -> List[Any]:
        user = f'Project context: {state.get("context") or "standard microservice"}'
        if state.get('spec'):
            user += f'\n\nSpecification:\n{state["spec"]}'
        if state.get('regeneration_feedback'):
            user += f'\n\nThe previous version failed review; fix: {state["regeneration_feedback"]}'
        return [{'role': 'system', 'content': self._system_prompt(state)},
                {'role': 'user', 'content': user}]

    def _evaluate_output(self, response: Any, state: Dict[str, Any], ctx: Any) -> float:
        text = _strip_fences(_text(response))
        state[self.artifact_field] = text
        report = nfr_pattern_report(text, state.get('mandatory_nfrs', MANDATORY_NFRS),
                                    state.get('language', 'python'))
        state['nfr_check_detail'] = report
        state.setdefault('agent_scores', {})[self.agent_name] = report['score']
        return float(report['score'])

    def _score(self, state: Dict[str, Any], checks: Dict[str, Any]) -> float:
        """The share of checks that pass. The chain repeats the step with the names of the others."""
        score = sum(map(bool, checks.values())) / len(checks)
        state.setdefault('agent_scores', {})[self.agent_name] = score
        state.setdefault('agent_gaps', {})[self.agent_name] = [name for name, ok in checks.items() if not ok]
        return score

    def _fallback(self, state: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
        missing = (state.get('nfr_check_detail') or {}).get('missing', [])
        return {'text': state.get(self.artifact_field, ''), 'degraded': True,
                'note': f'quality gate below threshold; missing NFR patterns: {missing}'}

    def _handle_error(self, error: Exception, state: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
        logging.error(f'[{self.agent_name}][{state.get("project_name", "?")}] {error}')
        state.setdefault('errors', []).append(f'{self.agent_name}: {error}')
        return state


class RequirementsAgent(SDLCAssistantAgent):
    agent_name = 'RequirementsAgent'
    artifact_field = 'spec'

    def _system_prompt(self, state: Dict[str, Any]) -> str:
        return ('You are a requirements architect. Produce the project specification: the '
                'TypedDict/DTO schema, the NFR list with the enforcing mechanism for each, the '
                'Clean Architecture layer map and the E2A class mapping. Return Markdown.\n'
                f'Name every one of these NFRs: {", ".join(state.get("mandatory_nfrs", []))}.\n'
                + self._declared(state))

    def _evaluate_output(self, response: Any, state: Dict[str, Any], ctx: Any) -> float:
        text = _strip_fences(_text(response))
        state['spec'] = text
        absent = [n for n in state.get('mandatory_nfrs', []) if n.lower() not in text.lower()]
        return self._score(state, {
            'a text': text,
            f'the NFRs {", ".join(absent)}': not absent,
            'the architecture layers': re.search(r'layer|architecture', text, re.I)})


class CodeGenAgent(SDLCAssistantAgent):
    """Code modes: observability module and NFR module (both in the default orders); business
    logic stays selectable but no order runs it since v1.2 (A-4)."""
    agent_name = 'CodeGenAgent'
    MODES = {'observability': ('generated_observability', ['Observability'],
                               'Generate ONLY the observability module: structured JSON logging, '
                               'OpenTelemetry tracing, metrics and an SLO checker.'),
             'nfr': ('generated_nfr_module', ['CircuitBreaker', 'RetryWithBackoff', 'Idempotency'],
                     'Generate ONLY the NFR module: circuit breakers per dependency, retry with '
                     'jittered backoff, idempotency claim helpers, policy-as-code loading.'),
             'business': ('generated_code', None, 'Generate the business-logic service on top of '
                          'the observability and NFR modules.')}

    def _mode(self, state: Dict[str, Any]) -> Tuple[Any, ...]:
        return self.MODES.get(state.get('codegen_mode') or 'business', self.MODES['business'])

    def _system_prompt(self, state: Dict[str, Any]) -> str:
        return str(super()._system_prompt(state) + '\n' + self._mode(state)[2])

    def _evaluate_output(self, response: Any, state: Dict[str, Any], ctx: Any) -> float:
        field, nfrs, _ = self._mode(state)
        text = _strip_fences(_text(response))
        state[field] = text
        report = nfr_pattern_report(text, nfrs or state.get('mandatory_nfrs', MANDATORY_NFRS),
                                    state.get('language', 'python'))
        state['nfr_check_detail'] = report
        state.setdefault('agent_scores', {})[f'{self.agent_name}:{state.get("codegen_mode") or "business"}'] = report['score']
        return float(report['score'])


class IaCAgent(SDLCAssistantAgent):
    agent_name = 'IaCAgent'
    artifact_field = 'generated_iac'

    def _system_prompt(self, state: Dict[str, Any]) -> str:
        return (f'You are a cloud infrastructure engineer. Generate Terraform for '
                f'{state.get("project_name")} on {state.get("target_cloud")}: container compute, '
                'load balancer, queue with a dead-letter queue, secrets, network. Variables for '
                'environment-specific values; no secrets in code. Return only HCL.'
                + (f'\nService port: {state["port"]}' if state.get('port') else '')
                + (f'\nLanguage: {state["language"]}' if state.get('language', 'python') != 'python' else '')
                + (f'\nPython package: {state["package_name"]}'
                   if state.get('package_name') and state.get('language', 'python') == 'python' else '')
                + (f'\nApp settings: {json.dumps(state["settings"])}' if state.get('settings') else ''))

    def _evaluate_output(self, response: Any, state: Dict[str, Any], ctx: Any) -> float:
        text = _strip_fences(_text(response))
        state['generated_iac'] = text
        return self._score(state, {
            'a complete configuration': len(text) > 100,
            'a resource or module': re.search(r'\b(resource|module)\s+"', text),
            'a dead-letter queue': re.search(r'dlq|dead[_-]?letter|redrive', text, re.I),
            'no secret as text': not re.search(r'(?i)(secret|password)\s*=\s*"[^"$]{4,}"', text)})


class CICDAgent(SDLCAssistantAgent):
    agent_name = 'CICDAgent'
    artifact_field = 'generated_cicd'

    def _system_prompt(self, state: Dict[str, Any]) -> str:
        return ('You are a CI/CD engineer. Generate a GitHub Actions workflow: OIDC cloud auth '
                '(id-token: write), build, tests, evaluation gate, image scan (Trivy), deploy and '
                'automatic rollback. Return only YAML.'
                + (' There is no Terraform in this project.' if _standalone(state) else '')
                + '\n' + self._declared(state))

    def _evaluate_output(self, response: Any, state: Dict[str, Any], ctx: Any) -> float:
        text = _strip_fences(_text(response))
        state['generated_cicd'] = text
        return self._score(state, {
            'on:': re.search(r'(?m)^on:', text), 'jobs:': 'jobs:' in text,
            'id-token: write': 'id-token: write' in text, 'a deploy step': re.search(r'deploy', text, re.I),
            'an image scan': re.search(r'trivy|scan', text, re.I)})


class CodeCriticAgent(BaseAgent):
    """Quality gate for generated code. The model reviews the code against
    the mandatory NFRs; the deterministic pattern check runs on the same code
    with comments removed. The reported score is the lower of the two, so a
    lenient review cannot pass code whose NFRs exist only in comments. A review
    without a score from 0 to 1 counts as 0.0, and so does Python code that does
    not compile. NFRs without a pattern are reported as not checked.
    Validation: _validate_code_critic_agent on the validation service."""
    agent_name = 'CodeCriticAgent'

    def _build_messages(self, state: Dict[str, Any], ctx: Any) -> List[Any]:
        code = '\n\n'.join(state.get(k, '') for k in
                           ('generated_observability', 'generated_nfr_module', 'generated_code'))
        return [{'role': 'system', 'content':
                 'You are a senior architect. Score 0.0-1.0: does this code contain all required '
                 'NFR patterns as code (not comments) and the Clean Architecture layers? Return '
                 'JSON only: {"score": float, "missing": [..], "passed": [..]}'},
                {'role': 'user', 'content':
                 f'Required NFRs: {", ".join(state.get("mandatory_nfrs", []))}\n\nCode:\n{code}'}]

    def _evaluate_output(self, response: Any, state: Dict[str, Any], ctx: Any) -> float:
        gaps = []
        try:
            review = json.loads(_strip_fences(_text(response)) or '{}')
            given = review.get('score', 0.0)
            model_score = float(given)
            if isinstance(given, bool) or not 0.0 <= model_score <= 1.0:      # 40 for 0.40, or NaN
                gaps, model_score = [f'the model review gave the score {given!r}, not one from 0.0 to 1.0'], 0.0
        except (AttributeError, ValueError, TypeError):
            review, model_score, gaps = {}, 0.0, ['the model review was not readable']
        named = review.get('missing')
        gaps += [str(n) for n in named] if isinstance(named, list) else []
        fields = ('generated_observability', 'generated_nfr_module', 'generated_code')
        pattern = nfr_pattern_report('\n'.join(state.get(k, '') for k in fields),
                                     state.get('mandatory_nfrs', MANDATORY_NFRS))
        broken = {}
        if str(state.get('language', 'python')).lower() == 'python':     # each text is a module of its own
            broken = {k: why for k in fields if (why := python_syntax_error(state.get(k, '')))}
        if broken:
            pattern.update(score=0.0, passed=[], missing=[f'{k}: {why}' for k, why in broken.items()])
        score = round(min(model_score, pattern['score']), 4)
        state['critic_report'] = {'score': score, 'model_score': model_score,
                                  'pattern_check': pattern,
                                  'missing': sorted(set(gaps) | set(pattern['missing'])),
                                  'passed': pattern['passed'], 'not_checked': pattern['not_checked'],
                                  'broken': list(broken), **_convention_report(state, fields)}
        return score

    def _fallback(self, state: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
        return {'text': 'Code review failed. Regenerating with stricter NFR prompt.', 'degraded': True}

    def _handle_error(self, error: Exception, state: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
        logging.error(f'[CodeCriticAgent] {error}')
        state.setdefault('errors', []).append(f'CodeCriticAgent: {error}')
        return state


# ═══════════════════════════════════════════════════════════════ artifacts
class LocalArtifactWriter:
    """Writes generated artifacts into the project workspace. Idempotency key:
    project + relative path. A write is conditional on the content hash read
    at the start of the run: if another writer changed the file meanwhile the
    write is a typed CONFLICT, never a silent overwrite."""
    _locks: Dict[str, threading.Lock] = {}
    _guard = threading.Lock()

    @classmethod
    def _lock(cls, path: str) -> threading.Lock:
        with cls._guard:
            return cls._locks.setdefault(path, threading.Lock())

    @staticmethod
    def read_version(root: str, rel: str) -> Optional[str]:
        p = Path(root) / rel
        return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None

    def write(self, root: str, rel: str, content: str, expected_version: Optional[str]) -> Dict[str, Any]:
        p = Path(root) / rel
        data = content if content.endswith('\n') else content + '\n'
        new = hashlib.sha256(data.encode()).hexdigest()
        with self._lock(str(p.resolve())):
            current = self.read_version(root, rel)
            if current == new:
                return {'status': 'UNCHANGED', 'path': rel, 'version': new}
            if current != expected_version:
                return {'status': 'CONFLICT', 'path': rel, 'current_version': current}
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(data, encoding='utf-8')
            return {'status': 'COMMITTED', 'path': rel, 'version': new}


_EXT = {'python': 'py', 'java': 'java', 'node': 'ts', 'go': 'go'}


def artifact_paths(state: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, str]:
    ext = _EXT.get(state.get('language', 'python'), 'txt')
    paths = {'spec': 'docs/a2c/spec.md',
             'generated_observability': f'src/generated/observability.{ext}',
             'generated_nfr_module': f'src/generated/nfr.{ext}',
             'generated_nfr_tests': 'tests/test_nfr_contract.py',
             'generated_iac': 'infra/main.tf',
             'generated_cicd': '.github/workflows/a2c-ci.yml'}
    paths.update((config or {}).get('a2c_artifact_paths') or {})
    return paths


def nfr_contract_tests(project_name: str, nfr_module_path: str, retry_policy: bool = False) -> str:
    """v1.7.0: executable NFR contract tests for the generated Python nfr module (retry only
    idempotent work, bounded retries, breaker opens, idempotency claim runs once). Deterministic:
    rendered from a template, never from a model. `nfr_module_path` is relative to the repo root."""
    from a2c_assets import read_template
    text = read_template('code/python/test_nfr_contract.py.tmpl')
    if retry_policy:                    # ADR 0012: the generated module takes one RetryPolicy
        settings = "budget or RetryBudget(ratio=1.0, cap=100.0), **kw)"
        if text.count(settings) != 1:
            raise ValueError('the NFR test template no longer builds the call as expected')
        text = text.replace(settings, "nfr.RetryPolicy(budget=budget or RetryBudget(ratio=1.0, cap=100.0), **kw))")
    return str(text.replace('{{project}}', project_name).replace('{{nfr_module_path}}', nfr_module_path))


# ═══════════════════════════════════════════════════════════════ workflow
# v1.2 (A-4): no business-service module any more. No project used generated/service.py
# (or <Project>Service.java); the service's real entry point is its workflow (G2C) and
# routers. The NFR and observability modules stay, and the critic reviews them.
NFR_FIRST = [('RequirementsAgent', None), ('IaCAgent', None), ('CodeGenAgent', 'observability'),
             ('CICDAgent', None), ('CodeGenAgent', 'nfr'), ('CodeCriticAgent', None)]
TOPOLOGY = [('RequirementsAgent', None), ('CodeGenAgent', 'nfr'), ('IaCAgent', None),
            ('CICDAgent', None), ('CodeCriticAgent', None)]


SEQUENCES = {'nfr_first': NFR_FIRST, 'topology': TOPOLOGY}


def _sequence(name: str) -> List[Any]:
    """The declared order. A misspelled name is refused, never read as the other order (A2C-046)."""
    if not isinstance(name, str) or name not in SEQUENCES:
        raise ConfigurationError(f"a2c_sequence {name!r} is not known: use 'nfr_first' or 'topology'")
    return SEQUENCES[name]


class SDLCAgentChain:
    """The workflow's node sequence, run as one unit by BaseWorkflow.execute()
    (it exposes run() with the agent signature). Order is NFR-first by default
    (config['a2c_sequence']='nfr_first'); 'topology' runs the five agents once
    each. Regenerates the NFR module with the critic's findings while the score
    is below threshold (≤ a2c_max_regenerations). Since v1.15.0 the specification,
    infrastructure and pipeline steps are repeated in the same way, and a secret
    as text stops the run at once. Writes artifacts only after every check
    passes. In a project with a coding convention the critic's findings about it go back to the model too,
    within the same limit; what remains is listed (enforcement "warn") or stops the run ("block"). Stops at
    the next step boundary when the deadline
    expires or an agent records an error. It works on a copy: the caller's
    request stays as it was, and the result is what execute() returns. For
    the cloud 'standalone' the infrastructure step does not run."""

    # the critic reads only the code, so these texts are checked right after their step
    CHECKED = {'RequirementsAgent': 'spec', 'IaCAgent': 'generated_iac', 'CICDAgent': 'generated_cicd'}

    OUTCOME = ('errors', 'status', 'response', 'outcome', 'failure', 'replayed', 'idempotency_status')

    def __init__(self, agents: Dict[str, BaseAgent], writer: Optional[LocalArtifactWriter] = None) -> None:
        self.agents, self.writer = agents, writer or LocalArtifactWriter()

    @staticmethod
    def _gaps(name: str, state: Dict[str, Any], threshold: float) -> Optional[str]:
        """Why the step's own check did not pass, or None."""
        score = state.get('agent_scores', {}).get(name)
        if score is None:                        # no check ran: only a fallback says that there is no answer
            return 'no usable answer' if state.get('evaluation') == 'FALLBACK' else None
        gaps = state.get('agent_gaps', {}).get(name) or 'its own check'
        return None if score >= threshold else f'score {score:.2f} below {threshold}; missing: {gaps}'

    def run(self, state: Dict[str, Any], config: Any = None, **kw: Any) -> Dict[str, Any]:
        config = config or {}
        cfg = a2c_settings(config)
        # v1.18.0 (A2C-039): without the outcome that an earlier call left in the same request
        state = {k: copy.deepcopy(v) for k, v in state.items() if k not in self.OUTCOME}
        deadline = Deadline.coerce(kw.pop('deadline', None))
        failed_keys = kw.get('failed_keys')
        if failed_keys is None:
            failed_keys = kw['failed_keys'] = []
        base_key = kw.pop('idempotency_key', None) or state.get('generation_key') or 'a2c'
        limits = dict(min_confidence=float(cfg['a2c_min_confidence']),
                      max_latency=float(cfg['a2c_max_latency']),
                      max_tokens=int(cfg['a2c_max_tokens']))
        seq = [node for node in _sequence(cfg['a2c_sequence'])
               if not (node[0] == 'IaCAgent' and _standalone(state))]
        root = state.get('project_root')
        versions = {}
        if root and cfg['a2c_write_artifacts']:      # version read for conditional writes
            versions = {f: LocalArtifactWriter.read_version(root, rel)
                        for f, rel in artifact_paths(state, config).items()}

        def step(name: str, mode: Optional[str]) -> Tuple[Dict[str, Any], bool]:
            if deadline:
                deadline.check(f'{name}')
            state['codegen_mode'] = mode
            before = len(state.get('errors', []))
            extra = {'model_id': cfg['critic_model_id']} if (
                name == 'CodeCriticAgent' and cfg['critic_model_id']) else {}
            out = self.agents[name].run(state, config, idempotency_key=f'{base_key}:{name}:{mode or "-"}',
                                        deadline=deadline, **limits, **extra, **kw)
            return out, len(out.get('errors', [])) > before

        threshold = float(cfg['a2c_min_confidence'])
        for name, mode in seq:
            for attempt in range(int(cfg['a2c_max_regenerations']) + 1):
                state.get('agent_scores', {}).pop(name, None)
                state, failed = step(name, mode)
                if failed:
                    failure = state.get('failure') or {}
                    if config.get('llm_service') is None and failure.get('error') == 'ValueError':
                        failure['retryable'] = True        # A2C-012: no model is bound; the request is fine
                    return self._fail(state, failed_keys, base_key, 'AGENT_FAILED')
                secrets = literal_secrets(state.get(self.CHECKED[name])) if name in self.CHECKED else []
                if secrets:
                    state.setdefault('errors', []).append(
                        f'{name}: the generated text holds {", ".join(secrets)}; nothing was written')
                    return self._fail(state, failed_keys, base_key, 'SECRET_IN_ARTIFACT')
                gaps = self._gaps(name, state, threshold) if name in self.CHECKED else None
                if not gaps:
                    break
                state['regeneration_feedback'] = gaps
            state.pop('regeneration_feedback', None)
            if gaps:
                state.setdefault('errors', []).append(f'{name}: {gaps}, after {attempt} repeats; nothing was written')
                return self._fail(state, failed_keys, base_key, 'QUALITY_THRESHOLD_NOT_MET')

        regen = 0
        best: Optional[Tuple[Dict[str, Any], int]] = None   # the passing state with the fewest convention findings
        while regen < int(cfg['a2c_max_regenerations']):
            report = state.get('critic_report') or {}
            if report.get('score', 0.0) >= threshold:
                if not report.get('convention'):
                    break
                if best is None or len(report['convention']) <= len(best[0]['critic_report']['convention']):
                    best = copy.deepcopy(state), len(failed_keys)
            regen += 1
            findings = report.get('convention', [])
            state['regeneration_feedback'] = [*report.get('missing', []), *findings]
            again = [('CodeGenAgent', 'nfr')]
            if 'generated_observability' in report.get('broken', []) \
                    or any(f.startswith('generated_observability:') for f in findings):      # A2C-045
                again.insert(0, ('CodeGenAgent', 'observability'))
            for name, mode in again + [('CodeCriticAgent', None)]:
                state, failed = step(name, mode)
                if failed:
                    break
            if failed:
                if not best or best[0]['critic_report'].get('convention_blocks'):
                    return self._fail(state, failed_keys, base_key, 'AGENT_FAILED')
                # code had passed: a failed retry does not fail a run that only warns
                logging.warning(f"[SDLCAgentChain] a retry failed, keeping the passing code: {state.get('errors')}")
                state = best[0]
                del failed_keys[best[1]:]
                break
        last = state.get('critic_report') or {}
        if best and not last.get('convention_blocks'):      # "warn" never loses code that had passed
            if last.get('score', 0.0) < threshold \
                    or len(last.get('convention', [])) > len(best[0]['critic_report']['convention']):
                state = best[0]
                del failed_keys[best[1]:]
        state.pop('regeneration_feedback', None)
        state.pop('codegen_mode', None)
        state['critic_report']['regenerations'] = regen
        if state['critic_report']['score'] < threshold:
            state.setdefault('errors', []).append(
                f"CodeCriticAgent: score {state['critic_report']['score']} below {threshold} after "
                f"{regen} regenerations; missing {state['critic_report'].get('missing')}")
            return self._fail(state, failed_keys, base_key, 'CRITIC_THRESHOLD_NOT_MET')
        if state['critic_report'].get('convention') and state['critic_report'].get('convention_blocks'):
            state.setdefault('errors', []).append(
                f'CodeCriticAgent: the coding convention is not met after {regen} regenerations; '
                f"{state['critic_report']['convention']}")
            return self._fail(state, failed_keys, base_key, 'CONVENTION_NOT_MET')

        if state.get('language', 'python') == 'python' and state.get('generated_nfr_module'):
            state['generated_nfr_tests'] = nfr_contract_tests(
                state.get('project_name', 'service'),
                artifact_paths(state, config)['generated_nfr_module'],
                retry_policy='class RetryPolicy:' in state['generated_nfr_module'])
        if root and cfg['a2c_write_artifacts']:
            self._write(state, config, root, versions, failed_keys, base_key)
        if not state.get('errors'):
            state['status'] = 'GENERATED'
        state['response'] = self._summary(state)
        return state

    def _write(self, state: Dict[str, Any], config: Any, root: Any, versions: Dict[str, Any],
               failed_keys: List[str], base_key: str) -> None:
        state['artifacts'], committed = {}, 0
        for field, rel in artifact_paths(state, config).items():
            if not state.get(field):
                continue
            r = self.writer.write(root, rel, state[field], versions.get(field))
            if r['status'] == 'CONFLICT':
                state.setdefault('errors', []).append(f'artifact conflict: {rel} changed by another writer')
                state['outcome'] = PhysicalOutcome.UNKNOWN.value if committed else None
                state['status'] = 'ARTIFACT_CONFLICT'
                failed_keys.append(base_key)
                return
            committed += r['status'] == 'COMMITTED'
            state['artifacts'][rel] = r['version']
            self._remember(root, rel)
        state['outcome'] = PhysicalOutcome.COMMITTED.value if committed else None

    @staticmethod
    def _remember(root: Any, rel: str) -> None:
        """A2C-018: record each file as it is written, so that a build that never finishes still knows
        its own files. Without a2c_generated (this file copied into a project) there is no such record."""
        try:
            from a2c_generated import record_outputs
        except ImportError:
            return
        if (Path(root) / rel).is_file():             # not with a writer that writes somewhere else
            record_outputs(root, [rel])

    @staticmethod
    def _fail(state: Dict[str, Any], failed_keys: List[str], key: str, status: str) -> Dict[str, Any]:
        state['status'] = status
        if key not in failed_keys:
            failed_keys.append(key)
        state['response'] = SDLCAgentChain._summary(state)
        return state

    @staticmethod
    def _summary(state: Dict[str, Any]) -> Dict[str, Any]:
        keys = ('generation_key', 'mandatory_nfrs', 'spec', 'generated_observability',
                'generated_nfr_module', 'generated_nfr_tests', 'generated_code', 'generated_iac',
                'generated_cicd', 'critic_report', 'artifacts', 'agent_scores', 'status', 'errors')
        return {k: state[k] for k in keys if k in state}


class SDLCWorkflow(BaseWorkflow):
    """execute(dev_request, config) -> DevRequest (inherited; never overridden).

    BaseWorkflow.execute() supplies the propagation fields, the deadline and
    the atomic idempotency claim on 'a2c:<generation_key>' (tenant-scoped).
    The DevRequest must already have passed DevPlatformValidationService and
    must carry tenant_id. On REPLAY, BaseWorkflow restores only 'response',
    so every artifact is also kept in state['response'] (the run summary)."""

    REQUIRED_NODES = ('RequirementsAgent', 'CodeGenAgent', 'IaCAgent', 'CICDAgent', 'CodeCriticAgent')

    def __init__(self, config: Optional[Dict[str, Any]] = None, agents: Optional[Dict[str, BaseAgent]] = None,
                 writer: Optional[LocalArtifactWriter] = None) -> None:
        self.config = config or {}
        self.agents = agents or {'RequirementsAgent': RequirementsAgent(),
                                 'CodeGenAgent': CodeGenAgent(), 'IaCAgent': IaCAgent(),
                                 'CICDAgent': CICDAgent(), 'CodeCriticAgent': CodeCriticAgent()}
        self.writer = writer

    def _build_workflow(self, config: Any = None, **kwargs: Any) -> Any:
        seq = _sequence(resolve_config('a2c_sequence', config, kwargs))
        return {'nodes': list(self.agents), 'sequence': seq}

    def _validate_workflow(self, workflow: Any, config: Any = None, **kwargs: Any) -> bool:
        return all(n in workflow['nodes'] for n in self.REQUIRED_NODES)

    def _get_agent(self, intent: str, config: Any = None, **kwargs: Any) -> 'SDLCAgentChain':
        return SDLCAgentChain(self.agents, self.writer)

    def _generate_idempotency_key(self, state: Dict[str, Any], config: Any = None, **kwargs: Any) -> str:
        return (f"a2c:{state.get('project_name')}:{state.get('project_type')}"
                f":{state.get('target_cloud')}")

    def _request_fingerprint(self, state: Dict[str, Any], config: Any = None, **kwargs: Any) -> str:
        """The same request object may come again: what an earlier call left in it is not part of the request."""
        return str(super()._request_fingerprint(
            {k: v for k, v in state.items() if not (v and k in SDLCAgentChain.OUTCOME)}, config, **kwargs))

    def _replayable_result(self, state: Dict[str, Any], config: Any = None, **kwargs: Any) -> Dict[str, Any]:
        return {'response': state.get('response'), 'outcome': state.get('outcome')}

    def _physical_outcome(self, state: Dict[str, Any], config: Any = None, **kwargs: Any) -> Any:
        o = state.get('outcome')
        return PhysicalOutcome(o) if o else None

    def _handle_error(self, error: Exception, state: Dict[str, Any], config: Any = None, **kwargs: Any) -> Dict[str, Any]:
        logging.error(f"[SDLCWorkflow][{state.get('project_name', '?')}] {error}")
        state.setdefault('errors', []).append(f'SDLCWorkflow: {error}')
        return state


# ═══════════════════════════════════════════════════════════════ validation
class DevPlatformValidationService(BaseValidationService):
    """Runs before the workflow (validation tier). One _validate_<agent_name>
    per agent; failure is a ValidationResult, not an exception."""

    def __init__(self, entitlement_policy: Any = None) -> None:
        self.entitlement_policy = entitlement_policy
        self.validator_registry = {
            'SDLCAssistantAgent': self._validate_sdlc_assistant_agent,
            'SDLCWorkflow': self._validate_sdlc_assistant_agent,
            'CodeCriticAgent': self._validate_code_critic_agent,
        }

    def _validate_sdlc_assistant_agent(self, state: Dict[str, Any], config: Any = None,
                                       **kwargs: Any) -> Tuple[bool, List[str]]:
        required = ['project_name', 'project_type', 'mandatory_nfrs', 'target_cloud', 'tenant_id']
        errors = [f'missing field: {k}' for k in required if k not in state]
        name, kind = state.get('project_name'), state.get('project_type')     # both are part of the business key
        if 'project_name' in state and not (isinstance(name, str) and re.fullmatch(PROJECT_NAME.rstrip('$'), name)):
            errors.append(f'project_name {name!r} is not allowed: it must match {PROJECT_NAME}')
        if 'project_type' in state and not (isinstance(kind, str) and kind.strip()):
            errors.append(f'project_type {kind!r} is not allowed: it must be a text that is not empty')
        if 'mandatory_nfrs' in state and not isinstance(state['mandatory_nfrs'], list):
            errors.append('mandatory_nfrs must be a list')
        return (not errors, errors)

    def _validate_code_critic_agent(self, state: Dict[str, Any], config: Any = None,
                                    **kwargs: Any) -> Tuple[bool, List[str]]:
        errors = [f'missing field: {k}' for k in ('generated_nfr_module', 'mandatory_nfrs') if k not in state]
        return (not errors, errors)

    def _enforce_entitlement_gate(self, agent_name: str, state: Dict[str, Any], config: Any = None,
                                  **kwargs: Any) -> ValidationResult:
        """ABAC hook. Default: allow, unless an entitlement_policy callable
        (agent_name, state, config) -> (bool, reason) denies."""
        cid = state.get('correlation_id')
        if self.entitlement_policy is not None:
            ok, reason = self.entitlement_policy(agent_name, state, config)
            if not ok:
                return ValidationResult(valid=False, errors=[reason], agent_name=agent_name,
                                        correlation_id=cid)
        return ValidationResult(valid=True, errors=[], agent_name=agent_name, correlation_id=cid)


# ═══════════════════════════════════════════════════════════════ tools
class CodeGenTool(BaseToolService):
    """Remote write of a generated file. Idempotency key: project + path."""
    tool_name = 'code_gen'

    def _get_endpoint(self, config: Any = None, tenant_id: Optional[str] = None, **kwargs: Any) -> str:
        return str(resolve_config('tool_base_url', config, kwargs) + '/codegen/write')

    def _build_payload(self, payload: Dict[str, Any], config: Any = None, **kwargs: Any) -> Dict[str, Any]:
        return {'project_name': payload['project_name'], 'file_path': payload['file_path'],
                'content': payload['content'], 'language': payload.get('language', 'python'),
                'expected_version': payload.get('expected_version'),
                'idempotency_key': f"{payload['project_name']}:{payload['file_path']}"}

    def _validate_input(self, payload: Dict[str, Any], config: Any = None, **kwargs: Any) -> bool:
        return all(k in payload for k in ('project_name', 'file_path', 'content'))


class IaCGenTool(BaseToolService):
    """Remote write of Terraform. Idempotency key: project + resource_type."""
    tool_name = 'iac_gen'

    def _get_endpoint(self, config: Any = None, tenant_id: Optional[str] = None, **kwargs: Any) -> str:
        return str(resolve_config('tool_base_url', config, kwargs) + '/iac/write')

    def _build_payload(self, payload: Dict[str, Any], config: Any = None, **kwargs: Any) -> Dict[str, Any]:
        return {**payload, 'idempotency_key': f"{payload.get('project_name')}:{payload.get('resource_type', 'main')}"}

    def _validate_input(self, payload: Dict[str, Any], config: Any = None, **kwargs: Any) -> bool:
        return 'terraform_hcl' in payload and len(payload['terraform_hcl']) > 100


class CICDGenTool(BaseToolService):
    """Remote write of a workflow. Idempotency key: project + workflow_name."""
    tool_name = 'cicd_gen'

    def _get_endpoint(self, config: Any = None, tenant_id: Optional[str] = None, **kwargs: Any) -> str:
        return str(resolve_config('tool_base_url', config, kwargs) + '/cicd/write')

    def _build_payload(self, payload: Dict[str, Any], config: Any = None, **kwargs: Any) -> Dict[str, Any]:
        return {**payload, 'idempotency_key': f"{payload.get('project_name')}:{payload.get('workflow_name', 'ci')}"}

    def _validate_input(self, payload: Dict[str, Any], config: Any = None, **kwargs: Any) -> bool:
        y = payload.get('workflow_yaml', '')
        return 'id-token: write' in y and 'jobs:' in y and bool(re.search(r'deploy', y, re.I))


class TerraformValidateTool(BaseToolService):
    """Read-only `terraform validate` call; no idempotency."""
    tool_name = 'terraform_validate'
    idempotency = False

    def _get_endpoint(self, config: Any = None, tenant_id: Optional[str] = None, **kwargs: Any) -> str:
        return str(resolve_config('tool_base_url', config, kwargs) + '/terraform/validate')

    def _build_payload(self, payload: Dict[str, Any], config: Any = None, **kwargs: Any) -> Dict[str, Any]:
        return {'terraform_hcl': payload['terraform_hcl']}

    def _validate_input(self, payload: Dict[str, Any], config: Any = None, **kwargs: Any) -> bool:
        return bool(payload.get('terraform_hcl'))
