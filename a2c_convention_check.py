"""aidlc-convention: do the functions a branch changed follow the project's coding convention?

    aidlc-convention --project reconciliation-service --base origin/main [--report out.json]

It reports, only for functions that differ from the merge base with --base:

  state       request data stored on `self` outside a constructor
  parameters  more than max_parameters, not counting `self` and `ctx`
  types       a parameter or result without a type
  names       a single letter or a generic name, a prefix or ending of another role, and in the prefix-style and
              custom profiles a list, dict or record parameter that does not match its pattern
  exemption   an exemption comment without a reason

An exemption is a comment on or above the `def` line: `# convention: allow <reason>`.
Without coding_convention.toml in the project folder nothing is checked. Test files are not checked. Python only:
Java is not checked yet. aidlc-verify runs the same check. Exit status 0 when the check passes (with
enforcement "warn" also with findings), 1 when it blocks, 2 when it cannot run (for example, no merge base).
"""
import argparse
import ast
import datetime as dt
import functools
import importlib
import inspect
import io
import json
import pkgutil
import re
import subprocess
import sys
import tokenize
from pathlib import Path
from typing import Dict, Iterator, List, Mapping, NamedTuple, Optional, Set, Tuple

from a2c_convention import CONVENTION_FILE, Convention, ConventionError, load_convention

__all__ = ['CheckError', 'check_sources', 'check_generated', 'check_branch', 'project_classes', 'main']

GENERIC = frozenset({'data', 'raw', 'value', 'item', 'items', 'row', 'rows', 'result', 'obj', 'tmp'})
TEST_FILE = re.compile(r'(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$|conftest\.py$|smoke_test[^/]*\.py$|\.a2c/)')
_EXEMPTION = re.compile(r'#\s*convention:\s*allow\b[\s:-]*(.*)')
_ROUTES = frozenset({'get', 'post', 'put', 'delete', 'patch', 'head', 'options', 'websocket', 'middleware',
                     'exception_handler', 'on_event', 'tool', 'command', 'fixture'})
_CONSTRUCTORS = frozenset({'__init__', '__post_init__', '__new__', '__set_name__', '__enter__', '__setstate__'})
_LISTS = frozenset({'list', 'List', 'Sequence', 'tuple', 'Tuple', 'set', 'Set', 'frozenset', 'Iterable', 'Collection'})
_DICTS = frozenset({'dict', 'Dict', 'Mapping', 'MutableMapping', 'defaultdict', 'OrderedDict'})
_SCALARS = frozenset({'str', 'int', 'float', 'bool', 'bytes', 'Decimal', 'date', 'datetime'})
_RECORDS = frozenset({'BaseModel', 'TypedDict', 'NamedTuple'})
_ROLES_OF = {'keys': ('keys', 'table', 'changing_table', 'output_table'), 'list': ('table', 'changing_table', 'output_table'),
             'dict': ('table_by_key', 'structure', 'changing', 'output_structure'),
             'record': ('structure', 'changing', 'output_structure'), 'scalar': ()}


class CheckError(RuntimeError):
    """The check cannot run."""


class Function(NamedTuple):
    name: str                           # Class.method or function
    node: ast.AST
    bases: Tuple[str, ...]              # of the class it is a method of
    method: bool                        # its first parameter is the instance or the class


class ClassInfo(NamedTuple):
    bases: Tuple[str, ...]
    record: bool                        # a dataclass, TypedDict, NamedTuple or pydantic model


