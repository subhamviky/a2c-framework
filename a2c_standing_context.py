"""Standing context for coding agents, generated from the request (backlog B-4).

Managed coding agents read a project file before they change code: Codex and the GitHub Copilot
coding agent read `AGENTS.md`, Claude Code reads `CLAUDE.md`, and Copilot also reads path-specific
instructions under `.github/instructions/`. `aidlc-build` writes all three from the same request,
so each tool is told the rules that `aidlc-verify` then enforces on its pull request:

  <project>/AGENTS.md                               the rules, the service, how to verify
  <project>/CLAUDE.md                               imports AGENTS.md (one source)
  <project>/.github/instructions/<project>.instructions.md
                                                    Copilot, scoped to the project's files
                                                    (monorepo: moved to the repository root)

The files tell a tool what the gate checks. They enforce nothing themselves: `aidlc-verify` does.
A repository-level AGENTS.md or CLAUDE.md written by people is never touched; these files sit in
the service folder, and the closest file applies there.
"""
from pathlib import Path
from typing import Any, Dict, List, Optional

from a2c_convention import LANGUAGES, parse_convention

__all__ = ['write_standing_context', 'move_instructions', 'agents_md', 'RULES', 'JAVA_RULES', 'rules_for']

RULES = [
    ('Records and secrets',
     'Never edit `.a2c/` (the manifest A2C writes) or any `.env*` file. The gate fails the pull request.'),
    ('Declarations',
     'Dependencies and versions (`pyproject.toml`, `pom.xml`, lock and requirements files) come from the '
     'request. To change one, change the request and regenerate (`aidlc-build --upgrade`); a hand edit fails '
     'the gate unless a maintainer allows regeneration for this pull request.'),
    ('Infrastructure',
     'Terraform, CI files of any provider, Dockerfiles and compose files change only when a maintainer allows infrastructure '
     'changes for this pull request. The same holds for the files coding agents read (`AGENTS.md`, `CLAUDE.md`, `.claude/`, '
     '`.mcp.json`, `.codex/`, `.cursor/` and others). CI files and these files are checked in the whole repository.'),
    ('Framework-owned methods',
     'Never define or override a method E2A owns (`run`, `execute` and the sealed lifecycle). Fill the hooks '
     'the generated class declares. `e2a.conformance` reports any new finding and the gate fails.'),
    ('Secrets in code', 'No keys, tokens or private keys in any changed file. The gate scans every changed file.'),
    ('The model and its limits',
     'Call the model only through the agent\'s `_infer()`: no provider SDK import or direct provider call, no own '
     'semaphore or rate limiter (the bound `llm_service` enforces them), no agent-level `_validate_state`. The A2C '
     'critic checks every changed Python file.'),
    ('Tests stay',
     'Do not delete, skip or empty a test, and do not remove cases or expectations from `evals/`. When the pull request '
     'has fewer tests, checks or evaluation cases than before, the gate fails unless a maintainer allows it. Renaming '
     'and moving tests is fine.'),
    ('Tests', 'Run the project\'s tests before you finish. The project\'s own CI runs them on the pull request.'),
]

# v1.10.1: a Java service (e2a-java) is told the Java form of the rules on owned methods, the model and tests, the ones the gate checks there
_JAVA = {
    'Framework-owned methods':
        'Never override `run`, `execute` or `retrieve`: `BaseAgent.run` is final and E2A owns the lifecycle. Fill '
        'the protected hooks the generated agent extends (`buildMessages`, `applyPolicy`, `evaluateOutput`, '
        '`fallback`, `act`, `confirm`). The gate fails on any class that defines a method the base owns.',
    'The model and its limits':
        'Call the model only through the bound LLM service: no provider SDK import (`com.openai`, `com.anthropic`, '
        'Vertex AI, Bedrock Runtime) and no own `Semaphore` or `RateLimiter` (the LLM service enforces capacity). '
        'The A2C critic checks every changed Java file, and the gate compiles them with Maven (`mvn test-compile`) and fails when Maven is missing.',
    'Tests': 'Run `mvn test` before you finish. The project\'s own CI runs the tests on the pull request.',
}
JAVA_RULES = [(name, _JAVA.get(name, text)) for name, text in RULES]


def rules_for(runtime: str) -> list:
    return JAVA_RULES if str(runtime).lower() == 'java' else RULES


def _facts(request: Dict[str, Any]) -> Dict[str, Any]:
    ctx, harness, a2c = request.get('context', {}), request.get('harness', {}), request.get('a2c_sdlc', {})
    agents = [a.get('name') for a in harness.get('agents', []) if isinstance(a, dict) and a.get('name')]
    if not agents and harness.get('agent_name'):
        agents = [harness['agent_name']]
    prompt = request.get('prompt', {}).get('user_prompt', '').strip().split('\n')[0]
    return {'project': ctx.get('project_name', 'service'), 'runtime': ctx.get('runtime', 'python'),
            'cloud': a2c.get('target_cloud') or ctx.get('platform', ''), 'agents': agents, 'prompt': prompt,
            'nfrs': list(a2c.get('mandatory_nfrs', [])),
            'settings': [s.get('name') for s in a2c.get('settings', []) if isinstance(s, dict)]}


