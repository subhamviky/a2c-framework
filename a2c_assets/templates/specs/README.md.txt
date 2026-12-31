# Specifications

This folder links the specification documents to code and tests. It holds no rules of its own.

| Fact | Source of truth | Link file |
|---|---|---|
| What an invariant says | A table row `I-1` in [REQUIREMENTS.md](../docs/requirements/REQUIREMENTS.md) | [invariants.toml](invariants.toml): where it is enforced and which tests verify it, or why there is no test |
| What a use case or business rule says | A table row `UC-1` or `BR-1` in the same document | [traceability.toml](traceability.toml): acceptance criteria, invariants and code |

Run `python3 tools/validate_specs.py` (Python 3.11 or newer). It checks that the links resolve. It does not prove that a test exercises a rule.
