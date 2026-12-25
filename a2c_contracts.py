"""Contracts to models (A2C v1.2, wave C design note C-02, item A-5).

    "a2c_sdlc": {"contracts": ["contracts/events/settlement-event.v1.schema.json"]}

Each JSON Schema becomes Pydantic models (Python) or Java records (Jackson), plus a
generated test that round-trips the schema's `examples`. The generator is part of A2C:
no network, no new tool. It supports a declared subset of JSON Schema and refuses
anything else by name, so a model never silently drops a rule:

    type (incl. [T, "null"]), properties, required, additionalProperties: false, enum,
    const, format (uuid, date-time, date, decimal), pattern, minLength, maxLength,
    minimum, maximum, items, local $ref / $defs, default, examples, and the
    "present only when" idiom: if {properties: {p: {const: v}}} then {required: [x]}
    else {not: {required: [x]}}.

v1.18.0: a pattern or a length of a decimal text is checked on the text, so a JSON number is
refused there; a field whose name the language does not allow (from, class, event-id) gets a safe
name in the code and keeps its own in the message; what cannot be written is refused before
anything is written (check()).
"""
import json
import keyword
import pprint
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ANNOTATIONS = {'$schema', '$id', '$comment', 'title', 'description', 'examples', 'default', '$defs',
               'definitions', 'readOnly', 'writeOnly', 'deprecated'}
SUPPORTED = ANNOTATIONS | {'type', 'properties', 'required', 'additionalProperties', 'enum', 'const', 'format',
                           'pattern', 'minLength', 'maxLength', 'minimum', 'maximum', 'items', '$ref',
                           'if', 'then', 'else'}
FORMATS = {'uuid', 'date-time', 'date', 'decimal'}
TYPES = {'string', 'integer', 'number', 'boolean', 'object', 'array'}
TEXT_RULES = {'pattern': 'pattern', 'minLength': 'min_length', 'maxLength': 'max_length'}


class ContractError(ValueError):
    """The schema uses something the generator does not support."""


def pascal(text: str) -> str:
    return ''.join(p[:1].upper() + p[1:] for p in re.split(r'[^A-Za-z0-9]+', text) if p)


def camel(text: str) -> str:
    p = pascal(text)
    return p[:1].lower() + p[1:]


def constant(text: str) -> str:
    c = re.sub(r'[^A-Za-z0-9]+', '_', str(text)).strip('_').upper()
    return c if c and not c[0].isdigit() else f'V_{c}'


def root_name(path: str, schema: Dict[str, Any]) -> str:
    stem = Path(path).name.split('.')[0]            # settlement-event.v1.schema.json -> settlement-event
    return pascal(schema.get('x-a2c-name') or stem)


# ------------------------------------------------------------------ the model
class Field:
    def __init__(self, name, spec, required, owner):
        self.name, self.spec, self.required, self.owner = name, spec, required, owner


class Model:
    def __init__(self, name: str, schema: Dict[str, Any]):
        self.name, self.schema = name, schema
        self.fields: List[Field] = []
        self.closed = schema.get('additionalProperties') is False
        self.present_when: Optional[Tuple[str, Any, str]] = None      # (property, value, field)


def load(path: str, base: Path = None) -> Dict[str, Any]:
    p = Path(path)
    if not p.is_absolute() and base is not None and not p.exists():
        p = base / p
    return json.loads(p.read_text(encoding='utf-8'))


def _check(node: Any, where: str) -> None:
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        if key.startswith('x-'):
            continue
        if key not in SUPPORTED:
            raise ContractError(f'{where}: unsupported JSON Schema keyword "{key}"')
        if key == 'format' and value not in FORMATS:
            raise ContractError(f'{where}: unsupported format "{value}" (supported: {", ".join(sorted(FORMATS))})')
        if key == 'additionalProperties' and value not in (False, True):
            raise ContractError(f'{where}: additionalProperties must be true or false')
        if key == '$ref' and not str(value).startswith('#/'):
            raise ContractError(f'{where}: only local $ref ("#/$defs/...") is supported, not {value}')
        if key in ('properties', '$defs', 'definitions'):
            for name, sub in value.items():
                _check(sub, f'{where}/{key}/{name}')
        elif key in ('items',):
            _check(value, f'{where}/items')
    if any(k in node for k in ('if', 'then', 'else')):
        _present_when(node, where)


