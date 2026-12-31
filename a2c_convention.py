"""coding_convention.toml: which names a project uses, and how strictly the check judges them.

    convention = load_convention(Path('reconciliation-service'))      # None without the file
    convention.render('table_by_key', name='order', key='id')          # 'orders_by_id'
    convention.render('table', name='order', language='java')          # 'orderList'

The standard is e2a-framework's docs/coding-standard.md. A file with two roles of one pattern, an unknown
placeholder, an unknown key or a pattern that makes no identifier is refused here, before anything is generated.
"""
import datetime as dt
import keyword
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional

__all__ = ['CONVENTION_FILE', 'PROFILES', 'ROLES', 'ConventionError', 'Convention', 'parse_convention', 'load_convention']

CONVENTION_FILE = 'coding_convention.toml'
LANGUAGES = ('python', 'java')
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
