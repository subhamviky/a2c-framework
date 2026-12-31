"""coding_convention.toml: which names a project uses, and how strictly the check judges them.

    convention = load_convention(Path('reconciliation-service'))      # None without the file
    convention.render('table_by_key', name='order', key='id')          # 'orders_by_id'
    convention.render('table', name='order', language='java')          # 'orderList'

The standard is e2a-framework's docs/coding-standard.md. A file with two roles of one pattern, an unknown
placeholder, an unknown key or a pattern that makes no identifier is refused here, before anything is generated.
"""
import datetime as dt
import json
import keyword
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional

__all__ = ['CONVENTION_FILE', 'PROFILES', 'ROLES', 'NONE', 'DEFAULT_SECTION', 'ConventionError', 'Convention',
           'parse_convention', 'load_convention', 'request_section', 'convention_in_use', 'convention_toml',
           'rule_lines', 'rules_prompt']

CONVENTION_FILE = 'coding_convention.toml'
LANGUAGES = ('python', 'java')
NONE = 'none'                       # a request's opt-out, and the record of a project generated without one
DEFAULT_SECTION = {'profile': 'e2a-default'}                 # what a new project gets when the request says nothing
_SECTION = 'coding_convention'
_RECORDS = ('.a2c/manifest.json', '.a2c/scaffold.json')
ROLES = ('keys', 'table', 'table_by_key', 'structure', 'changing', 'class_attribute', 'constant')
# prefix-style names more roles than the seven; a project may set them too
EXTRA_ROLES = ('changing_table', 'output_table', 'output_structure', 'local', 'local_table', 'local_structure',
               'class_table', 'class_structure')
_DEFAULT = {'keys': '{key}_keys', 'table': '{name}_list', 'table_by_key': '{name}s_by_{key}', 'structure': '{name}',
            'changing': '{name}_draft', 'class_attribute': '_{name}', 'constant': '{NAME}'}
_PREFIX = {'keys': 'it_{key}_keys', 'table': 'it_{name}', 'table_by_key': 'it_{name}_by_{key}', 'structure': 'is_{name}',
         'changing': 'cs_{name}', 'class_attribute': 'gv_{name}', 'constant': 'GC_{NAME}', 'changing_table': 'ct_{name}',
         'output_table': 'et_{name}', 'output_structure': 'es_{name}', 'local': 'lv_{name}', 'local_table': 'lt_{name}',
         'local_structure': 'ls_{name}', 'class_table': 'gt_{name}', 'class_structure': 'gs_{name}'}
PROFILES = {'e2a-default': _DEFAULT, 'prefix-style': _PREFIX, 'custom': _DEFAULT}
_PLACEHOLDER = re.compile(r'\{([^{}]*)\}')
_PLACEHOLDERS = {'name', 'key', 'NAME'}


class ConventionError(ValueError):
    """The convention is wrong. Nothing is generated or judged with it."""


def _camel(identifier: str) -> str:
    """it_order_keys -> itOrderKeys; _limits -> limits; MAX_ITEMS stays."""
    if identifier.isupper():
        return identifier
    words = [w for w in identifier.split('_') if w]
    return words[0] + ''.join(w[:1].upper() + w[1:] for w in words[1:]) if words else identifier


@dataclass(frozen=True)
class Convention:
    profile: str
    max_parameters: int
    enforcement: str
    block_from: Optional[dt.date]
    patterns: Mapping[str, Mapping[str, str]]            # language -> role -> pattern

    def render(self, role: str, name: str = '', key: str = '', language: str = 'python') -> str:
        pattern = self.patterns[language].get(role)
        if pattern is None:
            raise ConventionError(f'the {self.profile} convention names no role {role!r}')
        text = pattern.replace('{name}', name).replace('{key}', key).replace('{NAME}', name.upper())
        return _camel(text) if language == 'java' else text

    def blocks(self, today: dt.date) -> bool:
        """Whether a finding fails the check on `today`."""
        return self.enforcement == 'block' and (self.block_from is None or today >= self.block_from)


