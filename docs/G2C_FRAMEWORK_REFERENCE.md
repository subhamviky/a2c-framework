# G2C — Generate-to-Class Framework

<!-- e2a-docs-link -->
**Documentation:** [Enterprise-to-Agentic (E2A) Framework Documentation](https://subhamviky.github.io/e2a-docs/) · [Create only the classes](https://subhamviky.github.io/e2a-docs/build/guides/#create-only-the-classes) · [Build manual (PDF)](https://github.com/subhamviky/e2a-docs/blob/main/pdf/E2A_Build_Manual.pdf)
<!-- /e2a-docs-link -->

**Agentic AI Generator Classes for E2A, A2C, and P0 Frameworks**

E2A-governed generators that produce E2A abstract classes, A2C abstract classes, and inherited concrete implementations via LLM

Extends: A2C Framework | Requires: E2A Framework, P0 Framework | Generator runtime: Python

github.com/subhamviky/a2c-framework

Author: Subham Gupta, Staff Architect & AI Architect

## 1. Executive Summary

The G2C (Generate-to-Class) Framework is the top layer of the framework stack. It provides a set of agentic AI generator classes that use LLM calls to generate E2A abstract classes, A2C abstract classes, and their concrete inherited implementations. Every generator class is written in Python. Every generated output is runtime-agnostic — Python, Java, Node, or Go — determined entirely by the `runtime` parameter in the request.

A developer who needs a new E2A agent, an A2C SDLC workflow, or a complete scaffolded project provides a single JSON config or natural-language prompt. G2C resolves or generates the abstract class, scaffolds the project structure via P0, generates the class via LLM (or from templates), validates the output through a `GeneratorCriticAgent` quality gate, and writes all files. One call. One result.

> **The Self-Referential Design Principle.** All G2C generator classes are themselves E2A-governed agents. Every generator inherits from `BaseGeneratorAgent`, which follows the same Template Method Pattern as E2A's `BaseAgent`: one PUBLIC entry point (`generate()`), PROTECTED domain hooks, PRIVATE infrastructure methods (`__write_file`, `__generate_key`) and a model call delegated to a `BaseLLMAgentService`. The agent is governed by E2A. The output follows E2A. The framework stack is self-generating.

| Layer | Framework | Entry Point | What it produces | Built on |
|:---|:---|:---|:---|:---|
| 1 | E2A | `agent.run()` | Governed agentic AI agents, RAG pipelines, tool services | — |
| 2 | A2C | `sdlc_agent.run()` | Microservice code, Terraform IaC, GitHub Actions CI/CD | E2A |
| 3 | P0 | `bootstrapper.bootstrap()` | Project structure, build manifests, Dockerfile, Makefile | Alongside A2C |
| 4 | G2C (this document) | `generator.generate()` | E2A/A2C abstract classes, inherited class files, scaffolded projects | E2A + A2C + P0 |

## 2. Design Principles

### 2.1 Four Generator Classes

G2C provides four generator classes, each with a single responsibility:

| Generator Class | generator_type | Generates | P0 scaffold? |
|:---|:---|:---|:---|
| `E2AAbstractClassGenerator` | `'e2a_abstract'` | `e2a_base.py` or `E2ABase.java` — the E2A abstract class foundation | No — standalone file only |
| `A2CAbstractClassGenerator` | `'a2c_abstract'` | `a2c_base.py` — `SDLCAssistantAgent`, `DevRequest`, `SDLCWorkflow` | No — standalone file only |
| `E2AInheritedClassGenerator` | `'e2a_inherited'` | Agents on the installed E2A library, with their workflow, governance, tools and tests (Python, Java) + P0 project scaffold | Yes, when `scaffold` is given |
| `A2CInheritedClassGenerator` | `'a2c_inherited'` | E2A + A2C abstract classes (if needed) + P0 scaffold + `SDLCAssistantAgent` subclass | Yes, when `scaffold` is given |

### 2.2 BaseGeneratorAgent — Shared Base

All four generators inherit from `BaseGeneratorAgent(ABC)`. Cross-cutting concerns — LLM delegation (to `BaseLLMAgentService`), idempotency, latency SLO, token budget, quality gate, file writing, and observability — are enforced once in the base class via the Template Method Pattern. Subclasses override only domain-specific protected methods.

### 2.3 Runtime Agnosticism

The generator class is written in Python. The generated output is runtime-agnostic. The same `E2AAbstractClassGenerator` instance generates a Python abstract class or a Java abstract class based solely on `request['runtime']`. The generator never executes or imports the code it generates; the critic only checks its syntax, and compiles Java that needs nothing but its base. The `_write_output()` method writes the LLM response string to a file with the runtime-correct extension.

| request['runtime'] | Output file | Language pattern | Import style in generated code |
|:---|:---|:---|:---|
| `'python'` | `e2a_base.py` | Python 3.x ABC with `@abstractmethod` decorators | `from common.e2a_base import BaseAgent`; `from e2a import BaseAgent` in an `e2a_inherited` class |
| `'java'` | `E2ABase.java` | Java 21 abstract class with final template methods | `import com.company.common.E2ABase.BaseAgent` |
| `'node'` | `e2aBase.ts` | TypeScript abstract class with abstract methods | `import { BaseAgent } from './e2aBase'` |
| `'go'` | `e2a_base.go` | Go interface + struct with embedded base methods | `import 'github.com/org/e2a'` |

### 2.4 Abstract Class Source — Three Modes

For `a2c_inherited`, the abstract class can come from three sources. An `e2a_inherited` class always takes it from the installed library (`package`, with `e2a` in Python and `com.subhamviky.e2a` in Java); another value has no effect (since v1.3.0). If `abstract_class_source` is not provided, it defaults to `'generate'` — the abstract class is created automatically before the inherited class generation begins.

| Source mode | When to use | abstract_class_source value |
|:---|:---|:---|
| **Generate (default)** | No abstract class exists yet. Generator calls `E2AAbstractClassGenerator` internally and places the output in `common/` before generating the inherited class. | `'generate'` (default when not specified) |
| **Path** | Abstract class file already exists locally. Generator reads from `abstract_class_path` and uses the content as LLM context. | `'path'` |
| **Package** | Abstract class published as pip/Maven package. Generator produces the inherited class with the correct package import statement. | `'package'` + `package_name` field |

### 2.5 System Prompt Auto-Build

The system prompt encoding E2A NFR guardrails, governance, and reliability patterns is always auto-built from versioned prompt files stored in `a2c_assets/prompts/`. Whether or not `system_prompt_additions` is provided by the developer, the full E2A framework specification is always present in the system prompt. `system_prompt_additions` only adds domain/team-specific rules on top of the mandatory base.

### 2.6 Abstract Class Distribution — Standalone vs Library

Abstract classes can be distributed as standalone files or as published packages. G2C supports both distribution modes through the `abstract_class_source` field. Publishing as a library is a separate CI/CD concern outside the generator scope.

| Aspect | Standalone file | Library package |
|:---|:---|:---|
| abstract_class_source | `'generate'` or `'path'` | `'package'` |
| Location | `common/` directory in project repo | Installed pip/Maven dependency |
| Import style | `from common.e2a_base import BaseAgent` | `from e2a import BaseAgent` |
| Multi-team sharing | Copy `common/` file to each repo | All teams install same package version |
| G2C support | `a2c_inherited` | Both inherited types, through the `'package'` source mode; publishing is out of scope |

### 2.7 Quality Gate on All Paths

Every generator's `generate()` sequence ends with a `GeneratorCriticAgent` call that scores the generated output 0.0–1.0. A score below 0.75 triggers `_fallback()` and regeneration with a stricter prompt. The critic validates structural correctness: access modifier rules, required abstract methods, correct inheritance, NFR patterns in code not comments.

## 3. TypedDicts — Input and Output Contracts

### 3.1 GeneratorRequest — Unified Input

A single TypedDict accepted by all four generators. The `generator_type` field routes to the correct class via `GeneratorFactory`. All fields not explicitly provided resolve to safe defaults.

```python
class GeneratorRequest(TypedDict, total=False):
    # ── Universal (all generators) ─────────────────────────────────────────
    generator_type: str        # 'e2a_abstract' | 'a2c_abstract'
                               # | 'e2a_inherited' | 'a2c_inherited'
    source: str                # 'json' | 'inline' (default: 'inline'); free text goes in user_prompt
    config_path: str           # path to generator-config.json (if source='json')
    runtime: str               # 'python' | 'java' | 'node' | 'go'
    runtime_version: str       # '3.12' | '21' | '20' | '1.22'
    idempotency: bool          # include idempotency pattern (default: True)
    async_mode: bool           # async vs sync execution (default: True)
    platform: str              # 'aws' | 'gcp' | 'azure' | 'standalone'
    domain: str                # 'financial' | 'logistics' | 'e-commerce'
    team: str                  # team name for governance scoping
    company: str               # company name for governance scoping
    output_path: str           # base output directory
    tenant_id: str             # scopes the claim; required with config['llm_service']
    deadline_ms: int           # remaining budget; caps every wait
    # ── Prompt customisation ───────────────────────────────────────────────
    system_prompt_additions: str  # domain NFRs, governance rules to add to base prompt
    user_prompt: str           # developer natural-language requirement
    mandatory_nfrs: List[str]  # additional NFRs beyond E2A defaults
    optional_nfrs: List[str]
    # ── Abstract-class-specific (E2AAbstractClassGenerator, A2CAbstractClassGenerator) ──
    base_class_name: str       # 'BaseSettlementAgent' | 'BaseOrderProcessor'
    abstract_methods: List[str]  # method names beyond E2A defaults
    class_description: str     # one-line description for generated docstring
    # ── Inherited-class-specific (E2AInheritedClassGenerator, A2CInheritedClassGenerator) ──
    agent_name: str            # 'RefundAgent' | 'SettlementOrchestrator'
    abstract_class_source: str # 'generate' (default) | 'path' | 'package'
    abstract_class_path: str   # required if abstract_class_source='path'
    abstract_class_config: dict  # if abstract_class_source='generate'
    package_name: str          # if abstract_class_source='package'
    scaffold: dict             # ScaffoldRequest from P0 Framework
    coding_convention: dict    # v1.23.0: the keys of coding_convention.toml (P0 reference)
    # ── LLM config ─────────────────────────────────────────────────────────
    model_id: str              # main model (default: the one of config['llm_service'])
    critic_model_id: str       # turns on the semantic review of the critic (default: none)
    # ── Written by generator (do not supply) ───────────────────────────────
    generator_key: str         # idempotency key: name:type:runtime:platform[:project]
    generated_files: List[str] # absolute paths of all created files
    critic_report: dict        # {score, missing, passed}
    errors: List[str]
```

**Coding convention (v1.23.0).** With one (see the [P0 reference](P0_FRAMEWORK_REFERENCE.md#coding-convention-v1230)), a Python workflow gets `workflow/state.py`, a `TypedDict(total=False)` of the fields the request declares, and the agent, workflow and validation hooks take it as `state`. Hook and parameter names do not change. Model mode is told the same rules as `AGENTS.md`. Since v1.24.0 the critic of an inherited class also runs the checker of `aidlc-verify` over a Python answer: the findings go back within the regeneration limit; with `warn` the class is written and `critic_report.convention` lists what remains, with `block` the run ends `critic_threshold_not_met` and writes nothing. The shared abstract base classes are not told or checked. Java gets no state type.

**`per_item` (v1.23.0).** `{"step": "pay", "agent": "OrderAgent", "per_item": "order_ids"}`: the agent's writes run once per item of that state field, each call with the idempotency key `<request key>:<item>` and the payload `{"item": …}`. The state gets `<agent>_result` with `data` (item to outcomes), `failed_keys` and `messages`; an item that is not committed does not stop the others. The step needs one agent that writes, used by no other step, and no `route_by`.

### 3.2 GeneratorResult — Output Contract

```python
class GeneratorResult(TypedDict, total=False):
    success: bool
    status: str               # generated | replay | in_progress | conflict | recovery_required
                              # | failed_final | inference_rejected | deadline_exceeded
                              # | critic_threshold_not_met | scaffold_failed | model_refused
    generator_key: str
    generated_files: List[str]   # all created file paths
    abstract_class_path: str     # path to abstract class (inherited generators)
    e2a_abstract_class_path: str          # a2c_inherited chain only
    abstract_class_generated_fresh: bool  # this request created the abstract class
    project_root: str
    scaffold_result: dict        # ScaffoldResult from P0 (incl. dev_request), if P0 was invoked
    critic_report: dict          # {score, missing, passed, attempts, mode}
    trace_id: str                # UUID correlation ID
    latency_ms: float
    errors: List[str]
    replayed: bool               # True when a stored result was returned
    retryable: bool              # True for a typed transient failure; False for model_refused
    changed_files: List[str]     # with status conflict: the files that somebody changed
    warnings: List[str]          # e.g. fields that template mode did not follow
```

### 3.3 Minimum Viable Request per Generator

Based on default behaviour rules: if `abstract_class_source` is not provided it defaults to `'generate'`; if `system_prompt_additions` is not provided the full E2A base system prompt is used unchanged; if `idempotency` or `async_mode` are not provided they default to True.

| Generator | Minimum required fields | What defaults automatically |
|:---|:---|:---|
| `E2AAbstractClassGenerator` | generator_type, runtime, output_path | idempotency=True, async_mode=True, system prompt from versioned file |
| `A2CAbstractClassGenerator` | generator_type, runtime, output_path | Same as above + E2A abstract class resolved automatically |
| `E2AInheritedClassGenerator` | generator_type, runtime, agent_name, output_path | The installed E2A library as base, system prompt from file; without `scaffold` only the class |
| `A2CInheritedClassGenerator` | generator_type, runtime, agent_name, output_path | Same + E2A and A2C abstract classes generated if not provided |

## 4. BaseGeneratorAgent — Abstract Base Class

### 4.1 Class Variables

| Variable | Type | Default | Purpose |
|:---|:---|:---|:---|
| `generator_name` | str | `'BaseGeneratorAgent'` | Governance key — set in every subclass, used in all log entries |
| `idempotency` | bool | True | Same generator_key = skip. Set False to regenerate an existing output. |
| `APPROVED_RUNTIMES` | List[str] | `['python','java','node','go']` | Validated against `request['runtime']` at Step 3 |
| `APPROVED_GENERATOR_TYPES` | List[str] | `['e2a_abstract','a2c_abstract','e2a_inherited','a2c_inherited']` | Governance allow-list |
| `PROMPT_DIR` | str | `'prompts/'` | Base directory for versioned system prompt files; without such a folder, the ones in the package (`a2c_assets/prompts/`) |

### 4.2 Method Contract Table

| Access | Method / Signature | Returns | Purpose |
|:---|:---|:---|:---|
| PUBLIC | `generate(request, config, **kwargs)` | GeneratorResult | Single entry point. Fixed 12-step sequence. Never override in subclasses. |
| ABSTRACT | `_validate_request(request, config, **kwargs)` | bool | Check required fields for this generator type. Return False to abort. |
| PROTECTED | `_resolve_config(request, config, **kwargs)` | GeneratorRequest | Load from a JSON file if source is `json`; `prompt` is refused (free text goes in `user_prompt`). |
| PROTECTED | `_build_system_prompt(request, config, **kwargs)` | str | Load versioned base prompt + merge system_prompt_additions. |
| ABSTRACT | `_build_user_prompt(request, config, **kwargs)` | str | Construct developer-facing user prompt from request fields. |
| PROTECTED | `_apply_policy(request, config, **kwargs)` | None | Governance: approved runtime, approved generator type, NFR allow-lists. |
| ABSTRACT | `_evaluate_output(response, request, config, **kwargs)` | float | Score generated output 0.0–1.0 via `GeneratorCriticAgent`. |
| PROTECTED | `_fallback(request, config, **kwargs)` | str | Stricter regeneration prompt when critic score < 0.75. |
| ABSTRACT | `_write_output(response, request, config, **kwargs)` | List[str] | Write generated files to output_path. Return list of file paths. |
| ABSTRACT | `_template_output(request, config, **kwargs)` | str | Deterministic skeleton emitted instead of a model completion when no `config['llm_service']` is bound (template mode, Section 17.4). |
| PROTECTED | `_prepare(request, config, **kwargs)` | dict | Inherited generators only: resolve the abstract class and run P0 after the claim (steps 5-8 of Section 7.2). The base default does nothing. |
| PROTECTED | `_handle_error(error, request, result, config, **kwargs)` | GeneratorResult | Log error, append to errors[], return safe result. |
| PROTECTED (base-owned) | `_infer(system_prompt, user_prompt, request, config, deadline, idempotency_key, tenant_id, trace_id)` | str | The only model call. Delegates to `config['llm_service']` (a `BaseLLMAgentService`) with the tenant, deadline and an attempt-scoped idempotency key; a rejected or failed call raises the retryable `InferenceRejected`. No provider routing or SDK code in the generator. In template mode it returns `_template_output()`. |
| PRIVATE | `__track_tokens(messages)` | int | FinOps token count for budget enforcement. |
| PROTECTED (base-owned) | `_write_file(root, path, content)` | str | Idempotent file writer. Returns absolute path. |
| PRIVATE | `__generate_key(request)` | str | Business idempotency key: name:type:runtime:platform, plus :project with a scaffold |
| PRIVATE | `__load_prompt_file(filename)` | str | Load versioned system prompt file from PROMPT_DIR. |

### 4.3 generate() — 12-Step Fixed Sequence

| Step | Action | Condition |
|:---|:---|:---|
| 1 | Resolve config from source (JSON) | If source = 'json' |
| 2 | Validate `GeneratorRequest` via `_validate_request()` | Always — False aborts with ValueError |
| 3 | Governance approval check (runtime, generator_type in approved lists) | Always |
| 4 | Atomic idempotency claim on `g2c:<generator_key>` (tenant-scoped); a replay returns the stored result | Only if self.idempotency = True |
| 5 | Build system prompt via `_build_system_prompt()` + runtime pattern injection | Always |
| 6 | Build user prompt via `_build_user_prompt()` | Always |
| 7 | Token budget check via `__track_tokens()` | Always |
| 8 | LLM call via `_infer(messages, config)` → `config['llm_service']` | Always |
| 9 | Quality gate via `_evaluate_output()` → `GeneratorCriticAgent` | Always |
| 10 | Fallback regeneration via `_fallback()` if critic score < 0.75 or a gateway rule is broken (max 2 retries) | Only then |
| 11 | Write output files via `_write_output()` | Always on success |
| 12 | Latency SLO check + structured observability log (trace_id, latency, tokens, score) | Always |

### 4.4 Runtime Pattern Injection

The `_build_system_prompt()` method injects runtime-specific code patterns into the versioned system prompt via a `RUNTIME_PATTERNS` dictionary. This ensures the generated output uses correct language idioms regardless of which generator subclass is active.

```python
RUNTIME_PATTERNS = {
    'python': {
        'abstract_base': 'from abc import ABC, abstractmethod',
        'abstract_method': '@abstractmethod',
        'private_prefix': '__',
        'protected_prefix': '_',
        'type_hints': 'from typing import Any, Dict, List, Optional'
    },
    'java': {
        'abstract_base': 'public abstract class',
        'abstract_method': 'protected abstract',
        'private_prefix': 'private',
        'protected_prefix': 'protected',
        'type_hints': 'import java.util.*'
    },
    'node': {
        'abstract_base': 'abstract class',
        'abstract_method': 'abstract',
        'private_prefix': '#',
        'protected_prefix': 'protected',
        'type_hints': 'import type { ... }'
    },
    'go': {
        'abstract_base': 'type BaseAgent interface',
        'abstract_method': '// interface method',
        'private_prefix': 'lowercase',
        'protected_prefix': 'lowercase',
        'type_hints': ''
    }
}

# Usage in _build_system_prompt():
def _build_system_prompt(self, request, config=None, **kwargs) -> str:
    base = self.__load_prompt_file(f'{self.generator_name.lower()}_system_v1.txt')
    runtime = request.get('runtime', 'python')
    patterns = RUNTIME_PATTERNS.get(runtime, RUNTIME_PATTERNS['python'])
    additions = request.get('system_prompt_additions', '')  # empty = base prompt only
    return base.format(
        runtime=runtime,
        runtime_version=request.get('runtime_version', '3.12'),
        runtime_patterns=patterns,
        idempotency=request.get('idempotency', True),
        async_mode=request.get('async_mode', True),
        domain=request.get('domain', 'general'),
        system_prompt_additions=additions
    )
```

## 5. E2AAbstractClassGenerator

### 5.1 Purpose and Output

Generates the E2A base abstract class file — the foundation layer of a new E2A application. P0 scaffolding is not performed. The output is a single standalone file designed to be placed in a project's `common/` directory or published as a package.

| Field | Value |
|:---|:---|
| generator_name | `'E2AAbstractClassGenerator'` |
| generator_type (request field) | `'e2a_abstract'` |
| Output — Python | `e2a_base.py` containing `BaseAgent`, `BaseWorkflow`, `BaseRAGPipeline`, `BaseToolService`, `BaseLLMAgentService`, and four Foundation interfaces |
| Output — Java | `E2ABase.java` with abstract classes and final template methods |
| System prompt file | `a2c_assets/prompts/e2aabstractclassgenerator_system_v1.txt` |
| Critic validates | All 9 abstract classes present, abstract hooks marked, the source parses (Section 9.2) |

### 5.2 System Prompt — E2A Abstract Generator

The system prompt encodes the complete E2A framework specification. It is loaded from the versioned file and formatted with runtime-specific values. Even if `system_prompt_additions` is empty, the full E2A specification is always present.

```text
# a2c_assets/prompts/e2aabstractclassgenerator_system_v1.txt (structure -- full content in repo)
You are a Principal Cloud Architect generating production-grade {runtime} code.
Generate the E2A Architecture Framework base abstract class file.

MANDATORY STRUCTURE (Template Method Pattern):
  - Every class has exactly ONE public entry point per interaction mode: run() / execute() /
    retrieve(); BaseLLMAgentService alone has two: process_inference() (unary) and
    process_inference_stream() (streaming)
  - PROTECTED methods ({runtime_patterns[protected_prefix]}method): override in subclasses
  - PRIVATE methods ({runtime_patterns[private_prefix]}method): framework internals only
  - CLASS VARS: idempotency = {idempotency}, async_mode = {async_mode}

MANDATORY ABSTRACT CLASSES (generate all 9):
  BaseAgent         run()        agents/
  BaseWorkflow      execute()    orchestration/
  BaseRAGPipeline   retrieve()   rag/
  BaseToolService   execute()    tools/
  BaseLLMAgentService  process_inference() + process_inference_stream()  llm/ (model call
                    lives here ONLY; agents delegate via config['llm_service'])
  BaseInfraProvisioner      foundation/ (Interface -- no shared implementation)
  BaseObservability         foundation/ (Interface)
  BasePipeline              foundation/ (Interface)
  BaseGovernanceFramework   foundation/ (Interface)

MANDATORY NFRs (enforce structurally in base class, NOT as comments):
  Idempotency:    __ensure_idempotency() in run()/execute()/retrieve()
  Latency SLO:    time delta check, raise NFRViolationError if exceeded
  Token budget:   __track_tokens(), raise if > max_tokens
  Governance:     approved_agents/models/tools list check
  Observability:  structured JSON log (trace_id, latency, tokens, confidence)
  Fallback:       _fallback() triggered when confidence < min_confidence
  Async/sync:     async_mode class variable toggle in public method
  Capacity:       pod semaphore + RPM/TPM token bucket enforced in BaseLLMAgentService, never
                  in agents

DOMAIN: {domain} | RUNTIME: {runtime} {runtime_version}
ADDITIONAL NFRs: {system_prompt_additions}
```

### 5.3 Key Method Overrides

```python
class E2AAbstractClassGenerator(BaseGeneratorAgent):          # shortened
    generator_name = 'E2AAbstractClassGenerator'
    generator_type = critic_type = 'e2a_abstract'

    def _validate_request(self, request, config=None, **kwargs) -> bool:
        return all(k in request for k in ('runtime', 'output_path'))

    def _evaluate_output(self, response, request, config=None, **kwargs) -> float:
        return self._critic_review(response, request, config)      # GeneratorCriticAgent

    def _write_output(self, response, request, config=None, **kwargs) -> List[str]:
        # python: e2a_base.py, java: E2ABase.java, node: e2aBase.ts, go: e2a_base.go
        fname = T.ABSTRACT_FILES['e2a_abstract'][request['runtime']]
        return [self._write_file(request['output_path'], fname, response)]

    def _template_output(self, request, config=None, **kwargs) -> str:
        return T.e2a_abstract(request.get('runtime', 'python'))    # template mode

    # _resolve_config and _build_system_prompt are inherited
    # generate() is NOT overridden -- inherits the 12-step sequence from BaseGeneratorAgent
```

## 6. A2CAbstractClassGenerator

### 6.1 Purpose and Output

Generates the A2C base abstract class file — `SDLCAssistantAgent`, `DevRequest` TypedDict, `CodeCriticAgent`, `IaCAgent`, `CICDAgent`, and the `SDLCWorkflow` LangGraph StateGraph. No P0 scaffolding performed. The E2A abstract class is required as context; if not provided, it is generated automatically.

| Field | Value |
|:---|:---|
| generator_name | `'A2CAbstractClassGenerator'` |
| generator_type | `'a2c_abstract'` |
| Output — Python | `a2c_base.py` containing `SDLCAssistantAgent`, `DevRequest` TypedDict, `SDLCWorkflow`, `CodeCriticAgent` |
| System prompt file | `a2c_assets/prompts/a2cabstractclassgenerator_system_v1.txt` |
| Requires | E2A abstract class content as LLM context — `abstract_class_source` applies |
| Critic validates | `SDLCAssistantAgent`, `DevRequest`, `SDLCWorkflow`, `CodeCriticAgent` and `_apply_policy` present, mandatory NFRs named (Section 9.2) |

### 6.2 Key Difference — Requires E2A Context

`A2CAbstractClassGenerator` includes the content of `e2a_base.py` (at most its first 20 000 characters) in the system prompt so the LLM generates A2C classes that correctly extend `BaseAgent`. The `abstract_class_source` field determines how `e2a_base.py` is obtained. If a path is given and there is no file, the request is refused. If not provided, `E2AAbstractClassGenerator` is called first and the result is injected automatically.

```python
    # shortened: _prepare() runs after the claim, _abstract_context() fills {abstract_class_content}
    def _prepare(self, request, config=None, **kwargs) -> dict:
        if request.get('abstract_class_source', 'generate') == 'generate':
            result = E2AAbstractClassGenerator(config=config).generate(
                {'generator_type': 'e2a_abstract', 'runtime': request['runtime'],
                 'output_path': request['output_path'], ...}, config)
            request['abstract_class_path'] = result['generated_files'][0]
        return {}

    def _abstract_context(self, request) -> str:
        return Path(request['abstract_class_path']).read_text(encoding='utf-8')[:20000]
```

## 7. E2AInheritedClassGenerator

### 7.1 Purpose and Output

Generates a complete E2A project in a single call: runs P0 scaffolding to create the project structure, when `scaffold` is given, then generates the agents and what surrounds them on the installed E2A library.

> **v1.2.** For Python, the default `e2a_contract` is `"1.2"`: the abstract class is not generated (the project depends on the `e2a` package, `e2a-framework` at the version that A2C pins), and `harness.agents`, `harness.workflow` and `harness.governance` generate several agents, a declared workflow, a governance service, validation stubs, tool stubs and contract tests in one call (Section 18). `"e2a_contract": "1.1"` kept the output described here until A2C v1.3.0, which removes it (E2A v1.3 refuses the v1.1 hooks). Since v1.3.0 Java defaults to `"1.2"` too, against e2a-java. The abstract-class chain described here remains for `a2c_inherited` (E2A base, A2C base, SDLC subclass) and for the standalone `e2a_abstract` generator.

| Field | Value |
|:---|:---|
| generator_name | `'E2AInheritedClassGenerator'` |
| generator_type | `'e2a_inherited'` |
| Output | Full P0 project scaffold + agent, workflow, governance, validation, tool and test files (Section 18.2); no abstract class file |
| System prompt file | `a2c_assets/prompts/e2ainheritedclassgenerator_system_v1.txt` |
| Critic validates | Has a base class, required hooks overridden, `run()` NOT overridden, no direct `__private` calls, no R1 finding (Section 9.2) |

### 7.2 Internal Execution Phases

| Phase | Steps | What happens |
|:---|:---|:---|
| Setup | 1–4 | Resolve config, validate, governance check, idempotency |
| Abstract class resolution | 5–6 | `a2c_inherited`: resolve the base files via generate/path/package. `e2a_inherited`: nothing to do, the library is the base |
| P0 scaffold | 7–8 | Call `ProjectBootstrapperFactory.create(request['scaffold']).bootstrap()`; creates pyproject.toml/pom.xml, directories, Dockerfile, Makefile; then the base files are copied to the project's `common/` |
| Logic generation | 9–11 | Build system prompt (E2A rules + abstract class content + domain context); build user prompt; call `_infer()` |
| Quality gate | 12 | `GeneratorCriticAgent` validates inherited class structure; fallback if score < 0.75 |
| Output | 13–14 | Write inherited class file into scaffolded project; latency SLO + observability log |

### 7.3 Abstract Class Directory Placement

This holds for `a2c_inherited`. When the abstract classes are generated (`source='generate'`) or loaded from a path, they are placed in the project's `common/` directory, in Java in the Maven source tree. The generated inherited class uses the correct import pattern for the runtime:

```python
# Python, a2c_inherited -- abstract class at {project_root}/common/a2c_base.py
from common.a2c_base import SDLCAssistantAgent

class SettlementSDLCAgent(SDLCAssistantAgent):
    agent_name = 'SettlementSDLCAgent'
    ...

# Python, e2a_inherited -- the installed library
from e2a import BaseAgent
```

```java
// Java -- abstract class at {project_root}/common/E2ABase.java
import com.company.common.E2ABase.BaseAgent;

public class SettlementAgent extends BaseAgent {
    public static final String AGENT_NAME = "SettlementAgent";
    ...
}
```

### 7.4 System Prompt Design — Inherited Class

```text
# a2c_assets/prompts/e2ainheritedclassgenerator_system_v1.txt (structure)
You are a Principal Cloud Architect generating a production-grade {runtime}
inherited class that extends the E2A abstract class below.

E2A FRAMEWORK RULES:
  - PROTECTED methods: override only the hooks that the request lists
  - DO NOT define _validate_state: input validation lives in the BaseValidationService
    subclass as _validate_<agent_name>, and runs before the agent is instantiated
  - DO NOT override run()/execute()/retrieve() -- inherited from base class
  - DO NOT call any __private method from outside the class
  - _fallback(): safe degraded response without LLM call
  - _handle_error(): append to state['errors'], return safe state

ABSTRACT CLASS TO INHERIT FROM:
{abstract_class_content}

DOMAIN: {domain} | AGENT NAME: {agent_name}
ADDITIONAL NFRs: {system_prompt_additions}
```

## 8. A2CInheritedClassGenerator

### 8.1 Purpose and Output

Generates a complete A2C inherited class project: resolves or generates both the E2A and A2C abstract classes, runs P0 scaffolding, then generates a concrete `SDLCAssistantAgent` subclass implementing the developer's custom SDLC workflow. Used when a team needs their own code generation agent with domain/team-specific NFR injection.

| Field | Value |
|:---|:---|
| generator_name | `'A2CInheritedClassGenerator'` |
| generator_type | `'a2c_inherited'` |
| Output | E2A abstract class + A2C abstract class + P0 scaffold + `SDLCAssistantAgent` subclass |
| System prompt file | `a2c_assets/prompts/a2cinheritedclassgenerator_system_v1.txt` |
| Requires | Both e2a_base and a2c_base as LLM context — both resolved via `abstract_class_source` |
| Critic validates | Extends `SDLCAssistantAgent`, `_build_messages` and `_evaluate_output` overridden, `run()` not overridden |

### 8.2 Key Difference — Requires Both E2A and A2C Context

The system prompt for `A2CInheritedClassGenerator` includes both `e2a_base.py` and `a2c_base.py` content. The LLM generates a class that extends `SDLCAssistantAgent` (not `BaseAgent` directly) and adds team/domain-specific `_apply_policy()` logic on top of A2C's mandatory NFR injection.

```python
# Generated A2C inherited class (Python example):
from common.a2c_base import SDLCAssistantAgent

class FinancialSettlementSDLCAgent(SDLCAssistantAgent):
    agent_name = 'FinancialSettlementSDLCAgent'

    def _apply_policy(self, state, ctx) -> None:
        # Call parent to inject A2C mandatory NFRs first
        super()._apply_policy(state, ctx)
        # Add team-specific NFRs on top
        team_nfrs = ['DoubleEntryLedgerInvariant', 'SagaCompensation', 'AuditTrail']
        for nfr in team_nfrs:
            if nfr not in state.get('mandatory_nfrs', []):
                state['mandatory_nfrs'].append(nfr)

    def _build_messages(self, state, ctx) -> list:
        # Domain-specific generation context
        return [
            {'role':'system','content': f'Generate a transportation financial settlement '
                                       f'microservice: {state.get("context","")}'},
            {'role':'user','content': f'Project: {state.get("project_name")}'}
        ]
```

## 9. GeneratorCriticAgent — Quality Gate

### 9.1 Purpose

`GeneratorCriticAgent` validates the structural correctness of every generated class. It is called at Step 9 of every generator's sequence. A score below 0.75 triggers `_fallback()` and regeneration. Its rules are deterministic, so it needs no model. When a critic model is named (`critic_model_id` in the request or the config, or `GENERATOR_CRITIC_MODEL_ID`) and `config['llm_service']` is bound, that model reviews the class too, and the lower score counts (v1.6.0). Since v1.14.1 one broken gateway rule (an agent-level `_validate_state`, an own semaphore or rate limiter, a provider SDK import or a direct provider call) also triggers it, whatever the score; comments and docstrings do not count. Python is checked on its syntax tree, so an alias hides nothing and a word in a text costs nothing; the vendor modules are the lists `VENDOR_MODULES` and `CLOUD_MODULES` in `generator_critic_agent.py`. A semantic review whose score is not from 0 to 1 counts as unreadable and scores 0.0.

### 9.2 Critic Types and Validation Rules

| critic_type | Validates | Scoring |
|:---|:---|:---|
| `'e2a_abstract'` | All 9 abstract classes present; abstract hooks marked; the source parses (Java compiles when a JDK is there). The access rules and NFRs of Section 5.2 are asked for in the prompt, not checked here | Deduct 0.10 per missing class; 0.15 without `@abstractmethod` hooks (Python) |
| `'a2c_abstract'` | `SDLCAssistantAgent`, `DevRequest`, `SDLCWorkflow`, `CodeCriticAgent` and `_apply_policy` present; mandatory NFRs named | Deduct 0.15 per missing element |
| `'e2a_inherited'` | The class exists and has a base; `_build_messages` overridden, and with a model step `_evaluate_output` and `_fallback`; `run()`, `execute()` and `retrieve()` NOT overridden; no direct `__private` calls; no R1 finding of `e2a.conformance`. The generated project then runs `e2a.conformance --strict` over `src/` in its own tests | Deduct 0.15 per missing override, overridden entry point or finding; 0.5 without the class. A missing base class fails the gate by itself (A2C-102) |
| `'a2c_inherited'` | As e2a_inherited, and extends `SDLCAssistantAgent`; `_build_messages` and `_evaluate_output` overridden | Same as e2a_inherited |

### 9.3 Critic Response Format and Score Routing

```python
# review() returns the report, score() only its number:
# {"score": 0.85, "critic_type": "e2a_inherited", "passed": ["parses", "extends a base", ...],
#  "missing": ["override _fallback"], "findings": []}

# Score routing in generate() Step 9-10 (shortened):
report = GeneratorCriticAgent(config={'critic_type': critic_type}).review(response, request)
request['critic_report'] = report
if report['score'] >= 0.75 and not report['findings']:
    # Proceed to _write_output()
    pass
elif retry_count < 2:
    # Stricter regeneration
    response = self._fallback(request, config)
    retry_count += 1
else:
    return self._handle_error(
        NFRViolationError(f'Critic threshold 0.75 not met after 2 retries. '
                          f'Score: {report["score"]}. Missing: {report["missing"]}'),
        request, result, config
    )
```

## 10. GeneratorFactory and DeveloperPlatformWorkflow

### 10.1 GeneratorFactory

Resolves the correct generator subclass from `request['generator_type']`. Follows the same approved-list governance pattern as E2A's agent routing.

```python
class GeneratorFactory:
    _REGISTRY: Dict[str, type] = {
        'e2a_abstract':  E2AAbstractClassGenerator,
        'a2c_abstract':  A2CAbstractClassGenerator,
        'e2a_inherited': E2AInheritedClassGenerator,
        'a2c_inherited': A2CInheritedClassGenerator,
    }

    @classmethod
    def create(
        cls,
        request: GeneratorRequest,
        config: Dict[str, Any] = None
    ) -> BaseGeneratorAgent:
        gen_type = request.get('generator_type', '')
        cls_ = cls._REGISTRY.get(gen_type)
        if not cls_:
            raise ValueError(
                f'Unknown generator_type: {gen_type}. '
                f'Registered: {list(cls._REGISTRY.keys())}'
            )
        return cls_(config=config)

    @classmethod
    def register(cls, gen_type: str, generator_cls: type) -> None:
        """Register a new generator. Call at module import time."""
        cls._REGISTRY[gen_type] = generator_cls
```

### 10.2 DeveloperPlatformWorkflow

The top-level orchestrator. A developer passes a single `GeneratorRequest` and the workflow chains the correct generators automatically. The key chain: if `generator_type='a2c_inherited'` and `abstract_class_source` is not provided (defaults to `'generate'`), the generator calls `E2AAbstractClassGenerator` and `A2CAbstractClassGenerator` first, uses the results as its base files, then generates the class. For `e2a_inherited` there is nothing to generate first.

```python
class DeveloperPlatformWorkflow:
    def __init__(self, config: dict = None, artifact_registry=None):
        self.config = config or {}
        self.artifact_registry = (artifact_registry or self.config.get('artifact_registry')
                                  or InMemoryArtifactRegistry())

    def generate(self, request: GeneratorRequest, config: dict = None) -> GeneratorResult:
        config = config if config is not None else self.config
        request = dict(request or {})
        if request.get('generator_type') in INHERITED:
            request.setdefault('abstract_class_source', 'generate')   # default
        result = GeneratorFactory.create(request, config).generate(request, config)
        if result.get('success') and request.get('generator_type') in INHERITED:
            fresh = bool(result.get('abstract_class_generated_fresh'))
            for key in ('e2a_abstract_class_path', 'abstract_class_path'):
                if result.get(key):
                    register_artifact(self.artifact_registry, result[key],
                                      result['generator_key'], created_fresh=fresh)
        return result

    def compensate(self, request: GeneratorRequest, result: GeneratorResult, config: dict = None) -> dict:
        # Release this request's reference; delete an abstract class only where the
        # registry says this caller may (creator, last reference, not already deleted)
        # and nobody changed it, and free the claims of the deleted files (Section 17.2).
        ...
```

The chain itself (generate the abstract class first, run P0 when `request['scaffold']` is set, then generate the inherited class) runs inside the inherited generator, after its claim. This ordering matters for replays: a replay of a settled `generator_key` returns the stored result without generating or scaffolding again, which is the idempotent no-op. The abstract-class and P0 steps are idempotent in their own right (each has its own claim or directory check), so they are not treated as the first side effect: a later model failure still settles the claim as retryable.

## 11. API Exposure — FastAPI Router

### 11.1 GeneratorAPIRouter

Each generator is exposed as a FastAPI POST endpoint under `/api/v1/g2c/`. The router is an E2A exposure layer — no business logic, only parameter binding and response mapping. Public methods are exposed as APIs and can be linked to a UI-based application or an agentic AI-based orchestration system.

**Since v1.15.0 the server names the caller and the output folder.** Start the router with your sign-in function:

```python
def tenant_of_caller(request):                 # the FastAPI request
    user = my_sign_in(request)                 # raise HTTPException(401) to refuse
    return user.tenant

app.include_router(router)
configure_generator({'output_path': '/srv/generated', 'llm_service': llm}, authenticate=tenant_of_caller)
```

Files go to `/srv/generated/<tenant>/`. A request cannot set `output_path`, `config_path` or `abstract_class_path`, and cannot name another tenant. Until the router is configured, it answers 503. The endpoints in short, without these checks:

```python
from fastapi import APIRouter, Depends

router = APIRouter(prefix='/api/v1/g2c', tags=['G2C Generator'])

@router.post('/generate', response_model=GeneratorResult)
async def generate(
    request: GeneratorRequest,
    config: dict = Depends(get_generator_config)
) -> GeneratorResult:
    '''
    Universal endpoint. Routes to correct generator via generator_type.
    generator_type: e2a_abstract | a2c_abstract | e2a_inherited | a2c_inherited
    '''
    return DeveloperPlatformWorkflow(config=config).generate(request, config)

@router.post('/e2a/abstract', response_model=GeneratorResult)
async def generate_e2a_abstract(
    request: GeneratorRequest,
    config: dict = Depends(get_generator_config)
):
    request['generator_type'] = 'e2a_abstract'
    return GeneratorFactory.create(request, config).generate(request, config)

@router.post('/a2c/abstract', response_model=GeneratorResult)
async def generate_a2c_abstract(
    request: GeneratorRequest,
    config: dict = Depends(get_generator_config)
):
    request['generator_type'] = 'a2c_abstract'
    return GeneratorFactory.create(request, config).generate(request, config)

@router.post('/e2a/inherited', response_model=GeneratorResult)
async def generate_e2a_inherited(
    request: GeneratorRequest,
    config: dict = Depends(get_generator_config)
):
    request['generator_type'] = 'e2a_inherited'
    return DeveloperPlatformWorkflow(config=config).generate(request, config)

@router.post('/a2c/inherited', response_model=GeneratorResult)
async def generate_a2c_inherited(
    request: GeneratorRequest,
    config: dict = Depends(get_generator_config)
):
    request['generator_type'] = 'a2c_inherited'
    return DeveloperPlatformWorkflow(config=config).generate(request, config)
```

### 11.2 JSON Configuration File — generator-config.json

A developer can drive the full pipeline from a single JSON config file. The scaffold section (P0 config) is optional and only used by inherited class generators.

```json
{
  "generator": {
    "source": "json",
    "generator_type": "e2a_inherited",
    "runtime": "python",
    "runtime_version": "3.12",
    "platform": "aws",
    "idempotency": true,
    "async_mode": true,
    "domain": "financial",
    "team": "settlement-team",
    "company": "acme-corp",
    "agent_name": "SettlementAgent",
    "user_prompt": "Transportation charge-to-settlement reconciliation agent",
    "system_prompt_additions": "Additional NFR: double-entry ledger invariant",
    "output_path": "./generated/",
    "model_id": "anthropic.claude-3-5-sonnet-20241022-v2:0",
    "critic_model_id": "anthropic.claude-3-haiku-20240307-v1:0"
  },
  "scaffold": {
    "build_tool": "poetry",
    "project_name": "SettlementEngine",
    "package_name": "settlement_engine",
    "include_docker": true,
    "include_makefile": true,
    "dependencies": ["fastapi>=0.111", "pydantic>=2.7", "langgraph>=0.1"]
  }
}
```

## 12. End-to-End Developer Flow

### 12.1 Full Stack Generation — One Call

A developer needs a new E2A financial settlement agent from scratch. They provide one generator-config.json and call the API or workflow. The complete automated chain:

```text
Developer provides generator-config.json
        |
        v
DeveloperPlatformWorkflow.generate(request, config)
        |
        v
E2AInheritedClassGenerator.generate()
  Steps 1-4:   validate, governance, idempotency
  Steps 5-6:   nothing to generate: the base is the installed e2a package
  Steps 7-8:   P0 bootstrap -> pyproject.toml, dirs, Dockerfile, Makefile
  Steps 9-11:  LLM generates SettlementAgent(BaseAgent)
  Step 12:     GeneratorCriticAgent: has a base, hooks overridden, run() intact
  Steps 13-14: Write settlement_agent.py and the files around it + observability log
        |
        v
GeneratorResult {
  success: True,
  generated_files: [
    './generated/SettlementEngine/src/settlement_engine/agents/settlement_agent.py',
    ...                                        # what G2C wrote, absolute paths
  ],
  scaffold_result: {scaffolded_files: [...]},   # what P0 wrote
  critic_report: {score: 0.92, passed: [...], missing: []}
}
```

### 12.2 Common Developer Scenarios

| Scenario | generator_type | abstract_class_source | What G2C produces |
|:---|:---|:---|:---|
| New E2A app (Python, Java) | `'e2a_inherited'` | always `'package'`: the E2A library | P0 scaffold + agents, workflow, governance, tools, tests |
| Just the abstract base class file | `'e2a_abstract'` | N/A | Single e2a_base.py / E2ABase.java — no scaffold |
| A2C workflow with custom SDLC logic | `'a2c_inherited'` | `'generate'` | E2A + A2C abstract files + P0 scaffold + `SDLCAssistantAgent` subclass |
| The same, bases in the repository or in a package | `'a2c_inherited'` | `'path'` or `'package'` | P0 scaffold + `SDLCAssistantAgent` subclass |

## 13. Complete Class Relationship Map

How all G2C classes relate to each other and to the E2A, A2C, and P0 frameworks:

```text
E2A Framework (e2a_base.py)                           [Foundation]
  BaseAgent, BaseWorkflow, BaseRAGPipeline,
  BaseToolService, BaseLLMAgentService, 4 Foundation interfaces
        |
        |  governs (Template Method Pattern)
        v
BaseGeneratorAgent(ABC)                               [G2C Base]
  generate()              -- fixed 12-step sequence
  _infer()                -- delegates to BaseLLMAgentService
  __write_file()          -- idempotent file writer
  __track_tokens()        claim of g2c:<generator_key>
  __load_prompt_file()    __generate_key()
        |
        +----------+-----------+-----------+
        |          |           |           |
        v          v           v           v
E2AAbstract  A2CAbstract  E2AInherited  A2CInherited
ClassGen     ClassGen     ClassGen      ClassGen
        |          |           | P0        | P0
        v          v           v           v
[e2a_base   [a2c_base   [E2A project  [A2C project
 .py/.java]  .py/.java]  e2a library   common/
                         + scaffold    + scaffold
                         + agents]     + sdlc.py]

All four generators routed by:
  GeneratorFactory.create(request)
        |
  orchestrated by:
  DeveloperPlatformWorkflow.generate(request)
        |
  quality gate on all paths:
  GeneratorCriticAgent.score(response, request)
        |
  exposed via:
  GeneratorAPIRouter (FastAPI)
    POST /api/v1/g2c/generate
    POST /api/v1/g2c/e2a/abstract
    POST /api/v1/g2c/e2a/inherited
    POST /api/v1/g2c/a2c/abstract
    POST /api/v1/g2c/a2c/inherited
```

## 14. Repository Structure and Prompt File Layout

```text
a2c-framework/                               # G2C files live alongside A2C
  # ── G2C Core ───────────────────────────────────────────────────────────
  base_generator_agent.py                    BaseGeneratorAgent ABC
  e2a_abstract_class_generator.py            E2AAbstractClassGenerator
  a2c_abstract_class_generator.py            A2CAbstractClassGenerator
  e2a_inherited_class_generator.py           E2AInheritedClassGenerator
  a2c_inherited_class_generator.py           A2CInheritedClassGenerator
  generator_critic_agent.py                  GeneratorCriticAgent
  inherited_generator.py                     BaseInheritedClassGenerator (shared phases 5-14)
  generator_templates.py                     Deterministic skeletons for template mode
  a2c_base.py                                A2C reference classes (A2C Framework Reference)
  a2c_concurrency.py                         Claim store, artifact ownership record, Deadline
  smoke_test_generator_concurrency.py        Concurrency smoke tests (in-memory test doubles)
  smoke_test_g2c_contract.py                 Generator contract, replay, conflict, router
  smoke_test_a2c.py                          A2C classes with scripted model responses
  smoke_test_aidlc_integration.py            G2C + P0 + A2C composed through the AI-DLC pipeline
  .gitignore                                 Excludes __pycache__ and build output
  generator_factory.py                       GeneratorFactory
  developer_platform_workflow.py             DeveloperPlatformWorkflow
  generator_api_router.py                    FastAPI endpoints
  typedicts.py                               GeneratorRequest, GeneratorResult

  g2c_v12.py · g2c_java12.py                 Generation for the E2A v1.2 contract (Python, Java)

  # ── Versioned System Prompts ───────────────────────────────────────────
  a2c_assets/prompts/
    e2aabstractclassgenerator_system_v1.txt
    a2cabstractclassgenerator_system_v1.txt
    e2ainheritedclassgenerator_system_v1.txt
    a2cinheritedclassgenerator_system_v1.txt
    generatorcriticagent_system_v1.txt

  # ── JSON Schemas ───────────────────────────────────────────────────────
  schemas/
    generator-config-schema.json             JSON Schema for generator-config.json
  scaffold-config-schema.json                From P0 Framework (reused here)

  # ── Examples ──────────────────────────────────────────────────────────
  examples/
    e2a_abstract_config.json                 Minimal: generate E2A base class only
    e2a_inherited_minimal_config.json        Minimal: e2a_inherited with all defaults
    e2a_inherited_full_config.json           Full: all options explicit
    a2c_abstract_config.json                 Generate A2C base class only
    a2c_inherited_config.json                Full A2C inherited class pipeline
    java_spring_boot_config.json             Java runtime example
```

## 15. Environment Variable Reference

The generators read the `GENERATOR_*` variables below themselves, in the order config dict > environment variable > default. The `LLM_*` keys belong to E2A: they are defined once, in the `E2A_CONFIG` registry of the installed `e2a` package (Implementation Playbook Section 5), and resolved by `resolve_config()`. A project that G2C generates gets that registry from the package.

| Variable | Used in | Default | Controls |
|:---|:---|:---|:---|
| `LLM_MODEL_ID` | `BaseLLMAgentService` (model_id, via `config["llm_service"]`) | `'default'`: the service's own model | Main LLM for all generation calls |
| `LLM_POD_CONCURRENCY` / `LLM_MAX_RPM` / `LLM_MAX_TPM` / `LLM_REPLICA_COUNT` | `BaseLLMAgentService` | 32 / 600 / 300000 / 1 | Capacity governance of generation calls; full key list in the Implementation Playbook, Section 5 |
| `GENERATOR_CRITIC_MODEL_ID` | Step 9, the optional semantic review | none | The model of the review; without it the critic uses its structural rules only. The request or the config can name it too (`critic_model_id`) |
| `GENERATOR_MAX_LATENCY_MS` | `generate()` Step 12 | 60000 | Latency SLO — code generation takes longer than agent calls |
| `GENERATOR_MAX_TOKENS` | `generate()` Step 7 | 32000 | Token budget for class generation |
| `GENERATOR_MIN_CRITIC_SCORE` | `generate()` Step 9 | 0.75 | Quality gate threshold — regenerate if below. A broken gateway rule fails the gate whatever this is (v1.14.1) |
| `GENERATOR_PROMPT_DIR` | `BaseGeneratorAgent.__load_prompt_file()` | `'prompts/'`, then `a2c_assets/prompts/` | Base directory for versioned system prompt files |
| `BOOTSTRAP_OUTPUT_PATH` | P0 `BaseProjectBootstrapper` | `'./'` | Default output directory for P0 scaffold |

The claim store is an object, not a variable: `config['idempotency_store']`. Without one, the existing output file is the check, which holds for one process only (Section 17).

## 16. Implementation Checklist

**New Generator Subclass**

- Never call a model SDK from a generator — model calls go through `_infer()` to the bound `config['llm_service']`
- Define `generator_name` class attribute — governance key, used in all log entries
- Add `generator_type` to `GeneratorFactory._REGISTRY`
- Override `_validate_request()`: check all required `GeneratorRequest` fields for this generator
- `_resolve_config()` handles `source='json'` in the base class; override it only to add a source
- Override `_build_system_prompt()`: call `__load_prompt_file()` + inject runtime patterns + merge additions
- Override `_build_user_prompt()`: construct developer-facing prompt from request fields
- Override `_evaluate_output()`: call `GeneratorCriticAgent` with correct `critic_type`
- Override `_write_output()`: write generated files with runtime-correct filename, return paths
- Override `_fallback()`: return stricter regeneration prompt string
- Override `_handle_error()`: log error, append to `errors[]`, return safe `GeneratorResult`
- DO NOT override `generate()` — the 12-step sequence is enforced by the base class
- DO NOT call any `__private` method from outside the class
- Set max_latency = 60,000 ms (LLM code generation takes longer than agent calls)
- Set max_tokens = 32,000 (class generation requires large token budget)
- Claim the `generator_key` atomically before the first write, and settle the claim on every exit path (Section 17)
- Never remove a shared abstract class artifact on failure unless this request generated it and no other `generator_key` references it (Section 17)

**New Prompt File**

- Name: `a2c_assets/prompts/{generator_class_name_lowercase}_system_v{N}.txt`
- Include: Template Method Pattern rules, access modifier specification, mandatory NFRs, runtime pattern placeholders (`{runtime_patterns}`)
- Use `{placeholders}` for runtime, runtime_version, idempotency, async_mode, domain, system_prompt_additions
- Test: verify generated output passes `GeneratorCriticAgent` at score >= 0.75 before committing
- Version: increment N only for breaking changes; old versions remain available for rollback

**JSON Config File Validation**

- Validate against `schemas/generator-config-schema.json` before passing to `generate()`
- `generator` section required; `scaffold` section optional (only for inherited generators)
- `abstract_class_source` defaults to `'generate'` if omitted — no explicit field required
- `system_prompt_additions` defaults to empty string — base system prompt always valid without it

## 17. Concurrent Generation

Everything above describes one `generate()` call. In a shared environment several calls can run at the same time — two engineers requesting the same agent, a CI job retrying, two services sharing one abstract class. This section states what the generator layer must guarantee in that case. It changes none of the contracts above: `generate()` remains the single entry point, `DeveloperPlatformWorkflow.generate()` still embeds the `scaffold` field and still returns the stored result when the output already exists (the idempotent no-op), and a generator still calls the model only through `_infer()`.

> **Status.** This section is implemented in the generator layer of the `a2c-framework` repository: `a2c_concurrency.py` (claim, ownership record, deadline), `base_generator_agent.py` (`generate()`), `inherited_generator.py` (the shared inherited-class phases), `developer_platform_workflow.py` (shared abstract classes, compensation) and `generator_critic_agent.py` (structural rules and the concurrency rule check). It is exercised by `smoke_test_generator_concurrency.py` (concurrency) and `smoke_test_g2c_contract.py` (the contract, replay, conflict and router checks). Two limits apply. First, the tests run against in-memory test doubles and scripted responses; nothing has been validated against a live distributed store, a live inference gateway or production load. Second, without `config['llm_service']` a generator runs in template mode (Section 17.4), which proves the sequence and the critic rules, not the quality of model-written classes. The claim store accepts any object with E2A's `claim`/`complete`/`fail` surface, so an E2A `BaseIdempotencyStore` can be supplied as `config['idempotency_store']`. See also the AI-DLC Implementation Playbook and the Implementation Playbook, Section 2.19.

### 17.1 One owner per `generator_key`

Step 4 of Section 4.3 claims the `generator_key`. Without `config['idempotency_store']` it only looks whether the output already exists, which is correct for one process and is not mutually exclusive across processes: two runs can each find nothing and then both write. A distributed store must therefore provide an **atomic claim** rather than a read followed by a write:

| Outcome of the claim | Meaning | What `generate()` does |
|:---|:---|:---|
| Claimed | This run owns the key | Proceeds with Step 5 onward and settles the claim on every exit path |
| Replay | The key already succeeded | Returns the stored `GeneratorResult`; no files are written (the idempotent no-op) |
| In progress | Another run holds the key | Returns an "in progress" outcome promptly; it does not wait without a bound and does not start a second generation |
| Conflict | The same key arrived with a different request fingerprint | Rejected as a conflict, not treated as a duplicate |
| Recovery required | A previous owner's claim expired without settling | Left for reconciliation; never blindly re-run |

The `generator_key` is `name:type:runtime:platform`, and `name:type:runtime:platform:project` for a request with a scaffold, so two projects of one tenant can have an agent with the same name. An order that an earlier version settled under the key without the project is still replayed; a claim of another request under that key blocks nothing. In a multi-tenant deployment the claim is scoped by tenant, so two tenants generating the same agent name never collide. A run settles its claim as succeeded on success, as retryable on a transient failure (including a rejected or timed-out model call, an answer that was cut off at `max_output_tokens`, or a cancelled run) or a wrong setting such as a token budget that is too low (v1.18.0), as final when the critic threshold is not met after two retries, and as unknown (parked for reconciliation, never blindly re-run) when a failure occurs after the first file write began. The result carries a typed `status`: `generated`, `replay`, `in_progress`, `conflict`, `recovery_required`, `failed_final`, `inference_rejected`, `model_refused`, `deadline_exceeded` or `critic_threshold_not_met`. When the model declines a request on policy grounds, the status is `model_refused` with the reason: nothing was written, `retryable` is `False`, and the claim is free for the request in other words.

How an order arrives is not part of it (A2C-100): the same order is the same given inline, with `source: inline`, from a request file, or with its scaffold in a file. A scaffold file is read before the claim, so its content counts, and the project name in it is in the key. A claim that an earlier version stored for the same order still answers. A scaffold given as a prompt counts as its text, because reading it needs the model.

### 17.1.1 Files a developer changed (v1.14.0)

A claim protects against a second run only while its store lasts. The inherited generators therefore record the SHA-256 of every file they write in `<project>/.a2c/generated.json`, and compare before they write. P0 records its own files there too, because both write some of them (for example `agents/__init__.py` with the deprecated `langgraph_agent` type):

- A file that is as it was generated is replaced. A missing file is written, so deleting a file is the way to have it generated again.
- A file that was changed, or that differs and has no record, stops the run: status `conflict`, the files are named in `errors`, nothing is written, and the claim is released.

The same holds for the shared foundation files (`e2a_base.py`, `a2c_base.py` and their Java, Node and Go forms; their record is `.a2c/generated.json` beside them) and for their copies in a project's `common/`. Line endings alone are no change, so a Windows checkout with CRLF can be generated again.

`aidlc-build` makes the same check first, for every file in its manifest, before any phase runs; its report names `aidlc-build --upgrade`, which keeps changed files. A build that did not finish has no manifest: then the record tells which files G2C and A2C wrote. With a model, the recorded files are compared before the model is called, so a refused run costs nothing. Only a file without a record is judged after the call, when the new text is known.

### 17.2 Shared abstract classes

The abstract class that `DeveloperPlatformWorkflow` places in `common/` can be shared: `abstract_class_source='path'` and `'package'` reference an existing artifact, and several `generator_key`s can point at one generated file. Two rules follow.

- A run may remove an abstract class artifact during compensation only if that run generated it fresh for its own request and no other `generator_key` references it.
- Ownership of a shared artifact is recorded with a compare-and-set (references, creator, deleted flag), so that when two runs release their references at the same moment only one of them can remove the file, and only when no reference remains.

An artifact that was loaded from `'path'` or `'package'` is never removed by G2C.

When `compensate()` removes the files, it also frees their claims and the claim of the compensated order, so the next order generates them again. A file that somebody changed is kept and named in the result under `kept`. Called without `config`, it uses the configuration of the order it undoes (v1.22.0), not that of the last order. Freeing a settled claim needs a `release(key, tenant_id=...)` method on the claim store, which `InMemoryClaimStore` has and E2A's store contract does not. With a store that lacks it, the files are kept, because without them their claims would block every later order.

### 17.3 Capacity and cancellation

Generation is long-running (`GENERATOR_MAX_LATENCY_MS` defaults to 60 000 ms) and expensive. Concurrency is bounded at the gateway, not in the generators: all model calls, including the critic's, go through `config['llm_service']`, so the tenant-and-pod permit, the RPM/TPM quota and the per-call timeout of `BaseLLMAgentService` apply to generation exactly as they do to any agent. A generator does not add its own semaphores. A call that cannot obtain capacity within its bounded wait fails as a typed, retryable rejection, and its quota is refunded. The request deadline, when one is set, caps the wait and the model call; a cancelled run releases its permits and settles its claim as retryable. Because the critic retries up to twice, fleet-level model concurrency should be sized with that retry load included (Implementation Playbook, Section 2.19).

### 17.4 Template Mode and Test Evidence

With no `config['llm_service']` bound, a generator does not call a model. `_infer()` returns the generator's `_template_output()`: a deterministic skeleton that passes the same `GeneratorCriticAgent` rules for its generator type. Template mode lets the full `generate()` sequence run offline (CI, tests, air-gapped scaffolding). The templates are skeletons, not the reference implementation: the reference E2A classes are `e2a-framework/reference/e2a_base.py` and the reference A2C classes are `a2c_base.py`.

Claims are namespaced per framework: G2C claims `g2c:<generator_key>`, P0 claims `p0:<scaffold_key>`, A2C claims `a2c:<generation_key>` and the AI-DLC pipeline claims `aidlc:<build_key>`. Keys of similar shape in the same store therefore never collide. The AI-DLC `build_key` is the pipeline's identity and is distinct from G2C's `generator_key`.

The tests assert these behaviours: exactly one generation among many concurrent identical requests; a typed `in_progress`, `replay`, `conflict` or `recovery_required` outcome for every other caller; a retryable settlement for a rejected or timed-out model call and for a cancelled run; a final settlement when the critic threshold is not met after two regenerations; an `UNKNOWN` settlement when a failure follows the first write; a replay whose output file is missing reported as `recovery_required`, not re-generated; and at most one deletion of a shared abstract class under 200 racing releases.

---

## 18. E2A v1.2 Generation and Several Agents (v1.2)

Since A2C v1.2.0, `E2AInheritedClassGenerator` generates code for the E2A v1.2 contract (hooks that declare `state, ctx, io_read, io_modify, messages, failed_keys`), and one request can declare several agents. The module is `g2c_v12.py`; the design is in the G2C Framework Design Document, Section 5.6.

### 18.1 The request

| Field | Meaning | Default |
|:---|:---|:---|
| `harness.e2a_contract` | `"1.2"` | `"1.2"` for Python and Java `e2a_inherited` (v1.3.0: `"1.1"` is refused). `a2c_inherited` generates SDLC subclasses on the v1.2 hooks and ignores it; it refuses `agents`, `workflow` and `governance` (A2C-109) |
| `harness.agents` | list of `{name, kind: "model" \| "deterministic", reads, writes, output_schema}` | one agent from `harness.agent_name` |
| `harness.workflow` | `{name, steps: [{step, agent} \| {step, route_by, agents, material}]}` | no workflow |
| `harness.governance` | `{stages: [...]}` (E2A governance stages) | E2A defaults |

The declaration is checked when the request is validated, before a claim is taken or a file is written:

- **Names.** Agents and workflows are class names in PascalCase. Tools and steps start with a letter, followed by letters, digits, `_`, `.` or `-`. A tool `get-price` becomes the class `GetPrice`; two tools that would become the same class are refused.
- **Routes.** `route_by` must be a field in the `output_schema` of an earlier agent, and each route a value of its list. Each value that can arrive needs a route, because the declaration has no default route (A2C-103). It is not checked in a first step (the request carries the field) or after a deterministic agent (your code sets it).
- **An approval (v1.20.1).** With an `approval` stage, a `model` agent must not have `writes`: the model is asked again after the decision, so it could write something that nobody approved. Let the model agent propose, and add a `deterministic` agent that writes.
- **The scaffold.** For its project name, platform and other fields, an explicit value in the request wins, then the scaffold's file, then the default (A2C-104).
- **A project.** Several agents, a workflow or governance stages need a `scaffold`. One agent without a scaffold still gives one file, and with an `output_schema` a second one beside it, `<agent>_output.py`, the model of its answer.

G2C adds the E2A library to the scaffold's dependencies when it is missing, at the version that `aidlc-build` uses.

*(Before v1.2.1, a Java request with `"e2a_contract": "1.2"` was refused. Since v1.3.0 it is the Java default.)* An `e2a_inherited` request with `"e2a_contract": "1.1"` is refused: `e2a_contract 1.1 was removed in A2C v1.3`.

### 18.2 What is generated

| File | Content |
|:---|:---|
| `agents/<agent>.py` | v1.2 hooks declaring only what the agent uses: `kind: model` → `_build_messages(state, ctx)`, `_evaluate_output` checking the JSON against a generated Pydantic model of `output_schema`, `_fallback`; `kind: deterministic` → `_build_messages` returns `None`; `reads` → `_prepare(state, ctx, io_read)`; `writes` → `_act(state, ctx, io_modify)` |
| `workflow/<workflow>.py` | `_build_workflow(self, ctx)` returning the declared `Steps(...)`; an idempotency-key stub that raises `NotImplementedError` |
| `services/governance.py` | the declared stages; `tool_policy` from each agent's `reads + writes` |
| `services/validation.py` | one `_validate_<agent>` stub per agent |
| `services/bindings.py` | the model from a provider profile, `service_config()` and `handle(state)` |
| `tools/catalog.py` | one `BaseToolService` stub per tool; `material = True` for `writes` |
| `tests/test_agents_contract.py` | one `AgentContract` test class per agent |
| `tests/test_conformance.py` | runs `e2a.conformance --strict` over `src/` |

No `approved_agents` check is generated (it did nothing in every project).

### 18.3 The application-service module is gone

P0 no longer generates `generated/service.py` or `…ServiceService.java`; no project used them. The NFR module (`generated/nfr.py`, `NfrSupport.java`) and observability stay, and the A2C chain runs six agent steps instead of seven. With `harness.workflow`, the generated FastAPI router calls `workflow.execute(...)`.

### 18.4 Verification

`smoke_test_g2c_v12.py` (29 checks): a three-agent request generates code that passes `e2a.conformance --strict`, its own `AgentContract` tests and one request through the workflow with `SimulatedLLMService`; the single-agent request still works. `smoke_test_g2c_fixes.py`: keys, routes, answers and refusals.

## 19. Java on e2a-java (v1.2.1)

**Opting in:** a Java `e2a_inherited` request with `"e2a_contract": "1.2"` generates against e2a-java (`com.subhamviky.e2a`, shipped with E2A v1.2.2), from the same `agents` / `workflow` / `governance` declaration as Python. Since A2C v1.3.0 this is the Java default.

**What is generated (`g2c_java12.py`):**

| File | Content |
|:---|:---|
| `agents/<Agent>.java` | extends `com.subhamviky.e2a.agent.BaseAgent`; `buildMessages` (`null` for a deterministic agent), `evaluateOutput` checking the output schema and keeping only its declared fields (v1.14.5), `fallback`, `prepare` for reads, `act` for writes |
| `workflow/<Workflow>.java` | `Steps.of(Step…, Route….materialStep())`; a step with a writing agent is always material (v1.14.5) |
| `governance/ServiceGovernance.java` | the stages (`capacity`, `firewall`, `approval`; others refused) and each agent's tools. Since e2a-java 1.28.0 the firewall searches every text of the request; name exceptions in its fourth argument, for example `List.of("policy_text")` |
| `tools/<Tool>Tool.java` | `ToolService` stubs, `material()` for writes |
| `<Agent>ContractTest.java` | an `AgentContract` (e2a-test) per agent |

**What else changes:**
- **No `E2ABase.java`** is generated.
- **P0** adds `e2a-core` and `e2a-test`, and installs e2a-java from E2A's tag in the generated CI and Dockerfile.
- **The critic** checks the hooks and leaves compilation to `mvn verify`.

- **A model answer cannot steer the run (v1.14.5).** An `output_schema` that declares a control field, such as `approval_granted`, `tenant_id` or `outcome`, is refused. Without an `output_schema`, the answer is kept under one key, named after the agent.
- **A failed read stops the agent (v1.16.0).** `facts(...)` throws when a read has an `error`, so the model is not asked and nothing is written. The Python agents do the same with `_facts(...)`. The facts that were read are part of the prompt.
- **Governance is connected (v1.16.0).** `governance/ServiceConfig.build(llm, store)` returns the config with `ServiceGovernance` and the tools; pass it to `execute()`. In Python, `services/bindings.py` does this in `service_config()`, and `handle(state)` checks the request and runs the workflow. A generated test shows that a tool outside the allow-list is refused.

**Approvals:** when the `approval` stage pauses a step, run the request again with the same key and `ctx.withApproval(new Approval(step, approvedBy, requestedBy))`. See [e2a-java](https://github.com/subhamviky/e2a-framework/blob/v1.28.0/java/README.md).

**Tests:** `smoke_test_java12.py` (with `mvn verify` of the generated projects in CI). Design: wave D note D-01.

## Related Documents and Diagrams

The full high- and low-level design of G2C is in [`design/g2c/`](design/g2c/G2C_FRAMEWORK_DESIGN.md), with every diagram as PNG plus PlantUML or Graphviz source. This reference remains the contract; the design document explains how it fits together.

![Figure — G2C generator hierarchy](design/g2c/images/02_class_model.png)

*Figure — G2C generator hierarchy*

![Figure — generate(): fixed 12-step sequence](design/g2c/images/05_flow_generate.png)

*Figure — generate(): fixed 12-step sequence*

The family-level design (how E2A, P0, G2C, A2C and AI-DLC fit together, claim namespaces and open cross-framework gaps) is in the `e2a-framework` repository: [`docs/design/system/E2A_FAMILY_SYSTEM_DESIGN.md`](https://github.com/subhamviky/e2a-framework/blob/main/docs/design/system/E2A_FAMILY_SYSTEM_DESIGN.md).