def _last(node: ast.AST) -> str:
    if isinstance(node, (ast.Call, ast.Subscript)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ''


def project_classes(sources: Mapping[str, str]) -> Dict[str, ClassInfo]:
    """{class name: what the checks need to know} over the Python files of a project."""
    out: Dict[str, ClassInfo] = {}
    for text in sources.values():
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                bases = tuple(_last(b) for b in node.bases)
                record = bool(_RECORDS & set(bases)) or any(_last(d) == 'dataclass' for d in node.decorator_list)
                out[node.name] = ClassInfo(bases, record)
    return out


@functools.lru_cache(maxsize=1)
def _framework_members() -> Dict[str, Set[str]]:
    """{E2A class name: its method names}: a method that E2A names keeps E2A's signature."""
    import e2a
    out: Dict[str, Set[str]] = {}
    for info in pkgutil.walk_packages(e2a.__path__, 'e2a.'):
        try:
            module = importlib.import_module(info.name)
        except Exception:                              # an optional dependency is not installed
            continue
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__.startswith('e2a'):
                out[name] = {m for m in dir(cls) if callable(getattr(cls, m, None))}
    return out


def _inherited(bases: Tuple[str, ...], classes: Mapping[str, ClassInfo]) -> Set[str]:
    """The method names the E2A classes above these bases have."""
    seen: Set[str] = set()
    names: Set[str] = set()
    waiting = list(bases)
    while waiting:
        base = waiting.pop()
        if base in seen:
            continue
        seen.add(base)
        if base in classes:
            waiting += classes[base].bases
        else:
            names |= _framework_members().get(base, set())
    return names


def _functions(tree: ast.AST) -> Iterator[Function]:
    def visit(node, prefix, bases, in_class):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                yield from visit(child, f'{prefix}{child.name}.', tuple(_last(b) for b in child.bases), True)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                static = any(_last(d) == 'staticmethod' for d in child.decorator_list)
                yield Function(prefix + child.name, child, bases, in_class and not static)
                yield from visit(child, f'{prefix}{child.name}.', (), False)
            else:
                yield from visit(child, prefix, bases, in_class)
    yield from visit(tree, '', (), False)


def _parameters(function: Function) -> List[ast.arg]:
    args = function.node.args
    positional = list(args.posonlyargs) + list(args.args)
    if function.method and positional:
        positional = positional[1:]
    return positional + list(args.kwonlyargs)


def _exemption(node: ast.AST, comments: Mapping[int, str]) -> Optional[str]:
    """The reason of the exemption comment on the signature or above it; None without a comment."""
    first = min([node.lineno] + [d.lineno for d in node.decorator_list])
    for line in range(first - 1, max(node.body[0].lineno, node.lineno + 1)):
        found = _EXEMPTION.search(comments.get(line, ''))
        if found:
            return found.group(1).strip()
    return None


def _comments(text: str) -> Dict[int, str]:
    return {t.start[0]: t.string for t in tokenize.generate_tokens(io.StringIO(text).readline)
            if t.type == tokenize.COMMENT}


def _stored_on_self(function: Function) -> List[Tuple[int, str]]:
    """(line, attribute) of every `self.x = <something that comes from a parameter>`."""
    args = function.node.args
    positional = list(args.posonlyargs) + list(args.args)
    if not function.method or not positional or positional[0].arg != 'self' or function.node.name in _CONSTRUCTORS:
        return []
    tainted = {a.arg for a in _parameters(function)}
    tainted |= {a.arg for a in (args.vararg, args.kwarg) if a}
    found = []
    for node in sorted((n for n in ast.walk(function.node) if isinstance(n, (ast.Assign, ast.AnnAssign))),
                       key=lambda n: (n.lineno, n.col_offset)):
        if node.value is None or not any(isinstance(n, ast.Name) and n.id in tainted for n in ast.walk(node.value)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in (t for outer in targets for t in (outer.elts if isinstance(outer, ast.Tuple) else [outer])):
            if isinstance(target, ast.Name):
                tainted.add(target.id)
            elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == 'self':
                found.append((node.lineno, target.attr))
    return found


def _kind(annotation: Optional[ast.expr], classes: Mapping[str, ClassInfo]) -> Optional[str]:
    """keys, list, dict, record or scalar, when the type shows it clearly; else None."""
    node = annotation
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            node = ast.parse(node.value, mode='eval').body
        except SyntaxError:
            return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        sides = [s for s in (node.left, node.right) if not (isinstance(s, ast.Constant) and s.value is None)]
        return _kind(sides[0], classes) if len(sides) == 1 else None
    if node is None:
        return None
    name = _last(node)
    inner = node.slice if isinstance(node, ast.Subscript) else None
    if name in ('Optional', 'Annotated'):
        return _kind(inner.elts[0] if isinstance(inner, ast.Tuple) else inner, classes)
    if name in _LISTS:
        element = inner.elts[0] if isinstance(inner, ast.Tuple) else inner
        return 'keys' if element is not None and _last(element) in ('str', 'int') else 'list'
    if name in _DICTS:
        return 'dict'
    if name in _SCALARS:
        return 'scalar'
    return 'record' if name in classes and classes[name].record else None


def _affix(pattern: str) -> Optional[re.Pattern]:
    """The names a pattern stands for; None when it has no prefix or ending to recognise a role by."""
    parts = re.split(r'(\{name\}|\{key\}|\{NAME\})', pattern)
    if not ''.join(p for p in parts[::2]):
        return None
    return re.compile(''.join(re.escape(p) if i % 2 == 0 else r'[A-Za-z0-9_]+' for i, p in enumerate(parts)))


def _name_findings(function: Function, convention: Convention, classes: Mapping[str, ClassInfo]) -> List[str]:
    parameters = _parameters(function)
    if len([p for p in parameters if p.arg != 'ctx']) < 3:              # a helper with one or two parameters
        return []
    patterns = convention.patterns['python']
    affixes = {role: found for role, pattern in patterns.items()
               if role not in ('class_attribute', 'constant') and (found := _affix(pattern))}
    out = []
    for parameter in parameters:
        name = parameter.arg
        if name == 'ctx' or name.startswith('_'):
            continue
        if len(name) == 1 or name in GENERIC:
            out.append(f'parameter `{name}` is a single letter or a generic name; say what it holds')
            continue
        kind = _kind(parameter.annotation, classes)
        if kind is None:
            continue
        allowed = [role for role in _ROLES_OF[kind] if role in patterns]
        matched = [role for role, found in affixes.items() if found.fullmatch(name)]
        if matched and not set(matched) & set(allowed):
            out.append(f'parameter `{name}` is named like {matched[0]} ({patterns[matched[0]]}), but its type is a {kind}')
        elif (convention.profile != 'e2a-default' and not matched and allowed and kind != 'scalar'
                and all(role in affixes for role in allowed if role in ('table', 'keys', 'structure', 'table_by_key'))):
            wanted = ' or '.join(patterns[role] for role in allowed)
            out.append(f'parameter `{name}` does not match the {convention.profile} name for a {kind}: {wanted}')
    return out


def _function_findings(function: Function, convention: Convention,
                       classes: Mapping[str, ClassInfo]) -> List[Tuple[int, str, str]]:
    """(line, kind, message) of one changed function."""
    node = function.node
    out = [(line, 'state', f'request data is stored on self.{attribute}; pass it through parameters')
           for line, attribute in _stored_on_self(function)]
    parameters = _parameters(function)
    missing = [p.arg for p in parameters + [a for a in (node.args.vararg, node.args.kwarg) if a] if p.annotation is None]
    if node.returns is None and node.name != '__init__':
        missing.append('the result')
    if missing:
        out.append((node.lineno, 'types', f'no type for {", ".join(missing)}'))
    decorators = {_last(d) for d in node.decorator_list}
    external = (node.name.startswith('__') and node.name.endswith('__')) or bool(decorators & _ROUTES) \
        or node.name in _inherited(function.bases, classes)
    if external:
        return out
    counted = [p for p in parameters if p.arg != 'ctx']
    if len(counted) > convention.max_parameters:
        out.append((node.lineno, 'parameters', f'{len(counted)} parameters, the most is {convention.max_parameters}; '
                                               'use a typed state or a frozen dataclass'))
    out += [(node.lineno, 'names', message) for message in _name_findings(function, convention, classes)]
    return out


def check_sources(path: str, source: str, base_source: Optional[str], convention: Convention,
                  classes: Optional[Mapping[str, ClassInfo]] = None) -> Tuple[List[str], List[str]]:
    """(findings, exemptions) of the functions of `source` that are not the same in `base_source`."""
    try:
        tree = ast.parse(source)
        comments = _comments(source)
    except (SyntaxError, ValueError, tokenize.TokenError) as error:
        raise CheckError(f'{path} cannot be read as Python: {error}') from None
    try:
        before: Dict[str, Set[str]] = {}
        for function in _functions(ast.parse(base_source or '')):
            before.setdefault(function.name, set()).add(ast.dump(function.node))
    except (SyntaxError, ValueError):
        before = {}
    classes = {**project_classes({path: source}), **(classes or {})}
    findings, exemptions = [], []
    for function in _functions(tree):
        if ast.dump(function.node) in before.get(function.name, ()):
            continue
        found = _function_findings(function, convention, classes)
        reason = _exemption(function.node, comments)
        if reason:
            if found:
                exemptions.append(f'{path}:{function.node.lineno} {function.name}: {reason}')
            continue
        if reason == '':
            found.append((function.node.lineno, 'exemption', 'the exemption comment gives no reason'))
        findings += [f'{path}:{line} {function.name}: [{kind}] {message}' for line, kind, message in found]
    return findings, exemptions


def check_generated(texts: Mapping[str, str], convention: Convention) -> Tuple[List[str], List[str]]:
    """(findings, exemptions) of new code that no file holds yet: {name: source}, each a module of its own.
    A text that is not Python is left to the syntax check of the caller."""
    classes = project_classes(texts)
    findings, exemptions = [], []
    for name, source in texts.items():
        try:
            found, allowed = check_sources(name, source, None, convention, classes)
        except CheckError:
            continue
        findings += found
        exemptions += allowed
    return findings, exemptions


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, encoding='utf-8', errors='replace')
    if proc.returncode != 0:
        raise CheckError(f"git {' '.join(args)}: {proc.stderr.strip() or 'failed (is there a common commit?)'}")
    return proc.stdout


def check_branch(project: Path, base: str, today: Optional[dt.date] = None,
                 untracked: bool = True) -> Optional[dict]:
    """The report for the project folder; None when it has no convention file. `untracked` also reads new files
    that are not added to git yet."""
    project = Path(project).resolve()
    try:
        convention = load_convention(project)
    except ConventionError as error:
        return {'passed': False, 'findings': [f'{CONVENTION_FILE}: {error}'], 'exemptions': [], 'enforcement': 'block'}
    if convention is None:
        return None
    repo = Path(_git(project, 'rev-parse', '--show-toplevel').strip())
    under = project.relative_to(repo).as_posix() if project != repo else '.'
    prefix = '' if under == '.' else f'{under}/'
    merge_base = _git(repo, 'merge-base', base, 'HEAD').strip()

    def names(*args: str) -> List[str]:
        return [name for name in _git(repo, *args, '-z', '--', under).split('\0') if name]

    fields = names('diff', '--name-status', '-M', merge_base)
    changed: List[Tuple[str, Optional[str]]] = []                        # (path now, path in the merge base)
    while fields:
        status, path = fields.pop(0), fields.pop(0)
        if status[0] in 'RC':
            changed.append((fields.pop(0), path))
        elif status[0] != 'D':
            changed.append((path, None if status[0] == 'A' else path))
    if untracked:
        changed += [(path, None) for path in names('ls-files', '--others', '--exclude-standard', '--full-name')]
    tracked = names('ls-files', '--full-name') + [path for path, _ in changed]
    sources = {path: (repo / path).read_text(encoding='utf-8-sig', errors='replace') for path in set(tracked)
               if path.endswith('.py') and (repo / path).is_file()}
    classes = project_classes(sources)
    findings, exemptions = [], []
    for path, old in sorted(changed):
        relative = path[len(prefix):]
        if not path.endswith('.py') or path not in sources or TEST_FILE.search(relative):
            continue
        before = _git(repo, 'show', f'{merge_base}:{old}').lstrip('\ufeff') if old else None
        found, allowed = check_sources(relative, sources[path], before, convention, classes)
        findings += found
        exemptions += allowed
    blocks = convention.blocks(today or dt.date.today())
    return {'passed': not (blocks and findings), 'enforcement': 'block' if blocks else 'warn',
            'findings': findings, 'exemptions': exemptions}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='aidlc-convention', description=__doc__.split('\n')[0])
    parser.add_argument('--project', required=True, help='the service folder that has coding_convention.toml')
    parser.add_argument('--base', default='origin/main', help='the branch the change merges into')
    parser.add_argument('--report', default='', help='also write the JSON report to this file')
    args = parser.parse_args(argv)
    try:
        report = check_branch(Path(args.project), args.base)
    except (CheckError, OSError) as error:
        print(json.dumps({'passed': False, 'error': str(error)}, indent=2))
        return 2
    if report is None:
        report = {'passed': True, 'findings': [], 'exemptions': [], 'note': f'no {CONVENTION_FILE}: nothing is checked'}
    text = json.dumps(report, indent=2)
    print(text)
    if args.report:
        Path(args.report).write_text(text + '\n', encoding='utf-8')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
