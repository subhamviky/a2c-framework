# ADR 0009: The NFR presence check is structural; behaviour is proved by executable tests

- **Status:** Accepted (with a known gap)
- **Date:** 2026-11-30
- **Deciders:** repository owner

## Context

A2C's central claim is that generated services meet their non-functional requirements. The generation-time check (`nfr_pattern_report`) tests whether a requested NFR appears as code: the syntax tree for Python (comments, docstrings and log messages do not count), patterns for other languages. A review pointed out, correctly, that presence is not proof: code containing a `retry` function could still retry a non-idempotent operation.

## Options considered

A) Present the check as enforcement. B) State what it proves and does not, and rely on the layers that do prove behaviour: inheritance from E2A classes with strict conformance, and executable failure-injection tests. C) As B, and generate executable NFR contract tests for every generated service.

## Decision

B now, C as the planned next step. The README says what each layer proves. The executable evidence that exists is in the services built with A2C (failure matrices, crash-recovery tests, concurrency tests, and real-cloud drills with measured recovery times), written by hand per project.

## Consequences

The claim is accurate: the check catches omission by a model, and E2A plus tests carry the behavioural claim. The gap is explicit: generated services do not yet get a generated contract suite (idempotent replay and concurrency, retry only on idempotent operations, health fails closed, graceful drain, typed fast failure on a dependency outage). Closing it would be the strongest evidence for the A2C claim, and a measurable one (the share of generated services whose generated suite passes without manual change).
