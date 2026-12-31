# ADR 0013: Convention findings go back to the model, and under `warn` a retry can only help

- **Status:** Accepted
- **Date:** 2026-12-31
- **Deciders:** repository owner

## Context

[ADR 0012](0012-generators-follow-the-convention.md) put new projects in a convention. A model that writes code into them was not told the rules (only G2C's model mode was), and its mistakes appeared first in the pull request.

## Options considered

- Tell the model the rules and leave the rest to the gate: cheap, and mistakes reach review.
- Retry only under `block`: `warn` projects, the default, would gain nothing.
- Retry under both, within the existing limit.

## Decision

The critics of A2C and G2C and the verification of `aidlc-change` run the checker of `aidlc-verify` and send its findings back, within the retry limit each already had. What remains is listed under `warn` and fails the run under `block`. Under `warn` the passing answer with the fewest findings is kept, also when a later retry is worse or its model call fails. The project's `coding_convention.toml`, as edited, is what `aidlc-change` and `--upgrade` follow; the record decides only whether the project has a convention, and stands in when the file is gone. Warnings of `aidlc-change` are listed beside its checks, not as a failed check.

## Consequences

A `warn` run whose model does not fix a finding costs up to the whole retry limit in model calls, and in `aidlc-change` in test runs. Retries count against the deadline of the run, so a run with a tight deadline can end there. Java is not checked, so nothing goes back to the model for Java.
