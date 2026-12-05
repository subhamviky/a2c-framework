# Skills

Portable, read-only skills about design and delivery with A2C. Each skill is a folder with a `SKILL.md`
(the [Agent Skills format](https://agentskills.io/specification): `name`, `description`, then instructions).

| Skill | Use it to | Output |
|---|---|---|
| [`decide-abstraction-boundary`](decide-abstraction-boundary/SKILL.md) | decide whether to abstract, what the abstraction owns, what stays local or becomes configuration | a keep-local, extract or configure decision with a contract and migration plan |
| [`architecture-to-implementation`](architecture-to-implementation/SKILL.md) | turn requirements into an implementation plan that fits the generators | requirement trace, boundaries, contracts, validation plan, rollout |

Related skills in other repositories: [`design-governed-agent` and `design-replay-safe-execution`](https://github.com/subhamviky/e2a-framework/tree/main/skills).

## What a skill is and is not here
- A skill is **procedural knowledge** for an agent or an engineer: when to apply it, the steps, what to refuse, where authority lives.
- It is **not** a control. Conformance checks, generated contract tests, the release gate and the services' own tests stay in code. A skill cannot make an instruction non-bypassable.
- These skills are advisory: they plan and review, and never generate, deploy or act. They hold no credentials, call no services and ship no scripts.

## Evidence labels
Each skill states its evidence kind. All are currently **proposed skill behaviour (unvalidated)**: an initial activation check has been run and is recorded in [EVALUATION.md](EVALUATION.md); the quality of the advice has not been validated.

## Install on Claude Code
Claude Code reads skills from `.claude/skills/<name>/SKILL.md` (project) or `~/.claude/skills/<name>/SKILL.md` (personal), not from a repository-root `skills/` folder. Keep this folder as the single source and link it:

```bash
mkdir -p ~/.claude/skills
for d in skills/*/; do ln -sfn "$(pwd)/$d" ~/.claude/skills/"$(basename "$d")"; done
```

## Checks
`python tools/validate_skills.py` verifies structure only (metadata, required sections, resolving links and anchors, no secrets, no copied amounts). `smoke_test_skills.py` runs it in CI. It does not show that an agent activates or follows a skill.

## Evaluation

Activation results from a first matrix run (n=1, one host and model) are in [EVALUATION.md](EVALUATION.md). Answer quality is still unvalidated.
