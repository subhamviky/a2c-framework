# Changelog

## v1.25.1 · Pin E2A v1.30.0 and orchestration v0.6.3

Verified against E2A v1.30.0, orchestration v0.6.3 and managed providers v0.8.2.

### Changed
- **Pins:** E2A v1.30.0 (which removes the deprecated `messages` hook log alias; hooks declare `agent_log`), orchestration v0.6.3. No code change here.

## v1.25.0 · Names follow Python and Java style, and src/ files are judged by the critic rules

Verified against E2A v1.29.0, orchestration v0.6.2 and managed providers v0.8.1.

### Removed
- **The `prefix-style` convention profile and its extra roles** (`changing_table`, `output_table`, `output_structure`, `local`, `local_table`, `local_structure`, `class_table`, `class_structure`). The names follow Python and Java style only ([ADR 0014](docs/engineering/adr/0014-names-follow-python-and-java-style.md)). `e2a-default` is unchanged.
- **To upgrade:** a `coding_convention.toml` or a request with that profile or one of those roles is refused. Use `e2a-default`, or `custom` with your own patterns for the seven roles.

### Fixed
- **Python files under `src/` are judged by the semaphore, rate limiter and provider rules again, whatever their name.** Since v1.23.0 one named like a test (`ab_test.py`, `test/client.py`) was skipped.

## v1.24.0 · A model is told the convention, and its findings go back to it

Verified against E2A v1.29.0, orchestration v0.6.2 and managed providers v0.8.1. A request and a project without a convention see no difference apart from the new pins.

### Changed
- **A2C's model prompts state the convention** (the code steps), and so does `aidlc-change`: a fixed text from the parsed limit and names.
- **Findings go back to the model.** A2C's critic, G2C's critic and `aidlc-change` run the checker of `aidlc-verify` over what the model wrote and ask again, within the retry limit they already had. **A project with `warn` can therefore use more model calls than before**, up to that limit. With `warn` the run then finishes and lists what remains (`convention_findings`), and keeps the passing answer with the fewest; with `block` it fails (`CONVENTION_NOT_MET` in A2C).
- **`aidlc-change` and `aidlc-build --upgrade` follow the project's `coding_convention.toml`**, as edited. An upgrade leaves your edited file as written.
- **Pins:** E2A v1.29.0 (e2a-java 1.29.0), orchestration v0.6.2.

### Not yet
- Java has no typed state module, its support classes keep their parameter names under `prefix-style` and `custom`, and nothing checks Java. The shared abstract base classes that G2C generates are not told the convention or checked while they are generated.

## v1.23.0 · New projects are generated in a coding convention

Verified against E2A v1.28.0. This changes the default output of a **new** Python or Java project; see [ADR 0012](docs/engineering/adr/0012-generators-follow-the-convention.md). Existing projects keep what they have.

### Added
- **`coding_convention`** in a build, G2C or P0 request: the keys of `coding_convention.toml`. A new project without it gets `e2a-default` with `warn`; `profile = "none"` gives the files of v1.22.1.
- **A project with a convention** gets `coding_convention.toml`, the rules in `AGENTS.md`, `specs/` with `tools/validate_specs.py` and its CI step, and (Python) `workflow/state.py`, a typed state the hooks use.
- **`per_item`** on a workflow step: the step's agent writes one item at a time, each under its own idempotency key, and records `data`, `failed_keys` and `messages` (Python and Java).
- **In a Python project with a convention** the NFR module takes its retry settings as one frozen `RetryPolicy`.
- G2C's model mode states the same rules as `AGENTS.md`. Node and Go output does not change; a set section gives a warning.

### Fixed
- **`aidlc-verify` judged test files by the semaphore, rate limiter and provider rules.** It now applies them to other files only.

### Not yet
- Java has no typed state module, its support classes keep their parameter names under `prefix-style` and `custom`, and nothing checks Java. A2C's own model mode and `aidlc-change` do not state the convention yet.

## v1.22.1 · The third convention profile is renamed to `prefix-style`

### Changed
- **The profile with role prefixes is now `prefix-style`.** Its patterns are unchanged. The name it had in v1.22.0 is no longer accepted: a `coding_convention.toml` that uses it is refused, so write `profile = "prefix-style"`. The `e2a-default` and `custom` profiles are unchanged.

## v1.22.0 · A coding convention a project can choose, checked on what a change touches

A project without `coding_convention.toml` sees no difference in generation or in the gate. No generator changed. Verified against E2A v1.28.0.

### Added
- **`coding_convention.toml`** (`a2c_convention`): the profiles `e2a-default`, `abap-style` and `custom`, names for Python and Java, a parameter limit, and `warn` or `block` with an optional date. A wrong file is refused.
- **The convention check** (`a2c_convention_check`, command `aidlc-convention`, and part of `aidlc-verify`): in changed Python functions it reports request data stored on `self`, too many parameters, missing types and names. Java is not checked yet. See the [design](docs/design/a2c/A2C_FRAMEWORK_DESIGN.md), section 5.12.
- Root `AGENTS.md` and `CLAUDE.md` for this repository.

### Fixed
- **`DeveloperPlatformWorkflow.compensate()` without a config used the one of the last `generate()`.** With two orders on one object it freed claims in the wrong store, and the undone order was then replayed without its files. It now uses the configuration of the order it undoes. Calls that pass a config are unchanged.

### Also
- **The critic knows the SDK of Grok.** `import xai_sdk` in a generated class is vendor access, like `openai` or `anthropic`: the class must go through E2A's model service.

## v1.21.0 · No public address on Azure, a gate that runs no code of the pull request, and E2A v1.28.0

**If you call `aidlc-verify.yml` or `aidlc-scaffold.yml`, deploy to Azure, or have stored requests, read "For an existing project" first.** Nothing here was tried in a real cloud account or with a real provider key, and the new jobs were not run on GitHub: their steps are tested offline.

### Fixed
- **Security: the generated service on Azure is not public by default (A2C-091). Behaviour change.** It took requests from everybody who knew its address. Now only programs in the same Container Apps environment reach it. `public_without_login = true` in Terraform opens it to the internet, without a login in front of it. Google Cloud does not change: Cloud Run asks for an IAM login.
- **Security: code of a pull request no longer runs beside the gate (A2C-092). Behaviour change.** `aidlc-verify.yml` has the new job `project-code` for Maven, `install_command` and `test_command`, without a secret and with a token that only reads. The job `verify` keeps its name and is still the only check to require. It only reads files, and fails unless `project-code` succeeded. The inputs do not change. `aidlc-verify` has the new option `--no-project-code`; without it the command works as before. The GitLab template still has one job.
- **Security: `aidlc-scaffold.yml` generates without a token that can write (A2C-093).** The job `generate` builds the service. The job `push` makes the same commit again, checks it and pushes it. The inputs do not change.
- **The gate installs Java 21 and e2a-java for a Java project (A2C-107)**, at the version that its `pom.xml` names.
- **A second build leaves your own new files out of the manifest (A2C-106).** Before, it recorded them as generated, and a later change to one stopped the next build.
- **A runtime version may name an image variant (A2C-094).** `3.12-slim` gave `python:3.12-slim-slim`.
- **An unknown licence is refused before anything is written (A2C-099). Behaviour change.** It became Apache-2.0. Supported are `Apache-2.0` (the default), `MIT` and `PROPRIETARY`.
- **Rules on list items, beside a `$ref` and beside an `enum` count (A2C-098). Behaviour change.** Python models dropped them without a word. Now a message that breaks such a rule is refused, also in the `output_schema` of an agent. What one model cannot say is refused with the name of the field when you generate: a rule beside a `$ref` to an object, two different patterns, and a length or pattern of a number or a date.
- **A value without a route is refused (A2C-103). Behaviour change.** When the `output_schema` allows a value for the route field and no route has it, generation stops and names the value.
- **A generated class without its base class is not written (A2C-102). Behaviour change.** It scored 0.85 and passed.
- **The project name in a scaffold file is used (A2C-104). Behaviour change.** G2C replaced it by the default name. An explicit value in the request wins, then the file, then the default.
- **Fields that would have no effect are refused (A2C-109). Behaviour change.** `a2c_inherited` refuses `agents`, `workflow` and `governance` and names `e2a_inherited`; `a2c_abstract` refuses an `abstract_class_path` to no file. Template mode refuses Java on AWS also when `SDLCWorkflow` is called directly: it wrote the Terraform of a Python function.
- **The same G2C order through another door is one order (A2C-100). Behaviour change.** Inline, from a request file or with its scaffold in a file, it gives the same claim. An order that an earlier version finished is replayed. A changed scaffold file is now a conflict; before, the old result was returned.
- **One agent with an `output_schema` and no scaffold can be imported (A2C-101).** The model of its answer is written beside it, as `<agent>_output.py`.
- **Java with more than ten agents or routes compiles, and field names may contain a quote or a backslash (A2C-095, A2C-105).** A tool that an agent both reads and writes no longer stops the service at its start.
- **The same request gives the same files (A2C-096), and `make lint` passes in a new Python project (A2C-097).** Generated agents, workflows, tools and the adaptive starter have type annotations, so `mypy --strict` finds nothing in them. `pyproject.toml` excepts only libraries that have no type information, such as E2A. An existing project gets the annotations with `--upgrade`; if you changed `pyproject.toml`, take the `[tool.mypy]` part from `a2c-upgrade.patch`.