def _present_when(node, where) -> Tuple[str, Any, str]:
    try:
        (prop, cond), = node['if']['properties'].items()
        value = cond['const']
        (field,) = node['then']['required']
        (other,) = node['else']['not']['required']
        assert other == field and set(node['if']) == {'properties'} and set(node['then']) == {'required'}
    except (KeyError, ValueError, TypeError, AssertionError):
        raise ContractError(f'{where}: if/then/else is supported only as "x is present exactly when '
                            f'p == value" (if.properties.p.const, then.required [x], else.not.required [x])')
    return prop, value, field


class Contract:
    """One schema, resolved into models (root first, nested in order)."""

    def __init__(self, path: str, schema: Dict[str, Any]):
        _check(schema, Path(path).name)
        if schema.get('type') != 'object':
            raise ContractError(f'{Path(path).name}: the root must be an object')
        self.path, self.schema = path, schema
        self.root = root_name(path, schema)
        self.models: List[Model] = []
        self._names = set()
        self._refs: Dict[str, str] = {}             # the $defs entry -> the class it owns
        self._model(self.root, schema)

    def _unique(self, name: str, parent: str) -> str:
        while name in self._names:
            name = parent + name
        self._names.add(name)
        return name

    def _model(self, name: str, schema: Dict[str, Any]) -> Model:
        model = Model(name, schema)
        self._names.add(name)
        self.models.append(model)
        required = set(schema.get('required', []))
        if any(k in schema for k in ('if', 'then', 'else')):
            model.present_when = _present_when(schema, name)
            absent = [p for p in model.present_when[::2] if p not in (schema.get('properties') or {})]
            if absent:
                raise ContractError(f'{name}: if/then/else names {absent}, which is not a property')
        for prop, spec in (schema.get('properties') or {}).items():
            model.fields.append(Field(prop, self._resolve(spec, prop, name), prop in required, name))
        return model

    def _resolve(self, spec: Dict[str, Any], prop: str, parent: str, refs: Tuple[str, ...] = (),
                 key: Optional[str] = None) -> Dict[str, Any]:
        """`refs`: the $refs followed to get here; `key`: the place in $defs, whose class is shared."""
        where = f'{parent}.{prop}'
        if not isinstance(spec, dict):
            raise ContractError(f'{where}: a schema must be an object, not {spec!r}')
        if '$ref' in spec:
            ref = spec['$ref']
            place = re.fullmatch(r'#/(\$defs|definitions)/([^/]+)', ref)
            target = (self.schema.get(place.group(1)) or {}).get(place.group(2)) if place else None
            if target is None:
                raise ContractError(f'{where}: unknown $ref {ref}')
            if ref in refs:
                raise ContractError(f'{where}: $ref {ref} leads back to itself')
            return self._resolve(target, place.group(2), parent, (*refs, ref), ref)
        types, _ = _types(spec)
        if types == ['object']:
            if key is None or key not in self._refs:
                name = self._unique(pascal(prop), parent)
                if key is not None:
                    self._refs[key] = name
                self._model(name, spec)
            else:
                name = self._refs[key]
            return dict(spec, _model=name)
        if types == ['array'] and isinstance(spec.get('items'), dict):
            return dict(spec, items=self._resolve(spec['items'], prop + '_item', parent, refs,
                                                  key and f'{key}/items'))
        if 'const' not in spec and 'enum' not in spec:
            if types == ['array']:
                raise ContractError(f'{where}: an array needs "items" with a type')
            base = _base(spec)
            if base is None:
                raise ContractError(f'{where}: no type can be decided; give "type" one type, or one type and "null"')
            if base != 'string' and 'pattern' in spec:
                raise ContractError(f'{where}: a pattern applies to text, and a {base} has none; use "type": "string"')
        return spec


