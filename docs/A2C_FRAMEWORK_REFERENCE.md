# A2C Framework

<!-- e2a-docs-link -->
**Documentation:** [Enterprise-to-Agentic (E2A) Framework Documentation](https://subhamviky.github.io/e2a-docs/) · [Build a service (AI-DLC, P0, G2C, A2C)](https://subhamviky.github.io/e2a-docs/build/) · [Build manual (PDF)](https://github.com/subhamviky/e2a-docs/blob/main/pdf/E2A_Build_Manual.pdf)
<!-- /e2a-docs-link -->

**Architecture-to-Code**

A Developer Platform Framework for Generating Enterprise-Grade Code, IaC, and CI/CD Using Agentic AI

Built on: E2A Architecture Framework (github.com/subhamviky/e2a-framework)

Author: Subham Gupta, Staff Architect & AI Architect

A2C extends E2A. E2A governs agentic AI systems. A2C uses those governed agents to generate enterprise-grade software.

> **Core thesis.** The same architectural discipline that makes enterprise systems reliable should be enforced at code generation time, not discovered through production failures.

> **The Meta-Insight.** E2A governs how agentic AI systems are built. A2C applies E2A's own governance mechanism (`BaseAgent.run()` with idempotency, latency SLO, policy enforcement, quality gates) to GENERATE code that ITSELF follows E2A patterns. The agent is governed. The output is governed. The framework is self-referential.

## 1. Executive Summary

The Architecture-to-Code (A2C) Framework is a developer platform methodology that uses E2A-governed agentic AI to generate the scaffold of a service: microservice code, Infrastructure-as-Code (IaC), CI/CD pipelines, and NFR implementations. It addresses a fundamental gap: code generators produce functional code but not architecturally sound code. A2C enforces enterprise architecture patterns — idempotency, circuit breakers, observability, policy-as-code — at generation time through agent governance, not through post-generation review.

A2C extends E2A in one precise direction: E2A defines how to build governed agentic AI systems. A2C uses those governed agents as the engine for a developer platform that generates governed software. The developer specifies the requirement. The agent enforces the architecture.

| Dimension | E2A Framework | A2C Framework |
|:---|:---|:---|
| Purpose | Build governed agentic AI applications | Use governed agents to generate enterprise software |
| Primary abstraction | `BaseAgent`, `BaseRAGPipeline`, `BaseToolService` | `SDLCAssistantAgent`, `CodeCriticAgent`, `CodeGenTool`, `IaCGenTool`, `CICDGenTool` |
| Public entry point | `agent.run(state, config)` | `sdlc_agent.run(dev_request, config)` — same pattern |
| Output | Agent responses, tool results, RAG answers | Python/Java microservice code, Terraform IaC, GitHub Actions workflows, NFR implementations |
| NFR enforcement | Inherited by all agent subclasses from `BaseAgent` | Injected into all generated code artifacts via `_apply_policy()` |

### 1.1 What v1.2 changes

| Change | Effect | Where |
|:---|:---|:---|
| **No business-service module** (A-4) | `CodeGenAgent` writes the observability and NFR modules; the business mode is no longer run. The service's agents, workflow and tools come from G2C (`harness.agents`), its routers from P0. A2C runs 6 agent steps (topology order: 5). | Sections 3.7, 5 |
| **Declarations instead of patches** (C-02) | `a2c_sdlc.settings` (Terraform variables, runtime environment, secret references, a Terraform test per setting), `a2c_sdlc.contracts` (models), Maven coordinates, `repository_layout: monorepo`. | Section 9 |
| **Upgrades** (A-6) | `.a2c/manifest.json` and `aidlc-build --upgrade`. | Section 9 |
| **E2A v1.2 contract** | Generated agents use E2A's v1.2 hooks. A2C's own agents do so too since v1.2.2. | Section 3.7 |

## 2. The Problem A2C Solves

### 2.1 Code Generation Without Architecture

Current LLM-based code generation tools (GitHub Copilot, Cursor, Claude artifacts) produce syntactically correct code that fails the production-readiness test. The failure modes are consistent across tools and teams:

| Failure Mode | Description | Production Consequence |
|:---|:---|:---|
| NFR Amnesia | Generated code has no idempotency, no circuit breakers, no retry logic, no structured logging. These are not in the prompt. | Duplicate writes, cascading failures, silent errors, undebuggable production incidents. |
| Architecture Drift | LLM generates business logic directly in route handlers, skipping service layers, interface contracts, and data models. | Untestable components, tight coupling, impossible to maintain at scale. |
| Governance Gap | No approval gates, no policy-as-code, no PII redaction, no tool allow/deny lists in generated code. | Compliance failures discovered in production, not at generation time. |
| IaC Afterthought | Infrastructure is manually configured in the cloud console, not version-controlled or reproducible. | Environment drift, deployment failures, no audit trail, impossible to recreate. |
| CI/CD Bolted On | Pipelines are added after the code works, not designed as quality gates from day one. | No RAGAS gate, no vulnerability scan, no auto-rollback. Production is the test environment. |

### 2.2 What A2C Fixes

A2C treats NFR enforcement, IaC, and CI/CD not as post-generation additions but as mandatory generation targets. The `SDLCAssistantAgent`'s `_apply_policy()` method programmatically injects required NFRs into the generation contract before the LLM call. The agent cannot produce a microservice that lacks idempotency or observability — not because the developer remembered to ask, but because the architecture enforces it structurally.

> **The A2C Design Principle.** Architecture is not a prompt. It is a constraint. A2C embeds the architectural constraint (NFR requirements, Clean Architecture layers, E2A patterns) into the agent's governance layer (`_apply_policy`) before any LLM call. The developer specifies WHAT to build. A2C determines HOW it must be built. The output follows the architecture by construction; review and tests still decide whether it is right.

## 3. A2C Framework Architecture

### 3.1 The Meta-Abstraction

A2C is a meta-application of E2A. The same abstract class hierarchy that governs agentic AI systems is used to build the developer platform that generates those systems. This is not coincidence — it is the correct structural choice. Every A2C agent inherits NFR enforcement from E2A's `BaseAgent`. Every generated artifact follows the E2A pattern because the generating agent enforces it through its governance layer.

| Layer | E2A (governs agents) | A2C (generates governed code) |
|:---|:---|:---|
| Data model | `AgentState` TypedDict | `DevRequest` TypedDict (project_name, project_type, mandatory_nfrs, context, target_cloud) |
| Interface contract | `BaseAgent` abstract class | `SDLCAssistantAgent` extends `BaseAgent` (same contract, SDLC domain) |
| Business logic | Agent class: LLM + tool calls | `SDLCAssistantAgent`: LLM generates code + IaC + CI/CD artifacts |
| Quality gate | `CriticAgent`: RAGAS groundedness | `CodeCriticAgent`: validates generated code contains mandatory NFR patterns |
| Tool layer | `BaseToolService`: HTTP microservice calls | `CodeGenTool` (writes files), `IaCGenTool` (validates Terraform), `CICDGenTool` (generates YAML) |
| Orchestration | `BaseWorkflow`: LangGraph StateGraph | `SDLCWorkflow`: routes `DevRequest` through Code → IaC → CICD → Critic agents |

### 3.2 Multi-Agent SDLC Workflow

A production A2C implementation is a multi-agent LangGraph workflow. A single agent handling code + IaC + CI/CD in one LLM call is a prototype pattern. The correct architecture separates concerns across specialised agents, each governed by E2A's `BaseAgent` contract.

**SDLCWorkflow — LangGraph StateGraph topology**

```text
# SDLCWorkflow routes DevRequest through 5 specialist agents:
# Each agent inherits run() from BaseAgent. The model call is delegated to
# config['llm_service'] (a BaseLLMAgentService); agents hold no provider code.

DevRequest (input)
    ↓
RequirementsAgent   ← writes the specification: schema, NFRs, layers
    ↓
CodeGenAgent        ← generates the NFR module (NFR-first order: also the observability module)
    ↓
IaCAgent            ← generates Terraform (does not run for `standalone`)
    ↓
CICDAgent           ← generates GitHub Actions workflows with OIDC, Trivy, the release gate and a rollback step
    ↓
CodeCriticAgent     ← reviews the generated code: NFRs present, architecture layers correct
    ↓
DevRequest (output)  ← generated_* fields, critic_report, artifacts written into the P0 workspace
```

The reference implementation runs the agents in the NFR-first order of Section 5 by default (`a2c_sequence = nfr_first`); `topology` runs the five agents once each in the order above. Both orders end with `CodeCriticAgent`.

### 3.3 NFR Injection Pattern

The `_apply_policy()` hook in each agent is the enforcement point. It runs before the LLM call and modifies the `DevRequest` state to guarantee mandatory NFRs are included in the generation contract. This is the key architectural decision: governance enforced structurally, not as a prompt suggestion.

**NFR injection sequence in _apply_policy()**

```python
# _apply_policy() runs inside BaseAgent.run(), after validation and before the LLM call (shortened)
MANDATORY_NFRS = [
    'Idempotency',      # __ensure_idempotency + DynamoDB conditional write
    'Observability',    # structlog JSON + OTel tracing + CloudWatch metrics
    'CircuitBreaker',   # pybreaker per downstream service
    'RetryWithBackoff', # tenacity decorator with jitter
    'HealthCheck',      # /health endpoint for ECS/K8s readiness probe
    'GracefulShutdown', # SIGTERM handler for zero-downtime deploys
]

def _apply_policy(self, state: DevRequest, ctx) -> None:
    # 1. Inject missing mandatory NFRs into the generation contract (a new list: the old one is the caller's)
    nfrs = state.get('mandatory_nfrs') or []
    injected = [nfr for nfr in MANDATORY_NFRS if nfr not in nfrs]
    state['mandatory_nfrs'] = [*nfrs, *injected]
    if injected:
        logging.info(f'Policy injection: added mandatory NFRs: {injected}')
    # 2. Validate target cloud is in approved list
    approved = ctx.setting('approved_clouds', ['aws','gcp','azure','standalone'])
    if state.get('target_cloud','').lower() not in approved:
        raise GovernanceViolationError(
            f"Cloud {state['target_cloud']} not in approved list")
    # 3. Set idempotency key for this generation request
    #    (BaseAgent.__ensure_idempotency handles request_id; this is the
    #     business-level dedup key for the project itself)
    state['generation_key'] = (
        f"{state['project_name']}:{state['project_type']}"
        f":{state['target_cloud']}")
```

### 3.4 CodeCriticAgent

**CodeCriticAgent — the quality gate for generated code**

The critic combines two checks and reports the lower score. A model reviews the code against the mandatory NFRs; a deterministic pattern check runs on the same code with comments removed. A lenient model review therefore cannot pass code whose NFRs exist only in comments.

```python
class CodeCriticAgent(BaseAgent):
    agent_name = 'CodeCriticAgent'

    # No _validate_state here. Input validation is not an agent concern:
    # run() assumes state already passed BaseValidationService.validate()
    # (see 3.6, `_validate_code_critic_agent`).

    # The cheaper critic model is chosen by the chain (model_id=critic_model_id on
    # this agent's run), never by writing into the shared config dict.

    def _build_messages(self, state, ctx) -> list:
        code = '\n\n'.join(state.get(k, '') for k in
                           ('generated_observability', 'generated_nfr_module'))
        return [{'role': 'system', 'content':
                 'You are a senior architect. Score 0.0-1.0: does this code contain all '
                 'required NFR patterns as code (not comments) and the Clean Architecture '
                 'layers? Return JSON only: {"score": float, "missing": [..], "passed": [..]}'},
                {'role': 'user', 'content':
                 f'Required NFRs: {", ".join(state.get("mandatory_nfrs", []))}\n\nCode:\n{code}'}]

    def _evaluate_output(self, response, state, ctx) -> float:
        try:
            review = json.loads(_strip_fences(_text(response)) or '{}')
            model_score = float(review.get('score', 0.0))
            if not 0.0 <= model_score <= 1.0:        # 40 for 0.40, or NaN: not a score
                model_score = 0.0
        except (AttributeError, ValueError, TypeError):
            review, model_score = {'parse_error': True}, 0.0
        code = '\n'.join(state.get(k, '') for k in
                         ('generated_observability', 'generated_nfr_module'))
        pattern = nfr_pattern_report(code, state.get('mandatory_nfrs', MANDATORY_NFRS))
        score = round(min(model_score, pattern['score']), 4)
        state['critic_report'] = {'score': score, 'model_score': model_score,
                                  'pattern_check': pattern,
                                  'missing': sorted(set(review.get('missing', [])) | set(pattern['missing'])),
                                  'passed': pattern['passed'],
                                  'not_checked': pattern['not_checked']}
        return score

    def _fallback(self, state, ctx):
        return {'text': 'Code review failed. Regenerating with stricter NFR prompt.', 'degraded': True}
```

The reference implementation adds three rules. A review without a score from 0 to 1 counts as 0.0. Python code that does not compile scores 0.0, whatever the review says, and the syntax error is named in `missing`. A requirement without a pattern in `NFR_PATTERNS` does not change the score; it is listed in `not_checked`, and `aidlc-build` prints it as `nfrs_not_checked`.

Do not assign `config['model_id']` inside `_apply_policy`: it mutates a dictionary shared by concurrent requests, so one request could switch another request's model. The chain passes the critic model per call instead.

### 3.5 Concurrency and Capacity

A2C describes one generation request. In a shared environment, several requests run at once, and each fans out into agents that call a model. This subsection states the bounds that apply. It changes none of the contracts above: `SDLCWorkflow` still routes a `DevRequest` through the same agents in the same order, `run()` is still not overridden, and the second-phase rule is unchanged — generating a class does not produce IaC or CI/CD; the workflow (`IaCAgent`, `CICDAgent`) must be invoked explicitly to do so.

> **Status.** This subsection specifies how the A2C classes use the framework's concurrency primitives. The A2C classes are implemented in `a2c_base.py` of the `a2c-framework` repository (Section 3.7) and run on E2A's `BaseAgent`, `BaseWorkflow`, `BaseToolService` and `BaseValidationService`. They are exercised by `smoke_test_a2c.py` and `smoke_test_aidlc_integration.py` against in-memory test doubles and scripted model responses; nothing has been validated against a live inference gateway, a live distributed store or production load. In addition, the G2C generators emit these rules into generated A2C code through the versioned system prompts, and `GeneratorCriticAgent.concurrency_findings()` flags generated code that adds its own semaphore or rate limiter, imports a provider SDK, or defines `_validate_state` (a text heuristic, not a proof). The primitives it relies on are the E2A reference scaffold's; see the Implementation Playbook, Section 2.19.

- **Model capacity belongs to the gateway.** Every agent in the workflow — including `IaCAgent`, `CICDAgent` and `CodeCriticAgent` — obtains its completion through `config['llm_service']`, a `BaseLLMAgentService`. The tenant-and-pod permit, the RPM/TPM quota and the per-call timeout apply to these calls as they do to any other agent. No A2C agent keeps its own semaphore or rate limiter, and none calls a provider SDK.
- **Fan-out is bounded.** The topology in Section 3.2 is sequential. If an implementation runs independent branches in parallel (for example generating code and IaC concurrently for a large project), the number of concurrent branches is a bounded setting, not unbounded, and each branch draws on the same gateway quota. Sizing the fleet's model concurrency must include the critic's regeneration retries (Implementation Playbook, Section 2.19).
- **Duplicate requests resolve once.** `generation_key` (`project_name:project_type:target_cloud`) is a business key; `BaseAgent`'s idempotency claim is the technical one. With a distributed idempotency store the claim is atomic, so two identical `DevRequest`s produce one generation: the second receives the stored result or an "in progress" outcome. In the reference implementation `SDLCWorkflow` claims `a2c:<project_name>:<project_type>:<target_cloud>` (tenant-scoped, so `tenant_id` is required) through `BaseWorkflow.execute()`; on a replay only `state['response']` is restored, which is why the run summary carries every generated artifact.
- **Tool writes are conditional where writers compete.** `CodeGenTool`, `IaCGenTool` and `CICDGenTool` write with an idempotency key of project and path (Section 7). Two different requests writing the same path are different writers; where that can happen, the write is conditional on the version the writer read, and the loser receives a typed conflict rather than silently overwriting. In the reference implementation `LocalArtifactWriter` reads each artifact's SHA-256 at the start of the run and writes only if the file still has that version: an identical file is `UNCHANGED`, a changed file is a `CONFLICT` (status `ARTIFACT_CONFLICT`, outcome `UNKNOWN` if some files were already committed), and nothing is overwritten silently.
- **Cancellation and overload are typed.** A request deadline, when set, caps each agent's wait and model call; a cancelled workflow releases its permits and stops at the next step boundary. A call that cannot obtain capacity within its bounded wait fails as a retryable rejection, and its quota is refunded.


### 3.6 Input Validation (BaseValidationService)

Input validation is not an agent responsibility, so agents carry no `_validate_state` hook. Validation sits in a `BaseValidationService` subclass (Implementation Playbook Section 2.2) that runs **before** `BaseWorkflow` or `BaseAgent` is instantiated, typically in a small separate compute tier. `BaseAgent.run()` therefore assumes state that has already passed validation.

How it works for A2C agents:

- `BaseValidationService.validate(agent_name, state, config=None, correlation_id=None, **kwargs)` looks up the validator registered for `agent_name` (`validator_registry`).
- Each agent has one `_validate_<agent_name>` method that checks the required `DevRequest` fields for that agent's domain.
- The result is a `ValidationResult` dict `{valid, errors, agent_name, correlation_id}`. A failure is a normal return value (an HTTP 400 body), not an exception.
- When no validator is registered, `strict_mode` decides whether the request is rejected or allowed.
- After schema validation succeeds, the abstract `_enforce_entitlement_gate` (ABAC) runs.
- `correlation_id` now originates in `validate()` and is propagated to the workflow and agents.

```python
class DevPlatformValidationService(BaseValidationService):
    """Validators for the A2C SDLC agents. Runs before the workflow starts."""

    def _validate_sdlc_assistant_agent(self, state, config=None, **kwargs):
        required = ['project_name', 'project_type', 'mandatory_nfrs', 'target_cloud', 'tenant_id']
        errors = [f'missing field: {k}' for k in required if k not in state]
        # v1.18.0: project_name follows P0's rule for names, and project_type is not empty
        if 'mandatory_nfrs' in state and not isinstance(state['mandatory_nfrs'], list):
            errors.append('mandatory_nfrs must be a list')
        return (not errors, errors)

    def _validate_code_critic_agent(self, state, config=None, **kwargs):
        errors = [f'missing field: {k}'
                  for k in ('generated_nfr_module', 'mandatory_nfrs') if k not in state]
        return (not errors, errors)

    def _enforce_entitlement_gate(self, agent_name, state, config=None, **kwargs):
        ...  # ABAC check for the calling principal; deployment-specific
```

Policy checks that depend on configuration at run time (for example the `approved_clouds` check in `_apply_policy()`) stay in the agent, because they are governance rules rather than input-shape checks.

*Note: the reference implementation is `DevPlatformValidationService` in `a2c_base.py`. Its registry maps `SDLCAssistantAgent`, `SDLCWorkflow` and `CodeCriticAgent` to the validators above (the workflow is validated as a whole with the `SDLCAssistantAgent` validator), and a configurable `entitlement_policy` callable can deny a request at the ABAC gate. The validators return `(valid, errors)`; `validate()` wraps that in the `ValidationResult` dictionary.*

### 3.7 Reference Implementation (`a2c_base.py`)

`a2c_base.py` in the `a2c-framework` repository implements this document on top of E2A, installed as the `e2a-framework` package at the version that `pyproject.toml` pins (v1.29.0 for A2C v1.21.0). The classes:

| Class | Role |
|:---|:---|
| `DevRequest` | The `TypedDict` input/output contract (Section 4). |
| `SDLCAssistantAgent` | A2C base agent: NFR injection, approved-cloud check, `generation_key`. Used alone it generates one code module in one call (the prototype pattern). |
| `RequirementsAgent`, `CodeGenAgent`, `IaCAgent`, `CICDAgent` | Specialists extending `SDLCAssistantAgent`. `CodeGenAgent` writes the observability module and the NFR module; its business-logic mode remains selectable but neither order runs it since v1.2. |
| `CodeCriticAgent` | Model review plus deterministic NFR-pattern check; reports the lower score (Section 3.4). |
| `SDLCAgentChain` | The node sequence `BaseWorkflow.execute()` runs as one unit. |
| `SDLCWorkflow` | `BaseWorkflow` subclass; `execute(dev_request, config)` is inherited and never overridden. |
| `DevPlatformValidationService` | The `_validate_<agent_name>` validators (Section 3.6). |
| `LocalArtifactWriter` | Conditional writes keyed by project and path (Section 3.5). |
| `CodeGenTool`, `IaCGenTool`, `CICDGenTool`, `TerraformValidateTool` | `BaseToolService` subclasses for remote writes (Section 7). |

**How `SDLCAgentChain` runs a request.**

1. It reads the settings below, builds the sequence (NFR-first by default), and reads the version of each artifact path when `project_root` is set.
2. It runs each agent with the per-step idempotency key `<generation_key>:<agent>:<mode>`, the shared deadline, and the agent limits. The critic runs with `model_id = critic_model_id` when that is set.
3. The deadline is checked before each step. An agent that records an error stops the chain with status `AGENT_FAILED`.
4. While the critic score is below `a2c_min_confidence` it regenerates the NFR module (and the observability module when that does not compile), passing the critic's `missing` list back as `regeneration_feedback`, up to `a2c_max_regenerations` times. If the score is still below the threshold the chain stops with status `CRITIC_THRESHOLD_NOT_MET`; nothing is written.
   **Coding convention (v1.24.0).** A request with `coding_convention` has the rules in the prompts of the code steps, and the critic also runs the checker of `aidlc-verify` over the generated Python. Its findings go back with `regeneration_feedback`, within the same `a2c_max_regenerations`. With `warn` the run finishes, lists them in `critic_report.convention`, and writes the passing code with the fewest; with `block` (from `block_from`) it ends with `CONVENTION_NOT_MET` and writes nothing.
   Since v1.15.0 the specification, infrastructure and pipeline texts are checked in the same way, right after their step: below the limit the step runs again with what is missing, up to the same number of times, then the run ends with `QUALITY_THRESHOLD_NOT_MET`. A password or key written as text ends it at once with `SECRET_IN_ARTIFACT`. In both cases nothing is written.
5. Only after the critic passes does it write the artifacts (default paths: `docs/a2c/spec.md`, `src/generated/observability.<ext>`, `src/generated/nfr.<ext>`, for Python `tests/test_nfr_contract.py`, `infra/main.tf`, `.github/workflows/a2c-ci.yml`; overridable with `a2c_artifact_paths`). `status` becomes `GENERATED`.

**Settings** (registered in E2A's central registry, resolved kwargs > config > environment > default):

| Key | Environment variable | Default | Meaning |
|:---|:---|:---|:---|
| `a2c_min_confidence` | `A2C_MIN_CONFIDENCE` | 0.75 | Agent fallback threshold and critic pass mark. |
| `a2c_max_latency` | `A2C_MAX_LATENCY` | 30.0 | Per-agent latency SLO in seconds. |
| `a2c_max_tokens` | `A2C_MAX_TOKENS` | 32000 | Per-agent token budget. |
| `a2c_max_regenerations` | `A2C_MAX_REGENERATIONS` | 2 | Repeats of a step whose result did not pass its check. |
| `a2c_sequence` | `A2C_SEQUENCE` | `nfr_first` | `nfr_first` or `topology`; any other value is refused before the first model call. |
| `a2c_write_artifacts` | `A2C_WRITE_ARTIFACTS` | true | Write artifacts into `dev_request.project_root`. |
| `critic_model_id` | `CRITIC_MODEL_ID` | unset | Model for `CodeCriticAgent` (a cheaper one). |

**Second-phase rule.** Class generation (G2C) never produces IaC or CI/CD. `SDLCWorkflow` must be run explicitly, after `DevPlatformValidationService.validate()`, with the `dev_request` that P0 hands off (P0 Framework Reference, Section 4).

**Evidence level.** The A2C tests use scripted model responses and in-memory stores. They show the sequencing, regeneration, conditional-write and replay behaviour; they do not show the quality of code a real model produces.

## 4. SDLCAssistantAgent

**DevRequest TypedDict — structured input replacing plain dict**

```python
from typing import TypedDict, List, Optional

class DevRequest(TypedDict, total=False):
    # Developer / P0 hand-off
    project_name: str       # e.g. 'SettlementEngine'
    project_type: str       # 'FastAPI Microservice' | 'Spring Boot' | 'LangGraph Agent'
    mandatory_nfrs: List[str]  # NFRs developer requested (A2C will add missing mandatory ones)
    context: str            # free-text domain context
    target_cloud: str       # 'aws' | 'gcp' | 'azure' | 'standalone'
    language: str           # 'python' | 'java'
    tenant_id: str          # required by SDLCWorkflow.execute()
    project_root: str       # P0 workspace; artifacts are written here
    # Written by A2C agents:
    generation_key: str     # business idempotency key
    spec: str               # output from RequirementsAgent
    generated_observability: str   # CodeGenAgent, observability mode
    generated_nfr_module: str      # CodeGenAgent, NFR mode
    generated_nfr_tests: str       # Python only: contract tests from a template (v1.7.0)
    generated_code: str     # CodeGenAgent business mode (not run since v1.2)
    port: int; package_name: str   # from P0 (v1.1.2)
    settings: List[dict]    # declared app settings (v1.2)
    generated_iac: str      # output from IaCAgent
    generated_cicd: str     # output from CICDAgent
    critic_report: dict     # CodeCriticAgent: score, model_score, pattern_check, missing, passed
    artifacts: dict         # relative path -> sha256 of what was written
    agent_scores: dict      # per-agent quality scores
    status: str             # GENERATED | AGENT_FAILED | CRITIC_THRESHOLD_NOT_MET | ARTIFACT_CONFLICT
                            # | QUALITY_THRESHOLD_NOT_MET | SECRET_IN_ARTIFACT | CONVENTION_NOT_MET
    trace_id: str           # written by BaseAgent.run()
    request_id: str         # written by BaseAgent.__ensure_idempotency
    errors: List[str]       # error accumulator
```

**SDLCAssistantAgent**

```python
# SDLCAssistantAgent — generates enterprise-grade microservice code (shortened from a2c_base.py)
# Inherits run() from BaseAgent. All NFR enforcement inherited.
# The model call is delegated to config['llm_service'] — not overridden.
from e2a_base import BaseAgent
import logging

MANDATORY_NFRS = ['Idempotency','Observability','CircuitBreaker',
                  'RetryWithBackoff','HealthCheck','GracefulShutdown']

class SDLCAssistantAgent(BaseAgent):
    agent_name = 'SDLCAssistantAgent'

    # No _validate_state here. The required-field check for this agent lives
    # in `_validate_sdlc_assistant_agent` on the validation service (see 3.6)
    # and has already passed before run() is called.

    def _apply_policy(self, state, ctx) -> None:
        # 1. Inject missing mandatory NFRs
        nfrs = state.get('mandatory_nfrs') or []
        injected = [n for n in MANDATORY_NFRS if n not in nfrs]
        state['mandatory_nfrs'] = [*nfrs, *injected]
        if injected:
            logging.info(f'A2C policy injection: {injected}')
        # 2. Validate approved cloud
        approved = ctx.setting('approved_clouds', ['aws','gcp','azure','standalone'])
        if state.get('target_cloud','').lower() not in approved:
            raise GovernanceViolationError(
                f"Cloud {state['target_cloud']} not approved")
        # 3. Business dedup key (NOT idempotency — that is BaseAgent.__ensure_idempotency)
        state['generation_key'] = (
            f"{state['project_name']}:{state['project_type']}"
            f":{state['target_cloud']}")

    def _build_messages(self, state, ctx) -> list:
        # Construct generation prompt encoding E2A patterns as requirements
        nfr_list = ', '.join(state['mandatory_nfrs'])
        lang = state.get('language', 'python')
        cloud = state.get('target_cloud', 'aws')
        system_prompt = (
            f'You are a Principal Cloud Architect generating production-ready {lang} code. '
            f'Generate a {state["project_type"]} named {state["project_name"]} for {cloud}. '
            f'Mandatory architecture requirements:\n'
            f'1. Clean Architecture: separate data model, interface contract, '
            f'   service layer, exposure layer.\n'
            f'2. All NFRs structurally implemented: {nfr_list}.\n'
            f'3. NFRs must appear as code (decorators, middleware, classes) '
            f'   not as comments.\n'
            f'4. Include structured logging (JSON), OTel tracing, /health endpoint.\n'
            f'5. Follow E2A Template Method: one public entry point, '
            f'   protected domain methods, private infrastructure helpers.'
        )
        return [
            {'role':'system','content': system_prompt},
            {'role':'user',  'content':
             f'Project context: {state.get("context","standard microservice")}'}
        ]

    def _evaluate_output(self, response, state, ctx) -> float:
        # Deterministic check: which requested NFRs appear as code. Comments and
        # docstrings are stripped first, so an NFR mentioned only in a comment
        # does not count. The CodeCriticAgent adds a model review on top.
        text = _strip_fences(_text(response))
        state[self.artifact_field] = text
        report = nfr_pattern_report(text, state.get('mandatory_nfrs', MANDATORY_NFRS))
        state['nfr_check_detail'] = report      # {score, passed, missing}
        state.setdefault('agent_scores', {})[self.agent_name] = report['score']
        return report['score']

    def _fallback(self, state, ctx):
        # Fall back to the best draft so far, flagged as degraded
        missing = (state.get('nfr_check_detail') or {}).get('missing', [])
        return {'text': state.get(self.artifact_field, ''), 'degraded': True,
                'note': f'quality gate below threshold; missing NFR patterns: {missing}'}

    def _handle_error(self, error, state, ctx):
        # Structured error logging with project context
        logging.error(f'[SDLCAssistantAgent]'
                      f'[{state.get("project_name","?")}] {error}')
        state.setdefault('errors',[]).append(str(error))
        return state

# run() is NOT overridden. Inherits from BaseAgent:
# idempotency, latency SLO, token budget, observability log, trace_id.

# Usage:
config = {
    'llm_service': llm_service,   # required: your BaseLLMAgentService
    'model_id': 'anthropic.claude-3-5-sonnet-20241022-v2:0',
    'approved_clouds': ['aws','gcp','azure'],
    'min_confidence': 0.75,   # share of requested NFR patterns that must appear as code
    'max_latency': 30.0,      # code gen takes longer than agent calls
    'max_tokens': 32000       # code gen requires large token budget
}
# Validation has already run upstream (BaseValidationService.validate, Section 3.6)
result = SDLCAssistantAgent().run(dev_request, config)
```

## 5. NFR-First Generation Sequence

A2C applies the same NFR-First development sequence from the E2A Enterprise Framework to code generation. Every generated project follows this sequence — the artifacts are produced in the order that reflects production-readiness priority.

| Phase | Agent / Tool | Artifact Generated | Enterprise Equivalent |
|:---|:---|:---|:---|
| 1 | `RequirementsAgent` | Project spec: TypedDict schema, NFR list, architecture layer map, E2A class mapping | Application package design + transport structure + interface contract |
| 2 | `IaCAgent` | Terraform: Lambda with API Gateway, Cloud Run or Container Apps, a queue with a dead-letter queue, secrets, remote state | Three-tier system landscape provisioning (DEV → QA → PROD) |
| 3 | `CodeGenAgent` (Observability) | Observability module: structlog JSON, OTel tracing, CloudWatch custom metrics, SLO checker, error budget | Analytical views + application lifecycle monitoring |
| 4 | `CICDAgent` | GitHub Actions: OIDC auth, tests, the E2A release gate, Trivy scan, image build, deploy, a rollback step (a placeholder until a cloud account exists) | Change transport with static-check approval gates |
| 5 | `CodeGenAgent` (NFRs) | NFR module: circuit breaker, retry with jittered backoff, idempotency claim; for Python also its contract tests | Platform resilience framework + authorisation objects |
| 6 | `CodeCriticAgent` | Validation report: NFR patterns confirmed present, architecture layers verified, quality score ≥ 0.75 | Static transport check + authorisation review + quality gate |

*Since v1.2 the business logic (former phase 6: agent classes, RAG pipeline, tool microservices, routers, workflow) is not generated by A2C. G2C generates the service's E2A v1.2 agents, workflow, governance, validation and tool stubs from the request's `harness.agents` declaration, and P0 the routers; A2C's critic reviews the observability and NFR modules.*

## 6. Domain-Specific Use Cases

A2C is applicable to any project that needs enterprise-grade generated code. The following use cases demonstrate the breadth of the framework. They describe the finished service: A2C writes the NFR and observability modules, Terraform and workflow, G2C the declared agents, workflow and tool stubs, and the domain logic is yours.

| Domain | DevRequest | Generated Artifacts | Mandatory NFRs Injected |
|:---|:---|:---|:---|
| Transportation Settlement Engine | FastAPI Microservice, AWS, Python, context: OData integration with a core ERP, high-volume freight orders | Settlement orchestrator, ledger service, audit-AI service, Terraform (Lambda), GitHub Actions with the release gate | Idempotency (DynamoDB conditional write), double-entry ledger invariant, saga compensation, RAGAS CI/CD gate, FinOps routing |
| Order-to-Cash Agentic AI | LangGraph Agent, AWS, Python, context: 5-agent orchestration, hybrid RAG, MCP tools | `BaseAgent` subclasses, `BaseRAGPipeline`, `BaseToolService`, Terraform (Lambda), GitHub Actions with OIDC | Scaffold includes reference hooks and tests. Validate idempotency, resilience, grounding and policy for the actual service. |
| Payment Reconciliation Engine | Spring Boot Microservice, Google Cloud or Azure, Java, context: reconcile payments vs ledger, fraud detection | Spring Boot service layers, @Idempotent AOP, Kafka consumer, Terraform (Cloud Run or Container Apps), GitHub Actions | @Idempotent annotation, double-entry invariant, Kafka DLQ, structured logging, circuit breaker per downstream |
| Developer Platform Itself | A2C Platform, Any Cloud, Python, context: generate enterprise-grade code from requirements | `SDLCAssistantAgent`, `CodeCriticAgent`, `IaCAgent`, `CICDAgent`, `CodeGenTool`, LangGraph `SDLCWorkflow` | All above: A2C is its own reference implementation |

## 7. A2C Tool Services

Generation tools use the E2A tool lifecycle. The workflow and configured storage bind idempotency and conditional writes. Approval and latency objectives depend on operation policy and deployment configuration.

**CodeGenTool — writes generated code to disk / repository**

```python
# BaseToolService subclass: write generated code files
# Idempotency: same project_name + file_path identifies the operation. The writer checks the expected version.
class CodeGenTool(BaseToolService):
    tool_name = 'code_gen'

    def _get_endpoint(self, config=None, **kwargs) -> str:
        return resolve_config('tool_base_url', config) + '/codegen/write'

    def _build_payload(self, payload, config=None, **kwargs) -> dict:
        return {
            'project_name': payload['project_name'],
            'file_path': payload['file_path'],
            'content': payload['content'],
            'language': payload.get('language', 'python'),
            'expected_version': payload.get('expected_version'),
            'idempotency_key': f"{payload['project_name']}:{payload['file_path']}"
        }

    def _validate_input(self, payload, config=None, **kwargs) -> bool:
        return all(k in payload for k in
                   ['project_name','file_path','content'])

# IaCGenTool — validates Terraform before writing
class IaCGenTool(BaseToolService):
    tool_name = 'iac_gen'

    def _validate_input(self, payload, config=None, **kwargs) -> bool:
        # Terraform plan validation before writing IaC files
        return ('terraform_hcl' in payload and
                len(payload['terraform_hcl']) > 100)
```

| Tool | Operation | Idempotency Contract | Validation Rule |
|:---|:---|:---|:---|
| `CodeGenTool` | WRITE | project_name + file_path as idempotency key. Identical content can be reused. A competing change returns a conflict. Different key = new file. | file_path, content, project_name required |
| `IaCGenTool` | WRITE | project_name + resource_type as idempotency key. Prevents duplicate Terraform resource generation. | terraform_hcl > 100 chars; valid HCL syntax |
| `CICDGenTool` | WRITE | project_name + workflow_name as idempotency key. Same workflow = overwrite. | workflow_yaml contains OIDC auth, build, deploy stages |
| `TerraformValidateTool` | READ | No idempotency (`tool.idempotency = False`). Read-only validation call. | HCL syntax validation via `terraform validate` |

## 8. Quick Reference

### 8.1 A2C vs E2A — At a Glance

| Aspect | E2A Framework | A2C Framework |
|:---|:---|:---|
| What it governs | Agentic AI applications (agents, RAG, tools, workflows) | Developer platform agents that generate enterprise software |
| Input to `run()` | `AgentState` (query, intent, retrieved_docs, response) | `DevRequest` (project_name, project_type, mandatory_nfrs, target_cloud) |
| Output of `run()` | Updated `AgentState` with response, tokens, trace_id | Updated `DevRequest` with generated_observability, generated_nfr_module, generated_iac, generated_cicd, critic_report |
| `_apply_policy` enforces | Tool deny-lists, must-cite rules, approval gates, governance violations | Mandatory NFR injection, approved cloud validation, business dedup key |
| Quality gate | `CriticAgent`: RAGAS groundedness ≥ 0.85 | `CodeCriticAgent`: model review and deterministic NFR-pattern check (comments ignored); the lower score must be ≥ 0.75 |
| Tool layer | `BaseToolService`: HTTP API calls to microservices | `BaseToolService`: file write, IaC validate, YAML generate |

### 8.2 DevRequest Resolution Chain

Resolution follows the central `E2A_CONFIG` registry (Implementation Playbook Section 5): call-time kwargs > config dict (developer input and `_apply_policy` injection) > environment variable > registered default, always through `resolve_config()`. A2C-specific keys are added with `register_config_key()`; no A2C class calls `os.getenv()`.

```python
# Developer provides:
state = {'project_name':'SettlementEngine','project_type':'FastAPI Microservice',
         'mandatory_nfrs':['Observability'],'target_cloud':'aws'}

# _apply_policy injects:
state['mandatory_nfrs'] += ['Idempotency','CircuitBreaker','RetryWithBackoff',
                            'HealthCheck','GracefulShutdown']  # policy-driven
state['generation_key'] = 'SettlementEngine:FastAPI Microservice:aws'

# BaseAgent.__ensure_idempotency adds:
state['request_id'] = 'uuid4-...'   # technical dedup, prevents re-generation

# BaseAgent.run() adds:
state['trace_id'] = 'uuid4-...'     # observability correlation ID
```

### 8.3 Implementation Checklist

**New SDLCAgent subclass:**

- Define `agent_name` class attribute
- Do NOT add a `_validate_state` to the agent. Register a `_validate_<agent_name>(state, config=None, **kwargs)` method on your `BaseValidationService` subclass that checks the required `DevRequest` fields for this agent's domain (see 3.6)
- Override `_apply_policy`: inject domain-specific mandatory NFRs and validate `approved_clouds`
- Override `_build_messages`: construct generation prompt encoding E2A patterns as hard requirements
- Override `_evaluate_output`: structural keyword check OR delegate to `CodeCriticAgent`
- Override `_fallback`: return link to E2A template or regeneration instruction
- DO NOT override `run()` — all NFR enforcement inherited from `BaseAgent`
- Set `max_latency`: 30.0 (code generation takes longer than agent calls)
- Set `max_tokens`: 16000-32000 (code generation requires large token budgets)
- Obtain every model completion through `config['llm_service']`; never add a local semaphore, rate limiter or provider call (Section 3.5)
- Bound any parallel branch fan-out, and make a write conditional where two requests can write the same path (Section 3.5)
- Register the agent in `SDLCWorkflow(agents=...)` and add its node to `REQUIRED_NODES` only if the workflow cannot run without it; set A2C limits through the `a2c_*` settings (Section 3.7), not by editing the shared config dictionary

*A2C Framework (Architecture-to-Code) · Built on E2A · github.com/subhamviky/e2a-framework · Subham Gupta*

---

## 9. Declarations and Upgrades (v1.2)

A request declares what projects used to patch by hand after scaffolding. `aidlc-build` reads each declaration once and the component that owns the file writes it.

```json
{
  "context": {"project_name": "orders", "runtime": "python", "platform": "aws",
              "dependencies": ["fastapi>=0.111"], "repository_layout": "monorepo"},
  "a2c_sdlc": {
    "settings": [
      {"name": "TABLE_NAME", "terraform": "aws_dynamodb_table.orders.name"},
      {"name": "LEDGER_URL", "default": "http://ledger.internal:8080"},
      {"name": "LEDGER_TOKEN", "secret": true}
    ],
    "contracts": ["contracts/order-event.v1.schema.json"]
  }
}
```

| Declaration | Result |
|:---|:---|
| `settings` | A Terraform variable and runtime environment variable per setting on AWS, GCP and Azure; a secret is declared in the cloud's secret store and referenced (Terraform never holds its value); `terraform` takes the value from the project's own Terraform; `.env.example`; `settings.py` (`load_settings()` names missing settings at start-up) or an `app:` block in `application.yml`; one `terraform test` assertion per setting. A default is one line of text and arrives unchanged, also with `${`, `%{` or an apostrophe. For Java, a default with `${` or an unpaired brace is refused, because Spring reads it as a placeholder (v1.18.0). |
| `contracts` | Pydantic models (Python) or Java records (Jackson) and a test that round-trips the schema's `examples`; unsupported JSON-Schema keywords are refused by name. Since v1.18.0: two contracts that become the same file are refused (name them `payment-v1` and `payment-v2`, because the name ends at the first dot); a field that a language does not allow, such as `from`, is `from_` in the code and `from` in the message (write it with `model_dump_json(by_alias=True)`); a value without one type is refused. Since v1.21.0 the rules on list items and beside a `$ref` count too; what one model cannot say is refused with the name of the field: a rule beside a `$ref` to an object, two different patterns, and a length or pattern of a number or a date. |
| `dependencies` (Java) | `group:artifact[:version][@scope]` is a Maven coordinate; a short name is a Spring starter. |
| `target_cloud` | One cloud for the whole build: `context.platform` has the same value, or is left out. `standalone` builds without Terraform. Java on `aws` is refused until there is a container template (v1.18.0), in template mode also when `SDLCWorkflow` is called directly (v1.21.0). |
| `repository_layout: monorepo` | A build that would replace a file at the root that it did not write is refused, and a failed build moves nothing (v1.18.0). The generated workflows run from the repository root, scoped to the service (`paths`, working directories, `hashFiles`, Maven cache). |

**Upgrades.** Every build writes `<project>/.a2c/manifest.json` (version, request, a SHA-256 per generated file). `aidlc-build --upgrade <project>` regenerates with the installed version and replaces the files you have not changed, adds new ones, writes `a2c-upgrade.patch` for the files you changed (apply with `git apply --reject`), and never touches files outside the manifest. A patch stays pending until the content of its file changes: until then every upgrade lists the file under `yours` and `still_pending` and writes the patch again. Afterwards it counts as handled, and `notes` says so once; the manifest keeps the open ones under `pending`. Since v1.10.1 it does not add a file the new version moved (reported under `moved`; yours stays) or a new file that needs a generated file you deleted (`needs_missing_file`). A project scaffolded before v1.2 passes `--baseline <dir>`: the same request rebuilt with its original A2C version. **One place names the output folder (v1.15.0):** `--output`. A request whose own `output_path` is another folder is refused, and an upgrade ignores a saved one. **A build that did not finish** has no manifest, but G2C and A2C record each file they write in `<project>/.a2c/generated.json`, so the next build still finds the ones you changed. **Your own new files stay yours (v1.21.0):** a build into a project that exists lists only the files that a build wrote, so a change to a file you added stops no later build. A manifest from before v1.21.0 may list such a file already; an entry stays until you remove it. Line endings alone (CRLF on Windows) are no change. **The coding convention** of an upgrade (v1.24.0) is the project's own `coding_convention.toml`, as edited, when the project records a convention; the record when the file is gone; a project that records none gets none. A new `--request` with the section outranks the file. An edited file gets no patch ([P0 reference](P0_FRAMEWORK_REFERENCE.md#coding-convention-v1230)).

**The API on AWS needs a login (v1.20.0).** API Gateway checks a token on every route before the function starts, also on `/health`. A plan needs `jwt_issuer` (the https address of your token issuer, for example a Cognito user pool) and `jwt_audience` (a list with at least one entry), and is refused without them. In the deployment workflow they are the repository variables `JWT_ISSUER` and `JWT_AUDIENCE` (`["client-id"]`). The gateway checks who calls; what the caller may do is for the service to check, from the claims in the request. For a test against a local AWS stand-in such as moto, set `environment = "local"` and `local_tests_without_login = true`; with any other environment the plan is refused. `jwt_issuer` and `jwt_audience` need a value there too, any valid one.

**The service on Azure is not public (v1.21.0).** The address of the Container App works only inside its Container Apps environment, so nobody on the internet reaches it. Before, everybody did, without a login. Put something that checks callers in front of it, inside the environment. Or, when the service itself checks every caller, open it with a file `infra/public.auto.tfvars`:

```hcl
public_without_login = true
```

The gate treats that file as infrastructure, so a maintainer has to allow it. On Google Cloud, Cloud Run asks every caller for an IAM login, and the template lets nobody in without one: give your callers the role `roles/run.invoker`. The tests check both on the files, and Terraform plans the Azure one against a mock provider; neither was tried in a real cloud account.

**Remote state (v1.20.0).** Terraform remembers in its state what it has created. The deployment workflow runs on a new machine each time, so `infra/main.tf` keeps the state in a storage of yours: S3 (with a lock file, Terraform 1.11 or later), Google Cloud Storage or Azure Blob Storage, which lock by themselves. A2C does not create that storage, and the deploy job stops and names what is missing. **None of this was tried in a real cloud account:** the tests check the files and the workflow's scripts, and Terraform plans against mock providers.

| Cloud | Repository variables | Object in the storage |
|:---|:---|:---|
| AWS | `TF_STATE_BUCKET`, `TF_STATE_REGION` | `<project>/dev/terraform.tfstate` |
| Google Cloud | `TF_STATE_BUCKET`, `GCP_PROJECT_ID` | `<project>/dev/default.tfstate` |
| Azure | `TF_STATE_STORAGE_ACCOUNT`, `TF_STATE_CONTAINER`, `AZURE_SUBSCRIPTION_ID` | `<project>/dev/terraform.tfstate` |

Create the storage once, by hand. **A state can contain secrets as plain text**, so keep it private, encrypted (all three clouds do that by default) and versioned, and let only the deployment identity and the few people who repair deployments read it:

```bash
# AWS. The deployment role needs s3:ListBucket on the bucket, s3:GetObject and s3:PutObject on the state object,
# and s3:GetObject, s3:PutObject and s3:DeleteObject on the same name with .tflock at the end.
aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" --create-bucket-configuration LocationConstraint="$REGION"   # us-east-1: without the last option
aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

# Google Cloud. The deployment account needs roles/storage.objectUser on this bucket.
gcloud storage buckets create "gs://$BUCKET" --location="$REGION" --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update "gs://$BUCKET" --versioning

# Azure. The deployment identity needs "Storage Blob Data Contributor" on this container.
az storage account create --name "$ACCOUNT" --resource-group "$GROUP" --location "$REGION" --sku Standard_LRS --allow-blob-public-access false --allow-shared-key-access false --min-tls-version TLS1_2
az storage account blob-service-properties update --account-name "$ACCOUNT" --resource-group "$GROUP" --enable-versioning true
az storage container create --name tfstate --account-name "$ACCOUNT" --auth-mode login
```

If you have already applied `infra/` from your own machine, move that state before the first run of the workflow, or the workflow creates everything again. Run this in `infra/`, where `terraform.tfstate` is, with the values that the step "Deploy" of the workflow uses; keep the local file until `terraform plan` shows no change, then delete it:

```bash
terraform init -migrate-state -backend-config="bucket=$BUCKET" -backend-config="key=<project>/dev/terraform.tfstate" -backend-config="region=$REGION"   # AWS
terraform init -migrate-state -backend-config="bucket=$BUCKET" -backend-config="prefix=<project>/dev"                                               # Google Cloud
terraform init -migrate-state -backend-config="storage_account_name=$ACCOUNT" -backend-config="container_name=tfstate" -backend-config="key=<project>/dev/terraform.tfstate"   # Azure
```

`terraform init -backend=false`, `validate` and `test` need no storage. To apply against moto or for a short trial with a local state, put `terraform { backend "local" {} }`, on three lines, in a file `infra/backend_override.tf` and do not commit it. The step after a failed deployment is a placeholder: it says that nothing was rolled back, and fails.

The design is in the A2C Framework Design Document, Sections 5.6, 5.7 and 8.8.

## 10. Evaluation Sets and the Release Gate (v1.2.1)

```jsonc
"a2c_sdlc": {"evaluation": {"set": "evals/golden.json", "redteam": "evals/redteam.json", "threshold": 0.85}}
```

For a Python service on E2A v1.2, this generates:
- `src/<package>/release/gate.py`, an `e2a.release.ProjectReleaseGate` subclass. With declared agents and a workflow it runs the service on each case (v1.6.0); without them, its `_score_case` and `_probe` stubs fail until written.
- The evaluation files: with declared agents, one runnable case per agent; otherwise one example case each.
- A CI step after the tests: `python -m <package>.release.gate --skip-tests`, with the declared threshold.

Without `evaluation`, an E2A v1.2 service's CI runs the generic gate (`python -m e2a.release --skip-tests`).

Since E2A v1.23.0 the gate is `INCOMPLETE`, with exit code 1, when a project has no evaluation cases or no red-team cases. A2C cannot know them, so for each set that the request does not declare, the generated CI step sets `E2A_RELEASE_GATE_ALLOW_MISSING_EVALS` (v1.19.0). Delete that setting when `evals/` has both files.

Phase C (`aidlc-build`) uses E2A's secret patterns. For a v1.2 project it also runs:
- strict `e2a.conformance` and `compileall` over `src/`;
- a check that each declared set is well formed. The cases are scored by the project CI, not at build time.

Design: wave C note C-04 (o2c-platform-hub).

## 11. Changing Existing Code, and the Developer's Trail (v1.5)

```bash
aidlc-change --project <service> --prompt "<the change>" [--target path::Class.method] [--kind feature|fix|refactor|breaking] --llm profile:<E2A profile> [--signoff] [--pr] [--allow-infra]
```

```bash
aidlc-build --request <file> --output . --commit [--signoff]
```

```bash
aidlc-build --upgrade <project> --commit
```

**Contract.**
- **The developer is the author** of every commit a run makes: the checkout's git identity, or in a workflow the person who started it, with the bot as committer. No identifiable developer: refused before anything is written.
- **Trailers**: `Change-Id`, `Assisted-by: a2c-framework/<version>:<model>`, `Prompt-Sha256`, and `AIDLC-Run` in a workflow. `Signed-off-by` only with `--signoff`; `Co-authored-by` for the tool only if `.a2c/policy.json` asks for it. Trailer lines in the model's text (`Signed-off-by`, `Reviewed-by` and similar) are removed, and the plan shows the commit text.
- **Branches**: `aidlc/<project>`, `aidlc-upgrade/<project>/<change-id>`, `aidlc-change/<project>/<change-id>`. A clean working tree is required; the main branch is never written; the tool never merges.
- **`aidlc-change` edits only what a developer could edit**: hooks, functions, tests and new modules inside the confirmed plan. Never a method E2A owns, `.a2c/`, `.env*`, versions, dependencies or the changelog; Terraform, CI files of any provider, container and compose files, and the rule files of coding agents only with `--allow-infra`. A path that goes through a link is refused. A declaration change goes through the request and `aidlc-build --upgrade --commit`.
- **An edit writes its own region and new names only.** A `replace` may bring a helper, an import or a constant whose name is new; an `add` may define new names only (in Java also an overload with other parameter types). Anything that exists already needs a target of its own in the plan. After each edit the file is read again: the code must be in its region, and nothing beside it may have changed.
- **Files without regions** (everything except Python and Java, for example `README.md` or YAML) can only be replaced as a whole, with the region `<file>`; `add` is refused. The plan shows it, and the result warns when most lines are gone.
- **Verification**: compile, E2A conformance (no new findings), secret scan, the critic's concurrency checks, the project's tests (green on the base commit first). Three attempts; then nothing is committed and `aidlc-change.patch` is left for the developer. In the workflow `aidlc-change.yml` the tests run in a later job, so a failing test ends the run instead of going back to the model. Each failed attempt is undone byte for byte, and a changed file that would not be in the commit stops it. **In a project with `coding_convention.toml` (v1.24.0)** the model is told its rules, and findings about the changed Python functions go back to it within the same three attempts, also with `warn`. With `warn` the passing edit with the fewest findings is committed, and the report, change record and pull request list them as `convention_findings`, beside the checks; with `block` a finding that remains refuses the change. So does work that the developer did while the plan was made or shown.
- **A Java project needs Maven.** Without it the run is refused before the model is asked.
- **An interrupted run** (an error, Ctrl-C) restores the files and removes its empty branch; what the developer wrote meanwhile stays. When only the commit is refused, for example by a hook, the finished edits stay on the run's branch, uncommitted. The next run then names that branch. It answers "already made" only when the branch holds the change record.
- **Records**: `.a2c/changes/<change-id>.json` (prompt, plan and test output redacted for secrets; the prompt also as its hash only), the next release's version, a `CHANGELOG.md` entry under *Unreleased*, `origins` in the manifest (a changed file is never replaced by `--upgrade`), and one audit event on the `a2c.audit` logger.
- **Workflows**: `aidlc-scaffold.yml` and `aidlc-change.yml` push with `git push` (the developer is the author, the bot the committer; unsigned) and keep the run's log and the model's answers as an artifact. `signed: true` (repositories that require signed commits): `a2c_signed_push` has GitHub's bot author and sign the commit, with the developer as `Co-authored-by`. A push that failed after it made the branch can simply run again; a branch with other commits is refused.
- **`aidlc-change.yml` has three jobs (v1.20.0)**, so code the model wrote never runs beside a token that can write. `propose` has the model's credentials and a token that only reads; it checks the change without running it (a Java change is compiled). `check` runs the project's tests with no secret, no `id-token` and a token that only reads. `open` pushes and opens the pull request, and runs nothing of the change. The patch, the commit's data and the result travel between them, and `check` and `open` compare their SHA-256 with the one of `propose` (`a2c_handoff`). The change record says that the tests did not run in `propose`; the pull request links the run where they did. The job `check` can still use the network.
- **`aidlc-scaffold.yml` has two jobs (v1.21.0)**, for the same reason. `generate` runs `aidlc-build` with a token that only reads. `push` makes the same commit again from an artifact, compares its SHA-256 with the one of `generate`, and pushes it; it runs nothing of the service. It accepts only new files: the folder of the project, and the project's own workflows and Copilot instructions at the repository root. The inputs are as before; use the same tag in `uses` and `a2c_ref`. This was not tried in a real run on GitHub.
- **The key of the model's provider** is the one secret `model_api_key`, and `model_api_key_env` names the variable in which the profile looks for it, for example `GEMINI_API_KEY`. Only the step that calls the model gets it. A profile that needs no key (Google Cloud federation) or `llm: replay:<file>` needs neither. This was not tried with a real provider account.

**Project policy** (`.a2c/policy.json`, written by people):

```json
{"prompt_storage": "text", "attribution": {"co_author": false, "co_author_identity": ""}}
```

Python projects since v1.5.0. Java projects (Maven, e2a-java) since v1.5.1: a region is `Type.method` or `Type`; the methods e2a-java declares `final` (read with `javap`) are owned; Maven compiles and tests every attempt. Design: hub note AD-01 (o2c-platform-hub); A2C design document Sections 5.9 and 8.9.

## 12. Managed Coding Agents: Standing Context and the Gate (v1.10.0)

**Standing context (B-4).** `a2c_standing_context.write_standing_context()` runs at the end of a successful `aidlc-build`. It writes `AGENTS.md`, `CLAUDE.md` (`@AGENTS.md`) and `.github/instructions/<project>.instructions.md` (`applyTo` the service; moved to the repository root in a monorepo) from the request: the service description, its agents, mandatory NFRs and settings, the rules in `RULES`, and the `aidlc-verify` command. All three are in the manifest's `files`, so an upgrade replaces them when they are untouched and patches them when they are not.

**The gate.** `aidlc-verify --project <dir> --base <ref>` (`a2c_verify.py`) diffs the project against the merge base with `<ref>` and runs:

| Check | Fails when |
|---|---|
| paths | `.a2c/` or `.env.example` changed without `--allow-regeneration`; a declaration (`pyproject.toml`, `pom.xml`, `setup.py`, lock, requirements and constraints files, and the manifests of Node, Go and Gradle) changed without it; Terraform, CI (GitHub, GitLab, Jenkins, Azure Pipelines, CodeBuild, Cloud Build and others), Dockerfile, Containerfile or compose changed without `--allow-infra`; a rule or settings file of a coding agent (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.claude/`, `.mcp.json`, `.codex/`, `.cursor/`, `.vscode/`, `.devcontainer/`, Copilot's files under `.github/` and others) changed without it, unless the file is exactly as A2C wrote it (its hash in the manifest of the project, or in any manifest with the regeneration allowance); any other `.env*` file changed. CI files and agent files are checked in the whole repository, the others in the project folder (v1.20.0). The names are in `a2c_change.INFRA`, `PIPELINE`, `AGENT_FILES` and `DEPENDENCIES`, the same for `aidlc-change`. A list of names is never complete |
| fewer_tests | the changed test and evaluation files together have fewer tests, fewer tests that run (a skip or `xfail` counts as not run), fewer checks, or fewer files, cases or expectations in `evals/` than before, without `--allow-fewer-tests` (v1.19.0). Tests are pytest functions in `test_*.py` and `*_test.py`, and JUnit tests in `src/test`. A Python test that ran before and is skipped now is also reported when new tests were added. A renamed or moved test counts the same. The gate counts and does not judge: a test replaced by an empty one, or an expectation with another value, is for the review |
| compile | a changed Python file does not compile; in a Maven project, a changed Java file does not compile or Maven is missing. With `--no-project-code` Java is not compiled, and the report says so (v1.21.0) |
| conformance | `e2a.conformance` reports a finding the base did not have (compared without line numbers, so moved code is not new) |
| secret_scan | E2A's `SECRET_PATTERNS` match a changed file |
| critic_concurrency | the A2C critic's rules match a changed Python file |
| tests | only with `--test-command`; otherwise reported as not run |
| convention (v1.22.0) | only for a project with `coding_convention.toml`: the file is wrong, or a changed Python function breaks it while it says `block`. With `warn` the findings are listed and the check passes. Java is not checked yet |

**The coding convention (v1.22.0).** `coding_convention.toml` in the project folder turns the check on; the [coding standard](https://github.com/subhamviky/e2a-framework/blob/main/docs/coding-standard.md) has the file format, the profiles and what is reported, and the [design](design/a2c/A2C_FRAMEWORK_DESIGN.md), section 5.12, its limits. The smallest file is one line, `profile = "e2a-default"`. The same check runs alone, before a commit too:

```bash
aidlc-convention --project reconciliation-service --base origin/main      # exit 0 passed, 1 blocked, 2 cannot run
```

**The gate checks commits.** When the project has changes that are not committed, it stops with a message and exit status 2. Untracked build output (`build/`, `dist/`, `target/`, `__pycache__/`, `*.egg-info/`) is left out.

An `aidlc-build --upgrade` or `aidlc-change` pull request writes `.a2c/` records (the manifest, `.a2c/changes/<id>.json`), so it needs `--allow-regeneration`: in CI, a maintainer's label confirming the records come from that run. The gate cannot tell a genuine record from a hand-written one; that is the maintainer's check. With that allowance, an `AGENTS.md` or another agent file that A2C wrote passes too, because the manifest has its hash. A workflow at the root that A2C generated needs `--allow-infra` as well.

**Who may give an allowance (v1.20.0).** On GitHub, `aidlc-verify.yml` does not trust a label by itself, because whoever may edit a pull request can set one. The inputs `allow_infra`, `allow_regeneration` and `allow_fewer_tests` only ask. `a2c_allowance` then reads the timeline of the pull request, and the label (`aidlc:allow-infra`, `aidlc:regeneration`, `aidlc:allow-fewer-tests`) counts only when:

- a person set it last: no bot, and no app that acts in a person's name;
- this person has the role write, maintain or admin, and did not open the pull request;
- it was set after the last push, and the base branch was not changed since. After another commit, a maintainer removes the label and sets it again.

What cannot be read gives no allowance, and the run says why. The time of the last push comes from GitHub's record of the branch, not from the dates in the commits.

**The workflow in your repository.** This is a complete caller, for example `.github/workflows/aidlc-verify.yml`:

```yaml
name: aidlc-verify
on:
  pull_request:
    types: [opened, synchronize, reopened, labeled, unlabeled]
jobs:
  aidlc-verify:
    permissions:
      contents: read
      pull-requests: read
    uses: subhamviky/a2c-framework/.github/workflows/aidlc-verify.yml@v1.24.0
    with:
      project: reconciliation-service
      a2c_ref: v1.24.0
      allow_infra: ${{ contains(github.event.pull_request.labels.*.name, 'aidlc:allow-infra') }}
      allow_regeneration: ${{ contains(github.event.pull_request.labels.*.name, 'aidlc:regeneration') }}
      allow_fewer_tests: ${{ contains(github.event.pull_request.labels.*.name, 'aidlc:allow-fewer-tests') }}
```

A caller that moves here from v1.19.0 or earlier needs three things:

- `pull-requests: read` beside `contents: read`. Without it, GitHub does not start the workflow.
- the events `labeled` and `unlabeled`. Without them, a label starts no new run.
- the same tag in `uses` and in `a2c_ref`. The workflow calls programs and options of its own version, so an older `a2c_ref` fails.

Require one check, `aidlc-verify / verify`: the name of your job, then the name of the job in the reusable workflow.

**Agents open pull requests from another account.** The person who opened a pull request cannot allow it. So give your agents an account of their own, or a GitHub App: then they are the author, and your label counts. This strict rule is the default and fits normal use. Do not set `AIDLC_SOLE_MAINTAINER` for normal use; it gives the rule up for one person.

**Code of the pull request runs in a job of its own (v1.21.0).** Maven, `install_command` and `test_command` run code of the pull request, and that code could change the gate beside it. So the workflow has two jobs. `project-code` compiles a Java project with a changed Java file, after it installed Java 21 and e2a-java at the version the `pom.xml` names, and runs your two commands. It has no secret, and a token that only reads. `verify` is the gate: it only reads files (`aidlc-verify --no-project-code`), takes from the other job only whether it succeeded, and fails when it did not. The commands and the inputs are as before, with two differences: the tests also run when the gate finds something, and the report of the gate no longer has their result, which is in the log of `project-code`. Code of the pull request can still make its own tests pass; "fewer tests" and the review are for that. The GitLab template still has one job, so there Maven and `AIDLC_TEST_COMMAND` run code of the merge request beside the gate. What GitHub does with the two jobs was not tried in a real run; the steps of both are tested offline.

Two variables of the repository change who counts (Settings > Secrets and variables > Actions > Variables; a pull request cannot change them):

| Variable | Meaning |
|---|---|
| `AIDLC_MAINTAINERS` | Logins, separated by commas. Only these count, and they still need the role |
| `AIDLC_SOLE_MAINTAINER` | One login. This person, with the role admin, may also allow a pull request they opened. Every other rule stays |

Set `AIDLC_MAINTAINERS` when an agent has a user account of its own with the role write: to GitHub that is a person too. GitHub may not pass variables to a pull request from a fork; then everybody with the role counts, but still not the person who opened it.

**If you are the only maintainer:** without a setting, you cannot allow a pull request you opened yourself. The better way is to let agents open pull requests under another account, or through `aidlc-change.yml`, whose pull requests the workflow opens; then you are not the author and your label counts. `AIDLC_SOLE_MAINTAINER` with your login is the exception for a repository where that is not possible. Then your label only says that you looked. An agent that works with your own token looks like you to GitHub, so do not give one a token that can set labels.

On GitLab, `ci-templates/aidlc-verify.gitlab-ci.yml` still reads the labels only: it does not know who set them. There, restrict who may edit merge requests.

**What the gate cannot protect.** It is a script that the repository itself calls. On `pull_request`, GitHub runs the workflow files of the pull request, so a pull request can bring a workflow that does not call the gate, or a job with the same name that always passes. When the gate runs, it reports a changed workflow; when it does not run, it reports nothing. Only settings outside the files help:

1. a `CODEOWNERS` file for the pipeline and agent files:

   ```
   /.github/           @your-login
   /.gitlab-ci.yml     @your-login
   **/AGENTS.md        @your-login
   **/CLAUDE.md        @your-login
   **/.claude/         @your-login
   **/.mcp.json        @your-login
   **/.codex/          @your-login
   **/.cursor/         @your-login
   ```

2. a ruleset (or branch protection) for the main branch that requires a pull request, a review from code owners, a new review after a push, and the check `aidlc-verify / verify`. In an organization, a ruleset can also require a workflow from another repository, if your plan has it. Nobody can approve an own pull request: if you are alone, put yourself on the bypass list, and the rule still holds for agents and bots with another account.

The names of agent files are a list, and a list is never complete. `CLAUDE.md` can import other files, and the gate does not follow them.

The baseline's conformance runs in a temporary `git worktree` of the merge base, removed afterwards. The checks after paths are `a2c_change.verify()`, unchanged except that its conformance comparison now ignores line numbers (the same fix applies to `aidlc-change`).

## 13. The Request Schema (v1.11.0)

`a2c_request_schema` describes the requests of the three entry points a person writes, and `schema/a2c-request.schema.json` is its export.

| Entry | Request | Command |
|---|---|---|
| `aidlc-build` | `AIDLCPipelineRequest`: `context` (P0), `harness` (G2C), `prompt`, `a2c_sdlc` (A2C) | `aidlc-build --request request.json` |
| `g2c-generate` | `GeneratorRequest` | `POST /generate`, or `GeneratorFactory.create(request).generate(request, config)` |
| `p0-bootstrap` | `ScaffoldRequest` | `ProjectBootstrapperFactory.create(request, config).bootstrap(request, config)` |

**What the document holds:**
- **`$defs`:** a JSON Schema per request, with UI hints: `x-section`, `x-derived` (filled by the build) and `x-suggestions`.
- **`x-rules`:** declarative cross-field rules.
  - `error` rules are what the code refuses. Each names the code that enforces it and carries an example request it refuses.
  - `ui` rules only shape a form: hide a field, offer values, derive one field from another.
- **`x-scenarios`:** one ready request per supported variation, with the phases it runs.

**How the schema follows the code:**
- Enumerated values are read from the code that enforces them:
  - the bootstrapper registry (only Python + Poetry and Java + Maven are registered);
  - the generator factory;
  - the governance stages, and e2a-java's subset of them;
  - the NFR patterns and the evaluation keys.
- `smoke_test_request_schema.py` checks the two agree:
  - every example and scenario is valid for both;
  - every error rule's example is refused by both;
  - four scenarios build offline, one with A2C off.

**The continuing commands (v1.12.0, schema version 1.1):**
- `x-commands` describes `aidlc-build` (create and `--upgrade`), `aidlc-change`, `aidlc-session`, `aidlc-verify` and `aidlc-provenance report` / `mark`. The options are read from each command's argparse parser (`build_parser()`; `aidlc-change`'s `parser()`).
- `x-command-rules` holds the checks between options that each command makes. `x-command-scenarios` holds eleven ready command lines.
- `command_line()` renders options in the parser's order; `validate_command()` checks them.
- The smoke test runs each scenario through the command's own argument checks, and each rule's example must be refused by them.

**Two facts the schema records:**
- `aidlc-build` with A2C off (`a2c_sdlc.enabled: false`) builds the G2C classes and the P0 scaffold, skips Phase B, and Phase C checks what ran (v1.11.1; v1.11.0 failed such a build because Phase C always required A2C's artifacts).
- An E2A v1.2 agent always takes its base class from the installed package, so "abstract and inherited in one call" is an A2C variation.

## Related Documents and Diagrams

The full high- and low-level design of A2C is in [`design/a2c/`](design/a2c/A2C_FRAMEWORK_DESIGN.md), with every diagram as PNG plus PlantUML or Graphviz source. This reference remains the contract; the design document explains how it fits together.

![Figure — SDLCAgentChain: NFR-first order, critic loop, writes last](design/a2c/images/04_workflow.png)

*Figure — SDLCAgentChain: NFR-first order, critic loop, writes last*

![Figure — _apply_policy(): NFR injection before any model call](design/a2c/images/05_apply_policy.png)

*Figure — _apply_policy(): NFR injection before any model call*

The family-level design (how E2A, P0, G2C, A2C and AI-DLC fit together, claim namespaces and open cross-framework gaps) is in the `e2a-framework` repository: [`docs/design/system/E2A_FAMILY_SYSTEM_DESIGN.md`](https://github.com/subhamviky/e2a-framework/blob/main/docs/design/system/E2A_FAMILY_SYSTEM_DESIGN.md).

## Adaptive Python scaffolds

Set `context.adaptive` to `true` in an AI-DLC request, or `scaffold.adaptive`
in a P0 configuration. This option targets Python 3.12 and Poetry.
The generated `adaptive` extra pins orchestration v0.6.3 and E2A v1.30.0. The local interactive session evaluates the prepared answer with the trusted policy and uses one fewer model request per accepted offline replay turn. Generated applications retain the orchestration runtime default.
Install with `poetry install -E adaptive`. The normal generated workflow uses
E2A Steps and Route. The generator and adaptive scaffold use the same released core source for this version.

The starter includes a rules-first routing hook, an application-authorized read
wrapper, an optional in-memory conversation store, bounded inference settings and
synthetic evaluation fixtures. The application supplies trusted identity, tool
bindings, authorization, redaction, evaluation and pricing. Wire the read entry
point only when the application defines those controls. The generator does not
expose an adaptive HTTP endpoint. Workflow writes stay under the existing E2A
workflow and approval boundary.

The generated runtime accepts existing `(description, projection)` read
descriptors and trusted `LogicalRead` descriptors from a versioned E2A registry.
Register logical descriptors only after defining identity and implementation
grants in application code. Leave the generated bindings with the application
owner. A scaffold replay preserves application-owned files.

`langgraph_agent` remains accepted as a deprecated Python service alias and
retains the legacy package folders. Migrate the request to `fastapi_microservice`
and select adaptive mode explicitly if needed. Use a fresh output directory to
preview a scaffold change, then review it against the consumer's existing files.

## Read-only engineering session preview

The optional `interactive` extra targets Python 3.12 and later Python 3
versions. An embedding host constructs `RepositorySnapshot` with an explicit
local repository root and a small list of allowed files, then creates an
`EngineeringSession` with a verified owner, authorization and redaction
callbacks. The session can read a known file directly or investigate a
question through a caller-provided governed model and output evaluator.
The repository content is untrusted evidence.

Reads use committed regular text files and have a 2 KiB limit. Reads ignore
working-tree edits. A changed HEAD blocks snapshot reads until an explicit refresh. The in-memory
conversation store uses versioned turns and expires after 30 minutes by
default. The orchestration helper bounds the history passed to the model.
No material actions are exposed through this preview. Run the existing
structured build or change entry points for implementation.

The direct `/read` route and adaptive investigation
share one versioned capability declaration. Direct reads grant only the
local source implementation and require no adaptive import. Adaptive investigation registers one
versioned source capability and can delegate the same authorized read to a
deterministic local specialist. Both paths use the committed snapshot, the same
path checks and a shared turn ledger. Spec grants expose a separate
deterministic read of committed specifications. Draft planning, code
generation and test execution remain in the existing explicit command and
reviewed change paths. The model receives bounded, redacted evidence and
logical provenance. Standalone generated paths retain their existing pins.

Run `aidlc-session /path/to/repo --allow README.md --policy-factory my_policy:build`
to start a single-user session. The operator chooses the trusted factory at
startup. The factory returns the model configuration, evidence evaluator,
redactor and price ceilings. Use `/read README.md` for a direct read, plain
text for investigation, and `/quit` to finish.
Use `--specialist-reads` to select the local specialist, and repeat
`--allow-spec PATH` to expose explicitly granted committed specifications.
The existing `/spec` and `/refine` commands manage the local draft separately.
Use `/refresh` to switch to a new committed snapshot and revalidate evidence.
Omit `--specialist-reads` to use the logical direct implementation. For a version rollback, restore the earlier A2C version and its dependency set together. Each response is a JSON line.
The session does not load cloud credentials or choose a provider on its own.
Without an explicit factory the command exposes only direct reads with source
text withheld.

### Hand an exact local review to AI-DLC

Use `aidlc-change --reviewed-plan <file> --reviewed-digest <sha256>` with the
original `--prompt` or `--prompt-file` and a selected local project. The trusted
operator supplies the SHA-256 of the exact UTF-8 JSON bytes after reviewing them.
The envelope contains:

| Field | Value |
|---|---|
| `repository` and `project` | Absolute Git root and project path relative to that root |
| `base_commit` | Reviewed full Git commit SHA |
| `reviewer` | Verified local Git developer email |
| `prompt_sha256` | SHA-256 of the original request text |
| `spec_path` and `spec_sha256` | Repository-relative committed specification path and SHA-256 of its bytes |
| `plan` | Existing AI-DLC plan object with `kind`, `subject`, `targets` and optional plan metadata |

A local digest is an integrity check at the operator boundary. Remote approval
or signed identity would need its own trusted record. Keep the envelope outside
the target working tree. The command checks it again immediately before creating
a branch. It uses the approved targets, existing edit verification and bounded
correction. It records the envelope digest in the change evidence. Test overrides,
infrastructure changes and remote PR operations are disallowed in this mode.
An existing branch for the request blocks redispatch and requires inspection
of the change record. Use a disposable checkout for the reference scenario.

The interactive evidence session remains read-only. The operator invokes this
handoff explicitly through the existing change command.

### Recover local change status

Start a fresh session with a grant for a known change in a named top-level
project. For example, add `--allow-change sample:chg-12345678` and enter
`/status sample chg-12345678`. Status uses the exact local AI-DLC branch ref
and its committed provenance and works after a session restart or a HEAD
change. It returns the commit and recorded check counts. Status is a direct
read with zero inference calls. The grant is separate from model-visible
source grants.

A missing branch, an uncommitted run, or a branch tip that does not match the
recorded base produces `unresolved`. The command never retries execution.
It reads local Git evidence and does not establish whether a branch was
merged, pushed, or deployed. Preserve the branch until review if this status
lookup is needed. The dispatcher still requires explicit operator review and
remains outside the adaptive evidence loop.

### Refine a requirement in a local session

Grant a committed UTF-8 JSON specification with `--allow spec.json`. The
specification must have a `requirements` array with unique string IDs and
text. It can also include purpose, non-functional requirements and acceptance
criteria. The session applies the operator's redaction policy before exposing
the specification.

- `/spec spec.json` opens the proposed draft at version zero.
- `/refine {"path":"spec.json","version":0,"id":"R1","text":"Verify the receipt."}`
  revises one requirement's text. The result reports the affected ID, draft
  version and hash of the original approved specification.
- A competing edit at the same version fails. Reload the draft before
  refining again. A change of Git HEAD requires an explicit refresh.

These commands use direct execution with zero inference calls. Operators can
discuss requirements with the adaptive read path and apply a specific edit
explicitly. Drafts are session-local and do not overwrite source files or grant
approval. Commit the reviewed specification through the normal repository
process before reviewing a new `aidlc-change` envelope.

### Python change verification

The default pytest command uses a fresh temporary Python bytecode cache for
each verification run. This ensures rapid edits of the same size and file
timestamp are tested from the current source. The temporary cache is removed
after the test process exits. Custom test commands manage their own caches.

### Refresh the repository snapshot within a session

Use `/refresh` after inspecting a new local Git commit. It keeps the
conversation ID and turn version and checks the currently granted file set
against the previous snapshot. If the granted file entries are identical,
prior authorized context and draft versions remain usable. If any entry
changes, the session excludes earlier evidence turns from future prompts and
invalidates draft versions. Reload the specification before refining again.

This comparison covers the granted committed files. Include relevant specs
and dependency declarations in the grant when they matter. The current
conversation helper tracks no per-answer dependencies, so a change to any
granted file invalidates all prior evidence context in that session. Existing
approval and change-status commands still verify their own authoritative
Git and specification state. Refresh never updates files, reruns a change
or extends an approval to a new commit.
