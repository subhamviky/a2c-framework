---
name: architecture-to-implementation
description: Turn business requirements into an implementation plan that traces functional and non-functional requirements to contracts, tests and rollout, using the A2C, G2C and P0 generators where they fit. Use when planning a new service or a significant change, or when deciding what to generate versus hand-write. Produces a requirement trace, boundaries, contracts, a validation plan and a rollout. Advisory only.
---

# From architecture to implementation

## When to use
- Planning a new service or a significant change from business requirements.
- Deciding what a generator should produce and what a person must write.
- Reviewing a plan that jumps to technology before the requirements and invariants are clear.

## When not to use
- Deciding whether to abstract shared logic: use `decide-abstraction-boundary`.
- Designing agent authority or replay safety in detail: use `design-governed-agent` and `design-replay-safe-execution` (in E2A).
- Running the generator. This skill plans; the generator and its own checks do the work.

## Procedure
1. **Start from the business outcome and its invariants.** What must always be true (one effect per request, balanced books, bounded adjustments, an audit trail)? Write them before choosing technology.
2. **Trace requirements.** List functional requirements and the non-functional ones (availability, security, auditability, recovery, cost, quality), each with an enforcement point and the evidence that would show it holds.
3. **Draw the boundaries and state.** Who owns each fact, which operations change it, how failures and unknown outcomes are handled, and where a person must decide.
4. **Record trade-offs as decisions,** with the alternatives and what would reverse the decision.
5. **Choose technology after the requirements,** then map the plan onto what the generators accept. Read the pinned scaffold schema and the request examples; do not invent fields. Declare settings and contracts in the request, not by hand-patching afterwards.
6. **Follow the NFR-first sequence** in the generation order: requirements, infrastructure, observability, delivery pipeline, then the NFR modules and the checks on them. Business logic that the generators do not produce stays hand-written and reviewed.
7. **Plan validation before code.** Generated contract tests for the NFR module, conformance checks, evaluation sets and the release gate, and the service's own failure-injection tests for its invariants.
8. **Plan provenance and upgrades.** Keep the build manifest, classify generated files a person later completed or corrected, and plan how the project will take generator upgrades.
9. **Write the rollout:** order of delivery, what is verified at each step, and the stop criteria.

## Boundaries
- Do not invent generator fields or options; inspect the pinned schema.
- An NFR presence check shows that a control exists in code, not that it is correct. Do not claim production readiness from templates or from a passing generation run.
- Require specialist review where the domain needs it (security, financial, regulatory).
- This skill produces a plan. It does not generate, scaffold or deploy.

## References
- [A2C framework reference](../../docs/A2C_FRAMEWORK_REFERENCE.md): [NFR-first generation sequence](../../docs/A2C_FRAMEWORK_REFERENCE.md#5-nfr-first-generation-sequence), [declarations and upgrades](../../docs/A2C_FRAMEWORK_REFERENCE.md#9-declarations-and-upgrades-v12), [evaluation sets and the release gate](../../docs/A2C_FRAMEWORK_REFERENCE.md#10-evaluation-sets-and-the-release-gate-v121), [changing existing code and the developer's trail](../../docs/A2C_FRAMEWORK_REFERENCE.md#11-changing-existing-code-and-the-developers-trail-v15)
- [What the NFR check proves, and what it does not](../../README.md#what-the-nfr-check-proves-and-what-it-does-not)
- [Scaffold configuration schema](../../scaffold-config-schema.json)
- [Design document](../../docs/design/a2c/A2C_FRAMEWORK_DESIGN.md)
- [E2A NFR-first sequence](https://github.com/subhamviky/e2a-framework/blob/main/reference/nfr-first-sequence.md)

## Evidence
Proposed skill behavior (unvalidated). The guidance rests on documented A2C design, on the generator smoke tests and CI, and on the reference applications built with it; an initial activation check on one host and model has been run (see [the evaluation](../EVALUATION.md)), but the quality of the advice has not been validated.

Example prompts that should activate it: "Plan the implementation for a new settlement service from these requirements."; "What should we generate and what should we write by hand?" Prompts that should not: "Fix this failing test."; "Which cloud is cheaper?"