def _types(spec) -> Tuple[List[str], bool]:
    t = spec.get('type')
    types = t if isinstance(t, list) else ([t] if t else [])
    nullable = 'null' in types
    return [x for x in types if x != 'null'], nullable


def _base(spec) -> Optional[str]:
    """The one type of a value, or None. Without "type", a rule for text says that it is text."""
    types, _ = _types(spec)
    if not types and spec.get('type') is None and ({'format'} | set(TEXT_RULES)) & set(spec):
        return 'string'
    return types[0] if len(types) == 1 and types[0] in TYPES else None


# --------------------------------------------------------------------- Python
_BUILTINS = {'str', 'int', 'float', 'bool'}
# names that pydantic keeps for itself
_PYDANTIC = {'model_config', 'model_extra', 'model_fields_set', 'model_dump', 'model_dump_json', 'model_validate',
             'model_validate_json', 'model_validate_strings'}


class _Names(dict):
    """The imported names of one module: `date` is `_date` where a field or a class is called date."""

    def __init__(self, taken):
        super().__init__()
        self.taken = set(taken)

    def __missing__(self, name):
        self[name] = f'_{name}' if name in self.taken else name
        return self[name]

    def source(self, module: str, names) -> str:
        return f'from {module} import ' + ', '.join(
            n if self[n] == n else f'{n} as {self[n]}' for n in names)


def _attributes(model: Model, classes: set) -> Dict[str, str]:
    """{field of the message: attribute of the class}: the same name wherever Python allows it."""
    out: Dict[str, str] = {}
    for f in model.fields:
        attr = f.name
        if not attr.isidentifier() or unicodedata.normalize('NFKC', attr) != attr:
            attr = re.sub(r'\W+', '_', attr)
        attr = attr.lstrip('_')
        if not attr or attr[0].isdigit() or attr in _PYDANTIC:
            attr = f'field_{attr}'
        if keyword.iskeyword(attr) or attr in _BUILTINS | classes:
            attr += '_'
        other = next((name for name, used in out.items() if used == attr), None)
        if other is not None or not attr.isidentifier():
            raise ContractError(f'{model.name}: the field {f.name!r} has no name of its own in Python'
                                + (f': {other!r} is {attr!r} too' if other is not None else ''))
        out[f.name] = attr
    return out


def _py_type(spec: Dict[str, Any], imports: set, names: _Names, defined: set) -> str:
    def use(name):
        imports.add(name)
        return names[name]
    nullable = _types(spec)[1]
    if '_model' in spec:
        py = spec['_model'] if spec['_model'] in defined else repr(spec['_model'])     # a class below: quoted
    elif 'const' in spec:
        return f'{use("Literal")}[{spec["const"]!r}]'
    elif 'enum' in spec:
        return f'{use("Literal")}[' + ', '.join(repr(v) for v in spec['enum']) + ']'
    else:
        base, fmt = _base(spec), spec.get('format')
        if base == 'array':
            py = f'{use("List")}[{_py_type(spec["items"], imports, names, defined)}]'
        elif base == 'string':
            py = {'date-time': 'datetime', 'date': 'date', 'decimal': 'Decimal'}.get(fmt)
            py = names[py] if py else 'str'
        else:
            py = {'integer': 'int', 'boolean': 'bool'}.get(base) or (names['Decimal'] if fmt == 'decimal' else 'float')
        rules = [f'{arg}={spec[key]!r}' for key, arg in TEXT_RULES.items() if key in spec]
        if fmt == 'decimal' and base == 'string' and rules:         # A2C-013: the rule is about the text
            imports.add('_decimal_text')
            py = f'{use("Annotated")}[{py}, _decimal_text({", ".join(rules)})]'
    return f'{use("Optional")}[{py}]' if nullable else py


