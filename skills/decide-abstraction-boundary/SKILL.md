---
name: decide-abstraction-boundary
description: Decide whether recurring code should be abstracted, and if so what the abstraction owns, what stays local, and what is left to configuration. Use when someone sees the same logic in several services, proposes a shared base class or library, or asks whether to extract, inherit or configure. Produces a keep-local, extract or configure decision with a contract and a migration plan. Advisory only.
---

# Decide the abstraction boundary

## When to use
- The same logic appears in two or more services and someone proposes a shared base class, library or generator.
- Reviewing a proposed abstraction, or a request to add yet another option to an existing one.
- Deciding what a base should own and what a subclass or a configuration file should decide.

## When not to use
- Designing the base class's lifecycle and hooks in detail: use `design-base-class-contract` (in E2A).
- Deciding which values belong in configuration and how they resolve: use `design-config-driven-behavior`.
- Turning requirements into a delivery plan: use `architecture-to-implementation`.

## Procedure
1. **List the real consumers.** Name each service that already has the logic. As a default, one consumer, or consumers that are only expected, is not enough: keep it local until a second real one exists. Exceptions need a written justification: a security or compliance control that must not vary between services, a platform contract other teams will depend on, or a requirement that is already known and fixed. Even then, extract only what the exception covers.
2. **Compare them and sort each piece into three groups.** *Invariants* are identical in every consumer and must stay identical (idempotent claim, retry rule, identity at ingress). *Variation* differs by domain (the business step, the policy, the tool). *Accident* only looks shared (similar code with different meaning). Abstract the invariants. Leave accident alone.
3. **Pick one outcome per piece:** keep local, extract into a shared base or library, or expose as configuration. If you cannot say which invariant an extraction protects, do not extract.
4. **State the contract the abstraction publishes** and what it keeps protected: a stable public entry point that owns sequencing, and bounded hooks for the variation. Say what a subclass may not do (skip the lifecycle, redefine an invariant). Hand the details to the base-class and configuration skills.
5. **Price the abstraction.** Count the coupling it adds, the version pinning every consumer inherits, the compatibility promise you now owe, and who pays when it changes. Prefer composition or configuration when the variation is small.
6. **Plan the migration one consumer at a time.** Move one real consumer first as a proof, on a branch, with its own tests unchanged. Keep an upgrade path so existing consumers are not stranded.
7. **Add a check that stops bypass.** A rule that exists only in documentation or a prompt will be skipped. A conformance check or a generated contract test fails the build when a consumer routes around the abstraction.
8. **Write down the decision and its exit.** Record what would make you undo or split the abstraction.

## Boundaries
- Do not abstract speculative duplication, or because two pieces of code look similar. The two-consumer default is a heuristic, not a law; an exception is a decision to record, not a shortcut.
- Do not rely on private instructions to keep an abstraction honest. Enforce it with conformance checks and tests in code.
- This skill gives a decision and a plan. It does not change code, and it cannot show that a given abstraction is correct; the consumers' tests and the conformance check do that.

## References
- [How E2A emerged from the spikes and projects](https://github.com/subhamviky/e2a-framework/blob/main/docs/architecture-journey/03-journey.md)
- [Origin and evolution of the framework family](https://github.com/subhamviky/e2a-framework/blob/main/README.md#1-origin--from-architectural-spikes-to-e2a)
- [E2A framework design document](https://github.com/subhamviky/e2a-framework/blob/main/docs/design/core/E2A_FRAMEWORK_DESIGN.md)
- [A2C is a meta-application of E2A](../../docs/A2C_FRAMEWORK_REFERENCE.md#31-the-meta-abstraction)
- [Architecture decision records](../../docs/engineering/adr/README.md), in particular the decision to generate for E2A and take its classes from E2A
- [What the NFR check proves, and what it does not](../../README.md#what-the-nfr-check-proves-and-what-it-does-not)

## Evidence
Proposed skill behavior (unvalidated). The guidance generalizes from how E2A was extracted from several services and how A2C generates classes that inherit from it, which is documented in the repositories above. The skill itself has not yet been evaluated on an agent host.

Example prompts that should activate it: "Three of my services retry the same way. Should I make a shared library?"; "Someone wants another flag on the base class." Prompts that should not: "Rename this variable."; "Write the retry code."
