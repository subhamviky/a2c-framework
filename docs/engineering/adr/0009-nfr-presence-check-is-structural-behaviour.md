# ADR 0009: The NFR presence check is structural; behaviour is proved by executable tests

- **Status:** Accepted; option C implemented for Python in v1.7.0 (remaining gap below)
- **Date:** 2026-11-30
- **Deciders:** repository owner

## Context

A2C's central claim is that generated services meet their non-functional requirements. The generation-time check (`nfr_pattern_report`) tests whether a requested NFR appears as code: the syntax tree for Python (comments, docstrings and log messages do not count), patterns for other languages. A review pointed out, correctly, that presence is not proof: code containing a `retry` function could still retry a non-idempotent operation.

## Options considered

A) Present the check as enforcement. B) State what it proves and does not, and rely on the layers that do prove behaviour: inheritance from E2A classes with strict conformance, and executable failure-injection tests. C) As B, and generate executable NFR contract tests for every generated service.

## Decision

B first; C followed in v1.7.0 for Python. The README says what each layer proves. The executable evidence that exists is in the services built with A2C (failure matrices, crash-recovery tests, concurrency tests, and real-cloud drills with measured recovery times), written by hand per project.

## Consequences

The claim is accurate: the check catches omission by a model, and E2A plus tests carry the behavioural claim.

**v1.7.0 update.** Generated Python services get `tests/test_nfr_contract.py`: retry only idempotent work (and only retryable errors), bounded retries with backoff, a breaker that opens and fails fast, and an idempotency claim that runs once, replays, is per tenant and can be retried after a failure. The generated `call_with_resilience` is safe by default (`idempotent=False`); before v1.7.0 it retried every action, which is the review's example and was real. The smoke test proves the suite fails against that old module. A second change records what happened to each generated file a person edited (`aidlc-provenance`, completed versus corrected), so "passed without correction" can be measured from the manifest instead of inferred.

**Still open.** Health failing closed, graceful drain, concurrent-claim races and typed fast failure on a dependency outage stay hand-written per project; Java has no generated suite. The share of generated services whose suite passes without manual change is now countable (dispositions), but not yet measured across projects. Existing services keep the old `nfr.py` until regenerated: `aidlc-build --upgrade` does not overwrite a file that was changed, so each project reviews the new module as a patch.