_DECIMAL_TEXT = '''def _decimal_text(**rules: {Any}) -> {BeforeValidator}:
    """The contract's rules for the text of a decimal, checked before the text becomes a number."""
    text = {TypeAdapter}({Annotated}[str, {Field}(strict=True, **rules)])
    return {BeforeValidator}(lambda value: text.validate_python(str(value) if isinstance(value, {Decimal}) else value))
'''


def _py_constraints(spec: Dict[str, Any]) -> List[str]:
    out = []
    pattern = spec.get('pattern')
    if spec.get('format') == 'uuid' and not pattern:
        pattern = r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
    decimal = spec.get('format') == 'decimal'       # its rules for the text are in the type (_py_type)
    if pattern and not decimal:
        out.append(f'pattern={pattern!r}')
    for key, arg in (('minLength', 'min_length'), ('maxLength', 'max_length'), ('minimum', 'ge'), ('maximum', 'le')):
        if key in spec and not (decimal and key in TEXT_RULES):
            out.append(f'{arg}={spec[key]!r}')
    return out


def _needs(spec: Dict[str, Any]) -> set:
    return {spec['_model']} if '_model' in spec else _needs(spec['items']) if isinstance(spec.get('items'), dict) else set()


def _aliased(contract: Contract) -> bool:
    """Does a field have another name in the Python code than in the message?"""
    classes = {m.name for m in contract.models}
    return any(name != attr for m in contract.models for name, attr in _attributes(m, classes).items())


def python(contract: Contract) -> str:
    classes = {m.name for m in contract.models}
    attributes = {m.name: _attributes(m, classes) for m in contract.models}
    names = _Names(classes | {a for attrs in attributes.values() for a in attrs.values()})
    imports, body, defined = set(), [], set()
    config = ['serialize_by_alias=True'] if _aliased(contract) else []       # the message keeps its own names
    waiting = list(reversed(contract.models))            # nested models first
    while waiting:
        model = next((m for m in waiting if not set().union(*(_needs(f.spec) for f in m.fields)) - defined - {m.name}),
                     waiting[0])
        waiting.remove(model)
        attrs = attributes[model.name]
        doc = model.schema.get('description') or model.schema.get('title') or f'{model.name} (generated).'
        lines = [f'class {model.name}({names["BaseModel"]}):', f'    """{doc}"""']
        settings = (['extra="forbid"'] if model.closed else []) + config
        if settings:
            lines.append(f'    model_config = {names["ConfigDict"]}({", ".join(settings)})')
        for f in model.fields:
            typ = _py_type(f.spec, imports, names, defined)
            if not f.required and not typ.startswith(f'{names["Optional"]}['):
                imports.add('Optional')
                typ = f'{names["Optional"]}[{typ}]'
            attr = attrs[f.name]
            # absent -> None; a required nullable field must be present but may be null
            args = (['default=None'] if not f.required else []) + _py_constraints(f.spec)
            if attr != f.name:
                args.append(f'alias={f.name!r}')
            if f.spec.get('description'):
                args.append(f'description={f.spec["description"]!r}')
            lines.append(f'    {attr}: {typ} = {names["Field"]}({", ".join(args)})' if args else f'    {attr}: {typ}')
        if model.present_when:
            prop, value, field = model.present_when
            lines += ['', f'    @{names["model_validator"]}(mode="after")',
                      '    def _present_when(self):',
                      f'        if (self.{attrs[prop]} == {value!r}) != (self.{attrs[field]} is not None):',
                      f'            raise ValueError("{field} is present exactly when {prop} is {value}")',
                      '        return self']
        body.append('\n'.join(lines))
        defined.add(model.name)
    pydantic = ['BaseModel', 'ConfigDict', 'Field', 'model_validator']
    if '_decimal_text' in imports:
        body.insert(0, _DECIMAL_TEXT.format_map(names).rstrip('\n'))
        imports |= {'Any'}
        pydantic = ['BaseModel', 'BeforeValidator', 'ConfigDict', 'Field', 'TypeAdapter', 'model_validator']
    typing = sorted(imports & {'Annotated', 'Any', 'List', 'Literal', 'Optional'})
    head = [f'"""Models of {Path(contract.path).name} (generated by A2C from the contract; edit the schema,',
            'not this file)."""',
            names.source('datetime', ['date', 'datetime']) + '  # noqa: F401',
            names.source('decimal', ['Decimal']) + '  # noqa: F401']
    if typing:
        head.append(names.source('typing', typing))
    head += ['', names.source('pydantic', pydantic) + '  # noqa: F401']
    return '\n'.join(head) + '\n\n\n' + '\n\n\n'.join(body) + '\n'


