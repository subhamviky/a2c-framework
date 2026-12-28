# Threat model: a2c-framework

- **Status:** Draft 2026-11-28, awaiting owner review · STRIDE for a code generator: the risks are in what it writes into other people's projects and pipelines.

| # | Threat | Control | Evidence |
|---|---|---|---|
| A1 | **Tampering**: generated code bypasses the safety order | generated services subclass E2A with conformance in their CI (strict) | `a2c_*` generators |
| A2 | **Tampering**: a generated pipeline is invalid or insecure | a critic reviews output; YAML validity is tested (v1.6.1); the image scanner is resolved by the workflow (v1.6.2); the release-gate step is generated | CHANGELOG |
| A3 | **Spoofing/repudiation**: who generated or changed what | provenance recorded for every run; workflow commits signed as GitHub signs them (v1.5.4) | `a2c_provenance`, `a2c_signed_push` |
| A4 | **Information disclosure**: secrets in generated output | generated services read secrets from a secret store; no key is written into code | settings contract |
| A5 | **Elevation**: the cloud account used by generation workflows | workflows use the project's cloud identity (`aidlc-change` through the cloud account, v1.5.2), not a stored key | `aidlc-*.yml` |
| A6 | **Supply chain**: generated projects pin E2A and base images | tags are pinned in generated manifests; the vulnerability scan is part of the generated pipeline | generated delivery workflow |
| A7 | **Tampering**: a managed coding agent's pull request edits A2C's records, declarations, infrastructure or a framework-owned method (v1.10.0), or removes the tests that would fail (v1.19.0) | generated standing context tells the agent the rules; `aidlc-verify` fails the pull request unless a maintainer's label allows records and declarations, infrastructure or fewer tests; conformance against the merge base; secret scan; critic. The protected files are a list of names, never complete. Residual: a forged record passes once labelled (O-16); tests are counted, not judged, so an empty test in place of a real one passes | `a2c_verify`, `smoke_test_verify.py`, ADR 0010 |
| A8 | **Spoofing**: anybody who knows the address calls a generated API on AWS | every route needs a token that API Gateway checks; a plan without an issuer and an audience is refused; the exception for local tests works only with `environment = "local"` (v1.20.0). Residual: the claims are not mapped to rights, the service does that; not tried in a real AWS account | `aws.tf`, `aws.tftest.hcl`, `smoke_test_template_mode.py` |

Residual: dependency and supply-chain risk is managed by pinning tags and running CI, not by signing or an SBOM policy; a consuming project must run the conformance kit to benefit from the safety order; there is no penetration test.
