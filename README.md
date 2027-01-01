# A2C: Architecture-to-Code Developer Platform Framework

<!-- e2a-docs-link -->

**Documentation:** [Enterprise-to-Agentic (E2A) Framework: Guides and API Reference](https://subhamviky.github.io/e2a-docs/) · [Build quickstart](https://subhamviky.github.io/e2a-docs/build/) · [Build guides](https://subhamviky.github.io/e2a-docs/build/guides/) · [Build manual (PDF)](https://github.com/subhamviky/e2a-docs/blob/main/pdf/E2A_Build_Manual.pdf)

<!-- /e2a-docs-link -->

**Related concrete-agent implementation reference:** [Business case, use cases, HLD/LLD, security, tests and evidence limits](https://github.com/subhamviky/e2a-managed-providers/blob/main/docs/design/CONCRETE_AGENTS_DESIGN.md). The concrete-agent reference describes application behavior built on reusable runtime contracts; it is not an A2C scaffold feature or proof of automatic generation of every demonstrated agent.

[Adaptive Python scaffolds](docs/A2C_FRAMEWORK_REFERENCE.md#adaptive-python-scaffolds) are opt-in. The generated extra uses E2A v1.30.0 and orchestration v0.6.3. Existing structured generation continues to use the standalone entry points.

For a read-only walkthrough of build-time consumption (P0, G2C, A2C, AI-DLC) and how generated shells relate to E2A contracts, see the [Agent Framework Studio](https://subhamviky.github.io/enterprise-agentic-showcase/framework-studio/). It does not run generators.

![A2C — Architecture-to-Code](docs/assets/a2c-banner.png)

> **An AI-governed software factory framework designed to programmatically enforce enterprise-grade architectural discipline, Infrastructure-as-Code (IaC), and secure CI/CD pipelines at generation time.** [The challenges it handles, at a glance](#challenges-handled-at-a-glance).

**Positioning:** A2C is a production-derived enterprise extension layer for AI-assisted SDLC. It complements managed coding agents and established developer platforms rather than replacing them, applying 13+ years of enterprise platform and customer-facing engineering experience to architecture contracts, gated generation, verification and safe change control.

[![Status: Active Design](https://img.shields.io/badge/Status-Active%20Design-yellow.svg)](https://github.com/subhamviky/a2c-framework)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![Python: 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![Built on: E2A Architecture Framework](https://img.shields.io/badge/Built%20on-E2A%20Framework-purple.svg)](https://github.com/subhamviky/e2a-framework)
[![Article: Context, Harness & Evals](https://img.shields.io/badge/Architecture%20Paper-Context%2C%20Harness%20%26%20Evals-0A66C2.svg)](https://www.linkedin.com/pulse/context-harness-evals-what-ai-assisted-sdlc-can-borrow-subham-gupta-fplfc/)

---

<!-- design-docs-link -->

**Design documents:** [this repository's design documents, Markdown and PDF](#design-documents) · [every design document across the portfolio](https://github.com/subhamviky/subhamviky/blob/main/DESIGN_DOCUMENTS.md)

<!-- /design-docs-link -->

## 🏛️️ Executive Summary: The AI-Assisted SDLC as a Cloud-Native Pipeline

Modern autonomous developer tooling (Claude Code, GitHub Copilot, Gemini Code Assist) accelerates coding velocity. However, without deterministic structural guardrails, generated code frequently suffers from architectural drift, omitted non-functional requirements (NFRs), and unverified deployment scripts.

A2C operationalizes the core architectural thesis established in [Context, Harness, and Evals: What the AI-Assisted SDLC Can Borrow from Distributed Systems](https://www.linkedin.com/pulse/context-harness-evals-what-ai-assisted-sdlc-can-borrow-subham-gupta-fplfc/):

```
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                   THE A2C GENERATION PIPELINE                                   │
└─────────────────────────────────────────────────────────────────────────────────────────────────┘
                                                 │
                                                 ▼
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│ 1. CONTEXT COMPILATION (G2C & P0)                                                               │
│    • G2C: Turns the declared agents, workflow and governance into typed E2A classes             │
│    • P0: Lays out the project: build manifest, source tree, settings, contract models           │
└────────────────────────────────┬────────────────────────────────────────────────────────────────┘
                                 │ Bounded, Typed Read-Model Context
                                 ▼
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│ 2. HARNESS-GOVERNED GENERATION (A2C Core & E2A BaseAgent)                                       │
│    • Single public orchestrator entry point enforcing policy gates before model execution       │
│    • Multi-agent generation: CodeGenAgent, IaCAgent (Terraform), and CICDAgent (GitHub Actions) │
│    • Each step settles through an E2A idempotency claim, one owner per request                  │
└────────────────────────────────┬────────────────────────────────────────────────────────────────┘
                                 │ Proposed Code & IaC Artifacts
                                 ▼
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│ 3. LAYERED VERIFICATION GATES (A2C CodeCriticAgent)                                             │
│    • Deterministic AST check: each mandatory NFR must appear as code, not in a comment          │
│    • Model review scored with the AST check: the lower score must be >= 0.75                    │
│    • Secret scan and E2A conformance in the aidlc-verify gate on every PR                       │
└────────────────────────────────┬────────────────────────────────────────────────────────────────┘
                                 │
                ┌────────────────┴────────────────┐
           Pass │                                 │ Fail
                ▼                                 ▼
┌─────────────────────────────────────────────────┐ ┌─────────────────────────────────────────────┐
│ 4. DETERMINISTIC COMMIT & PR                    │ │ 5. FAIL CLOSED AND COMPENSATE               │
│    • Commits verified codebase & Terraform IaC  │ │    • Nothing written if the critic fails    │
│    • Writes only after the critic passes        │ │    • compensate() removes its own files     │
│    • Audit event and change record per run      │ │    • Partial writes parked UNKNOWN          │
└─────────────────────────────────────────────────┘ └─────────────────────────────────────────────┘
```

---

## Used to build: the finance portfolio, and what each build changed

The AI-DLC pipeline (P0 + G2C + A2C, composed by the [E2A AI-DLC profile](https://github.com/subhamviky/e2a-framework/blob/main/docs/design/aidlc/E2A_AIDLC_DESIGN.md)) scaffolded every service of the independent finance portfolio. Each repository keeps the untouched scaffold on an `aidlc/*` branch; `main` completes the domain logic on the generated contracts. Building them exposed gaps; the fixes went back into this framework, and later framework changes were carried back into the projects ([CHANGELOG](CHANGELOG.md)).

| Service (repository) | Untouched scaffold | Where A2C's changelog names it |
| --- | --- | --- |
| `o2c-agent-service` ([order-to-cash-agentic-ai](https://github.com/subhamviky/order-to-cash-agentic-ai)) | [`aidlc/o2c-agent-service`](https://github.com/subhamviky/order-to-cash-agentic-ai/tree/aidlc/o2c-agent-service) | v1.1.2, see below; v1.7.0: the O2C service had to declare its call idempotent |
| `settlement-service`, `audit-ai-service` ([financial-settlement-platform](https://github.com/subhamviky/financial-settlement-platform)) | [`aidlc/settlement-service`](https://github.com/subhamviky/financial-settlement-platform/tree/aidlc/settlement-service), [`aidlc/audit-ai-service`](https://github.com/subhamviky/financial-settlement-platform/tree/aidlc/audit-ai-service) | v1.2.0: `aidlc-build --upgrade` proven on settlement; v1.7.0: retries became safe by default, and the settlement client had to declare its call idempotent |
| `reconciliation-service` ([payment-reconciliation-engine](https://github.com/subhamviky/payment-reconciliation-engine)) | [`aidlc/reconciliation-service`](https://github.com/subhamviky/payment-reconciliation-engine/tree/aidlc/reconciliation-service) | v1.2.0: `--upgrade` proven on reconciliation; settings read from a project's own Terraform, shown with reconciliation's table; v1.7.0: the ledger client had to declare its call idempotent |
| `genai-assistant-service` ([enterprise-finance-genai-assistant](https://github.com/subhamviky/enterprise-finance-genai-assistant)) | [`aidlc/genai-assistant-service`](https://github.com/subhamviky/enterprise-finance-genai-assistant/tree/aidlc/genai-assistant-service) | v1.6.1: the generated release-gate step is valid YAML (GitHub had run none of the workflow); v1.6.2: the image-scanner action is pinned to a tag that exists |

The first three repositories form one Order-to-Cash landscape. Building them together led to A2C v1.1.2, "Fixes from the Order-to-Cash projects": no hard-coded author, one service port across the Dockerfile and Terraform, an AWS Lambda entry point, and a GCP instance limit.

**After the build (v1.10.0):** every one of these services now carries generated standing context for coding agents and runs the `aidlc-verify` gate on every pull request, pinned to a release tag. Each was brought there by `aidlc-build --upgrade`; what the upgrades left out, and why, is in each repository's design document (Section 13.1).

**Evidence level:** these are independent projects on synthetic data, built and verified by their own CI; they are not team or production adoption of the framework.

---

## Challenges handled at a glance

**A2C is a framework for AI-assisted software delivery (AI-DLC) on E2A.** Governed agents generate a service's scaffold (structure, contracts, Terraform, CI and the release gate), and deterministic gates decide what is written and what may be merged. It handles the delivery pipeline's distributed-system challenges and the ones that come from a model writing code.

Each row names the class, method or gate that does the work and the smoke test that exercises it (all run in CI). The [design document, Appendix C](docs/design/a2c/A2C_FRAMEWORK_DESIGN.md#appendix-c-challenges-handled-traceability) links each row to its specification. Generated services inherit E2A's runtime controls; [E2A's own table](https://github.com/subhamviky/e2a-framework#challenges-handled-at-a-glance) lists those.

**Find your concern:** platform and SRE → A1–A6 · security and audit → A7–A8, B7–B8, C3 · architecture → A9–A11, B1–B2, B8 · AI quality → B3–B6, B9 · engineering leads → C.

**A. Distributed-system challenges (deterministic)**

| # | Challenge | How A2C handles it | Proof |
|---|---|---|---|
| A1 | Duplicate or concurrent generation requests | An E2A idempotency claim per tenant and `generator_key`: eight identical requests make one generation; a replay returns the stored result without a model call | [generator_concurrency](smoke_test_generator_concurrency.py) |
| A2 | Two runs overwriting each other's files | `LocalArtifactWriter`: each write is conditional on the version read at the start; a conflict is typed and nothing is committed | [a2c](smoke_test_a2c.py) |
| A3 | A failure part-way through writing | A failure after writing began is parked `UNKNOWN` for reconciliation; `DeveloperPlatformWorkflow.compensate` removes only what this request generated | [generator_concurrency](smoke_test_generator_concurrency.py), [g2c_contract](smoke_test_g2c_contract.py) |
| A4 | Retrying what should not be retried | A failed model call or a wrong setting settles retryable; a critic failure or an unapproved cloud settles final and is never re-run | [generator_concurrency](smoke_test_generator_concurrency.py), [a2c](smoke_test_a2c.py) |
| A5 | Invalid or unapproved requests | `DevPlatformValidationService` returns a `ValidationResult`; `_apply_policy` stops an unapproved cloud before any model call | [a2c](smoke_test_a2c.py) |
| A6 | An upgrade overwriting developer edits | `a2c_upgrade.upgrade` compares manifest hashes: edited files are kept, moved files reported, files that need a moved file held | [upgrade_moves](smoke_test_upgrade_moves.py), [manifest_order](smoke_test_manifest_order.py) |
| A7 | Secrets in a project or a prompt | The E2A secret patterns in `aidlc-verify` and change mode; `a2c_provenance.redact` before a prompt is stored | [verify](smoke_test_verify.py), [provenance](smoke_test_provenance.py) |
| A8 | Not knowing who wrote the code | The developer is the author, the bot the committer; an `Assisted-by` trailer, the prompt hash and an audit event; no identity, no run | [provenance](smoke_test_provenance.py), [change](smoke_test_change.py) |
| A9 | Generated services without runtime NFRs | Services subclass E2A; a template-rendered `test_nfr_contract.py` fails a module that retries every action | [nfr_contract](smoke_test_nfr_contract.py) |
| A10 | Infrastructure and delivery bolted on | `IaCAgent` output needs a dead-letter queue and no literal secret; `CICDAgent` output needs OIDC (`id-token: write`) and a deploy job; the CI template pins the Trivy scan | [template_mode](smoke_test_template_mode.py), [a2c](smoke_test_a2c.py) |
| A11 | Provider lock-in in generated services | A generated composition root binds the model from a profile; no generated source constructs a model service by name | [profile_binding](smoke_test_profile_binding.py) |

**B. AI-specific challenges (probabilistic): the model writes code**

| # | Challenge | How A2C handles it | Proof |
|---|---|---|---|
| B1 | The model forgets non-functional requirements | `_apply_policy` injects the six `MANDATORY_NFRS` before any model call | [a2c](smoke_test_a2c.py) |
| B2 | An NFR named only in a comment | `nfr_pattern_report` reads the Python syntax tree; a comment, docstring or log line does not count | [a2c](smoke_test_a2c.py) |
| B3 | Plausible but wrong code | `CodeCriticAgent`: the score is the lower of the structural check and a model review, at least 0.75; an unreadable review scores 0; nothing is written on failure | [critic_v160](smoke_test_critic_v160.py), [a2c](smoke_test_a2c.py) |
| B4 | Code that does not compile or pass its tests | The Java critic compiles (a failure scores 0.0); in change mode a failing test goes back to the model | [template_mode](smoke_test_template_mode.py), [change](smoke_test_change.py) |
| B5 | Run-to-run variation | Template mode generates P0, G2C and A2C output with no model; contract tests are rendered from templates, never by a model | [template_mode](smoke_test_template_mode.py), [nfr_contract](smoke_test_nfr_contract.py) |
| B6 | Invented interfaces | G2C generates typed contracts from the specification; a structural critic rejects bad output after three attempts and nothing is written | [g2c_contract](smoke_test_g2c_contract.py) |
| B7 | An AI edit beyond its brief | `check_edit`: an edit outside the plan, a framework-owned method, or infrastructure without `--allow-infra` is refused; a stale base commit is refused | [change](smoke_test_change.py) |
| B8 | Coding agents drifting from the architecture | `AGENTS.md`, `CLAUDE.md` and Copilot instructions from the request; `a2c_verify.gate` fails an override, a provider SDK import or an unallowed infrastructure edit | [verify](smoke_test_verify.py) |
| B9 | AI services that regress | A declared evaluation set; the generated CI runs the E2A release gate at the declared threshold. It fails a wrong route and a case with no expectation; red-team cases check that an injection has no material effect | [evaluation](smoke_test_evaluation.py) |

**C. Where they meet: the model proposes, deterministic gates decide**

| # | Challenge | How A2C handles it | Proof |
|---|---|---|---|
| C1 | The model writes, deterministic code decides what lands | Policy before the model; critic and conditional writes after it; the E2A claim around both | [a2c](smoke_test_a2c.py), [generator_concurrency](smoke_test_generator_concurrency.py) |
| C2 | Telling model-written from person-finished code | `a2c_dispositions`: unchanged, completed, corrected; `--require-disposition` fails CI while a modified file is unclassified | [dispositions](smoke_test_dispositions.py) |
| C3 | Any pull request, whoever wrote it | `aidlc-verify`, a reusable workflow, runs the same gate on a person's, an agent's or A2C's change | [verify](smoke_test_verify.py) |

These are checks on generated scaffolds with synthetic requests, not a claim that a generated service is production-ready: the domain logic is completed afterwards, and [What the NFR check proves](#what-the-nfr-check-proves-and-what-it-does-not) says where the evidence stops.

---

## 🎯 Multi-Stakeholder Value Realization

| Stakeholder Lens | Enterprise Risk Solved | How A2C Delivers Business Value |
| :--- | :--- | :--- |
| **Chief Architect & VP of Eng** | Architectural entropy & framework sprawl | **Clean Architecture by Construction:** Generated services automatically inherit strict interface contracts, ports, and adapters without developer shortcuts. |
| **CISO & Enterprise Risk** | Ungoverned AI code generation & secret leakage | **Deterministic gates on every pull request:** `aidlc-verify` fails a committed key, a direct provider SDK import, an override of a framework-owned method or an unallowed infrastructure edit, whoever wrote the change. |
| **FinOps & Cloud Economics** | Context window bloat & runaway generation costs | **Bounded model calls:** each agent has a token budget and a deadline, regeneration is limited to two repeats, with an idempotency store a repeated request returns the stored result without a model call, and template mode generates without a model. |
| **SRE & Platform Operations** | Broken deployments & orphaned build artifacts | **Fail closed, then compensate:** nothing is written when the critic fails; a failure after writing began is parked `UNKNOWN` for reconciliation; `compensate()` removes only what that request generated. |
| **Product Leadership** | Slow sprint velocity due to manual scaffolding | **A scaffold in one request:** structure, contracts, Terraform, CI and the release gate are generated together; the domain logic is completed afterwards. |

---

## 💡 The Meta-Insight: Self-Referential Governance

The E2A Framework has a natural extension in A2C. E2A governs how runtime agentic AI applications execute safely. A2C applies E2A's own structural governance mechanisms (`BaseAgent.run()` with strict idempotency loops, latency SLO boundaries, policy enforcement, and automated quality evaluation gates) to **generate code that itself complies with E2A standards**.

The generator agent is governed by E2A. The output artifact is governed by E2A. Architecture is enforced structurally at generation time — not discovered later through costly production failures.

| Dimension | E2A Framework | A2C Framework |
| :--- | :--- | :--- |
| **Core Target** | Governs runtime agentic AI applications. | Generates governed enterprise software assets. |
| **Input Interface** | `AgentState` (query, intent, history). | `DevRequest` (project_name, mandatory_nfrs, target_cloud). |
| **Output Artifact** | Validated agent responses, context-grounded RAG answers. | Service scaffolds: code structure, Terraform IaC, CI/CD pipelines. |

---

## 🛡️ The Five Failure Modes A2C Fixes

| Failure Mode | What Happens Without A2C | A2C Cloud-Native Solution |
| :--- | :--- | :--- |
| **NFR Amnesia** | Generated code lacks idempotency keys, circuit breakers, and telemetry. | `_apply_policy()` injects 6 mandatory enterprise NFRs before any LLM generation call. |
| **Architecture Drift** | Business logic lands haphazardly inside HTTP route handlers; no clean service tiers. | `_build_messages()` encodes Clean Architecture (Ports & Adapters) as an immutable contract. |
| **Governance Gap** | No policy-as-code or quality evaluation gates in generated code. | `CodeCriticAgent` scores the lower of the AST NFR check and a model review (at least 0.75) before anything is written; the generated CI runs E2A's release gate at the threshold the request declares. |
| **IaC Afterthought** | Infrastructure is manually provisioned, untracked, and prone to configuration drift. | `IaCAgent` generates modular Terraform (AWS / GCP / Azure landing zones; none for `standalone`) as Phase 2 of the SDLC. |
| **CI/CD Bolted On** | Deployment lacks vulnerability scanning, workload identity or a release gate. | `CICDAgent` generates GitHub Actions pipelines with OIDC, a pinned Trivy scan and the release gate; the rollback step is a placeholder until a cloud account exists. |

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
IaCAgent            ──▶ Generates Terraform (Lambda, Cloud Run or Container Apps, queue + DLQ, secrets, remote state)
      │
      ▼
CICDAgent           ──▶ Generates GitHub Actions with OIDC, Trivy, the release gate and a rollback step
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

* **The agent is governed by E2A:** Inherits single entry point execution, the idempotency claim, governance stages and token budgets.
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

* **Build and package definitions:** `pyproject.toml` / `pom.xml` / `go.mod`
* **Full directory tree structure:** Strict adherence to Clean Architecture layers (domain, application, infrastructure, interfaces)
* **Core environment configurations:** `.gitignore`, `.env.example` (generated from the central `E2A_CONFIG` registry, so generated projects share one configuration model), `application.yml`
* **Project governance:** `README.md`, `LICENSE`
* **Enterprise containerization:** Multi-stage `Dockerfile` (non-root UID 1001, `HEALTHCHECK`), `.dockerignore`
* **Automation:** `Makefile`, `.github/workflows/` (OIDC, lint, test, security scan)

*See [`base_project_bootstrapper.py`](base_project_bootstrapper.py) and [`scaffold-config-schema.json`](scaffold-config-schema.json).*

---

## 🧬 G2C Extension — Generate-to-Class Framework

`G2C` is the declarative interface compilation layer of the stack. It uses E2A-governed generator classes to produce E2A abstract classes, A2C abstract classes, and their concrete inherited implementations via LLM.

**The framework stack is self-generating.**

### Four Generator Classes, One Unified Entry Point:

`E2AAbstractClassGenerator` emits the full E2A abstract set: nine classes including `BaseLLMAgentService`, so generated agents get `config['llm_service']` delegation by construction. Agents for the E2A v1.2 contract (`e2a_inherited`, Python and Java) do not need it: they import the installed E2A library. A repository that already holds an older `e2a_base.py` (no `BaseLLMAgentService`) should be treated as stale and regenerated before reuse; see [`docs/G2C_PHASE_TRIGGER_DECISION_REFERENCE.md`](docs/G2C_PHASE_TRIGGER_DECISION_REFERENCE.md).


| Generator Class | Output Generated | P0 Scaffold Included? |
| :--- | :--- | :--- |
| `E2AAbstractClassGenerator` | `e2a_base.py` or `E2ABase.java` | No |
| `A2CAbstractClassGenerator` | `a2c_base.py` | No |
| `E2AInheritedClassGenerator` | Agents on the installed E2A library, their workflow, governance, tools and tests (Python, Java) | Yes, when `scaffold` is given |
| `A2CInheritedClassGenerator` | E2A + A2C abstract classes + scaffold + SDLC subclass | Yes, when `scaffold` is given |

### One Call, Complete Output:

```python
from developer_platform_workflow import DeveloperPlatformWorkflow

config = {}                    # no config['llm_service']: template mode
workflow = DeveloperPlatformWorkflow(config=config)
result = workflow.generate({
    'generator_type': 'e2a_inherited',
    'runtime':        'python',
    'agent_name':     'SettlementAgent',
    'user_prompt':    'Transportation financial settlement agent with HMAC-SHA256 idempotency',
    'output_path':    './'
}, config)

# One call:
# 1. P0 scaffold, when request['scaffold'] is given (inline, inside the generator)
# 2. SettlementAgent, extending BaseAgent of the installed e2a package, written into the scaffold
#    (without a scaffold: ./settlement_agent.py)
# 'a2c_inherited' first generates the E2A and A2C base classes (abstract_class_source: 'generate').
# Every output passes GeneratorCriticAgent (score >= 0.75) before any file is written.
# Without config['llm_service'] the generators run in template mode (deterministic skeletons).
```

**Runtime-Agnostic Compilation:** Generator classes are written in Python; generated output is Python, Java 21, Node.js, or Go based on `request['runtime']`. `e2a_inherited` writes Python and Java only, because there is no E2A library for Node.js and Go; P0 scaffolds Python (Poetry) and Java (Maven).

*See [`docs/G2C_FRAMEWORK_REFERENCE.md`](docs/G2C_FRAMEWORK_REFERENCE.md) for the full specification and [`docs/G2C_PHASE_TRIGGER_DECISION_REFERENCE.md`](docs/G2C_PHASE_TRIGGER_DECISION_REFERENCE.md) for which phases to run or skip for a given repository state.*

---

## 🗂️ Repository Layout

```
a2c-framework/
├── README.md · LICENSE
├── docs/                          A2C, G2C, G2C phase-trigger and P0 reference documents (Markdown)
│   ├── design/                    HLD and LLD design documents with diagrams and PDF copies (p0/, g2c/, a2c/)
│   └── engineering/               ADRs, security, testing, operations, with one PDF copy
├── a2c_base.py                    A2C — DevRequest, SDLCAssistantAgent and specialists,
│                                  CodeCriticAgent, SDLCWorkflow, validation service, tools
├── base_project_bootstrapper.py   P0 — project bootstrap, BootstrapAndGenerateWorkflow
├── base_generator_agent.py · inherited_generator.py · generator_templates.py
├── e2a_abstract_class_generator.py · e2a_inherited_class_generator.py
├── a2c_abstract_class_generator.py · a2c_inherited_class_generator.py
├── generator_critic_agent.py · generator_factory.py
├── developer_platform_workflow.py · generator_api_router.py · typedicts.py      G2C
├── a2c_concurrency.py             claim store, shared-artifact ownership, deadlines
├── smoke_test_generator_concurrency.py    G2C/P0 concurrency (in-memory test doubles)
├── smoke_test_g2c_contract.py     G2C method contract: files, critic, chain, P0 inline, API
├── smoke_test_a2c.py              A2C workflow, critic, conditional writes, P0 -> A2C
├── smoke_test_aidlc_integration.py   E2A AI-DLC build over the real G2C, P0 and A2C
├── scaffold-config-schema.json
├── schemas/                       generator-config-schema.json
├── a2c_assets/                    prompts/ (versioned generator prompts) and templates/ (template mode)
├── a2c_template_llm.py · a2c_cli.py   A2C template mode and the `aidlc-build` command
├── g2c_v12.py · g2c_java12.py     G2C for the E2A v1.2 contract (Python, Java)
├── a2c_change.py · a2c_verify.py  the `aidlc-change` and `aidlc-verify` commands
├── a2c_request_schema.py · schema/    the request schema
├── .github/workflows/             CI, and the reusable aidlc-scaffold, aidlc-change and aidlc-verify
├── ci-templates/                  the gate for GitLab
├── skills/                        two advisory agent skills
└── examples/                      scaffold and generator config examples
```

Run the tests after `pip install ".[api]" pytest pyyaml` (the A2C and AI-DLC ones need `e2a-framework/reference` checked out next to this repository, or `E2A_REFERENCE_PATH` set). Five of them, as an example; [`ci.yml`](.github/workflows/ci.yml) has the whole list:

```bash
python smoke_test_generator_concurrency.py
python smoke_test_g2c_contract.py
python smoke_test_a2c.py
python smoke_test_aidlc_integration.py
python smoke_test_template_mode.py
```

All of them use in-memory test doubles; nothing has been validated against a live store, a live inference gateway or production load.

`e2a_base.py` is intentionally **not** duplicated here: the single source of truth is [`e2a-framework/reference/e2a_base.py`](https://github.com/subhamviky/e2a-framework/blob/main/reference/e2a_base.py). Generated projects import it from the resolved shared-abstractions package.

---

## 📐 Reference Documentation

| Document | Covers |
| :--- | :--- |
| [A2C Framework Reference](docs/A2C_FRAMEWORK_REFERENCE.md) | Multi-agent SDLC workflow, NFR injection, critic gates |
| [G2C Framework Reference](docs/G2C_FRAMEWORK_REFERENCE.md) | Generator classes and the unified `generate()` entry point |
| [G2C Phase Trigger Decision Reference](docs/G2C_PHASE_TRIGGER_DECISION_REFERENCE.md) | Which of the seven phases run or skip for a given repository state |
| [Engineering records](docs/engineering/README.md) | Decisions, threat model, test strategy, release process |
| [P0 Project Bootstrap Reference](docs/P0_FRAMEWORK_REFERENCE.md) | `bootstrap()`, `scaffold-config.json`, directory trees per runtime |
| [Design documents](docs/design/README.md) | HLD and LLD with diagrams for P0, G2C and A2C |

---

## The declarations of one request (since v1.2)

```jsonc
{
  "context": {"project_name": "orders", "runtime": "python", "platform": "gcp", "repository_layout": "monorepo"},
  "harness": {
    "agents": [{"name": "RouterAgent", "kind": "model", "output_schema": {...}},
               {"name": "OrderAgent", "kind": "deterministic", "reads": ["get_price"], "writes": ["submit_payment"]}],
    "workflow": {"name": "OrderWorkflow", "steps": [{"step": "route", "agent": "RouterAgent"},
                 {"step": "act", "route_by": "intent", "agents": {"ORDER": "OrderAgent"}, "material": true}]},
    "governance": {"stages": ["capacity", "token_budget", "firewall", "approval", "redaction"]}
  },
  "a2c_sdlc": {
    "settings": [{"name": "LEDGER_URL"}, {"name": "LEDGER_TOKEN", "secret": true}],
    "contracts": ["contracts/order-event.v1.schema.json"]
  }
}
```

generates the E2A v1.2 agents, workflow, governance, validation, tool stubs and their tests (G2C);
settings in Terraform, the runtime and the code; models from the contracts; root workflows for a
monorepo; and a manifest so that `aidlc-build --upgrade <project>` can bring the scaffold to a later
A2C version. Examples: [`examples/requests/`](examples/requests/).

**The model is bound from a profile (v1.4).** A generated Python E2A service has a composition
root, `services/bindings.py`: `bindings()` calls `e2a.bindings_from_profile(...)` and
`service_config()` returns the config for `workflow.execute()`. The profile is
`E2A_PROVIDER_PROFILE`, else the request's `a2c_sdlc.provider_profile` (default `simulated`,
which ships with E2A and needs no account). To deploy on a managed provider, name its profile and
the package that provides it:

```json
"a2c_sdlc": {"provider_profile": "anthropic_bedrock",
             "provider_requirement": "e2a-managed-providers[anthropic-aws] @ git+https://..."}
```

The generated tests always bind `simulated`, so they run without a provider account.

## Changing existing code, and a developer's trail for every run (v1.5)

AI-DLC creates projects, and since v1.5 it also changes them. Every run, new or changed, ends the
way a developer's own work does: a commit on a branch, **authored by the developer**, for a
reviewed pull request (hub design note AD-01, checked against GitHub Copilot, GitLab Duo, Claude
Code, Aider and the Linux kernel, Fedora and Apache policies).

```bash
aidlc-build --request request.json --output . --commit
```

```bash
aidlc-change --project orders --prompt "Refuse orders above the customer's credit limit" --llm profile:anthropic_bedrock --signoff --pr
```

- **The developer is the author**: the checkout's git identity, or in a workflow the person who
  started the run (the bot is only the committer). A run nobody can be identified for is refused.
- **The tool is disclosed, not credited as a person**: `Assisted-by: a2c-framework/<version>:<model>`,
  with `Change-Id`, `Prompt-Sha256` and, in a workflow, `AIDLC-Run`. `Signed-off-by` only when the
  developer passes `--signoff`: the tool never signs off on anyone's behalf.
- **`aidlc-change`** plans the change, shows the plan, edits only what a developer could edit by hand
  (never a method E2A owns, never `.a2c/`, versions or dependencies; Terraform, CI and Dockerfiles
  only with `--allow-infra`; never a member outside the plan), then verifies: compile, E2A conformance, secret scan, the critic's
  concurrency checks and the project's tests, with up to three attempts. If it still fails, nothing
  is committed: the last attempt is left in `aidlc-change.patch`.
- **As a developer would by hand**: the version moves for the next release (semantic versioning),
  `CHANGELOG.md` gets an entry under *Unreleased*, tags stay manual. `.a2c/changes/<id>.json`
  records the prompt and the plan (secrets redacted), the model, file hashes and the checks; one audit
  event per run goes to the `a2c.audit` logger.
- **Workflows**: `aidlc-scaffold.yml` and `aidlc-change.yml` commit as the developer (the bot is the
  committer) and keep the run's log and the model's answers. `aidlc-change.yml` has three jobs: the model
  proposes, the tests run without a secret or a token that can write, then the pull request is opened.
  `aidlc-scaffold.yml` has two: it generates without a token that can write, then pushes. `signed: true`, for repositories that
  require signed commits: GitHub's bot authors and signs, the developer is `Co-authored-by`.
- Python projects since v1.5.0; Java projects (Maven, e2a-java) since v1.5.1: the methods e2a-java
  declares `final` are never touched, and Maven compiles and tests every attempt.

## Managed coding agents on an AI-DLC project: standing context and the gate (v1.10.0)

A team can use a managed coding agent (Claude Code, OpenAI Codex, the GitHub Copilot coding agent, Gemini CLI) on a service A2C generated. Two pieces keep that agent inside the same rules as `aidlc-change`:

- **Standing context (backlog B-4).** `aidlc-build` writes `AGENTS.md` (read by Codex and the Copilot coding agent), `CLAUDE.md` (Claude Code; it imports `AGENTS.md`) and `.github/instructions/<project>.instructions.md` (Copilot, scoped to the service) from the request. They state the rules below and the command that checks them. They are recorded in the manifest, so `--upgrade` keeps them current. A repository-level `AGENTS.md` written by people is never touched.
- **The gate: `aidlc-verify`.** It checks a pull request whoever wrote it: `.a2c/` records and declarations change only in a regeneration, infrastructure, CI files and the rule files of coding agents (`AGENTS.md`, `.claude/`, `.mcp.json` ...) only with a maintainer's allowance, the last two in the whole repository, `.env` files never; not fewer tests, checks or evaluation cases than before without a maintainer's allowance; changed Python compiles, and changed Java with Maven; `e2a.conformance` finds nothing the base did not have (framework-owned methods); E2A's secret scan; the A2C critic (no provider SDK, own semaphore or rate limiter). It is `a2c_change.verify()`, the check `aidlc-change` already runs on its own model's edits.

```bash
aidlc-verify --project reconciliation-service --base origin/main      # exit 0 passed, 1 failed, 2 usage or not committed
```

**Coding convention (v1.22.0).** A project with `coding_convention.toml` also has its changed Python functions checked for request data on `self`, parameter count, types and names; with `warn` the findings are reported and the gate passes. Java is not checked yet. The same check runs alone:

```bash
aidlc-convention --project reconciliation-service --base origin/main
```

In CI: the reusable workflow [`.github/workflows/aidlc-verify.yml`](.github/workflows/aidlc-verify.yml) for GitHub, and [`ci-templates/aidlc-verify.gitlab-ci.yml`](ci-templates/aidlc-verify.gitlab-ci.yml) for GitLab merge requests. Make `aidlc-verify / verify` a required check; code of the pull request (Maven, your install and test commands) runs in another job, `project-code`. The three allowances (infrastructure, regeneration, fewer tests) come from labels. On GitHub a label counts only when a maintainer who did not open the pull request set it after the last push. The gate cannot protect the workflow that calls it: use `CODEOWNERS` and a ruleset. So let agents open pull requests from an account of their own. A complete caller workflow and these rules are in the [reference, section 12](docs/A2C_FRAMEWORK_REFERENCE.md#12-managed-coding-agents-standing-context-and-the-gate-v1100). A pull request that an A2C run made (`aidlc-build --upgrade`, `aidlc-change`) writes `.a2c/` records, so it needs the regeneration label too: the maintainer confirms the records come from that run.

**What this proves, and what it does not.** `smoke_test_verify.py` builds a service and runs the gate on a passing change and on each kind of failing change, offline. The files tell a coding agent the rules; they enforce nothing. The gate enforces what it checks and nothing more: a change that passes it can still be wrong, which is why review and the project's own tests stay.

## How code is written here

Work starts from the requirement, request data is passed as state rather than kept on `self`, and names show the role of a value: see the [coding standard](https://github.com/subhamviky/e2a-framework/blob/main/docs/coding-standard.md) and [AGENTS.md](AGENTS.md).

**Generated projects follow it too (v1.23.0).** A new Python or Java project gets the `e2a-default` convention unless the request says otherwise in `coding_convention`; `profile = "none"` opts out, and an existing project is left alone. Since v1.24.0 a model is told the rules and its findings go back to it, within the retry limit. See the [P0 reference](docs/P0_FRAMEWORK_REFERENCE.md#coding-convention-v1230).

## The request schema (v1.11.0)

What each entry point takes is one machine-readable document: [`schema/a2c-request.schema.json`](schema/a2c-request.schema.json), exported by [`a2c_request_schema.py`](a2c_request_schema.py).

- **What it covers:** the `aidlc-build`, `g2c-generate` and `p0-bootstrap` requests, with their sections (context, harness, prompt, delivery).
- **What it holds:**
  - the cross-field rules (when a condition holds, a field is required, refused, hidden or derived);
  - twelve ready scenarios, from "P0 only" to "abstract and inherited in one call" to "G2C and P0 only (A2C off)" to a full AI-DLC build.
- **How it is kept honest:** [`smoke_test_request_schema.py`](smoke_test_request_schema.py) checks that the schema and the code agree, rule by rule, and builds four of the scenarios.
- **To check a request:** `python -m a2c_request_schema check aidlc-build request.json`.
- **The continuing commands (v1.12.0):** the schema also describes `aidlc-build --upgrade`, `aidlc-change`, `aidlc-session`, `aidlc-verify` and `aidlc-provenance`. Their options are read from each command's parser, alongside the checks between options and eleven ready command lines.

## Compatibility

| a2c-framework | e2a-framework | capability-oriented-dsa (used by generated services) |
|---|---|---|
| `v1.25.1` | `v1.30.0` for A2C and Python services, e2a-java `1.29.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.25.0` | `v1.29.0` for A2C and Python services, e2a-java `1.29.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.24.0` | `v1.29.0` for A2C and Python services, e2a-java `1.29.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.23.0`, `v1.22.1`, `v1.22.0` | `v1.28.0` for A2C and Python services, e2a-java `1.28.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.21.0` | `v1.28.0` for A2C and Python services, e2a-java `1.28.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.20.1` | `v1.27.0` for A2C and Python services, e2a-java `1.24.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.20.0` | `v1.25.0` for A2C and Python services, e2a-java `1.24.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.19.0` | `v1.23.0` for A2C and Python services, e2a-java `1.23.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.18.0` | `v1.22.0` for A2C and Python services, e2a-java `1.21.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.17.1`, `v1.17.0` | `v1.22.0` for A2C and Python services, e2a-java `1.21.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.16.0` | `v1.20.2` for A2C and Python services, e2a-java `1.21.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.15.0` | `v1.20.2` for A2C and Python services, e2a-java `1.21.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.14.5` | `v1.20.2` for A2C and Python services, e2a-java `1.21.0` for Java services | `v0.2.x`, `v0.3.x` |
| `v1.14.4` | `v1.20.2`, also in generated Python services (and e2a-java `1.9.1` for Java) | `v0.2.x`, `v0.3.x` |
| `v1.14.3` | `v1.20.1`, also in generated Python services (and e2a-java `1.9.1` for Java) | `v0.2.x`, `v0.3.x` |
| `v1.5.4` | `v1.6.1` (and e2a-java `1.6.1` for Java) | `v0.2.x`, `v0.3.x` |
| `v1.5.3` | `v1.6.1` (and e2a-java `1.6.1` for Java) | `v0.2.x`, `v0.3.x` |
| `v1.5.2` | `v1.6.1` (and e2a-java `1.6.1` for Java) | `v0.2.x`, `v0.3.x` |
| `v1.5.1` | `v1.6.1` (and e2a-java `1.6.1` for Java) | `v0.2.x`, `v0.3.x` |
| `v1.5.0` | `v1.6.1` (and e2a-java `1.6.1` for Java) | `v0.2.x`, `v0.3.x` |
| `v1.4.0` | `v1.6.1` (and e2a-java `1.6.1` for Java) | `v0.2.x`, `v0.3.x` |
| `v1.3.0` | `v1.3.0` (and e2a-java `1.3.0` for Java) | `v0.2.x`, `v0.3.x` |
| `v1.2.2` | `v1.2.2` | `v0.2.x`, `v0.3.x` |
| `v1.2.1` | `v1.2.2` | `v0.2.x`, `v0.3.x` |
| `v1.2.0` | `v1.2.0` | `v0.2.x`, `v0.3.x` |
| `v1.1.2` | `v1.1.2` | `v0.2.x` |
| `v1.1.1` | `v1.1.1` | `v0.2.0` |
| `v1.1.0` | `v1.1.0` | `v0.2.0` |

---

## Agent skills

Two advisory, read-only [agent skills](skills/README.md), `decide-abstraction-boundary` and `architecture-to-implementation`, turn A2C's design rules into reusable procedures. They change no code and call no live system. An initial activation check (two runs per prompt, one host and model) is recorded in [skills/EVALUATION.md](skills/EVALUATION.md); the quality of their advice is not validated. The generator's checks and tests, not the skills, enforce the rules.

## 🔗 The Framework Ecosystem

A2C operates as a core pillar of the enterprise generative AI and distributed systems ecosystem:

* [**`e2a-framework`**](https://github.com/subhamviky/e2a-framework): The runtime governance substrate providing Template Method lifecycles, the vendor-neutral `BaseLLMAgentService`, MCP execution harnesses, and distributed idempotency locks.
* [**`capability-oriented-dsa`**](https://github.com/subhamviky/capability-oriented-dsa): governed algorithms with declared operations, used by the generated services for bounded matching and ranking.

**Built with A2C.** The three projects below began as architectural spikes (kept on their `spike/v1-original` branches) that informed this framework family. Their `main` branches are the completed projects: every service was generated by `aidlc-build` (P0 + G2C + A2C, template mode) from one request file, then completed by hand on the E2A contracts. The untouched scaffolds are on their `aidlc/*` branches.

| Project | Generated services | Target cloud (A2C landing zone) |
|---|---|---|
| [`financial-settlement-platform`](https://github.com/subhamviky/financial-settlement-platform) | `settlement-service` (Java 21, Maven), `audit-ai-service` (Python, Poetry) | Azure |
| [`payment-reconciliation-engine`](https://github.com/subhamviky/payment-reconciliation-engine) | `reconciliation-service` (Python, Lambda) | AWS |
| [`order-to-cash-agentic-ai`](https://github.com/subhamviky/order-to-cash-agentic-ai) | `o2c-agent-service` (Python, Cloud Run) | Google Cloud |

---

## 👤 Author & Strategic Architecture Advisory

**Subham Gupta** — Staff Architect · Distributed Systems & Enterprise Agentic Governance  
13+ years building ledger-grade distributed systems at enterprise scale.

[![LinkedIn](https://img.shields.io/badge/LinkedIn-Connect-0077B5?logo=linkedin)](https://linkedin.com/in/subham-gupta-0a05a058)
[![Email](https://img.shields.io/badge/Email-subhamviky@gmail.com-D14836?logo=gmail)](mailto:subhamviky@gmail.com)

---
*Trademarks: AWS, GCP, Azure, Anthropic, Claude, and OpenAI belong to their respective owners and are used purely for architectural reference and nominative identification.*

<!-- design-docs:begin -->
## Design documents

Each design document is Markdown here, with a PDF copy to view or download. The PDFs are built from the present Markdown; [how](docs/design/README.md#pdf-copies-and-diagrams).

| Document | Read | PDF |
|---|---|---|
| A2C architecture-to-code framework | [Markdown](docs/design/a2c/A2C_FRAMEWORK_DESIGN.md) | [View](docs/design/a2c/A2C_Framework_Design_Document.pdf) · [Download](https://github.com/subhamviky/a2c-framework/raw/main/docs/design/a2c/A2C_Framework_Design_Document.pdf) |
| G2C generate-to-class framework | [Markdown](docs/design/g2c/G2C_FRAMEWORK_DESIGN.md) | [View](docs/design/g2c/G2C_Framework_Design_Document.pdf) · [Download](https://github.com/subhamviky/a2c-framework/raw/main/docs/design/g2c/G2C_Framework_Design_Document.pdf) |
| P0 project bootstrap framework | [Markdown](docs/design/p0/P0_FRAMEWORK_DESIGN.md) | [View](docs/design/p0/P0_Framework_Design_Document.pdf) · [Download](https://github.com/subhamviky/a2c-framework/raw/main/docs/design/p0/P0_Framework_Design_Document.pdf) |
| **Records:** Engineering records (ADRs, security, operations) | [Folder](docs/engineering/) | [View](docs/engineering/A2C_Framework_Engineering_Records.pdf) · [Download](https://github.com/subhamviky/a2c-framework/raw/main/docs/engineering/A2C_Framework_Engineering_Records.pdf) |

Every design document across the portfolio, in one table: [design document index](https://github.com/subhamviky/subhamviky/blob/main/DESIGN_DOCUMENTS.md).
<!-- design-docs:end -->