def python_test(package: str, contracts: List[Contract]) -> str:
    parts = ['"""Generated by A2C: every contract example round-trips through its model."""',
             'import pytest', '']
    cases = []
    for c in contracts:
        module = module_name(c.path)
        parts.append(f'from {package}.contracts.{module} import {c.root}')
        for i, example in enumerate(c.schema.get('examples', [])):
            cases.append((c.root, i, example))
    by_alias = 'by_alias=True' if any(map(_aliased, contracts)) else ''
    # a Python literal (None, True), not JSON (null, true)
    parts += ['', '', 'CASES = ' + pprint.pformat([[r, i, e] for r, i, e in cases], width=100), '', '',
              '@pytest.mark.parametrize("model, index, example", CASES)',
              'def test_examples_round_trip(model, index, example):',
              '    parsed = globals()[model].model_validate(example)',
              f'    assert globals()[model].model_validate_json(parsed.model_dump_json({by_alias})) == parsed', '']
    if not cases:
        parts += ['', 'def test_contracts_import():', f'    assert {contracts[0].root}', '']
    return '\n'.join(parts)


def module_name(path: str) -> str:
    return re.sub(r'[^a-z0-9]+', '_', Path(path).name.split('.')[0].lower()).strip('_')


# ----------------------------------------------------------------------- Java
_JAVA_RESERVED = set('''abstract assert boolean break byte case catch char class const continue default do double else
enum extends final finally float for goto if implements import instanceof int interface long native new package private
protected public return short static strictfp super switch synchronized this throw throws transient try void volatile
while true false null clone finalize getClass hashCode notify notifyAll toString wait'''.split())   # and Object's methods
_JAVA_TYPES = {'String', 'Long', 'Double', 'Boolean', 'Object', 'JsonProperty', 'JsonIgnoreProperties'}


def _java_class(name: str, where: str) -> str:
    if not re.fullmatch(r'[A-Za-z]\w*', name) or name in _JAVA_TYPES:
        raise ContractError(f'{where}: {name!r} cannot be the name of a Java class here')
    return name


def _component(name: str) -> str:
    text = camel(name)
    if text[:1].isdigit():
        text = f'field{text}'
    return f'{text}_' if text in _JAVA_RESERVED else text


def _distinct(pairs, where: str) -> None:
    seen: Dict[str, Any] = {}
    for name, value in pairs:
        if not name or name in seen:
            raise ContractError(f'{where}: {value!r} has no name of its own in Java'
                                + (f': {seen[name]!r} is {name!r} too' if name else ''))
        seen[name] = value


