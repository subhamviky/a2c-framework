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

## Compensation uses its own request's configuration

| # | Acceptance criterion | Test |
|---|---|---|
| AC-W1 | With two requests on one `DeveloperPlatformWorkflow`, `compensate()` without a config frees the claims in the store of the request it undoes | `smoke_test_compensate_mixup.py` |

Out of scope: running the generated service, hosting, a UI.