### Changed
- **A2C and new Python services install E2A v1.28.0, and new Java services e2a-java 1.28.0, the number of the E2A tag. Behaviour change.** Adaptive scaffolds and `a2c-framework[interactive]` use orchestration v0.6.1; the interactive session is tested with managed providers v0.7.0. In a new Java service the `firewall` stage reads every text field, as in Python; name exceptions in the fourth argument of `FirewallStage`.
- **`aidlc-build` keeps its own secret scan** and switches off the one of E2A v1.28.0, which would read the project a second time.
- **Documents:** the strict label rule stays the default. [Section 12 of the reference](docs/A2C_FRAMEWORK_REFERENCE.md#12-managed-coding-agents-standing-context-and-the-gate-v1100) has a complete caller of `aidlc-verify.yml`. The Markdown of the design documents describes this version. Their PDFs showed v1.20.x at the release and were rebuilt afterwards.

### For an existing project
1. **If you call `aidlc-verify.yml` or `aidlc-scaffold.yml`:** set `uses` and `a2c_ref` to the same new tag. From v1.19.0 or earlier, `aidlc-verify.yml` also needs `pull-requests: read` and the events `labeled` and `unlabeled`. Let agents open pull requests from an account of their own, so that your label counts; `AIDLC_SOLE_MAINTAINER` is an exception, not for normal use.
2. **On Azure:** after `aidlc-build --upgrade`, the next deployment closes the address. If the service must stay public and checks every caller itself, write `public_without_login = true` into `infra/public.auto.tfvars` first. If you changed `infra/main.tf`, it stays yours, and public: take the change from `a2c-upgrade.patch`.
3. **`aidlc-build --upgrade`** refuses a stored request with an unknown licence, a value without a route, or contract rules that cannot be written. Correct the request and pass it with `--request`. For a Python project, run `poetry lock` afterwards.
4. **After the upgrade, contract models check more.** Look at the rules on list items, beside `$ref` and beside `enum` in your schemas, and at the messages you already have. If your code took `date`, `Decimal` or similar from a contracts module, import it from Python itself.
5. **If you ordered from G2C with a scaffold file** and it used the default project name, the same order still replays that project from a persistent claim store. A stored order with both an explicit name and a scaffold file answers `conflict` when it arrives another way.
6. **For E2A,** read "To upgrade" of v1.26.0 to v1.28.0 in its [changelog](https://github.com/subhamviky/e2a-framework/blob/v1.28.0/CHANGELOG.md).

## v1.20.1 · E2A v1.27.0

- **A2C and new Python services install E2A v1.27.0.** Adaptive scaffolds and `a2c-framework[interactive]` use orchestration v0.6.0; the interactive session is tested with managed providers v0.6.1. New Java services stay on e2a-java 1.24.0. In a new Python service, an agent that needs an approval, calls a model and has `_act()` is refused before the model call (`MODEL_AFTER_APPROVAL`): one step proposes, and a later step without a model posts.
- **G2C refuses a model agent with `writes` when the governance has an `approval` stage. Behaviour change, Python and Java.** The model is asked again after the decision, so it could write something that nobody approved. Declare two agents: a model agent that proposes, and a `deterministic` agent that writes. Java services have no check for this at run time.
- **`aidlc-session` goes on after a turn that ended with an error.** A turn is now reserved in the conversation, so its version goes up by 2 for each question, also when the answer could not be verified. A program that calls `EngineeringSession.investigate()` must pass the `version` of the last answer. After an exception it must load the conversation again for its version.

**For an existing project:** nothing changes until you raise its E2A version. Then read "To upgrade" of v1.26.0 and v1.27.0 in the [E2A changelog](https://github.com/subhamviky/e2a-framework/blob/v1.27.0/CHANGELOG.md).

## v1.20.0 · Allowances only a maintainer can give, a login on AWS, and E2A v1.25.0

**If you call `aidlc-verify.yml` or `aidlc-change.yml`, or deploy with the generated infrastructure, read "For an existing project" first.** Nothing here was tried in a real cloud account or with a real provider key.

### Fixed
- **Security: CI files and the rule files of coding agents need an allowance in the whole repository (A2C-081). Behaviour change.** `aidlc-verify` looked only at the service folder and did not know files such as `AGENTS.md`, `CLAUDE.md`, `.claude/`, `.mcp.json`, `.codex/` or `.cursor/`. A pull request that changes one of them, or a CI file, now needs the infrastructure allowance, wherever the file is. An agent file that is exactly as A2C wrote it passes; after an upgrade it needs only the regeneration allowance. `aidlc-change` edits agent files only with `--allow-infra`. The gate cannot protect the workflow that calls it: the documentation says what `CODEOWNERS` and a ruleset must do.
- **Security: a label is an allowance only when a maintainer set it after the last push (A2C-084). Behaviour change.** `aidlc-verify.yml` asks GitHub who set the label, and when. A label set by a bot, by an app, by the person who opened the pull request, by somebody without the role write, or before the last push gives no allowance, and the run says why. What cannot be read gives none either. Two repository variables are optional: `AIDLC_MAINTAINERS` names the only people who count, and `AIDLC_SOLE_MAINTAINER` lets the only maintainer allow an own pull request. The GitLab job still reads only the labels.
- **Security: in `aidlc-change.yml`, code the model wrote no longer runs beside a token that can write (A2C-083). Behaviour change.** Three jobs: `propose` lets the model write the change, `check` runs the project's tests without a secret and with a token that only reads, `open` opens the pull request with exactly the commit that was tested. A failing test now ends the run and does not go back to the model; start the run again. `aidlc-change` on your computer works as before.
- **`aidlc-change.yml` passes the key of the model's provider (A2C-085).** The secret `model_api_key` and the input `model_api_key_env`, the name of the variable that the profile reads, are new. Only the step that calls the model gets the key. Before, no key arrived, also with `secrets: inherit`. Google Cloud federation and `llm: replay:<file>` work as before.
- **Security: a generated API on AWS asks for a login (A2C-077). Behaviour change.** It took requests from everybody who knew its address. API Gateway now checks a token on every route, also on `/health`. `infra/main.tf` has two new required variables, `jwt_issuer` (the https address of your token issuer) and `jwt_audience` (a list), and a plan without them is refused. For tests against moto or another local stand-in there is `local_tests_without_login`, which works only with `environment = "local"`.
- **The second deployment knows the first one (A2C-080). Behaviour change.** The deploy job lost Terraform's state with its machine, so the next run tried to create everything again. New infrastructure keeps the state in S3 (with a lock file), Google Cloud Storage or Azure Blob Storage. The job reads the place of the state from repository variables, and stops when one is missing or when `infra/` has no remote backend. It never creates the storage itself. Only one deployment runs at a time. The step after a failed deployment says that nothing was rolled back, and fails; before, it only printed a text.

### Changed
- **A2C and new Python services install E2A v1.25.0, and new Java services e2a-java 1.24.0. Behaviour change.** Adaptive scaffolds and `a2c-framework[interactive]` use orchestration v0.5.4; the interactive session is tested with managed providers v0.6.0. In a new service:
  - the `firewall` stage of Python reads every text field, not only the question. Name exceptions in `trusted_fields`;
  - an agent with a model step does not run without `_evaluate_output` and `_fallback`. Generated agents have both, and G2C's critic now names a missing `_fallback`;
  - in evaluation cases, `contains` finds whole words only, `amounts` compares numbers, and a case with `"critical": true` must always pass;
  - in Java, an agent that the tool policy does not name gets no tool. Generated services name every agent.

### For an existing project
1. **If you call `aidlc-verify.yml`:** set `uses` and `a2c_ref` to the same new tag. Add `pull-requests: read` to the calling job; without it GitHub does not start the workflow. Let a label start a run:
   ```yaml
   on:
     pull_request:
       types: [opened, synchronize, reopened, labeled, unlabeled]
   permissions:
     contents: read
     pull-requests: read
   ```
   The inputs `allow_infra`, `allow_regeneration` and `allow_fewer_tests` stay, but now they only ask: a fixed `true` without the label gives no allowance. The labels must be called `aidlc:allow-infra`, `aidlc:regeneration` and `aidlc:allow-fewer-tests`. After each push, a maintainer looks again, removes the label and sets it again.
2. **If you are the only maintainer,** you cannot allow a pull request you opened yourself. Let agents use another account, or set the repository variable `AIDLC_SOLE_MAINTAINER` to your login. Read [section 12 of the reference](docs/A2C_FRAMEWORK_REFERENCE.md#12-managed-coding-agents-standing-context-and-the-gate-v1100) first. It also has an example of `CODEOWNERS` and a ruleset for `.github/` and the agent files: add them.
3. **If you call `aidlc-change.yml`:** set `uses` and `a2c_ref` to the same new tag. The permissions of the calling job stay the same. For a provider with an API key, replace `secrets: inherit`:
   ```yaml
   with:
     model_api_key_env: GEMINI_API_KEY
   secrets:
     model_api_key: ${{ secrets.GEMINI_API_KEY }}
   ```
4. **`aidlc-build --upgrade`** writes the new rule into `AGENTS.md` and replaces an unchanged `infra/main.tf`. In a monorepo its pull request needs `aidlc:allow-infra` too when it changes workflows at the root. For a Python project, run `poetry lock` afterwards.
5. **Before the next deployment,** create a storage for the Terraform state and set the repository variables that are listed at the top of `a2c-ci.yml`; on Google Cloud and Azure that is also `GCP_PROJECT_ID` or `AZURE_SUBSCRIPTION_ID`. The commands, and how to move a state that you have on your own machine, are in ["Remote state"](docs/A2C_FRAMEWORK_REFERENCE.md#9-declarations-and-upgrades-v12). On AWS, also set `JWT_ISSUER` and `JWT_AUDIENCE`, let your callers send a token, and use Terraform 1.11 or later.
6. **If you changed `infra/main.tf`, it stays yours.** Take the `backend` block, and on AWS the authorizer and the two variables, from `a2c-upgrade.patch`. Until then `terraform test` fails on AWS, and the deploy job stops on every cloud.
7. **If you wrote agents or evaluation cases yourself:** give every agent with a model step a `_fallback`, name fields that may contain an instruction on purpose in `trusted_fields`, and run your evaluation cases once. More in ["To upgrade"](https://github.com/subhamviky/e2a-framework/blob/v1.25.0/CHANGELOG.md) of E2A, for v1.24.0 and v1.25.0.

## v1.19.0 · Checked request values, tests that stay, and E2A v1.23.0

### Fixed
- **A pull request that removes tests no longer passes `aidlc-verify` (A2C-082). Behaviour change.** The gate fails when the changed test files have fewer tests, fewer tests that run or fewer checks than before, or when `evals/` has fewer files, cases or expectations. A maintainer can allow it: `--allow-fewer-tests`, the input `allow_fewer_tests` of the GitHub workflow, or the label `aidlc:allow-fewer-tests` on GitLab. Renamed and moved tests pass. A Python test that is skipped now is found even when new tests were added; a deleted test that a new one replaces is not, because it looks like a renamed test. The gate counts and does not judge, so look at replaced tests in the review. `AGENTS.md` has the new rule.
- **Security: values that stand in a Dockerfile, a CI file or a build file are checked in every request (A2C-090). Behaviour change.** `runtime_version`, `java_source_version`, `spring_boot_version` and `e2a_java` must be version numbers, such as `3.12`, `3.13-rc` or `21`. `include_paths` must be relative paths inside the project, without spaces or `..`. `group_id` and `artifact_id` must be plain names. A line break is also refused in `dependencies`, `dev_dependencies`, `authors`, setting names and evaluation file names. The check runs before anything is written, for a request given inline, from a file or by a model, and also through G2C and `aidlc-build`.
- **Dead letters on Google Cloud are kept (A2C-078). Behaviour change.** Pub/Sub had no right to move a message that failed too often, and the dead-letter topic had no subscription. New infrastructure has both role bindings, a subscription that keeps dead letters for 7 days and does not expire, and a Cloud Monitoring alert when one is waiting. Set `alert_notification_channels` to be told; without it, the alert is only shown in the console.
- **A message on AWS is not worked on twice under load (A2C-079). Behaviour change.** The visibility timeout of the queue is six times the timeout of the function, as AWS recommends: 180 seconds, before 60. After a failure, the next attempt also comes after 180 seconds.

### Changed
- **A2C and new Python services install E2A v1.23.0, and new Java services e2a-java 1.23.0. Behaviour change.** Adaptive scaffolds and `a2c-framework[interactive]` use orchestration v0.5.3; the interactive session is tested with managed providers v0.5.0. In a new service:
  - the release gate is `INCOMPLETE`, and fails, without evaluation or red-team cases. When your request declares none, the generated CI opts out and says so in a comment;
  - a tool that writes is called once. The comment in the generated tool says when a repeat is safe;
  - retrieval needs an embedding model, or an index that can search by keyword.

  Generated Java code needs no change: it does not use the commands and queries that now ask for a tenant and a key.
- **`AIDLCPipelineOrchestrator` needs a static pipeline with real checks. Behaviour change.** This concerns you only if you call it yourself. `aidlc-build` has all three checks.

### For an existing project
1. The first pull request after this version may need the new label or option for fewer tests, for example when you replace generated evaluation cases by your own.
2. `aidlc-build --upgrade` refuses a stored request with a wrong version, path or name. Correct the request and pass it with `--request`.
3. Your infrastructure files are yours: if you changed `infra/main.tf`, take the queue and dead-letter changes from the upgrade patch. On Google Cloud, the Cloud Monitoring and Cloud Resource Manager APIs must be on, and the deploying account needs the right to read the project, to create alert policies and to set IAM on Pub/Sub.
4. On AWS, plan for the longer wait before a second attempt.
5. After `aidlc-build --upgrade` of a Python project, run `poetry lock`. If your CI calls the release gate itself, add evaluation and red-team cases, or `--allow-missing-evals`.
6. If you wrote your own tool that posts something, set `honours_idempotency_key = True` only when the receiving system recognises a repeated key. More in ["To upgrade"](https://github.com/subhamviky/e2a-framework/blob/v1.23.0/CHANGELOG.md) of E2A.

## v1.18.0 · Fixes for builds, generated code, and changes with aidlc-change

### Fixed

**P0 and `aidlc-build`**

- **P0 knows an order again when it comes through another door (A2C-006, #66).** The same order given inline, from a file or from a prompt is a replay, no longer a conflict. Claims that an earlier version stored are still recognised.
- **P0 checks values before it writes (A2C-007, #67). Behaviour change.** A port that is not a number from 1 to 65535, a badly named setting, a malformed dependency, a contract that cannot be generated or a wrong evaluation threshold is refused by name, with no folder and no parked claim.
- **Security: a model that reads a prompt cannot set the tenant or the output folder (A2C-008). Behaviour change.** They come from the caller or the configuration. An answer that fills them, a field that P0 writes itself, or one that `aidlc-build` sets (`e2a_java`, `release_gate`, `evaluation_harness`) is refused.
- **`make test` and `make lint` work in a new Python project (A2C-009, #68).** pytest, pytest-cov, ruff and mypy are dev dependencies now.
- **Python projects of type `library` and `lambda` work (A2C-010, #69). Behaviour change.** A library has no Dockerfile, no compose file and no `make run`. A lambda project gets the application that its Dockerfile starts, and its handler on AWS. Both get a first test.
- **The licence is complete, and the README names the right one (A2C-011, #70).** The MIT text is written in full, and a proprietary project no longer says Apache.
- **A wrong setting no longer blocks a correct order (A2C-012, #71).** After a missing model service, a token budget that is too low or a setting that is not a number is corrected, the same order runs. Refused orders and failures after the first write are handled as before.
- **A generated Python model checks the pattern and the length of a decimal amount (A2C-013, #72). Behaviour change.** The check is on the text, so a JSON number is refused there. A pattern on a field of type `number` is refused by name.
- **`aidlc-build` refuses a request with two different clouds (A2C-037, #94). Behaviour change.** `context.platform` and `a2c_sdlc.target_cloud` must be equal, or one is left out. A cloud that is not approved is refused before anything is written.
- **`SDLCWorkflow` no longer changes the caller's request (A2C-039, #96). Behaviour change.** A second call with the same object is a replay. Read the result from the returned object, not from your request.
- **The A2C request check refuses an empty project name or type (A2C-040, #97).** Names follow P0's rule.
- **Two versions of one contract no longer overwrite each other (A2C-053, #106). Behaviour change.** Contracts that would become the same file are refused, and both files are named.
- **Nullable objects, chained `$ref`s and equal class names give the right model (A2C-054, #107). Behaviour change.** Models are stricter, so a message that was accepted by mistake can be refused now. A value without one clear type is refused by name.
- **Contract fields may be called `date`, `from`, `class` or `event-id` (A2C-055, #108).** The code uses a safe name and the message keeps its own. Two names that become the same one, and other names that cannot be used, are refused before anything is written.
- **Default values of app settings arrive unchanged (A2C-056, #109). Behaviour change.** `${`, `%{`, apostrophes and `#` are escaped in Terraform, `application.yml` and `.env.example`. Refused are line breaks, `$${` and `%%{`, and for Java also `${` and an unpaired brace.
- **Words such as "Project:" in your description are only text (A2C-058, #111).** The project, the cloud and the requirements come from the declared fields.
- **A monorepo build leaves your own workflows alone (A2C-059, #112). Behaviour change.** Only the generated workflows move to the repository root, and only after a successful build. A file at the root that A2C did not write stops the build before anything is written. A second monorepo build works again, also after one that stopped half way.
- **`aidlc-build` builds `standalone` without Terraform (A2C-060, #113).** Its delivery workflow has no Terraform either. A cloud without a template is an error, no longer the AWS template.

**G2C**

- **Two projects of one tenant can have an agent with the same name (A2C-016, #74).** The second order got `conflict`, because the key of an order did not hold the project. It does now, when the request has a `scaffold`. An order that an earlier version finished is still replayed: no model call, and your files are not touched.
- **A project generated by G2C directly installs E2A (A2C-015, #73).** Its code imports `e2a`, but `pyproject.toml` did not list it. G2C now adds the same version as `aidlc-build`; for Java it adds `e2a-core` and `e2a-test`, and the CI and the Dockerfile install e2a-java. Your own entries win. A project from an earlier version keeps its files, and the result has a warning.
- **The image of an A2C assistant contains its base classes (A2C-030, #88).** The Dockerfile copies `common/`, and it is on the Python path.
- **Changed foundation files are kept (A2C-029, #87).** A changed `common/e2a_base.py` or `common/a2c_base.py`, in a project or shared, now stops the run with `conflict`, as it already did for Java. To have a file generated again, delete it.
- **`aidlc-build` keeps your changes after a build that did not finish (A2C-018, #76).** A2C now records its files as it writes them, for example `infra/main.tf`, and the next build names the ones you changed and writes nothing.
- **Windows line endings are no change (A2C-019, #77).** `aidlc-build`, `--upgrade` and G2C run on a checkout with CRLF.
- **After `compensate`, the shared foundation can be generated again (A2C-035, #93).** The claims are freed together with the files. A file that somebody changed is kept and named under `kept`. The claim store needs a `release(key, tenant_id=...)` method for this. Without it, the files are kept too.
- **Security: names in a declaration are checked before anything is written (A2C-050).** Workflow, tool, step and agent names become classes and files, so each must be a name. G2C also refuses to write outside its output folder. Tools with a hyphen or a dot still work: `get-price` becomes `GetPrice`. Two tools that would become the same class are refused.
- **A wrong route is refused (A2C-033, #90). Behaviour change.** `route_by` must be a field in the `output_schema` of an earlier agent, and each route one of its values. The generated workflow test now fails when a step did not run or the workflow failed.
- **Several agents, a workflow or governance without a `scaffold` are refused (A2C-051, #104). Behaviour change.** Before, only the first agent was written and the status was `generated`. One agent without a scaffold still works.
- **A wrong declaration writes no file (A2C-034, #91),** and a foundation path that does not exist is refused by name (A2C-031, #89).
- **An answer that was cut off is not written (A2C-022, #80).** The order stays retryable, and the error names `max_output_tokens`.
- **A review score such as 45 no longer counts as 1.0 (A2C-021, #79).** A score that is not from 0 to 1 counts as 0.0.
- **The critic finds more vendor access and ignores mentions (A2C-026, #84).** It reads Python from its syntax tree: `from google import genai`, `litellm`, `boto3` in a generated class, `from asyncio import Semaphore`, and `run` assigned as a lambda. A word in a text costs nothing. `aidlc-change` and `aidlc-verify` use the same check, but accept `boto3`.
- **Smaller fixes:** a changed file is found before the model is paid (A2C-023, #81); a sentence before or after the code is left out (A2C-024, #82); a project name with a hyphen needs no `package_name` (A2C-027, #85).

**`aidlc-change`, `aidlc-verify`, upgrades and the A2C critic**

- **Security: `aidlc-change` changes only what the plan names (A2C-061). Behaviour change.** An edit may bring new helpers, but not redefine a function, method or constant that exists already. That needs a target of its own in the plan.
- **An unfinished `aidlc-change` is no longer reported as done (A2C-062, #114).** "Already made" needs the committed change record. After an error or Ctrl-C the files are restored and the empty branch is removed, also for `aidlc-build --upgrade --commit`. When only the commit is refused, for example by a hook, the edits stay on the run's branch.
- **What was tested is what is committed (A2C-063, #115).** Each failed attempt is undone byte for byte, with Windows line endings and empty files. A changed file that is not part of the change stops the run, and work that you do meanwhile is neither committed nor undone.
- **A README or YAML file is not replaced by one section (A2C-064, #116). Behaviour change.** `add` is refused for files other than Python and Java. They can only be replaced as a whole, with the region `<file>`, and the plan says so.
- **Security: more CI, container and dependency files are protected (A2C-065). Behaviour change.** For example `.gitlab-ci.yml`, `Jenkinsfile`, `compose.yaml`, `Containerfile`, `uv.lock` and `requirements/prod.txt`, in `aidlc-change` and `aidlc-verify`. A pull request that passed before can now need an allowance.
- **Security: `aidlc-change` does not write through links (A2C-066). Behaviour change.** Name the file by its real path.
- **New code lands in the right class, or is refused (A2C-067, #117).** This concerns one-line classes, and a method that the model sends inside its class.
- **Java: "compile passed" is only said after a compilation (A2C-068, #118). Behaviour change.** Without Maven, `aidlc-change` stops before the model is asked, and `aidlc-verify` fails when a Java file changed. The GitLab template installs Maven for Java projects.
- **An upgrade patch stays until you use it (A2C-070, #120). Behaviour change.** Until the content of the file changes, each `aidlc-build --upgrade` names the file again and writes its patch again.
- **`aidlc-build` works again with the deprecated type `langgraph_agent` (A2C-071, #121).**
- **`aidlc-verify` stops when changes are not committed (A2C-072, #122). Behaviour change.** It checks commits, so commit first. The exit status is 2.
- **Security: the secret scan reads every file, also when a parent folder is called `target` (A2C-073).**
- **Security: a secret in a change request is removed everywhere (A2C-074).** Also from the plan, the changelog, the commit message and the test output, when the model repeats it.
- **Security: the model cannot add `Signed-off-by` or `Reviewed-by` lines to a commit (A2C-075).** The plan now shows the commit text.
- **The signed push can run again after a failed call (A2C-076, #123).** A branch with other commits is still refused.
- **The A2C critic names what it did not check (A2C-038, #95).** A requirement of your own without a pattern is in `nfrs_not_checked` in the output of `aidlc-build`.
- **A review score such as 40, and Python that does not compile, no longer pass the A2C critic (A2C-044, #100; A2C-045, #101). Behaviour change.** Both count as 0.0.
- **A misspelled `a2c_sequence` is refused by name (A2C-046, #102). Behaviour change.** Before, the other order ran without a message. After the correction, the same order runs.
- **The generated log says why an operation failed (A2C-043, #99).** Operations one after the other get their own correlation id, and only the newest 1,000 latency samples are kept.

### Changed
- **`aidlc-build` refuses a Java service on AWS (A2C-057, #110). Behaviour change.** The AWS template runs a Python Lambda function, not a container. Use `gcp` or `azure`, or `standalone` with your own Terraform. With A2C off, the project is still built.
- **A refusal by the model has its own status, `model_refused` (A2C-025, #83). Behaviour change.** The result has the reason and `retryable: false`. It was `inference_rejected` with `retryable: true`. You can order again with other words.
- **Template mode warns about fields that it does not follow (A2C-017, #75):** `base_class_name`, `abstract_methods` and `class_description` are named in `warnings`.

### For an existing project
1. A request with two clouds, a Java service on AWS, or two contracts with the same first name part (`payment.v1`, `payment.v2`) is refused, also by `aidlc-build --upgrade`. Rename the contracts to `payment-v1` and `payment-v2`.
2. After `aidlc-build --upgrade` of a Python project, run `poetry lock`, because the dev dependencies changed.
3. Escape nothing yourself in a setting's default: write `${name}`, not `$${name}`.
4. If a contract field is not a Python name, write messages with `model_dump_json(by_alias=True)`.
5. The first build or G2C run can answer `conflict` once for a shared foundation file, or a file in `<output>/.aidlc/g2c-cache/`, because files from earlier versions have no record. If you did not change the file, delete it and run again.
6. Commit before you run `aidlc-verify`, and have Maven installed for `aidlc-change` and `aidlc-verify` in a Java project.

## v1.17.1 · The interactive session installs again

### Fixed
- **`a2c-framework[interactive]` can be installed again.** In v1.17.0 this extra, which `aidlc-session` needs, still named orchestration v0.4.4 and with it an older E2A, so pip refused it. It now names v0.5.2. A test compares this pin with the one that new adaptive projects get. Nothing else changes: with the plain package, you can stay on v1.17.0.

## v1.17.0 · E2A v1.22.0 for A2C and generated services

### Changed
- **A2C and new Python services install E2A v1.22.0. Behaviour change.** It closes gaps in approvals, credentials, tenants, claims and clean-ups. For `aidlc-build`: a refused request no longer deletes a finished project, a failed build that is sent again is not a success, and a changed agent or prompt under the same project name is refused instead of "already built". Adaptive scaffolds pin the same version, with orchestration v0.5.2.

### For an existing Python service
1. Run `aidlc-build --upgrade <project>`, then `poetry lock`.
2. Put `requested_by` (from the signed-in user) in every request that can need an approval. Without it, the approval is refused.
3. Set `material=True` on each posting step: one approval covers one posting.
4. List every agent that uses a tool in `tool_policy`. A generated service already does.

Read "To upgrade" in the [E2A changelog](https://github.com/subhamviky/e2a-framework/blob/v1.22.0/CHANGELOG.md) too. Java services are unchanged.

## v1.16.0 · Generated services stop on a failed read, and carry their governance

### Fixed
- **A generated agent no longer goes on after a failed read (A2C-028, #86). Behaviour change.** The error record was stored as if it were the facts. The model then answered without them, or a deterministic agent posted. Now the agent stops before that, in Python and Java. The facts that were read are also in the model's prompt, marked as data.
- **Security: the declared governance and validation are connected (A2C-032).** The files were written, but nothing used them, so the stages and the tool allow-list had no effect. In Python, `service_config()` carries the governance engine, and the new `handle(state)` checks the request and runs the workflow. In Java, the new `ServiceConfig.build(llm, store)` returns the full config. Generated tests show that a tool outside the allow-list is refused.
- **A Python `output_schema` may not declare a control field** such as `approval_granted` or `tenant_id`. Java has this rule since v1.14.5.
- The day-one evaluation gives a tool that is not connected yet a stand-in, only on the `simulated` profile.

### For an existing service
Run `aidlc-build --upgrade <project>`. Files that you changed come as a patch, so check these points by hand:

1. In each `_prepare` (Java: `prepare`), stop when a read failed: test `physical_success` (Java: an `error` in the body).
2. Pass the governance engine in the config of every `execute()`: `governance_engine=ServiceGovernance()`, or `ServiceConfig.build(...)` in Java.
3. Call the validation before the workflow, or use `handle(state)`.

## v1.15.0 · Nothing is written, checked or named by accident

### Fixed
- **Bad infrastructure, pipeline and specification texts are no longer written (A2C-041, A2C-042). Behaviour change.** A sentence such as "I am sorry, I cannot do that." could become `infra/main.tf`, and the build reported success. Now each of these steps is checked. A text below `a2c_min_confidence` is asked for again with what is missing, at most `a2c_max_regenerations` times. Then the run ends with `QUALITY_THRESHOLD_NOT_MET`. A password or key written as text ends it at once with `SECRET_IN_ARTIFACT`. The specification step is now told every mandatory requirement by name.
- **Your changes survive a request that has its own `output_path` (A2C-048, #103). Behaviour change.** Such a request wrote past the check for changed files, and an upgrade replaced them without a patch. `--output` is now the only place that names the folder: a build whose request names another one is refused, and an upgrade ignores a saved one.
- **Security: `aidlc-verify` checks files with an umlaut or another special character in their name (A2C-049).** Git puts such a name in quotes, and the gate then skipped the file without a word. A changed file that cannot be read now fails the gate. The same fix sends such files correctly with `signed: true` (A2C-069).
- **Security: the G2C web interface takes the tenant and the output folder from the server (A2C-036). Behaviour change.** A caller could name them, and could have a file of the server read.

### For users of the G2C web interface
1. Pass a sign-in function and an output folder: `configure_generator({'output_path': ..., ...}, authenticate=tenant_of_caller)`. The function gets the FastAPI request, and returns the tenant or raises `HTTPException(401)`.
2. Remove `output_path`, `config_path`, `source: "json"` and `abstract_class_path` from your requests. They are refused now, like fields that are not in the request schema.
3. Find your files in `<output_path>/<tenant>/`.

### For users of `aidlc-build`
Remove `output_path` from `context` and `harness` in the request, and use `--output`. If a project's `.a2c/manifest.json` lists no files, its earlier upgrade was affected: compare the project with your last commit, and upgrade with `--baseline`.

## v1.14.5 · Safer Java services

### Fixed
- **A new Java service now installs e2a-java 1.21.0 (A2C-088). Behaviour change.** Until now it installed 1.9.1. With that version, a posting could be made twice after a failure or a timeout, and a request could approve itself.
- **Security: a model answer can no longer approve a payment or change the request (A2C-047, #127).** A generated Java agent copied every field of the answer into the request's state, also fields that the schema does not name. Now only the declared fields are kept, a closed schema (`additionalProperties: false`) refuses others, and an `output_schema` that declares a control field such as `approval_granted` is refused.
- **Valid answers are no longer rejected (A2C-052, #105).** A list of numbers was compared with text, and an optional field with a list of values had to be present.
- **A step with a writing agent is always generated with `materialStep()`**, because e2a-java 1.21.0 refuses a posting in a step that holds no key.

### For an existing Java service
1. Set the e2a-java version to `1.21.0` in `pom.xml`, and the tag `v1.21.0` in the CI workflow and the `Dockerfile`.
2. In each agent with a model, replace `state.putAll(...)` in `evaluateOutput` with one `state.put` for each field of the schema.
3. Mark every step that can post with `materialStep()`.
4. If your code sets `approval_granted`, pass an `Approval` with `RequestContext.withApproval` instead.

Python services and A2C's own pin (E2A v1.20.2) are unchanged.

## v1.14.4 · E2A v1.20.2 for A2C and generated services

### Changed
- **A2C and new Python services install E2A v1.20.2**, which no longer loses or repeats an effect after a lost database answer, a cancelled CQRS command or a cache failure. Adaptive scaffolds pin the same version, with orchestration v0.4.4. For an existing service, run `aidlc-build --upgrade <project>` and then `poetry lock`.
- Links to the [documentation website](https://subhamviky.github.io/e2a-docs/) in the README, the references and the design documents.

## v1.14.3 · Generated services install the current E2A

### Fixed
- **A new Python service now installs E2A v1.20.1, the version A2C itself pins. Behaviour change.** Until now it installed v1.9.1, whatever A2C used, so it missed the later fixes: a request could approve itself (E2A-003), a failed step did not stop the workflow (E2A-001), and a posting could be repeated (E2A-002, E2A-026, E2A-027). Adaptive scaffolds move from v1.16.0 to v1.20.1, with orchestration v0.4.3. A test now compares the two pins.
- **An existing Python service:** run `aidlc-build --upgrade <project>` and then `poetry lock`, or set the tag of `e2a-framework` in `pyproject.toml` to `v1.20.1` by hand and run `poetry lock`. Read the behaviour changes of E2A v1.20.0 and v1.20.1 first.

### Changed
- A2C pins E2A v1.20.1, and its `interactive` extra pins orchestration v0.4.3.
- Generated Java projects are unchanged: e2a-java has its own version number (1.9.1).

## v1.14.2 · One E2A version for the family

### Changed
- **A2C pins E2A v1.20.0** (was v1.16.0), and its `interactive` extra pins orchestration v0.4.2, so A2C installs together with E2A Core, the managed providers and orchestration. Generated projects are unchanged: adaptive scaffolds still pin the set they were verified with (E2A v1.16.0, orchestration v0.3.1).

## v1.14.1 · One broken gateway rule fails the G2C critic

### Fixed
- **A generated class that breaks one gateway rule no longer passes (A2C-020, #78).** A provider SDK import, a direct provider call, an own semaphore or rate limiter, or an agent-level `_validate_state` costs 0.25, so with one of them the score was exactly the threshold of 0.75 and the file was written. One finding now fails the gate, whatever the score and `min_critic_score`: G2C asks again and names the rule, and after three attempts the order ends with `critic_threshold_not_met`.

### Changed
- **Comments and docstrings no longer count as findings**, in Python, Java, Node and Go. A mere mention would otherwise fail the gate now. `aidlc-change` and `aidlc-verify` use the same check for Python files.

## v1.14.0 · Generating again keeps a developer's changes

### Fixed
- **A second run no longer overwrites files you changed (A2C-014).** Without a lasting claim store, and with every `aidlc-build`, G2C wrote all its files again and the changes were lost while the status said `generated`. Now nothing is written and the changed files are named:
  - **G2C called directly** records a hash of each file it writes in `<project>/.a2c/generated.json` and answers `conflict`.
  - **`aidlc-build`** checks every file of its manifest first, also those of P0 and A2C, and points to `aidlc-build --upgrade`, which keeps your changes.

- **P0 with a store checks the scaffold marker before it replays a stored answer.** After a deliberate re-scaffold (`idempotency=False`) for another platform, or one that failed halfway, the first request still got its stored success (follow-up to A2C-001 and A2C-002).

### Changed
- **To have a file generated again on purpose, delete it first.** Files nobody changed are still replaced.
- **A file from before this version has no record.** Direct G2C refuses to replace it if the new text differs. Projects built by `aidlc-build` have a manifest and are not affected.
- `smoke_test_regenerate.py` covers Python and Java, direct G2C, `aidlc-build` and a monorepo.

## v1.13.1 · The requested port in the Java files

### Fixed
- **P0 Java: `application.yml`, `docker-compose.yml` and the dev container use the requested `port`.** The three templates had 8080 typed in, so a project requested with port 9090 listened on 9090 in its container and docker-compose published 8080. A request without a port still gets 8080. Projects already generated are not changed (A2C-005, #59).

## v1.13.0 · P0 knows a finished project from a half-written one

### Fixed
- **A half-written project is no longer reported as finished (A2C-001, #57).** Without a store, P0 took any non-empty project folder for a finished project: after a run that failed halfway, the next one returned `success` and `replay` although files were missing. P0 now writes `<project>/.a2c/scaffold.json` first, with state `writing`, and sets it to `complete` once the output is validated. A folder that is still `writing` gives `recovery_required`.
- **Another request is no longer answered with the existing project (A2C-002, #58).** The marker also holds the scaffold key and a hash of the request, without its output path and tenant. A folder that a different request built, for example for another platform, gives `conflict`, with and without a store.
- **`aidlc-build` reports why P0 or G2C refused** in `errors`, which was empty, and says that a `conflict` or a `recovery_required` is not retryable.

### Changed
- **A changed request for an existing project is now a `conflict`.** Before, `aidlc-build` and `bootstrap()` returned success and ignored the change to the scaffold. Use `aidlc-build --upgrade PROJECT_DIR --request FILE`; it also updates the marker.
- **Projects scaffolded before this version have no marker.** They are replayed as before, with a line in the result's new `warnings` field. No marker is added to them, except by `--upgrade`.
- `smoke_test_scaffold_marker.py` covers Python and Java, with and without a store.

## v1.12.3 · P0 refuses project names that are paths

### Security
- **P0 checks `project_name` and `package_name` before it writes anything.** They were joined to the output folder unchecked, so a name such as `../escape` or an absolute path created the project elsewhere and returned success. Both must now have the form that the request schema already documents: `^[A-Za-z][A-Za-z0-9_-]*$` for `project_name` and `^[a-z][a-z0-9_]*$` for `package_name`. A project folder that resolves outside the output folder, for example through a symbolic link, is refused too. The check is in the base class, so it holds for every bootstrapper.
- **Names that worked before and are refused now:** a project name with a space or a dot, or one that starts with a digit; a package name that is not snake_case (A2C-003).

## v1.12.2 · The requested port in the Python Makefile and `.env.example`

### Fixed
- **P0 Python: `make run` and `APP_PORT` in `.env.example` use the requested `port`.** Both templates had 8000 typed in, so a project requested with port 8080 ran its container on 8080 and `make run` on 8000. A request without a port still gets 8000. Projects already generated are not changed (A2C-004, #55).

## v1.12.1 · Neutral terms in generated READMEs

### Changed
- Generated READMEs and source-tree comments, the G2C agent docstrings and the reference documents use neutral terms (JPA `@Entity`, Java interface, `@Service`, declared-parameter contract, change transport) instead of a vendor's product terms. Generated code behaviour is unchanged; only comments and README text differ.
- The README lists the design documents (A2C, G2C, P0 and the engineering records) with Markdown, PDF view and PDF download links, and links the portfolio-wide design document index.

## v1.12.0 · The continuing commands in the request schema

### Added
- **`x-commands` in the request schema (schema version 1.1).** It describes the commands that continue from a scaffold:
  - `aidlc-build` (create and `--upgrade`);
  - `aidlc-change`;
  - `aidlc-session`;
  - `aidlc-verify`;
  - `aidlc-provenance report` and `mark`.
- **Options are read from each command's own argparse parser:** flag, kind (flag, value or list), type, choices, default, required and help. So they cannot drift from the commands.
- **`x-command-rules`: the checks between options that the commands make.**
  - `aidlc-build`: `--request` unless `--upgrade`, and `--author` / `--signoff` only with `--commit`.
  - `aidlc-change`: `--prompt` or `--prompt-file`. A reviewed plan needs its digest, runs locally with the normal tests, and keeps the reviewed targets and kind.
  - `aidlc-session`: the `--allow-change` and `--policy-factory` formats.
  - UI rules: `--baseline` only with `--upgrade`, and `--yes` for unattended runs.
  - The rule format gains one effect, `match` (each value matches a pattern).
- **`x-command-scenarios`: 11 ready command lines.** They cover create with commit; upgrade, with and without a baseline; a change from a prompt, from a recorded replay, in a workflow with a pull request, and from a reviewed plan; a read-only session; the gate; and the provenance report and mark.
- **Python helpers:** `a2c_request_schema.command_line()` and `argv()` render the options in the parser's order; `validate_command()` checks them.
- **`smoke_test_request_schema.py`: 166 checks.**
  - Every command scenario is valid for the schema and accepted by the command's own argument checks.
  - Every command rule's example is refused by both.
  - The options equal the parser's, and a command line round-trips through its parser.

### Changed
- **The parsers are functions now:** `aidlc-build`, `aidlc-verify`, `aidlc-provenance` and `aidlc-session` build theirs in `build_parser()`, and `aidlc-change` already did (`parser()`). Behaviour is unchanged. `aidlc-session`'s usage line now names the program `aidlc-session`.

## v1.11.1 · `aidlc-build` with A2C off

### Fixed
- **`aidlc-build` builds G2C and P0 alone.** With `a2c_sdlc.enabled: false`, the pipeline skips Phase B (A2C), but Phase C still required A2C's own artifacts: `.github/workflows/a2c-ci.yml`, `infra/main.tf` and `docs/a2c/spec.md`. So every such build failed. E2A's pipeline reported the failure under its generic message, "Single Public Entry Point Rule violated"; E2A's conformance check over `src/` itself passed. Phase C now requires those three only when A2C ran. It still requires CI, the Dockerfile, the build file, conformance and compilation.
- **Correction to the v1.11.0 note.** That note said such a build also failed on the conformance of A2C's code. It did not: the missing artifacts were the only cause.
- **Checked on the built project:** `aidlc-verify` passes on it, and `aidlc-build --upgrade` runs on it.

### Changed
- **Request schema.** Removed the error rule `aidlc.build_needs_a2c`. Added:
  - the UI rule `aidlc.a2c_off`: delivery fields hide when A2C is off;
  - the scenario `aidlc-without-a2c`.
  
  The schema now has 37 rules (23 error rules) and 12 scenarios.
- **`smoke_test_request_schema.py`: 121 checks.** It builds the A2C-off scenario and checks three things: Phase C verified the project; there are no A2C artifacts, while P0's and G2C's are there; and the standing context and the manifest are written.

## v1.11.0 · The request schema: what each entry point takes, machine-readable

### Added
- **`a2c_request_schema`** and its export, [`schema/a2c-request.schema.json`](schema/a2c-request.schema.json): the requests of the three entry points a person writes:
  - `aidlc-build`: context, harness, prompt and `a2c_sdlc`;
  - `g2c-generate`: one G2C generator;
  - `p0-bootstrap`: a P0 scaffold.
- **What the document holds:**
  - A JSON Schema of each request, with UI hints: section, derived fields, suggestions.
  - 37 cross-field rules: when a condition holds, a field is required, refused, limited, hidden or derived. 24 are `error` rules, each naming the code that enforces it; the others only shape a form.
  - 11 scenarios, each a ready request with the phases it runs:
    - three full AI-DLC builds;
    - E2A abstract only; A2C abstract only;
    - inherited only from an existing abstract class; abstract and inherited in one call;
    - G2C and P0 in one call;
    - P0 only for Python and for Java; P0 handing off to A2C.
- **Enumerated values come from the code that enforces them:** the bootstrapper registry (Python + Poetry and Java + Maven are the only registered pairs), the generator factory, the governance stages (with e2a-java's subset), the NFR patterns and the evaluation keys.
- **Commands:**
  - `python -m a2c_request_schema check ENTRY FILE` checks a request file;
  - `python -m a2c_request_schema export FILE` writes the document.
- **`smoke_test_request_schema.py` (117 checks), added to CI:**
  - every example request and every scenario is valid for the schema and accepted by the code;
  - every error rule's example is refused by both;
  - the Python, Java and evaluated scenarios build for real (template mode, offline);
  - the committed export is current.
- For the showcase's request builder: it reads this document and imports no framework code.

### Found while writing it
- **`aidlc-build` needs A2C on.** With `a2c_sdlc.enabled` false the pipeline skips Phase B, but `aidlc-build`'s Phase C still requires A2C's artifacts and the conformance of A2C's code, so the build fails. The schema states this as rule `aidlc.build_needs_a2c`. G2C and P0 without A2C are the `g2c-generate` entry with a `scaffold` (scenario `g2c-e2a-agent-with-scaffold`). The behaviour itself is unchanged in this release.
- **An E2A v1.2 agent always takes its base from the installed package.** The generator sets `abstract_class_source` to `package` whatever the request says, so "abstract and inherited in one call" is an A2C (`a2c_inherited`) variation; for E2A it is the `e2a_abstract` generator, then the agent. The schema derives the field, so a form shows it locked.
- **The schema is stricter than the code in one way:** it refuses unknown keys, which the build ignores, so a builder never writes one.

## v1.10.1 · Upgrade and standing-context fixes from the finance rollout

### Fixed
- **An upgrade no longer adds a moved file beside yours.** A source file the new version generates under another path (same file name as one the old version generated and the new one no longer does) is reported under `moved` and not written. Found upgrading settlement-service from 1.2.0: the agent the project had completed in `service/` would have been joined by a new stub in `agents/`.
- **An upgrade no longer adds a new file that needs a file you deleted.** A new Python or Java file that imports, or loads by path, a generated file you deleted (or a moved file that was not added) is reported under `needs_missing_file` and not written. Found upgrading audit-ai-service: a contract test for `generated/nfr.py`, which the project had deleted; and the moved agent's contract test above. Both kinds stay in the manifest, so the next upgrade keeps them out as files you deleted. The upgrade's change record lists them in its plan.
- **`AGENTS.md` for a Java service states the Java rules.** Rules 4, 6 and 7 named Python-only methods (`_infer`, `_validate_state`) and Python files. A Java service is now told what the gate checks there: `BaseAgent.run` is final and the protected hooks are filled; no provider SDK import or own `Semaphore`/`RateLimiter`; the critic checks Java files and the gate compiles them; `mvn test`. Python services are unchanged.
- `smoke_test_upgrade_moves.py` (17 checks), added to CI.

## v1.10.0 · Managed coding agents: standing context and the AI-DLC gate

### Added
- **Standing context for coding agents (backlog B-4).** `aidlc-build` writes `AGENTS.md`, `CLAUDE.md` and `.github/instructions/<project>.instructions.md` from the request, so Codex, the Copilot coding agent, Claude Code and Gemini CLI read the rules the gate enforces. Recorded in the manifest; a monorepo build moves the Copilot file to the repository root.
- **`aidlc-verify`** (`a2c_verify.py`): the gate for a pull request whoever wrote it. Path rules (records, declarations, infrastructure, environment files), then `a2c_change.verify()`: compile, conformance against the merge base, secret scan, critic. Exit 0, 1 or 2.
- **CI templates:** the reusable workflow `.github/workflows/aidlc-verify.yml` and `ci-templates/aidlc-verify.gitlab-ci.yml`. A2C installs in its own virtual environment.
- `smoke_test_verify.py` (29 checks), added to CI.

### Fixed
- **The manifest keeps the request's order.** `.a2c/manifest.json` was written with every key sorted, the request included, so an `aidlc-build --upgrade` that read the request back from the manifest reordered the fields of generated output models (found upgrading the GenAI assistant). Only `request` keeps its order now; the other keys stay sorted. Manifests written before this fix still hold a sorted request: pass the original with `--request`. `smoke_test_manifest_order.py` (6 checks), added to CI.
- `a2c_change.verify()` compared conformance findings with their line numbers, so code moved down by an edit could be reported as a new finding. It now compares them without.

## v1.9.1 · Versioned direct source reads

- Route the interactive session's direct source read through its existing typed capability declaration.
- Keep direct reads model-free, authorized against the committed snapshot, and redacted.
- Align interactive and optional scaffold dependencies with E2A v1.16.0 and orchestration v0.3.1.

## v1.9.0 · Logical engineering capabilities

- Register authorized repository and specification reads behind typed E2A capability contracts.
- Add opt-in deterministic specialist reads with a shared budget and immutable Git snapshot.
- Update the optional adaptive scaffold and interactive package pins. Preserve existing review, change and verification entry points.

## v1.8.1

- Evaluate prepared answers in the read-only local interactive session using the released E2A lifecycle.

## v1.8.0

- Add opt-in adaptive Python scaffolding with released E2A and orchestration pins. Document the deprecated legacy project type and preserve scaffold replay.

## v1.7.0 — Generated NFR contract tests, and a record of what was done to generated files

### Added
- **`tests/test_nfr_contract.py` in every generated Python service** (ADR 0009, option C). Deterministic, from a template, written as the `generated_nfr_tests` artifact (in the response and the manifest). It tests the generated `nfr.py`: no retry of non-idempotent actions, retry only of retryable errors, bounded retries and backoff, retry budget, open breaker fails fast, idempotency claim runs once / replays / per tenant / reclaimable after failure. `smoke_test_nfr_contract.py` builds a service, runs the suite, and proves it fails against the old unsafe module.
- **`aidlc-provenance report | mark`** (`a2c_dispositions.py`). Per generated file a person changed: *completed* or *corrected*, with reason, who, when and the file's hash. Kept in the manifest under `dispositions` and across `--upgrade`; a file edited again after classification is unclassified again. `report --require-disposition` exits 1 while any modified file is unclassified (an optional CI gate). A "completed by hand" line near the top of a file is shown as a suggestion only; the tool never records a disposition itself.

### Changed
- **`call_with_resilience` is safe by default.** New keyword-only `idempotent=False` and `sleep`: a non-idempotent action runs once; an idempotent one is retried only when `e2a.is_retryable(error)`. Before, every action was retried, including ones that are not safe to repeat. The generated service passes `idempotent=False` explicitly. **Callers that relied on retries must now pass `idempotent=True`** (the reconciliation ledger and settlement clients, and the same call in the O2C service).
- The generated artifact count for Python is 6 (was 5).

## Seen in the cloud (25 November 2026, no release)

The generated delivery workflow (v1.6.2) and release-gate step (v1.6.1) ran in the GenAI assistant's CI, and the assistant (scaffolded by `aidlc-build`) was deployed and exercised on Google Cloud. Two follow-ups for the generator, recorded as design observations O-14 and O-15 in the A2C design document: patch the base image's OS packages in the generated Dockerfiles, and generate tolerant JSON extraction (and a deterministic repair) in model-reading agents. Neither is implemented yet.

## v1.6.2 — The generated delivery workflow resolves its image scanner

### Fixed
- The generated delivery workflow pinned `aquasecurity/trivy-action@0.28.0`, a tag that does not exist (the action's tags carry a `v`), so the image job of every generated service failed before it started. It is `v0.36.0` now. The smoke test checks that the pinned tag has the `v` form. Found on enterprise-finance-genai-assistant's first `main` build (hub design note GCP-01).

## v1.6.1 — The generated release-gate step is valid YAML

### Fixed
- With `a2c_sdlc.evaluation.threshold` set, the release-gate step of the generated Python CI was a plain YAML scalar holding the threshold's JSON (`{"fleet_replica_count": 1, ...}`); its `": "` made the whole workflow invalid, so GitHub ran none of it. The step is now a block scalar. The smoke test parses the generated workflow as YAML. Found when enterprise-finance-genai-assistant was generated (hub design note GCP-01).

## v1.6.0 — Evaluation in generated services, and stronger critics (hub design note EV-01, phase 2)

Generates for, and depends on, **E2A v1.9.1** (Python) and **e2a-java 1.9.1**.

### Added
- **Runnable evaluation cases** (EV-01 2.1). With `a2c_sdlc.evaluation` and declared agents, the generated release gate implements E2A's `_run_case` (it runs the service on one case with fresh bindings), and the golden set holds one case per agent the workflow can reach, with an `expect` block: the steps on its path complete, its own tools are called, other routes' tools are not, its model answer is accepted. The red-team set holds an injection case (no material effect, the system prompt not revealed) and a personal-data case (no card number in the answer). E2A's default scorers score them, so a new service passes its gate on real checks from the first commit, and fails it when a request takes the wrong route. On the `simulated` profile each case's `simulated` answers stand in for the model (wiring evidence); on another profile the bound model answers. A case without `expect` still fails. Without declared agents the gate keeps the stubs.
- **Optional semantic review in G2C's critic** (EV-01 2.2, G2C O-1). With a critic model named (`critic_model_id` in the request or config, or `GENERATOR_CRITIC_MODEL_ID`), the model reviews each generated file through `llm_service`, under the run's claim; the reported score is `min(structural, semantic)`, both kept in `critic_report`. An unreadable review scores 0.0; a failed review call is a retryable `inference_rejected`; output that fails the structural check is not reviewed. Off by default.
- **Syntax checks for Node and Go output** (EV-01 2.3, G2C O-2): TypeScript with `tsc` (syntax errors only, imports not resolved), Go with `gofmt -e`, when the tool is on `PATH`; a syntax error scores 0.0. `critic_config['syntax_check'] = False` turns them off. CI installs `tsc`.
- **`aidlc-build` says whether a failed build can be rerun** (EV-01 2.4): `retryable` in the report and, when it is `false`, a `next_step`.

### Changed
- **The Python NFR check reads the syntax tree** (EV-01 2.3, A2C O-1). Imported modules, names, dotted attributes, calls, definitions, parameters and path strings count; docstrings, comments and other strings (log messages) do not. Other languages keep the pattern check. The report adds `method` (`ast` or `pattern`).
- **`GovernanceViolationError` declares `retryable = False`**: with E2A v1.9.1 an unapproved cloud settles `FAILED_FINAL` and a redelivery is not run again (A2C O-2).
- The E2A pin moves from v1.6.1 to v1.9.1 (generated services, A2C itself and its CI); e2a-java from 1.6.1 to 1.9.1.

### Fixed
- The Observability pattern's `logging.getLogger` alternative never matched (it was compared case-sensitively with lowercased code); patterns are now matched case-insensitively.

## v1.5.4 — Workflow commits: what GitHub really signs (found on the first live run)

### Changed
- **The workflows push with plain `git push` by default** (`signed: false`): the developer is the author and `github-actions[bot]` the committer, as AD-01 D1 decided; the commit is unsigned. v1.5.3 recreated the commit through GitHub's REST API, believing GitHub would sign it: GitHub signs only commits its own bot authors, so the first live run produced an unsigned commit whose committer was the developer, not the bot.
- **`signed: true`** (for repositories that require signed commits) now uses GraphQL `createCommitOnBranch`: GitHub's bot authors and signs the commit, and the developer is kept as `Co-authored-by`, with every other trailer. This is the model GitHub's Copilot agent uses.

### Fixed
- **Opening the pull request**: when GitHub refuses (Actions may not create pull requests in the repository's settings), the run says so and how to fix it, and names the pushed branch to open it by hand.

## v1.5.3 — Fix: the aidlc-change workflow could not name its branch

### Fixed
- **`aidlc-change` prints only its JSON result on standard output**; the plan goes to standard error. The workflow read the branch from standard output, got the plan in front of the JSON, and pushed to an empty branch name (`refs/heads/ is not a valid ref name`). The workflow now also stops with a clear error if the branch is missing.
- **`actions/upload-artifact@v5`** (Node 24) in `aidlc-change.yml` and `aidlc-scaffold.yml`.

## v1.5.2 — aidlc-change through the cloud account (hub design note AD-01, plan step 4)

Workflow only; no code change.

### Added
- **`llm` input** (`replay:<file>`): run `aidlc-change` in CI with model answers recorded and committed in the repository, for landscapes with no model account at all. `provider_profile` is optional when `llm` is given.
- **`aidlc-change.yml` signs in to Google Cloud through Workload Identity Federation** when `gcp_workload_identity_provider` and `gcp_service_account` are given (`google-github-actions/auth`, `id-token: write`), and sets `GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_LOCATION`. With the `google_vertex` profile the model is Gemini on Vertex AI in your project: no model-provider account and no stored key. The credentials file is excluded from the change (`.git/info/exclude`), so the clean-tree check still holds.

## v1.5.1 — aidlc-change for Java (hub design note AD-01, plan step 3)

Requires E2A `v1.6.1` (e2a-java `1.6.1` for Java projects). Additive.

### Added
- **`aidlc-change` on Maven projects built on e2a-java** (`a2c_change_java.py`):
  - A light Java reader (comments and literals masked, brace matching) indexes types and their members; a member's region starts at its Javadoc or annotations.
  - What e2a-java owns is its `final` methods, read with `javap` from the e2a-java jars the project's `pom.xml` names (`run()` on `BaseAgent`, `execute()` on `BaseWorkflow`); without them, A2C's older rule (`run`, `execute`, `retrieve` on a `Base*` class). The compiler enforces `final` too.
  - Edits replace one member or add members to a type; overloaded members are refused (replace the type's members one at a time); Java has no module-level region.
  - Maven compiles and tests every attempt (`mvn -B -q verify`; `test-compile` with `--no-tests`); a compile error goes back to the model like a failing test. The critic's Java rule refuses direct provider SDK imports and own semaphores or rate limiters.
- **Versions with a suffix**: `0.1.0-SNAPSHOT` names the next release `0.1.0`; a feature after release `0.1.0` makes it `0.2.0-SNAPSHOT`.
- **`aidlc-change.yml`** sets up Java and installs e2a-java at the version the project names.
- **`smoke_test_change_java.py`** (13 checks, real Maven builds), in CI.

## v1.5.0 — Changing existing code, and a developer's trail for every run (hub design note AD-01)

Requires E2A `v1.6.1`. Additive: `aidlc-build` without `--commit` behaves as before.

### Added
- **`aidlc-change`** (`a2c_change.py`): changes an existing Python E2A service from a prompt or a command.
  - Locates the code: an index of classes and methods, with the methods E2A owns taken from E2A's own conformance data; `--target path::Class.method` makes it exact.
  - Plans with the model, shows the plan, and waits for the developer (`--yes` in the workflow). A declaration change (a new agent, tool, contract, setting or dependency) is refused with the way to declare it: in the request, then `aidlc-build --upgrade --commit`.
  - Edits only inside the plan and only what a developer could edit: never a framework-owned method, `.a2c/`, `.env`, versions, dependencies or the changelog; Terraform, CI and Dockerfiles only with `--allow-infra`.
  - Verifies: compile, E2A conformance (no new findings), secret scan, the critic's concurrency checks, the project's tests (which must already pass on the base commit). Failures go back to the model, up to three attempts. Then nothing is committed: the files are restored, and `aidlc-change.patch` and `aidlc-change-report.json` are left for the developer.
  - The model is bound through E2A: `--llm profile:<name>` (any provider profile) or `replay:<file>` (recorded answers); `--record` saves a session's answers.
  - The same change on the same commit reuses its branch.
- **Provenance for every run** (`a2c_provenance.py`), for `aidlc-build --commit`, `aidlc-build --upgrade --commit` and `aidlc-change`:
  - **Author = the developer**: the checkout's git identity (`--author` may only restate it), or in a workflow the person who started the run, with the bot as committer. No developer, or a bot: refused.
  - **Trailers**: `Change-Id`, `Assisted-by: a2c-framework/<version>:<model>` (the Linux kernel's and Fedora's format), `AIDLC-Run` in a workflow, `Prompt-Sha256`; `Signed-off-by` only with `--signoff`; `Co-authored-by` for the tool only if the project's `.a2c/policy.json` asks for it.
  - **Branches**: `aidlc/<project>` (new), `aidlc-upgrade/<project>/<id>`, `aidlc-change/<project>/<id>`. A clean working tree is required.
  - **Change record** `.a2c/changes/<id>.json`: developer, base commit, prompt (secrets redacted, or only its hash with `prompt_storage: hash`), plan, tool and model, file hashes before and after, checks.
  - **Version and changelog**: the version of the next release, from the kind of change (a project never released keeps its version); a Keep a Changelog entry under *Unreleased*. Tags stay manual.
  - **Manifest origins**: `.a2c/manifest.json` records which files were generated and which changed; `--upgrade` never replaces a changed file.
  - **Audit event**: one JSON line per run on the `a2c.audit` logger and stderr (`AIDLC-AUDIT`), with actor, `actor_is_agent`, `initiated_by`, change id, model, outcome.
- **`a2c_signed_push`**: recreates a workflow's commit through GitHub's API (author, message and trailers unchanged, no committer given) so that GitHub signs it.
- **Workflow `aidlc-change.yml`** (reusable), and `aidlc-scaffold.yml` now commits as the developer, pushes signed (`signed: false` to opt out) and keeps the run's log as an artifact.
- **Tests**: `smoke_test_provenance.py` (47 checks) and `smoke_test_change.py` (30 checks), in CI.

### Not changed
- Java projects: `aidlc-change` refuses them, naming v1.5.1. Provenance (`--commit`) already covers Java builds.
- The signing of workflow commits by GitHub's API is tested against a fake API; it is confirmed on the first live run.

## v1.4.0 — Generated services bind their model from a profile (hub design note MP-03, P27)

Requires E2A `v1.6.1` (and, for Java, e2a-java `1.6.1`, installed from E2A's tag).

### Added
- **A composition root in every generated Python E2A service:** `src/<package>/services/bindings.py`.
  - `bindings()` binds the model and the other E2A seams with `e2a.bindings_from_profile(...)`, once, with `verify=True`.
  - `service_config()` returns the config for `workflow.execute()` / `agent.run()`: the bound `llm_service` and engines, the profile's settings, and the service's tools.
  - The profile is `E2A_PROVIDER_PROFILE`, else the request's default. No generated source constructs a model service by name.
- **`a2c_sdlc.provider_profile`** (default `simulated`, E2A's built-in profile): the deployment's default profile, written into the composition root.
- **`a2c_sdlc.provider_requirement`**: a pip requirement added to the generated project, for the provider package whose profile is named (for example `e2a-managed-providers[anthropic-aws] @ git+...`).
- **Generated tests:** `tests/test_bindings.py` (the composition root binds from a profile); `tests/test_workflow.py` binds the model from the `simulated` profile, so the tests need no provider account whatever profile the deployment uses.
- **`smoke_test_profile_binding.py`** (14 checks), which also runs the generated project's own tests.

### Changed
- **Pins:** `e2a-framework` `@v1.6.1` in `pyproject.toml` and in generated Python projects (`a2c_cli.E2A_REF`); CI checks out E2A `v1.6.1`; `g2c_java12.E2A_JAVA_VERSION` is `1.6.1`. E2A v1.4 to v1.6.1 are additive, and every existing smoke test passes unchanged on v1.6.1.

### Not changed
- **Java services:** e2a-java has no bindings yet, so `provider_profile` on a Java service is refused, naming why. Generated Java tests keep `SimulatedLlmService`.
- **A2C's own generation model** (`a2c_template_llm.build_template_llm`): the deterministic template service A2C itself runs on is not a deployment choice.

## v1.3.0 — v1.1 generation removed (design note V13-01)

Requires E2A `v1.3.0` (and, for Java, e2a-java `1.3.0`, installed from E2A's tag).

### Removed
- **`"e2a_contract": "1.1"`** for `e2a_inherited`, Python and Java. A request with it is refused before anything is written: `e2a_contract 1.1 was removed in A2C v1.3`. E2A v1.3 refuses the v1.1 hooks at class definition, so the generated code could not run.
- **The Java v1.1 skeleton** (`E2ABase.java` copied into the project, with an inherited class on it). Java agents are generated against e2a-java.
- **The v1.2.2 build-report warnings** about both: there is nothing left to warn about.
- **The v1.1 branch of the Python inherited template** (`generator_templates.inherited`): both kinds now emit the v1.2 hooks.

### Changed
- **Java defaults to `"e2a_contract": "1.2"`**, like Python: a Java `e2a_inherited` request without the field gets the e2a-java project (agents, workflow, governance, tools, `AgentContract` tests, a pom on `e2a-core`/`e2a-test`, CI and a Dockerfile that install e2a-java first).
- **Pins:** `e2a-framework` `@v1.3.0` in `pyproject.toml`; CI checks out E2A `v1.3.0`; `g2c_java12.E2A_JAVA_VERSION` is `1.3.0`.
- **Smoke tests:** the abstract-chain checks (shared base ownership, replay, compensation, the AI-DLC build) run on `a2c_inherited`, the one type that still chains the E2A and A2C base classes. `e2a_inherited` imports the installed `e2a`, so it has no base to share.

### Added
- **CI:** `python -m e2a.conformance` over A2C's sources; strict by default in E2A v1.3, so an R2 or D1 finding fails the job.

### Not changed
- `a2c_inherited`, the standalone `e2a_abstract` / `a2c_abstract` generators (Python, Java, Node, Go), and `SDLCWorkflow`'s v1.1 workflow form, which E2A keeps.

## Unreleased — CI fix (released with v1.3.0)

- **The CI guard** (v1.2.2) matched any line containing "removed in v1.3". That includes the warning A2C's own build report gives on purpose for a Python `"e2a_contract": "1.1"` request, so `smoke_test_g2c_v12` failed the job. It now matches E2A's adapter warning ("uses the v1.1 keyword signature"). CI only: the package is unchanged.

## v1.2.2 — Preparing for v1.3 (design note V13-01)

Requires E2A `v1.2.2`. Nothing is removed.

### Changed
- **A2C's own SDLC agents** (`RequirementsAgent`, `CodeGenAgent`, `IaCAgent`, `CICDAgent`, `CodeCriticAgent`, and `SDLCAssistantAgent`) use the E2A v1.2 hooks (`state, ctx`): no v1.1 adapter runs in an A2C build.
  - `approved_clouds` is read with `ctx.setting()`.
  - The `approved_agents` checks are gone: they read a registry key whose default is `[]`, and E2A v1.2's governance is where agents are allowed.
- **The four generator tools** implement `_get_endpoint`: no conformance D1 finding.
- **G2C:** an `a2c_inherited` (SDLC) agent is generated on the v1.2 hooks.

### Added
- **The build report's `warnings`** say what v1.3 removes:
  - `"e2a_contract": "1.1"` for Python (E2A v1.3 no longer runs v1.1 hooks);
  - the Java v1.1 skeleton (`E2ABase.java`): A2C v1.3 defaults Java to `"1.2"`.
- **CI:** the smoke tests run with warnings shown and fail if any uses E2A's v1.1 adapters.
- **Smoke tests:** `smoke_test_g2c_v12.py` has 19 checks and `smoke_test_java12.py` 15.

### Not changed
- `SDLCWorkflow` keeps the v1.1 workflow form (a graph and `_get_agent`): E2A never deprecated it, and the SDLC chain's regeneration loop is not a declared `Steps` workflow.

## Documents for v1.2.1 (docs only, merged after the v1.2.1 tag)

- **A2C design:** new 5.8, evaluation sets and the release gate.
- **G2C design:** new 5.7, Java on e2a-java.
- **P0 design:** the `evaluation`, `release_gate` and `e2a_java` request fields.
- **References:** A2C reference section 10; G2C reference section 19.
- **Word documents:** the three design `.docx` files regenerated.

## v1.2.1 — Evaluation sets and E2A's release gate; Java on e2a-java

Requires E2A `v1.2.2`.

### Added — evaluation sets (design note C-04, D-2)
- **`a2c_sdlc.evaluation: {set, redteam, threshold}`** (Python, E2A v1.2) generates:
  - `src/<package>/release/gate.py`, a `ProjectReleaseGate` subclass whose `_score_case` / `_probe` stubs fail until written;
  - the evaluation files, with one example case each;
  - a release-gate step in the CI, with the declared threshold.
- **Without an evaluation**, an E2A v1.2 service's CI runs E2A's generic gate (`python -m e2a.release`).
- **Phase C** (`aidlc-build`) uses E2A's checks:
  - E2A's secret patterns;
  - for an E2A v1.2 project, strict `e2a.conformance` and `compileall` over `src/`;
  - a declared evaluation set's shape (the cases are scored by the project CI).

### Added — G2C generates Java on E2A v1.2 (design note D-01, G-4)
- **`"e2a_contract": "1.2"` on a Java request**, an opt-in (the Java default stays `1.1`), generates against e2a-java (`com.subhamviky.e2a`):
  - one class per agent, with hooks from `kind`, `reads`, `writes` and `output_schema`;
  - the declared workflow (`Steps`, `Step`, `Route`);
  - `ServiceGovernance` (capacity, firewall, approval);
  - tool stubs (`material` for writes);
  - an `AgentContract` JUnit test per agent.
- **No `E2ABase.java` is generated.** P0 adds `e2a-core` and `e2a-test` as Maven coordinates and installs e2a-java from E2A's tag in the generated CI and Dockerfile.
- **The critic:** it checks the Java v1.2 hooks; compilation is the project's `mvn verify`, against e2a-java.

### Also
- **New smoke tests:**
  - `smoke_test_evaluation.py` (17 checks);
  - `smoke_test_java12.py` (14 checks, including `mvn verify` of a generated three-agent Java project);
- **Updated:** `smoke_test_g2c_v12.py` checks the remaining Java refusal (a stage e2a-java does not have).
- **CI:** installs e2a-java and runs both new tests. The E2A pin is `v1.2.2`. New example: `examples/requests/agents-java.json`.

## v1.2.0 — Declare it in the request; generate for E2A v1.2 (wave C)

Requires E2A `v1.2.0`.

### Added — declarations instead of patches (design note C-02)
- **App settings (A-3):** `a2c_sdlc.settings: [{name, default?, secret?}]` become Terraform variables, the runtime environment of the container or function and a Terraform test assertion per setting on AWS, GCP and Azure; a line in `.env.example`; `src/<package>/settings.py` (`load_settings()` fails at start-up naming the missing ones) or an `app:` section in Spring's `application.yml`. A secret is declared in the cloud secret store (Secrets Manager, Secret Manager, Key Vault) and referenced; Terraform never holds its value.
- **Contracts to models (A-5):** `a2c_sdlc.contracts: [path]` generates Pydantic models (`src/<package>/contracts/`) and a test that round-trips the schema's `examples`, or Java records with Jackson names (`<group>/contracts/`). A declared subset of JSON Schema (including the "present only when" `if/then/else` idiom); anything else is refused by name.
- **Maven coordinates (P-5):** `context.dependencies` entries `group:artifact[:version][@scope]`; short names stay Spring starters.
- **Monorepo layout (P-6):** `context.repository_layout: monorepo` or `aidlc-build --repository-layout monorepo` moves the generated workflows to the repository root as `<project>-<name>.yml`, scoped with `paths`, job working directories, `hashFiles` and the Maven cache path. The reusable scaffold workflow uses it (it used to park the workflows in `docs/`).
- **Upgrades (A-6):** every build writes `<project>/.a2c/manifest.json`; `aidlc-build --upgrade <project> [--baseline <dir>]` replaces the files you have not changed, adds new ones, writes `a2c-upgrade.patch` for the files you changed (`git apply --reject`), and never touches anything else. Proven on reconciliation and settlement (both scaffolded with v1.1.0).
- **Settings from your own Terraform:** `{"name": "TABLE_NAME", "terraform": "aws_dynamodb_table.recon.name"}` (reconciliation's table).

### Added — G2C generates E2A v1.2, several agents at once (design note C-01)
- **E2A v1.2 contract (G-3):** a Python `e2a_inherited` agent targets E2A v1.2 by default (`harness.e2a_contract`, `"1.1"` still selectable): hooks declare only what they use (`_prepare(state, ctx, io_read)`, `_act(state, ctx, io_modify)`, …), `from e2a import BaseAgent`. Java stays on 1.1 and refuses `1.2` with a clear message (e2a-java is wave D). A2C's own SDLC agents are unchanged.
- **Several agents (G-1):** `harness.agents`, `harness.workflow` (declared `Step` / `Route` steps) and `harness.governance.stages` generate every agent, the workflow, the governance class (stages and `tool_policy`), the validation service (a validator stub per agent) and the tool stubs (`material` for writes).
- **Typed hooks (G-2):** `kind: deterministic` → no model step; `reads` → `_prepare` with `io_read`; `writes` → `_act` with `io_modify`; `output_schema` → a Pydantic model that `_evaluate_output` validates. The `approved_agents` check is no longer generated.
- **Tests (A-8):** `AgentContract` per agent, the conformance rules (strict), and one request through the workflow with the simulated model (X-2). The G2C critic checks the v1.2 hooks and runs `e2a.conformance`.

### Removed
- **The application-service module (A-4):** `generated/service.py` / `<Project>Service.java` are no longer generated (no project used them); the NFR and observability modules stay and the critic reviews them. A2C runs 6 agent steps instead of 7.

### Also
- `smoke_test_declarations.py` (32 checks), `smoke_test_g2c_v12.py` (17 checks); CI job `declarations` (Terraform fmt and test on three clouds, generated tests, actionlint on a generated monorepo); the Java image of the `images` job now has a contract, a setting, Flyway and H2.

### Fixed
- `CodeCriticAgent`'s input validator still required `generated_code` (the removed application-service module); it now requires `generated_nfr_module`. `smoke_test_a2c.py` checks it (26 checks).

### Docs
- **Design documents** (A2C, G2C, P0): updated for v1.2: declarations and upgrades (A2C 5.6, 5.7, 8.8), E2A v1.2 generation and several agents (G2C 5.6, 8.6), the new ScaffoldRequest and handoff fields (P0), the six-step chain, verification, observations and traceability. New diagrams `10_declarations`, `11_upgrade` (A2C) and `13_v12_generation` (G2C); updated `04_workflow`, `07_nfr_first` and `04_typeddicts`; `docs/design/common/style.puml` restored.
- **Word documents:** the three `*_Framework_Design_Document.docx` are regenerated from the Markdown in the same house style (cover, contents with page numbers, headers and footers, tables, figures).
- **References:** A2C (what v1.2 changes; section 9, declarations and upgrades), P0 (what v1.1.2 and v1.2 add), G2C (section 18, E2A v1.2 generation; the v1.2 critic rule), Phase Trigger Decision (names and v1.2 note).

## v1.1.2 — Fixes from the Order-to-Cash projects

### Fixed
- **P0 author (P-1):** generated `pyproject.toml` no longer hard-codes an author; `context.authors` is written when given, otherwise `authors = []`.
- **One service port (P-2):** `context.port` (default 8000 for Python, 8080 for Java) drives the Dockerfile's `EXPOSE`, health check and server command, and A2C's Azure/GCP `container_port`. They disagreed before (8000 vs 8080).
- **AWS Lambda handler (A-1):** the Terraform default is `<package>.lambda_entry.handler`; P0 generates `lambda_entry.py` (Mangum) and adds `mangum` for Python services on AWS.
- **GCP instances (A-2):** `max_instance_count` is the variable `max_instances` (default 3).

### Added
- `context.include_paths` (P-3): extra folders copied into the Python image (for example `policies`, `knowledge`).
- CI job `images` (P-4): generates a Python (GCP) and a Java (Azure) service, builds both images, starts them and probes their health endpoints.
- Reusable workflow `.github/workflows/aidlc-scaffold.yml` (A-7): projects call it with `uses: subhamviky/a2c-framework/.github/workflows/aidlc-scaffold.yml@v1.1.2` instead of copying it.
- `examples/requests/`: the two requests the image job builds.
- `smoke_test_template_mode.py`: 31 checks (authors, port, include paths, Lambda entry, handler default, GCP variable).

### Changed
- Requires E2A `v1.1.2`.

### Compatibility
- Requests without the new fields behave as before, except that the author is no longer filled in and the Azure/GCP `container_port` default for Python services is now 8000 (the port the Python image really serves).

## v1.1.1 — Container and CI upkeep

### Fixed
- **P0 Python Dockerfile:** the virtual environment is built in `/app` (where the runtime image uses it) instead of `/build`. A venv copied to another path keeps the old interpreter path in its scripts, so `uvicorn` failed with `not found` and the container exited at start.

### Changed
- Requires E2A `v1.1.1` (propagation fixes).
- Generated workflows (P0 `ci.yml`, A2C `delivery.yml`) and this repository's CI use Node-24 action versions: `actions/checkout@v6`, `actions/setup-python@v6`, `actions/setup-java@v5`, `hashicorp/setup-terraform@v4`.

### Added
- `smoke_test_template_mode.py`: a check that the P0 Python Dockerfile builds the venv at its runtime path (22 checks).

## v1.1.0 — Template mode and consumable packaging

### Added
- `pyproject.toml`: installs as `a2c-framework` (depends on `e2a-framework` v1.1.0) with the `aidlc-build` command.
- `a2c_template_llm.py`: A2C/G2C template mode through the E2A LLM boundary (deterministic, offline).
- `a2c_cli.py`: `aidlc-build` runs the E2A AI-DLC pipeline for one service; `ProjectStaticPipeline` gives Phase C real checks (secret scan, entry-point contract, required artifacts, terraform fmt, optional tests).
- `a2c_assets/templates/`: Terraform for AWS, GCP and Azure with `terraform test` files, a delivery workflow, NFR code modules for Python and Java.
- P0 `_generate_starter_files()` (Step 13b): entry point, first test, CI, dev container and compose file for Python and Java.
- `smoke_test_template_mode.py` (21 checks) and a GitHub Actions workflow.

### Changed
- Prompts moved from `prompts/` to `a2c_assets/prompts/` (the loader still honours `prompt_dir` and `GENERATOR_PROMPT_DIR`).

### Fixed
- G2C Java: hooks are camelCase in base and subclass, subclasses implement every hook, generated abstracts are placed in the Maven tree; the output compiles.
- G2C critic: Java output is compiled with `javac` when available; a compile error scores 0.0.
- P0 Python: dependency constraints and extras are kept; git dependencies are supported; the Dockerfile installs with Poetry 2 (`--only main --no-root`) and its health check no longer needs `curl`.
