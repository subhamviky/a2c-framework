# Test strategy: a2c-framework

| Layer | What it proves |
|---|---|
| Smoke tests | each generator and the CLI (`a2c_cli`), the layout, settings and contracts, the template LLM used offline |
| Packaging check | the installed package works, not only the checkout |
| Generate, build, probe | a service is generated, its image built and run, and probed (Python), plus a Java service built against e2a-java |
| Conformance | generated services pass E2A's strict conformance |
| Output validity | generated YAML and Node code parse (`tsc`, YAML tests added after findings) |
| Workflows (v1.20.0, v1.21.0) | the shell steps of `aidlc-verify.yml`, `aidlc-change.yml` and `aidlc-scaffold.yml` run offline from the workflow files, each job in its own clone; what GitHub itself does with permissions and artifacts needs a real run |
| Coding convention (v1.22.0) | `smoke_test_convention.py`: the file and the check on a temporary git repository; `smoke_test_compensate_mixup.py` |
| Generation in the convention (v1.23.0) | `smoke_test_generated_convention.py`: new, existing and opted-out projects, the profiles, a step over several items, and the generated projects' own tests; `smoke_test_project_commands.py` installs and lints each new Python project type |
| Convention with a model in the loop (v1.24.0) | `smoke_test_convention_models.py`: scripted models for A2C, G2C and `aidlc-change` (fixed on retry, never fixed under `warn` and `block`, a worse retry), an upgrade on an edited file, and one generated project per profile through its tests, strict conformance and the gate. No live model: how often a real one fixes a finding is not measured |
| Gate on pull requests (v1.10.0) | `smoke_test_verify.py` builds a service and runs `aidlc-verify` on a passing change and on each kind of failing change, offline; a field trial ran it in GitHub CI on payment-reconciliation-engine (ADR 0010) |
| Real runs | consuming projects (settlement, reconciliation, O2C, the assistant) were scaffolded with it; the first live run of each feature fed the CHANGELOG |

Gaps: generated infrastructure is checked in CI with `terraform fmt` and `terraform test` on mocked providers for the three clouds, never in a real cloud account; critics are heuristics. Python services get executable NFR contract tests (v1.7.0: retry only idempotent work, bounded retries, a breaker, the idempotency claim); health failing closed, graceful drain, concurrent-claim races and typed fast failure are still written by hand, and Java has no generated suite. The NFR presence check alone proves that a construct appears, not that it is correct (ADR 0009).
