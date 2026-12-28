# ADR 0010: Tell managed coding agents the rules, and gate every pull request whoever wrote it

- **Status:** Accepted (merged in [a2c-framework#44](https://github.com/subhamviky/a2c-framework/pull/44); released in v1.10.0)
- **Date:** 2026-12-21
- **Deciders:** repository owner

## Context

`aidlc-change` (ADR 0005) checks its own model's edits before it commits: no framework-owned method, no records, declarations or infrastructure without leave, conformance, secret scan, critic and tests. Teams also use managed coding agents (Claude Code, OpenAI Codex, the GitHub Copilot coding agent, Gemini CLI) on the same services. Their changes arrive as ordinary pull requests and skip those checks. Backlog item B-4 noted that the agents read standing context files (`AGENTS.md`, `CLAUDE.md`, Copilot instructions) that A2C did not write.

## Options considered

A) Document the rules in each project's README and rely on review. B) Generate the standing context only, so agents are told the rules. C) Generate the standing context, and run the checks `aidlc-change` already uses as a CI gate on every pull request. D) Wrap each coding agent so it calls `aidlc-change`.

## Decision

C. `aidlc-build` writes the three files from the request, recorded in the manifest. `aidlc-verify` runs path rules, then `a2c_change.verify()`, against the merge base. It ships as a reusable GitHub workflow and a GitLab job. D was rejected: it would tie A2C to each vendor's interface, and the gate works for people as well. A2C runs in its own virtual environment in CI, so its E2A pin does not meet the project's.

Writing `.a2c/` records and declarations needs a maintainer's allowance, a label only maintainers may apply. Infrastructure needs a second allowance. An `.env` file always fails.

## Consequences

- A coding agent is told the same rules a person is, and one check applies to every author.
- **Field trial, 21 December 2026 (payment-reconciliation-engine, GitHub CI):**
  - The A2C upgrade failed on its `.a2c/` records until labelled, as designed.
  - A hook-level fix by Claude Code passed.
  - A dependency added by hand-editing `pyproject.toml` passed the service's tests and failed the gate.
- The trial found that `aidlc-change` pull requests also write `.a2c/` records and so need the label. Only the messages changed.
- **Limits:**
  - The gate cannot tell a genuine record from a hand-written one; the label is the maintainer's word.
  - It checks the project folder only. Since v1.20.0 it also checks pipeline files and the files of coding agents in the whole repository.
  - It runs tests only when asked.
  - Its conformance uses A2C's E2A pin.
  - Design document observations O-16 to O-18.

## Update, v1.20.0

- A label alone was no proof: whoever may edit a pull request can set one, and it stayed for later commits. On GitHub it now counts only when a maintainer who did not open the pull request set it after the last push. A repository with one maintainer can name that person in a repository variable.
- A pull request can still bring a workflow that does not call the gate. A script in the repository cannot prevent this. `CODEOWNERS` and a ruleset can.

## Update, v1.21.0

- The strict label rule stays the default. Agents open pull requests from an account of their own, so that the owner's label counts. `AIDLC_SOLE_MAINTAINER` is an exception, not for normal use.
- Maven and the caller's install and test commands ran code of the pull request in the job of the gate, and could change its answer. On GitHub they run in a job of their own now. The check to require keeps its name, `verify`, and fails when that job does. The GitLab template still has one job.