def _table(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ConventionError(f'{where} must be a table')
    return value


def _patterns(table: Mapping[str, Any], where: str) -> dict:
    out = {}
    for role, pattern in table.items():
        if role not in ROLES + EXTRA_ROLES:
            raise ConventionError(f'{where}: unknown role {role!r} (roles: {", ".join(ROLES + EXTRA_ROLES)})')
        if not isinstance(pattern, str):
            raise ConventionError(f'{where}.{role} must be a text')
        unknown = sorted(set(_PLACEHOLDER.findall(pattern)) - _PLACEHOLDERS)
        if unknown:
            raise ConventionError(f'{where}.{role}: unknown placeholder {{{unknown[0]}}} (use {{name}}, {{key}} or {{NAME}})')
        out[role] = pattern
    return out


def parse_convention(data: Mapping[str, Any]) -> Convention:
    """The convention of a parsed file or of a request section; ConventionError when it cannot be followed."""
    data = _table(data, 'coding_convention')
    unknown = sorted(set(data) - {'profile', 'max_parameters', 'enforcement', 'block_from', 'names'})
    if unknown:
        raise ConventionError(f'unknown setting {unknown[0]!r}')
    profile = data.get('profile', 'e2a-default')
    if profile not in PROFILES:
        raise ConventionError(f'unknown profile {profile!r} (profiles: {", ".join(PROFILES)})')
    limit = data.get('max_parameters', 5)
    if type(limit) is not int or limit < 1:
        raise ConventionError('max_parameters must be a whole number of at least 1')
    enforcement = data.get('enforcement', 'warn')
    if enforcement not in ('warn', 'block'):
        raise ConventionError("enforcement must be 'warn' or 'block'")
    block_from = data.get('block_from')
    if block_from is not None and type(block_from) is not dt.date:
        try:
            block_from = dt.date.fromisoformat(block_from)
        except (TypeError, ValueError):
            raise ConventionError('block_from must be a date, for example 2027-02-01') from None
    names = _table(data.get('names', {}), 'names')
    own = _patterns({k: v for k, v in names.items() if k not in LANGUAGES}, 'names')
    patterns = {language: {**PROFILES[profile], **own,
                           **_patterns(_table(names.get(language, {}), f'names.{language}'), f'names.{language}')}
                for language in LANGUAGES}
    convention = Convention(profile, limit, enforcement, block_from, patterns)
    for language, roles in patterns.items():
        seen: dict = {}
        for role in roles:
            made = convention.render(role, 'order', 'id', language)
            if not made.isidentifier() or keyword.iskeyword(made):
                raise ConventionError(f'{language}: the {role} pattern {roles[role]!r} makes no identifier ({made!r})')
            if language == 'java' and role == 'class_attribute':
                continue                        # Java shows class-wide by scope: self._limits is the field `limits`
            if made in seen:
                raise ConventionError(f'{language}: {seen[made]} and {role} have the same pattern')
            seen[made] = role
    return convention


def load_convention(project: Path) -> Optional[Convention]:
    """The convention of the project folder, or None when it has no coding_convention.toml."""
    path = Path(project) / CONVENTION_FILE
    if not path.is_file():
        return None
    try:
        data = tomllib.loads(path.read_text(encoding='utf-8-sig'))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConventionError(f'{CONVENTION_FILE}: {error}') from None
    return parse_convention(data)


def request_section(*parts: Any) -> Optional[dict]:
    """The `coding_convention` section of a request, checked; None when no part sets it.

    `parts` are the places of one request that may hold it. ConventionError when two differ or it is invalid."""
    found = [part[_SECTION] for part in parts if isinstance(part, Mapping) and part.get(_SECTION) is not None]
    if not found:
        return None
    if any(section != found[0] for section in found[1:]):
        raise ConventionError('coding_convention is set in two places with different content')
    section = dict(_table(found[0], _SECTION))
    if section.get('profile') == NONE:
        if set(section) != {'profile'}:
            raise ConventionError('profile "none" takes no other setting')
        return section
    parse_convention(section)
    return section


def _recorded(project: Path) -> Any:
    """What the project's records say: a section, NONE for a project without one, None for a new project."""
    project = Path(project)
    for name in _RECORDS:
        try:
            record = json.loads((project / name).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        return record.get(_SECTION) or NONE
    try:                                        # the records are gone, but the project's own file still says it
        own = tomllib.loads((project / CONVENTION_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return NONE if project.is_dir() and any(project.iterdir()) else None
    return {key: value.isoformat() if isinstance(value, dt.date) else value for key, value in own.items()}


def convention_in_use(section: Optional[Mapping[str, Any]], project: Path, recorded: Any = None) -> Optional[dict]:
    """The section a build follows, or None for none: the request's, else the project's record, else the
    default for a new project. `recorded` replaces the record on disk (an upgrade builds elsewhere)."""
    if section is None:
        record = recorded if recorded is not None else _recorded(project)
        section = DEFAULT_SECTION if record is None else None if record == NONE else record
    if section is None or section.get('profile') == NONE:
        return None
    parse_convention(section)
    return dict(section)


def _toml(value: Any) -> str:
    if isinstance(value, dt.date):
        return value.isoformat()
    return json.dumps(value)                    # texts and whole numbers are written alike in TOML


def convention_toml(section: Mapping[str, Any]) -> str:
    """coding_convention.toml for a section."""
    convention = parse_convention(section)
    lines = ['# The names and limits of this project: aidlc-verify and aidlc-convention judge changed Python code by them.',
             f'profile = {_toml(convention.profile)}', f'max_parameters = {convention.max_parameters}',
             f'enforcement = {_toml(convention.enforcement)}']
    if convention.block_from:
        lines.append(f'block_from = {_toml(convention.block_from)}')
    names = section.get('names') or {}
    own = {role: pattern for role, pattern in names.items() if role not in LANGUAGES}
    for header, table in [('names', own)] + [(f'names.{language}', names.get(language) or {}) for language in LANGUAGES]:
        if table:
            lines += ['', f'[{header}]'] + [f'{role} = {_toml(pattern)}' for role, pattern in table.items()]
    return '\n'.join(lines) + '\n'


def rule_lines(convention: Convention, language: str) -> list:
    """The rules of the standard with this project's names, as AGENTS.md and the model prompts state them.
    A fixed text: of the request only the parsed limit and names reach it, and each name is an identifier."""
    def name(role: str, noun: str = 'order', key: str = '') -> str:
        return f'`{convention.render(role, noun, key, language)}`'
    return ['- Pass request data through parameters: `ctx` (read-only) and a typed state. Never store it on `self`.',
            '- `self` holds only what belongs to the class for its whole life: clients, stores, limits, settings, locks.',
            '- Return one result. If a method handles several items, return `data`, `failed_keys` and `messages`.',
            f'- At most {convention.max_parameters} parameters besides `self` and `ctx`. Above that, use a typed state '
            'or a frozen dataclass.',
            '- Never rename an E2A hook parameter, a state field, or a stored or public name.',
            f"- Names: keys {name('keys', key='order')}, table {name('table')}, table by key "
            f"{name('table_by_key', key='key')}, structure {name('structure')}, changed by the method "
            f"{name('changing')}, class-wide {name('class_attribute', 'limits')}, constant "
            f"{name('constant', 'max_items')}."]


def rules_prompt(section: Optional[Mapping[str, Any]], language: str = 'python') -> str:
    """What a model is told before it writes code: nothing without a convention, and nothing for a language
    the standard does not cover."""
    if not section or section.get('profile') == NONE or language not in LANGUAGES:
        return ''
    lines = rule_lines(parse_convention(section), language)
    types = '\n- Give every parameter and result of a function a type.' if language == 'python' else ''
    return 'How code is written here:\n' + '\n'.join(lines) + types
