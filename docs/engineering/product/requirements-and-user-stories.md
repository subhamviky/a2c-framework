# Requirements and user stories

| # | As a... | I want... | So that... | Acceptance |
|---|---|---|---|---|
| A1 | architect | to declare a service in one request file | the code, IaC and pipeline match the declaration | `aidlc-build` generates from the request |
| A2 | developer | generated services to start with NFRs, tests, a gate and a vulnerability scan | I begin inside the guardrails | generated pipeline and `evals/` |
| A3 | developer | to change existing code with the same discipline | I am not forced to regenerate | `aidlc-change` for Python and Java |
| A4 | tech lead | a trail of what was generated or changed | I can audit it | provenance per run |
| A5 | developer | the model to be a configuration | I can use any supported model | profile-bound services |
| A6 | maintainer | upgrades of generated projects | they follow the frameworks | `--upgrade` with provenance |
| A7 | tech lead | a project to say which names and limits its code follows, and changes checked against them | code reads alike whoever wrote it, and existing code is left alone | `coding_convention.toml`; `aidlc-verify` and `aidlc-convention` (`smoke_test_convention.py`) |
| A8 | tech lead | new projects generated in my naming convention | generated code and pull requests are judged alike | `coding_convention` in the request; `smoke_test_generated_convention.py` |
| A9 | maintainer | existing projects and requests to behave as before | upgrading A2C renames nothing | `profile = "none"`, records, fingerprints; `smoke_test_generated_convention.py` |

## The convention check (A7)

The rules are the family's [coding standard](https://github.com/subhamviky/e2a-framework/blob/main/docs/coding-standard.md).

| # | Acceptance criterion | Test |
|---|---|---|
| AC-C1 | A project without `coding_convention.toml` gets no finding, and the gate's report is as before | `smoke_test_convention.py` |
| AC-C2 | A convention with two roles of one pattern, an unknown placeholder, an unknown setting or a pattern that makes no identifier is refused | `smoke_test_convention.py` |
| AC-C3 | Only functions that differ from the merge base are reported: request data stored on `self`, too many parameters, missing types, names that break the convention | `smoke_test_convention.py` |
| AC-C4 | An exemption is a comment with a reason; one without a reason is a finding | `smoke_test_convention.py` |
| AC-C5 | A missing merge base is an error, never a pass | `smoke_test_convention.py` |
| AC-C6 | With `warn` findings are reported and the check passes; with `block`, from `block_from` on, it fails | `smoke_test_convention.py` |
| AC-C7 | Java is not checked, and the documents say so | review |

## Generating in the convention (A8, A9)

The request section `coding_convention` has the keys of `coding_convention.toml`: `profile` (`e2a-default`, `prefix-style`, `custom`, `none`), `max_parameters`, `enforcement`, `block_from`, `names`. It is `context.coding_convention` in a build request, `scaffold.coding_convention` or `coding_convention` in a generator request. Two places with different content are refused.

| # | Acceptance criterion |
|---|---|
| AC-G1 | A new project from a request without the section gets `e2a-default`, `warn` |
| AC-G2 | With `profile = "none"` the files are byte for byte those of v1.22.1 |
| AC-G3 | A project whose record has no convention stays as it is on regeneration |
| AC-G4 | The project record stores the convention in use; only the tools write it |
| AC-G5 | A request without the section has the fingerprint it had before the convention existed (a new E2A pin moves it, as before); a set section is part of it |
| AC-G6 | An invalid section is refused before any file is written |
| AC-G7 | A project with a convention has `coding_convention.toml`, the rules in `AGENTS.md`, `specs/` with its validator and CI job, and a typed state module |
| AC-G8 | Hooks use the typed state. E2A hook names and parameters, and state field names, do not change |
| AC-G9 | `aidlc-convention` over every generated Python file gives no finding, for `e2a-default`, `prefix-style` and a `custom` example |
| AC-G10 | Template mode and model mode both follow the convention |
| AC-G11 | A workflow step with `per_item` returns `data`, `failed_keys` and `messages` |
| AC-G12 | Node and Go output does not change; a set section gives a warning |
| AC-G13 | A model that writes code is told the convention in a fixed text built from the parsed values; no free text of the section reaches it |
| AC-G14 | The critics and `aidlc-change` run the checker of `aidlc-verify`; findings go back to the model within the retry limit they had |
| AC-G15 | When findings remain after the last retry: with `warn` the run finishes and lists them; with `block` it fails. under `warn` a retry for the convention that fails or is worse does not fail the run (retries do count against the deadline) |
| AC-G16 | `aidlc-change` and `aidlc-build --upgrade` follow the project's `coding_convention.toml` |
| AC-G17 | The AI-DLC result records the convention used (E2A v1.29.0) |
| AC-G18 | An example project for each of the three profiles passes its tests, strict conformance and the gate |
| AC-G19 | The semaphore, rate limiter and provider rules of `aidlc-verify` do not judge test files |

Java follows the names and the typed result. Nothing checks Java. Open: the Java support classes keep their parameter names under `prefix-style` and `custom`, and the shared abstract base classes are not told or checked while G2C generates them.

## Compensation uses its own request's configuration

| # | Acceptance criterion | Test |
|---|---|---|
| AC-W1 | With two requests on one `DeveloperPlatformWorkflow`, `compensate()` without a config frees the claims in the store of the request it undoes | `smoke_test_compensate_mixup.py` |

Out of scope: running the generated service, hosting, a UI.