def _java_type(spec, model_name: str, enums: Dict[str, List[Any]], field: str) -> str:
    if '_model' in spec:
        return spec['_model']
    if 'enum' in spec:
        name = _java_class(pascal(field), f'{model_name}.{field}')
        if name in enums or name == model_name:
            raise ContractError(f'{model_name}.{field}: the name {name!r} is used twice in Java')
        _distinct([(constant(v), v) for v in spec['enum']], f'{model_name}.{field}')
        enums[name] = spec['enum']
        return name
    if 'const' in spec:
        return 'String'
    base, fmt = _base(spec), spec.get('format')
    if base == 'string':
        return {'uuid': 'java.util.UUID', 'date-time': 'java.time.OffsetDateTime', 'date': 'java.time.LocalDate',
                'decimal': 'java.math.BigDecimal'}.get(fmt, 'String')
    if base == 'array':
        return f'java.util.List<{_java_type(spec["items"], model_name, enums, field + "_item")}>'
    return {'integer': 'Long', 'number': 'java.math.BigDecimal' if fmt == 'decimal' else 'Double',
            'boolean': 'Boolean'}.get(base, 'Object')


def _java_text(value: Any) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def java(contract: Contract, package: str) -> Dict[str, str]:
    """One file per model: a record with Jackson names; enums nested in the record."""
    files = {}
    for model in contract.models:
        enums: Dict[str, List[Any]] = {}
        comps = []
        _java_class(model.name, Path(contract.path).name)
        _distinct([(_component(f.name), f.name) for f in model.fields], model.name)
        for f in model.fields:
            typ = _java_type(f.spec, model.name, enums, f.name)
            comps.append(f'        @JsonProperty({_java_text(f.name)}) {typ} {_component(f.name)}')
        enum_src = ''
        for name, values in enums.items():
            consts = ',\n'.join(f'        @JsonProperty({_java_text(v)}) {constant(v)}' for v in values)
            enum_src += f'\n    public enum {name} {{\n{consts}\n    }}\n'
        doc = (model.schema.get('description') or model.name).replace('*/', '* /')
        files[f'{model.name}.java'] = (
            f'package {package};\n\nimport com.fasterxml.jackson.annotation.JsonIgnoreProperties;\n'
            f'import com.fasterxml.jackson.annotation.JsonProperty;\n\n'
            f'/** {doc} Generated by A2C from {Path(contract.path).name}; edit the schema, not this file. */\n'
            f'@JsonIgnoreProperties(ignoreUnknown = {"false" if model.closed else "true"})\n'
            f'public record {model.name}(\n' + ',\n'.join(comps) + f') {{\n{enum_src}}}\n')
    return files


# ------------------------------------------------------------------ entry points
def check(contracts: List[Contract], for_java: bool = False) -> None:
    """v1.18.0 (A2C-053, A2C-055): refuse, before anything is written, contracts that would overwrite each
    other or that become code which cannot be used."""
    owner: Dict[str, Tuple[str, str]] = {}

    def claim(target: str, path: str, text: str = None) -> None:
        other = owner.setdefault(target, (path, text))
        if other[0] != path and (text is None or other[1] != text):
            raise ContractError(f'{other[0]} and {path} both become {target}: rename one of the files '
                                '(for example payment-v2.schema.json), or give one contract')

    for i, c in enumerate(contracts):
        if any(c.path == earlier.path for earlier in contracts[:i]):
            raise ContractError(f'{c.path} is declared twice')
        if for_java:
            for name, text in java(c, 'contracts').items():
                # the same nested record in two contracts is one file; only its comment names the contract
                claim(f'contracts/{name}', c.path, re.sub(r'(?m)^/\*\* .*$', '', text))
            continue
        module = module_name(c.path)
        if not module.isidentifier() or keyword.iskeyword(module):
            raise ContractError(f'{c.path}: {module!r} cannot be the name of a Python module; rename the file')
        claim(f'contracts/{module}.py', c.path)
        claim(f'class {c.root}', c.path)                # the generated test imports them side by side
        try:
            compile(python(c), f'contracts/{module}.py', 'exec')
        except SyntaxError as error:
            raise ContractError(f'{c.path}: it cannot be written as Python ({error.msg}): '
                                f'{(error.text or "").strip()!r}') from error


def contracts_from(paths: List[str], base: Path = None) -> List[Contract]:
    return [Contract(str(p), load(p, base)) for p in paths or []]
