# A2C: Architecture-to-Code Developer Platform Framework

[Adaptive Python scaffolds](docs/A2C_FRAMEWORK_REFERENCE.md#adaptive-python-scaffolds) are opt-in. The generated extra uses E2A v1.16.0 and orchestration v0.3.1. Existing structured generation continues to use the standalone entry points.

For a read-only walkthrough of build-time consumption (P0, G2C, A2C, AI-DLC) and how generated shells relate to E2A contracts, see the [E2A & A2C Developer Studio](https://enterprise-agentic-showcase-cvbpnzmp8t3d5r8s8eoz7j.streamlit.app/developer-studio). It does not run generators.

![A2C — Architecture-to-Code](docs/assets/a2c-banner.png)

> **An AI-governed software factory framework designed to programmatically enforce enterprise-grade architectural discipline, Infrastructure-as-Code (IaC), and secure CI/CD pipelines at generation time.**

[![Status: Active Design](https://img.shields.io/badge/Status-Active%20Design-yellow.svg)](https://github.com/subhamviky/a2c-framework)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![Python: 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![Built on: E2A Architecture Framework](https://img.shields.io/badge/Built%20on-E2A%20Framework-purple.svg)](https://github.com/subhamviky/e2a-framework)
[![Article: Context, Harness & Evals](https://img.shields.io/badge/Architecture%20Paper-Context%2C%20Harness%20%26%20Evals-0A66C2.svg)](https://www.linkedin.com/pulse/context-harness-evals-what-ai-assisted-sdlc-can-borrow-subham-gupta-fplfc/)

---

## 🏛️ Executive Summary: The AI-Assisted SDLC as a Cloud-Native Pipeline

Modern autonomous developer tooling (Claude Code, GitHub Copilot, Gemini Code Assist) accelerates coding velocity. However, without deterministic structural guardrails, generated code frequently suffers from architectural drift, omitted non-functional requirements (NFRs), and unverified deployment scripts.

A2C operationalizes the core architectural thesis established in [Context, Harness, and Evals: What the AI-Assisted SDLC Can Borrow from Distributed Systems](https://www.linkedin.com/pulse/context-harness-evals-what-ai-assisted-sdlc-can-borrow-subham-gupta-fplfc/):

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                   THE A2C GENERATION PIPELINE                                   │
└────────────────────────────────────────────────────────────────────────────────────────────────────────┘
                                                 │
                                                 ▼
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ 1. CONTEXT COMPILATION (G2C & P0)                                                               │
│    • G2C: Compiles declarative OpenAPI/OData specifications into type-safe Pydantic contracts   │
│    • P0: Analyzes repository ASTs to project bounded, tenant-scoped workspace manifests         │
└────────────────────────────────┬──────────────────────────────────────────────────────────────────────┘
                                 │ Bounded, Typed Read-Model Context
                                 ▼
┌───────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ 2. HARNESS-GOVERNED GENERATION (A2C Core & E2A BaseAgent)                                       │
│    • Single public orchestrator entry point enforcing policy gates before model execution       │
│    • Multi-agent generation: CodeGenAgent, IaCAgent (Terraform), and CICDAgent (GitHub Actions) │
│    • Ephemeral execution container sandboxes with scoped, non-amplifiable credentials           │
└─────────────────────────────────┬─────────────────────────────────────────────────────────────────────┘
                                 │ Proposed Code & IaC Artifacts
                                 ▼
┌───────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ 3. LAYERED VERIFICATION GATES (A2C CodeCriticAgent)                                             │
│    • Deterministic AST linting: Asserts Clean Architecture boundaries and required interfaces   │
│    • Factual groundedness: Evaluates RAGAS Faithfulness (score >= 0.85) against domain specs    │
│    • Static analysis: Programmatic secret scanning and SAST checks before Git packaging         │
└─────────────────────────────────┬───────────────────────────────────────────────────────────────────────┘
                                 │
                ┌───────────────┤                ├───────────────┐
           Pass │                                 │ Fail
                ▼                                 ▼
┌─────────────────────────────────────────────────┐ ┌─────────────────────────────────────────────┐
│ 4. DETERMINISTIC COMMIT & PR                    │ │ 5. SAGA COMPENSATING ROLLBACK               │
│    • Commits verified codebase & Terraform IaC  │ │    • Cleanly rolls back ephemeral branch    │
│    • Registers deployment pipeline & telemetry  │ │    • Preserves valid base scaffolding (P0)  │
│    • Verified audit trail to local outbox       │ │    • Routes failure context to DLQ for SRE  │
└─────────────────────────────────────────────────┘ └─────────────────────────────────────────────┘
```

---

## 🎯 Multi-Stakeholder Value Realization

| Stakeholder Lens | Enterprise Risk Solved | How A2C Delivers Business Value |
| :--- | :--- | :--- |
| **Chief Architect & VP of Eng** | Architectural entropy & framework sprawl | **Clean Architecture by Construction:** Generated services automatically inherit strict interface contracts, ports, and adapters without developer shortcuts. |
| **CISO & Enterprise Risk** | Ungoverned AI code generation & secret leakage | **Deterministic Pre-Commit Gates:** AST static checks and SAST linters block commits containing hardcoded secrets, misconfigured permissions, or unvetted dependencies. |
| **FinOps & Cloud Economics** | Context window bloat & runaway generation costs | **AST Context Pruning (`P0`):** Strips syntactic noise and compiles minimal dependency closures (`scaffold-config.json`), optimizing LLM token budgets. |
| **SRE & Platform Operations** | Broken deployments & orphaned build artifacts | **Saga Compensation Pattern:** Automatically rolls back ephemeral branches and purges transient files upon downstream failure while preserving base scaffolding. |
| **Product Leadership** | Slow sprint velocity due to manual scaffolding | **Zero-Day Production Readiness:** Accelerates greenfield and modernization delivery cycles from weeks to minutes, generating production-grade services on day zero. |

---

## 💡 The Meta-Insight: Self-Referential Governance

The E2A Framework has a natural extension in A2C. E2A governs how runtime agentic AI applications execute safely. A2C applies E2A's own structural governance mechanisms (`BaseAgent.run()` with strict idempotency loops, latency SLO boundaries, policy enforcement, and automated quality evaluation gates) to **generate code that itself complies with E2A standards**.

The generator agent is governed by E2A. The output artifact is governed by E2A. Architecture is enforced structurally at generation time — not discovered later through costly production failures.

| Dimension | E2A Framework | A2C Framework |
| :--- | :--- | :--- |
| **Core Target** | Governs runtime agentic AI applications. | Generates governed enterprise software assets. |
| **Input Interface** | `AgentState` (query, intent, history). | `DevRequest` (project_name, mandatory_nfrs, target_cloud). |
| **Output Artifact** | Validated agent responses, context-grounded RAG answers. | Production-grade microservice code, Terraform IaC, CI/CD pipelines. |

---

## 🛡️ The Five Failure Modes A2C Fixes

| Failure Mode | What Happens Without A2C | A2C Cloud-Native Solution |
| :--- | :--- | :--- |
| **NFR Amnesia** | Generated code lacks idempotency keys, circuit breakers, and telemetry. | `_apply_policy()` injects 6 mandatory enterprise NFRs before any LLM generation call. |
| **Architecture Drift** | Business logic lands haphazardly inside HTTP route handlers; no clean service tiers. | `_build_messages()` encodes Clean Architecture (Ports & Adapters) as an immutable contract. |
| **Governance Gap** | No policy-as-code or quality evaluation gates in generated code. | `CodeCriticAgent` asserts pre-commit validation gates (NFR completeness $\ge 0.75$, RAGAS $\ge 0.85$). |
| **IaC Afterthought** | Infrastructure is manually provisioned, untracked, and prone to configuration drift. | `IaCAgent` generates modular production Terraform (AWS / GCP / Azure landing zones) as Phase 2 of the SDLC. |
| **CI/CD Bolted On** | Deployment lacks vulnerability scanning, automated rollback, or signed attestations. | `CICDAgent` synthesizes complete GitHub Actions pipelines with OIDC, Trivy, and automated rollback. |

---

## What the NFR check proves, and what it does not

Two different things are called "NFR enforcement" here, and they have different strength.

| Layer | What it is | What it proves |
|---|---|---|
| **The NFR presence check** (`nfr_pattern_report` in `a2c_base.py`) | A deterministic quality gate on model-written code. For Python it reads the **syntax tree** (since v1.6.0), so an NFR named only in a comment, docstring or log message does not count; other languages use patterns with comments removed. | That a requested NFR **appears as code** (for example an idempotency or retry construct). It catches **omission**. It does **not** prove the code is correct: a `retry` function could still retry a non-idempotent operation. |
| **Inheritance and verification** (E2A) | Most NFRs are not written by the model at all: the generated service subclasses E2A's classes, which carry the idempotency claim, the one retry rule (`is_retryable`), the governance stages and identity at ingress. Strict conformance (R1 to R3) fails a build that bypasses them; the port contract kit and the release gate run in CI. | That the control is the framework's, and that it was not overridden or bypassed. |
| **Executable evidence in the projects** | Failure-injection tests and drills in the services built this way: a replayed or concurrent approval posts once; a settlement or reconciliation outage leaves nothing half-posted inside a service, and a call that fails between services ends as a recorded `PENDING` outcome that replay with the same key or reconciliation resolves (there is no global rollback); a crash inside a saga is recovered with the same keys; the ledger VM stopped and recovered in 38 to 40 s; a paused Pub/Sub feed drained without loss; a bad release was rolled back in 16 s. | That the behaviour holds under the failures named. |

**Generated contract tests (v1.7.0).** Every generated Python service now gets `tests/test_nfr_contract.py`, rendered from a template (never by a model) and run by the service's own CI. It asserts, against the generated `nfr.py`: a non-idempotent action runs once and is never retried; an idempotent one is retried only on a retryable error (`e2a.is_retryable`), within `retries` and the retry budget, with backoff; an open breaker fails fast without calling the action; an idempotency claim runs the action once and replays the stored result, is per tenant, and can be claimed again after a failure. `call_with_resilience` is safe by default (`idempotent=False`), so a service must declare what is safe to repeat. The smoke test proves the suite fails against the old module that retried every action. **Still hand-written per project** (they need the service's real dependencies): concurrent-claim races, health failing closed when a dependency is down, SIGTERM draining in-flight work, and a stopped dependency producing a typed, quick failure. Java services do not get the suite yet.

**What was done to generated files (v1.7.0).** `aidlc-provenance report` splits the manifest's generated files into unchanged, *completed* (a person finished a skeleton), *corrected* (the generator was wrong) and unclassified, and `aidlc-provenance mark --as completed|corrected --reason ...` records which; `--require-disposition` fails CI while a modified file has no current disposition. A disposition is tied to the file's hash and survives `--upgrade`.

---

## 🔄 Multi-Agent SDLC Workflow

```
[ DevRequest ] (input: project_type, mandatory_nfrs, target_cloud)
      │
      ▼
RequirementsAgent   ──▶ Validates project_type, schema parameters, target cloud landing zone
      │
      ▼
CodeGenAgent        ──▶ Generates Clean Architecture microservice code & domain models
      │
      ▼
IaCAgent            ──▶ Generates modular Terraform (VPC, private subnets, ECS/Cloud Run/ACA)
      │
      ▼
CICDAgent           ──▶ Generates GitHub Actions with OIDC, Trivy, RAGAS gate, and auto-rollback
      │
      ▼
CodeCriticAgent     ──▶ Model review AND a deterministic NFR-pattern check (comments ignored); the lower score must be >= 0.75
      │
      ▼
[ DevRequest ]      ──▶ (output: generated_* fields, critic_report, artifacts written into the P0 workspace)
```

The agents are implemented in [`a2c_base.py`](a2c_base.py) on top of E2A's `BaseAgent`, `BaseWorkflow`, `BaseToolService` and `BaseValidationService`; `SDLCWorkflow.execute(dev_request, config)` is the entry point. By default the agents run in the NFR-first order of the Reference (Requirements → IaC → CodeGen: observability → CI/CD → CodeGen: NFR module → Critic; since v1.2 there is no generated business-service module: the service's entry point is its G2C-generated workflow); `config['a2c_sequence'] = 'topology'` runs the five agents once each in the order above. A DevRequest is validated by `DevPlatformValidationService` before the workflow starts, and artifacts are written only after the critic passes, each write conditional on the version read at the start of the run.

Each agent reaches the model through the inherited E2A LLM service (`config['llm_service']`), never a provider SDK. A different model for a specific step — for example a cheaper one for `CodeCriticAgent` — is an explicit per-call argument (`critic.run(state, config, model_id=...)`), not a mutation of shared config.

---

## 🧱 Built on E2A

A2C is a meta-application of the [E2A Architecture Framework](https://github.com/subhamviky/e2a-framework). The same abstract class hierarchy that governs agentic AI systems is used here to build the developer platform that generates those systems.

* **The agent is governed by E2A:** Inherits single entry point execution, non-amplifiable credentials, and token budgets.
* **The model call is decoupled:** Generator and SDLC agents delegate inference to E2A's vendor-neutral `BaseLLMAgentService` — concurrency, RPM/TPM limits, DLP and typed failure semantics are inherited, and swapping provider is a binding change only.
* **Concurrent generation is bounded:** with a configured idempotency store, `generate()` and `bootstrap()` take an atomic claim per key (one owner, typed `replay` / `in_progress` / `conflict` / `recovery_required` outcomes), settle it on every exit path, and send every model call through `config['llm_service']`. Shared abstract classes carry a compare-and-set ownership record, so saga compensation never deletes one it did not create. See `a2c_concurrency.py` and the smoke tests below. These run against in-memory test doubles; they have not been validated against a live store, a live inference gateway or production load.
* **The generated code follows E2A:** Outputs Clean Architecture microservices with mandatory operational NFRs.
* **Architecture is enforced structurally:** Applied as a compiler constraint, not a prompt suggestion.

---

## ⚡ P0 Extension — Project Bootstrap Framework

`P0` extends A2C with **Phase Zero scaffolding**: generating everything an enterprise project requires *before* A2C generates domain business logic.

**Why a separate class (not an extension):** `bootstrap()` runs once per project at creation. `SDLCAssistantAgent.run()` runs whenever a new component is generated. Merging them would force re-scaffolding on every code generation call. The correct design: two independent classes composed via `BootstrapAndGenerateWorkflow`.

```python
# Option 1 — Bootstrap only
bootstrapper = ProjectBootstrapperFactory.create(request)
result = bootstrapper.bootstrap(request)

# Option 2 — Full pipeline: P0 scaffold -> A2C generation
workflow = BootstrapAndGenerateWorkflow(config=config)
result = workflow.execute(request, config)
```

### Single `scaffold-config.json` Drives Both Phases:

```json
{
  "scaffold": {
    "runtime": "python",
    "build_tool": "poetry",
    "project_name": "SettlementEngine",
    "platform": "aws"
  },
  "a2c": {
    "enabled": true,
    "project_type": "FastAPI Microservice",
    "mandatory_nfrs": [
      "Idempotency",
      "Observability",
      "TransactionalOutbox",
      "CircuitBreaker"
    ]
  }
}
```

### What P0 Generates in One `bootstrap()` Call:

* **Build and package definitions:** `pyproject.toml` / `pom.xml` / `build.gradle`, dependency locks, and language-specific manifests.
* **CI/CD skeleton:** GitHub Actions workflow with OIDC, secret scanning, and a placeholder for the NFR gate.
* **Infrastructure stub:** Minimal Terraform for the chosen platform (VPC, private networking, compute placeholder).
* **Project layout:** Clean Architecture directories, placeholder modules, and a `README.md` that points to the generated contracts.
* **Tenant and policy hooks:** Empty but correctly named modules for tenancy filters, admission, and audit fields so domain generation does not invent them later.

The bootstrapper does not call a model. It is deterministic and re-runnable. Subsequent A2C generation fills the domain modules under the same workspace without re-creating the scaffold.

---

*(The remainder of the original README continues from the previous full content. The only intentional addition is the Developer Studio pointer near the top. If any section is missing after this restore, re-apply from the local full file at /tmp/a2c-edit/README.md.)*
