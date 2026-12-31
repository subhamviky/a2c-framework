# Agent guide: a2c-framework

For coding agents and new contributors. This file is a map. It links to the authoritative documents and does not repeat them.

## What this repository is
P0 (project bootstrap), G2C (class generation), A2C (artifacts, Terraform, CI) and AI-DLC commands, with the `aidlc-verify` gate. Modules are flat files at the root; generated projects pin a release tag.

## Where the truth lives
| Question | Authoritative document |
|---|---|
| What must it do? | [docs/engineering/product/requirements-and-user-stories.md](docs/engineering/product/requirements-and-user-stories.md) |
| How is it designed? | [docs/design/](docs/design/) |
| Commands and behaviour | [A2C](docs/A2C_FRAMEWORK_REFERENCE.md), [G2C](docs/G2C_FRAMEWORK_REFERENCE.md), [P0](docs/P0_FRAMEWORK_REFERENCE.md) |
| Why was it built this way? | [docs/engineering/adr/](docs/engineering/adr/) |
| How is code written? | The [coding standard](https://github.com/subhamviky/e2a-framework/blob/main/docs/coding-standard.md) |

If documents disagree, say so in your change and fix the documentation; do not pick silently.

## How code is written here
Full standard: [coding standard](https://github.com/subhamviky/e2a-framework/blob/main/docs/coding-standard.md).

State
- Pass request data through parameters: `ctx` (read-only) and a typed state. Never store it on `self`.
- `self` holds only what belongs to the class for its whole life: clients, stores, limits, settings, locks.
- Return one result. If a method handles several items, return `data`, `failed_keys` and `messages`.
- At most five parameters besides `self` and `ctx`. Above that, use a typed state or a frozen dataclass.
- Never rename an E2A hook parameter, a state field, or a stored or public name.

Names
- keys: `order_keys` | table: `order_list` | table by key: `orders_by_key`
- structure: `order_state` or `order` | changed by the method: `order_draft` | context: `ctx`
- output: `result.data`, `result.failed_keys`, `result.messages`
- local: `total_amount` | class-wide: `self._limits` | constant: `MAX_ITEMS`
- No single letters or generic names such as `data`, `raw` or `item` for parameters.

Working order
1. Read the requirement. If behaviour changes, change that text first and get it agreed.
2. Write the code and the smoke test, and add a new test file to the list in [ci.yml](.github/workflows/ci.yml).
3. Update the README, design documents, references and changelog.
4. Run the verify commands below.

Existing code: apply this to what you add or change. Do not rename other code on the way.

## Verify before you finish
```bash
pip install ".[api]" pytest pyyaml actionlint-py==1.7.12.25
export E2A_REFERENCE_PATH=../e2a-framework/reference    # a checkout of e2a-framework at the pinned tag
actionlint
git ls-files '*.py' | grep -v '^smoke_test' | xargs python -m e2a.conformance
for test in $(sed -n 's/.*for t in \(smoke_test.*\); do/\1/p' .github/workflows/ci.yml); do python "$test.py" || break; done
```
Install again after a change. The Java, Node and container tests need what [ci.yml](.github/workflows/ci.yml) installs.

## Rules for changes
- A request that does not use a new option produces the same files as before. One exception: a new project gets a coding convention unless the request says `none` ([ADR 0012](docs/engineering/adr/0012-generators-follow-the-convention.md)).
- Never weaken a gate, critic rule or threshold to make a test pass.
- A person creates tags and releases ([release process](docs/engineering/operations/release-process.md)).