def _convention_lines(request: Dict[str, Any], convention: Optional[Dict[str, Any]]) -> List[str]:
    """The short form of the coding standard, with this project's names (ADR 0012); nothing without one."""
    runtime = _facts(request)['runtime']
    if not convention or runtime not in LANGUAGES:
        return []
    rules = parse_convention(convention)
    def name(role: str, noun: str = 'order', key: str = '') -> str:
        return f'`{rules.render(role, noun, key, runtime)}`'
    checked = ('aidlc-verify reports code that breaks these rules in what a pull request changes.'
               if runtime == 'python' else 'No tool checks these rules for Java.')
    return ['', '## How code is written here', '',
            'Full standard: https://github.com/subhamviky/e2a-framework/blob/main/docs/coding-standard.md. '
            f'Names for this project: `coding_convention.toml`. {checked}', '',
            '- Pass request data through parameters: `ctx` (read-only) and a typed state. Never store it on `self`.',
            '- `self` holds only what belongs to the class for its whole life: clients, stores, limits, settings, locks.',
            '- Return one result. If a method handles several items, return `data`, `failed_keys` and `messages`.',
            f'- At most {rules.max_parameters} parameters besides `self` and `ctx`. Above that, use a typed state '
            'or a frozen dataclass.',
            '- Never rename an E2A hook parameter, a state field, or a stored or public name.',
            f"- Names: keys {name('keys', key='order')}, table {name('table')}, table by key "
            f"{name('table_by_key', key='key')}, structure {name('structure')}, changed by the method "
            f"{name('changing')}, class-wide {name('class_attribute', 'limits')}, constant "
            f"{name('constant', 'max_items')}."]


def agents_md(request: Dict[str, Any], version: str, monorepo: bool = False,
              convention: Optional[Dict[str, Any]] = None) -> str:
    f = _facts(request)
    lines = [f"# {f['project']}: rules for coding agents", '',
             f'Generated by a2c-framework {version} from the request recorded in `.a2c/manifest.json`. Do not edit '
             'this file by hand: change the request and regenerate. A repository-level AGENTS.md still applies.',
             '', '## The service', '', f['prompt'] or '(no description in the request)', '',
             f"- Runtime: {f['runtime']}; cloud: {f['cloud'] or 'not set'}"]
    if f['agents']:
        lines.append(f"- E2A agents: {', '.join(f['agents'])}")
    if f['nfrs']:
        lines.append(f"- Mandatory NFRs: {', '.join(f['nfrs'])}")
    if f['settings']:
        lines.append(f"- Settings (declared in the request): {', '.join(f['settings'])}")
    lines += _convention_lines(request, convention)
    lines += ['', '## Rules the gate enforces on every pull request', '']
    lines += [f'{i}. **{name}.** {text}' for i, (name, text) in enumerate(rules_for(f['runtime']), 1)]
    lines += ['', '## Verify before you finish', '', 'Commit your work first: the gate checks commits, and stops when a changed file '
              'is not committed.', '', '```bash',
              f"aidlc-verify --project {f['project'] if monorepo else '.'} --base origin/main",
              '```', '',
              'It prints each check (paths, fewer tests, compile, conformance, secret scan, critic) and exits 1 on any failure. '
              'The same command runs in CI.', '']
    return '\n'.join(lines)


def _claude_md(project: str) -> str:
    return (f'@AGENTS.md\n\n<!-- Generated by a2c-framework for {project}: Claude Code reads this file and the '
            'import above. Change the request, not this file. -->\n')


def _instructions(request: Dict[str, Any], version: str, monorepo: bool,
                  convention: Optional[Dict[str, Any]] = None) -> str:
    project = _facts(request)['project']
    return (f'---\napplyTo: "{project + "/**" if monorepo else "**"}"\n---\n\n'
            + agents_md(request, version, monorepo, convention).replace(f'# {project}: rules for coding agents',
                                                  f'# {project}: rules for GitHub Copilot', 1))


def write_standing_context(project_root: Path, request: Dict[str, Any], version: str,
                           monorepo: bool = False, convention: Optional[Dict[str, Any]] = None) -> List[str]:
    """Write the three files into the generated project; returns their paths relative to it."""
    root = Path(project_root)
    project = _facts(request)['project']
    files = {'AGENTS.md': agents_md(request, version, monorepo, convention), 'CLAUDE.md': _claude_md(project),
             f'.github/instructions/{project}.instructions.md': _instructions(request, version, monorepo, convention)}
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    return sorted(files)


def move_instructions(output: Path, project: str) -> List[str]:
    """Monorepo: Copilot reads `.github/` at the repository root only."""
    src = Path(output) / project / '.github' / 'instructions' / f'{project}.instructions.md'
    if not src.is_file():
        return []
    dest = Path(output) / '.github' / 'instructions' / src.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(src.read_text(encoding='utf-8'), encoding='utf-8')
    src.unlink()
    for d in (src.parent, src.parent.parent):
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    return [str(dest.relative_to(output))]
