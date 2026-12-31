# ADR 0011: Check the coding convention on changed code only, and warn first

- **Status:** Accepted
- **Date:** 2026-12-31
- **Deciders:** repository owner

## Context

The family now has a [coding standard](https://github.com/subhamviky/e2a-framework/blob/main/docs/coding-standard.md). Existing services were written before it. A gate that judged whole files would fail them for code nobody touched, and renaming that code is risk without a change of behaviour.

## Options considered

- Judge every file: too many findings in existing projects.
- A linter configuration: it knows nothing about request state, E2A hooks or the roles of names.
- Judge changed functions in the existing gate, with a file the project opts in with.

## Decision

`aidlc-verify` judges only functions that differ from the merge base, only for projects with `coding_convention.toml`, and only warns unless the file says `block`. Java is not checked.

## Consequences

Existing projects stay green. Old code keeps its names until it is changed. A method whose signature a library other than E2A sets needs an exemption with a reason. A pull request can loosen the file it is judged by, which `CODEOWNERS` can prevent. Whether the generators use the same check is decided with their change.
