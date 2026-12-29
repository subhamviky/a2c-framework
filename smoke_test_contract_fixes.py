"""Contracts and app settings become code that keeps every rule and can be used, or are refused by name.

A2C-013 the pattern of a decimal amount · A2C-053 two versions of one contract · A2C-054 nullable objects, $ref and
class names · A2C-055 field names that a language does not allow · A2C-056 default values of app settings ·
A2C-096 the same files in every run · A2C-098 rules in a list and beside a $ref.
The generated Python is imported and used; the generated Java is compiled when javac is there.
No network, no cloud. Run: python smoke_test_contract_fixes.py"""
import copy
import importlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if os.getenv('E2A_REFERENCE_PATH'):
    sys.path.insert(0, os.environ['E2A_REFERENCE_PATH'])

import a2c_contracts as contracts                                  # noqa: E402
import a2c_settings as settings                                    # noqa: E402
from a2c_cli import build                                          # noqa: E402
from a2c_contracts import Contract, java, python, python_test      # noqa: E402
from a2c_request_schema import scenario                            # noqa: E402

logging.disable(logging.CRITICAL)
passed, failures = 0, []


def check(name, ok, detail=''):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name + (f'  [{detail}]' if detail and not ok else ''))
    if ok:
        passed += 1
    else:
        failures.append(name)


def out():
    return Path(tempfile.mkdtemp())


def obj(properties, **rules):
    return {'type': 'object', 'properties': properties, **rules}


packages = 0


def load(*named):
    """Write the generated modules and their test as a project has them, import them, and run the test's examples."""
    global packages
    packages += 1
    root, package = out(), f'pkg{packages}'
    (root / package / 'contracts').mkdir(parents=True)
    made = [Contract(path, schema) for path, schema in named]
    for c in made:
        (root / package / 'contracts' / f'{contracts.module_name(c.path)}.py').write_text(python(c), encoding='utf-8')
    (root / package / 'round_trip.py').write_text(python_test(package, made), encoding='utf-8')
    sys.path.insert(0, str(root))
    try:
        test = importlib.import_module(f'{package}.round_trip')
        for case in test.CASES:
            test.test_examples_round_trip(*case)
        return [getattr(importlib.import_module(f'{package}.contracts.{contracts.module_name(c.path)}'), c.root)
                for c in made]
    finally:
        sys.path.remove(str(root))


def usable(name, path, schema):
    try:
        return load((path, schema))[0]
    except Exception as error:                      # any failure to import or round-trip is the finding
        check(name, False, f'{type(error).__name__}: {error}')
        return None


def accepts(model, value):
    try:
        model.model_validate(value)
        by_text = model.model_validate_json(json.dumps(value))
    except (ValueError, TypeError):
        return False
    return json.loads(by_text.model_dump_json(by_alias=True, exclude_unset=True)) is not None


def refused(fn, *words):
    try:
        fn()
    except ValueError as error:
        return all(word in str(error) for word in words)
    except Exception:
        return False
    return False


def checked(*named, for_java=False):
    return contracts.check([Contract(path, copy.deepcopy(schema)) for path, schema in named], for_java)


JAVAC = shutil.which('javac')
ANNOTATION = ('package com.fasterxml.jackson.annotation;\nimport java.lang.annotation.*;\n'
              '@Retention(RetentionPolicy.RUNTIME)\npublic @interface {0} {{ {1} }}\n')


def compiles(*named):
    """javac's errors for the records of these contracts, against stand-ins for Jackson's two annotations."""
    if not JAVAC:
        return ''
    root = out()
    files = {'JsonProperty.java': ANNOTATION.format('JsonProperty', 'String value() default "";'),
             'JsonIgnoreProperties.java': ANNOTATION.format('JsonIgnoreProperties', 'boolean ignoreUnknown();')}
    for path, schema in named:
        files.update(java(Contract(path, schema), 'com.acme.contracts'))
    for name, text in files.items():
        (root / name).write_text(text, encoding='utf-8')
    run = subprocess.run([JAVAC, '-encoding', 'UTF-8', '-d', str(root / 'classes'), *map(str, root.glob('*.java'))],
                         capture_output=True, text=True, timeout=300)
    return '' if run.returncode == 0 else run.stderr[-600:]


# ---------------------------------------------------------------- A2C-013: the pattern of a decimal amount
event = json.loads((HERE / 'examples/contracts/payment-event.v1.schema.json').read_text(encoding='utf-8'))
Event = load(('payment-event.v1.schema.json', event))[0]
ok = event['examples'][0]
for amount in ('120.005', '-5', '1e3', '120', '120.00\n', ' 120.00', 120.0, 120, True, None):
    check(f'A2C-013 the amount {amount!r} breaks the contract and is refused', not accepts(Event, {**ok, 'amount': amount}))
for amount in ('0.00', '120.00', '12345678901234567890.10'):
    check(f'A2C-013 the amount {amount} is accepted and written unchanged',
          json.loads(Event.model_validate({**ok, 'amount': amount}).model_dump_json())['amount'] == amount)
check('A2C-013 it is still a Decimal, and code may give one', Event.model_validate(ok).amount == Decimal('120.00')
      and Event.model_validate({**ok, 'amount': Decimal('5.10')}).amount == Decimal('5.10')
      and not accepts(Event, {**ok, 'amount': '1E+3'}))
AMOUNT = {'type': ['string', 'null'], 'format': 'decimal', 'pattern': r'^[0-9]+\.[0-9]{2}$', 'maxLength': 6,
          'minimum': 1, 'description': 'An amount.'}
M = usable('A2C-013 a nullable amount with more rules', 'm.json', obj(
    {'a': AMOUNT, 'l': {'type': 'array', 'items': {k: v for k, v in AMOUNT.items() if k != 'minimum'}}}, required=['a']))
if M:
    check('A2C-013 null, the length, the minimum and list items', accepts(M, {'a': None}) and accepts(M, {'a': '1.00'})
          and accepts(M, {'a': '1.00', 'l': ['2.00', None]}) and not accepts(M, {'a': '1234.00'})
          and not accepts(M, {'a': '0.50'}) and not accepts(M, {'a': '1.00', 'l': ['2.001']}))
check('A2C-013 a decimal without a pattern still takes a number', accepts(
    load(('n.json', obj({'a': {'type': 'string', 'format': 'decimal'}})))[0], {'a': 1.5}))
check('A2C-013 a pattern for a JSON number is refused by name', refused(lambda: Contract('x.json', obj(
    {'amount': {'type': 'number', 'format': 'decimal', 'pattern': '^1$'}})), 'X.amount', 'pattern'))

# ---------------------------------------------------------------- A2C-053: equal names
V1, V2 = obj({'amount': {'type': 'string'}}), obj({'total': {'type': 'string'}})
for for_java in (False, True):
    check(f'A2C-053 two versions of one contract are refused with both names (Java: {for_java})', refused(
        lambda: checked(('payment.v1.schema.json', V1), ('payment.v2.schema.json', V2), for_java=for_java),
        'payment.v1.schema.json', 'payment.v2.schema.json'))
    check(f'A2C-053 two folders with one file name (Java: {for_java})', refused(
        lambda: checked(('a/payment.json', V1), ('b/payment.json', V2), for_java=for_java),
        'a/payment.json', 'b/payment.json'))
    checked(('payment.v1.schema.json', V1), ('payment-v2.schema.json', V2), for_java=for_java)
    check(f'A2C-053 a contract declared twice (Java: {for_java})', refused(
        lambda: checked(('payment.json', V1), ('payment.json', V1), for_java=for_java), 'payment.json'))
check('A2C-053 one class name in two files is refused too', refused(lambda: checked(
    ('a.json', {**V1, 'x-a2c-name': 'Payment'}), ('b.json', {**V2, 'x-a2c-name': 'Payment'})), 'a.json', 'b.json'))
A, B = obj({'line': obj({'id': {'type': 'string'}})}), obj({'line': obj({'no': {'type': 'integer'}})})
check('A2C-053 Java: two different nested records with one name are refused', refused(
    lambda: checked(('a.json', A), ('b.json', B), for_java=True), 'Line.java', 'a.json', 'b.json'))
checked(('a.json', A), ('b.json', A), for_java=True)
checked(('a.json', A), ('b.json', B))
check('A2C-053 Java: the same nested record, and Python with one module each, stay allowed', True)
for name in ('aidlc-python', 'aidlc-java'):
    d, work, request = out(), out(), copy.deepcopy(scenario(name)['request'])
    for file, schema in (('payment.v1.schema.json', V1), ('payment.v2.schema.json', V2)):
        (work / file).write_text(json.dumps(schema), encoding='utf-8')
    request['a2c_sdlc']['contracts'] = ['payment.v1.schema.json', 'payment.v2.schema.json']
    request['_request_dir'] = str(work)
    check(f'A2C-053 {name}: the build is refused before anything is written',
          refused(lambda: build(request, d), 'payment.v1.schema.json', 'payment.v2.schema.json') and not list(d.iterdir()))

# ---------------------------------------------------------------- A2C-054: weaker or wrong models
CUSTOMER = {'type': ['object', 'null'], 'required': ['id'], 'properties': {'id': {'type': 'string'}}}
M = usable('A2C-054 a nullable object', 'order.json', obj({'customer': CUSTOMER}, required=['customer']))
if M:
    check('A2C-054 a nullable object keeps its rules', accepts(M, {'customer': None})
          and accepts(M, {'customer': {'id': 'c'}}) and not accepts(M, {'customer': {'x': 1}})
          and not accepts(M, {'customer': 7}) and not accepts(M, {}))
REFS = obj({'lines': {'$ref': '#/$defs/lines'}, 'more': {'$ref': '#/$defs/lines'}, 'price': {'$ref': '#/$defs/price'},
            'buyer': {'$ref': '#/$defs/buyer'}}, required=['lines', 'price'], examples=[
                {'lines': [{'no': 1}], 'price': 7, 'buyer': None}],
           **{'$defs': {'lines': {'type': 'array', 'items': {'$ref': '#/$defs/line'}},
                        'line': obj({'no': {'type': 'integer'}}, required=['no']), 'price': {'$ref': '#/$defs/cents'},
                        'cents': {'type': 'integer', 'minimum': 0}, 'buyer': {'$ref': '#/$defs/party'},
                        'party': {**CUSTOMER}}})
M = usable('A2C-054 $ref to a list, to another $ref and to a nullable object', 'order.json', REFS)
if M:
    good = REFS['examples'][0]
    check('A2C-054 $ref: valid is accepted, invalid refused', accepts(M, good) and not accepts(M, {**good, 'lines': ['a']})
          and not accepts(M, {**good, 'lines': [{}]}) and not accepts(M, {**good, 'price': 'x'})
          and not accepts(M, {**good, 'price': -1}) and not accepts(M, {**good, 'buyer': {}})
          and accepts(M, {**good, 'buyer': {'id': 'b'}}))
check('A2C-054 one $defs entry is one class', [m.name for m in Contract('order.json', REFS).models]
      == ['Order', 'Line', 'Party'], [m.name for m in Contract('order.json', REFS).models])
for order in (('address', 'billing'), ('billing', 'address')):
    parts = {'address': obj({'street': {'type': 'string'}}, required=['street']), 'billing': {'$ref': '#/$defs/Address'}}
    schema = obj({k: parts[k] for k in order}, **{'$defs': {'Address': obj({'iban': {'type': 'string'}}, required=['iban'])}})
    M = usable('A2C-054 a property and a $defs entry of one name', 'invoice.json', schema)
    if M:
        check(f'A2C-054 {order[0]} first: a property and a $defs entry of one name are two models',
              accepts(M, {'address': {'street': 's'}, 'billing': {'iban': 'i'}})
              and not accepts(M, {'billing': {'street': 's'}}) and not accepts(M, {'address': {'iban': 'i'}}))
root = obj({'ref': {'$ref': '#/$defs/Invoice'}}, **{'$defs': {'Invoice': obj({'no': {'type': 'string'}}, required=['no'])}})
M = usable('A2C-054 a $defs entry with the name of the contract', 'invoice.json', root)
if M:
    check('A2C-054 a $defs entry with the name of the contract is its own model', accepts(M, {'ref': {'no': '1'}})
          and not accepts(M, {'ref': {}}))
M = usable('A2C-054 classes in the order that Python needs, and a tree', 'shop.json', obj(
    {'c': {'$ref': '#/$defs/C'}, 'b': {'$ref': '#/$defs/B'}}, **{'$defs': {
        'B': obj({'c': {'$ref': '#/$defs/C'}}),
        'C': obj({'n': {'type': 'integer'}, 'children': {'type': 'array', 'items': {'$ref': '#/$defs/C'}}})}}))
if M:
    check('A2C-054 classes in the order that Python needs, and a tree', accepts(M, {'b': {'c': {'n': 1}}, 'c': {
        'children': [{'n': 2}]}}) and not accepts(M, {'c': {'children': [{'n': 'x'}]}}))
for name, spec, more in (
        ('no type', {'description': 'anything'}, {}), ('two types', {'type': ['string', 'integer']}, {}),
        ('a list without items', {'type': 'array'}, {}), ('a list of anything', {'type': 'array', 'items': {}}, {}),
        ('an unknown type', {'type': 'text'}, {}), ('a $ref to nothing', {'$ref': '#/$defs/none'}, {}),
        ('a $ref to a property', {'$ref': '#/properties/ok'}, {'$defs': {'ok': {'type': 'string'}}}),
        ('a $ref to itself', {'$ref': '#/$defs/a'}, {'$defs': {'a': {'$ref': '#/$defs/b'}, 'b': {'$ref': '#/$defs/a'}}}),
        ('a list of itself', {'$ref': '#/$defs/a'}, {'$defs': {'a': {'type': 'array', 'items': {'$ref': '#/$defs/a'}}}})):
    check(f'A2C-054 {name} is refused by name, never text', refused(
        lambda: Contract('x.json', obj({'ok': {'type': 'string'}, 'field': spec}, **more)),
        'leads back to itself' if 'itself' in name else 'X.field'))
check('A2C-054 a rule for text without "type" is still text', accepts(load(('x.json', obj(
    {'id': {'format': 'uuid'}, 'k': {'pattern': '^a'}})))[0], {'k': 'ab'}))
check('A2C-054 Java compiles the same schemas', not compiles(('order.json', REFS)) and not compiles(('invoice.json', schema)))

# ---------------------------------------------------------------- A2C-098: rules in a list and beside a $ref
UUID = '0b8f6c2e-1d2a-4c3b-9a8e-111111111111'
RULES = obj({
    'codes': {'type': 'array', 'items': {'type': 'string', 'pattern': '^[A-Z]{3}$'}},
    'names': {'type': 'array', 'items': {'type': ['string', 'null'], 'minLength': 2, 'maxLength': 3}},
    'counts': {'type': 'array', 'items': {'type': 'integer', 'minimum': 1, 'maximum': 9}},
    'ids': {'type': 'array', 'items': {'type': 'string', 'format': 'uuid'}},
    'amounts': {'type': 'array', 'items': {'type': 'string', 'format': 'decimal', 'pattern': r'^\d+\.\d{2}$', 'minimum': 1}},
    'grid': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'integer', 'minimum': 0}}},
    'shared': {'type': 'array', 'items': {'$ref': '#/$defs/count', 'maximum': 5}},
    'low': {'$ref': '#/$defs/count', 'maximum': 5}, 'wide': {'$ref': '#/$defs/count', 'minimum': 0, 'maximum': 200},
    'word': {'$ref': '#/$defs/word', 'pattern': '^a'}, 'some': {'$ref': '#/$defs/kind', 'enum': ['b', 'c']},
    'one': {'$ref': '#/$defs/kind', 'const': 'b'}, 'maybe': {'$ref': '#/$defs/perhaps', 'type': 'string'},
    'chain': {'$ref': '#/$defs/longer', 'maxLength': 4},
    'steps': {'type': 'array', 'items': {'type': 'integer', 'enum': [0, 1, 2, 9], 'minimum': 1, 'maximum': 5}},
    'sizes': {'type': 'array', 'items': {'$ref': '#/$defs/kind', 'type': 'string', 'pattern': '^[ab]'}},
    'level': {'enum': ['low', 'high', 'mid', None], 'type': 'string', 'minLength': 4},
    'party': {'$ref': '#/$defs/party', 'description': 'Who pays.'}},
    examples=[{'codes': ['EUR'], 'names': ['ab', None], 'amounts': ['1.10'], 'party': {'id': 'a'}, 'low': 5}],
    **{'$defs': {'count': {'type': 'integer', 'minimum': 1, 'maximum': 100}, 'word': {'type': 'string', 'maxLength': 3},
                 'kind': {'enum': ['a', 'b', 'd']}, 'perhaps': {'type': ['string', 'null']},
                 'longer': {'$ref': '#/$defs/word', 'minLength': 2},
                 'party': obj({'id': {'type': 'string'}}, required=['id'], description='A party.')}})
M = usable('A2C-098 a contract with rules in lists and beside $ref', 'rules.json', RULES)
if M:
    for field, good, bad in (
            ('codes', ['EUR', 'USD'], ['EUR', 'eur']), ('names', ['ab', None], ['a']), ('names', ['abc'], ['abcd']),
            ('counts', [1, 9], [0]), ('counts', [], [10]), ('ids', [UUID], ['no']), ('amounts', ['1.00'], ['1.000']),
            ('amounts', ['2.00'], ['0.99']), ('grid', [[0], []], [[1], [-1]]), ('shared', [1, 5], [6]), ('shared', [], [0]),
            ('low', 5, 6), ('low', 1, 0), ('wide', 1, 0), ('wide', 100, 101), ('word', 'abc', 'bcd'), ('word', 'a', 'abcd'),
            ('some', 'b', 'a'), ('some', 'b', 'c'), ('one', 'b', 'a'), ('maybe', 'x', None), ('chain', 'ab', 'a'),
            ('chain', 'abc', 'abcd'), ('steps', [1, 2], [0]), ('steps', [], [9]), ('sizes', ['a', 'b'], ['d']),
            ('level', 'high', 'low'), ('level', 'high', None), ('party', {'id': 'a'}, {})):
        # an optional field may be null, so null is tried where the field is required
        model = M if bad is not None else load(('r.json', {**RULES, 'required': [field], 'examples': []}))[0]
        check(f'A2C-098 {field}: {good!r} is accepted and {bad!r} refused',
              accepts(model, {field: good}) and not accepts(model, {field: bad}))
    check('A2C-098 the description beside a $ref is the one of the field', 'Who pays.' in python(Contract('rules.json', RULES)))
check('A2C-098 Java compiles the same contract', not compiles(('rules.json', RULES)), compiles(('rules.json', RULES)))
PARTS = {'$defs': {'word': {'type': 'string', 'pattern': '^b'}, 'party': RULES['$defs']['party'], 'kind': {'enum': ['a']},
                   'list': {'type': 'array', 'items': {'type': 'string'}}}}
for name, spec, words in (
        ('another pattern', {'$ref': '#/$defs/word', 'pattern': '^a'}, ('X.field', 'pattern', '#/$defs/word')),
        ('a type that does not go with it', {'$ref': '#/$defs/word', 'type': 'integer'}, ('X.field', 'integer')),
        ('an enum without a common value', {'$ref': '#/$defs/kind', 'enum': ['b']}, ('X.field', 'enum')),
        ('a const that is not in the enum', {'$ref': '#/$defs/kind', 'const': 'b'}, ('X.field', 'no value')),
        ('a list of an enum whose values all break a rule', {'type': 'array', 'items': {'enum': [1, 2], 'minimum': 3}},
         ('X.field', 'no value')),
        ('a rule for a shared object', {'$ref': '#/$defs/party', 'required': ['id', 'name']}, ('X.field', 'required')),
        ('other items', {'$ref': '#/$defs/list', 'items': {'type': 'integer'}}, ('X.field', 'items')),
        ('a length of a number', {'type': 'array', 'items': {'type': 'integer', 'minLength': 1}}, ('X.field', 'minLength')),
        ('a pattern of a date', {'type': 'string', 'format': 'date', 'pattern': '^2'}, ('X.field', 'pattern', 'date'))):
    check(f'A2C-098 {name}: refused by name', refused(lambda: checked(('x.json', obj({'field': spec}, **PARTS))), *words))

# an enum with a null or with values of several types, beside rules that count for one type only; a type beside a target without one
MIXED = {'opt': ({'enum': ['ab', None], 'minLength': 2}, ['ab', None], ['a']), 'mix': ({'enum': ['Aa', 'b', 1], 'minLength': 2}, ['Aa', 1], ['b']),
         'number': ({'enum': [1, 2, 'x'], 'minimum': 2}, [2, 'x'], [1]), 'uuid': ({'enum': [UUID, 'no'], 'format': 'uuid'}, [UUID], ['no']),
         'null': ({'$ref': '#/$defs/any', 'type': ['string', 'null'], 'minLength': 1}, [None, 'a'], ['b', 1])}
for name, (spec, good, bad) in MIXED.items():
    model = load(('mixed.json', obj({'f': spec}, required=['f'], **{'$defs': {'any': {'enum': ['a', None, 1]}}})))[0]
    check(f'A2C-098 {name}: {good} are accepted and {bad} refused', all(accepts(model, {'f': v}) for v in good)
          and not any(accepts(model, {'f': v}) for v in bad))
check('A2C-098 an enum of texts beside a $ref to a list is refused', refused(lambda: checked(('x.json', obj(
    {'field': {'$ref': '#/$defs/list', 'enum': ['a']}}, **PARTS))), 'X.field', 'no value'))
long_name = 'VeryLongNamedDomainSpecialistAgent'
check('A2C-097 one import with long names is broken as ruff wants it', contracts.import_modules(
    [f'from zebra_very_long_package_name_for_the_service.agents.very_long_named_domain_specialist_agent import {long_name}', 'from b import C'])
    == f'from b import C\nfrom zebra_very_long_package_name_for_the_service.agents.very_long_named_domain_specialist_agent import (\n    {long_name},\n)')

# ---------------------------------------------------------------- A2C-055: names of fields
FIELDS = {'date': {'type': 'string', 'format': 'date', 'description': 'The day.'}, 'from': {'type': 'string'},
          'class': {'enum': ['in-progress', 'done']}, 'event-id': {'type': 'string', 'pattern': '^e'},
          'due': {'type': 'string', 'format': 'date'}, '_id': {'type': 'string'}, '1st': {'type': 'integer'},
          'str': {'type': 'integer'}, 'text': {'type': 'string', 'minLength': 1}, 'Decimal': {'type': 'string', 'format': 'decimal'},
          'List': {'type': 'array', 'items': {'type': 'string'}}, 'model_config': {'type': 'string'},
          'model_dump': {'type': 'string'}, 'field': obj({'from': {'type': 'string'}}, required=['from']),
          'Party': obj({'id': {'type': 'string'}}), 'wait': {'type': 'string'}, 'Optional': {'type': ['string', 'null']},
          'datetime': {'type': 'string', 'format': 'date-time'}}
EXAMPLE = {'date': '2026-12-24', 'from': 'a', 'class': 'in-progress', 'event-id': 'e1', 'due': '2026-12-25', '_id': 'i',
           '1st': 1, 'str': 2, 'text': 't', 'Decimal': '1.10', 'List': ['x'], 'model_config': 'c', 'model_dump': 'd',
           'field': {'from': 'b'}, 'Party': {'id': 'p'}, 'wait': 'w', 'Optional': None, 'datetime': '2026-12-24T10:00:00Z'}
NAMES = obj(FIELDS, required=list(FIELDS), additionalProperties=False, examples=[EXAMPLE], **{
    'if': {'properties': {'class': {'const': 'done'}}}, 'then': {'required': ['note-1']},
    'else': {'not': {'required': ['note-1']}}})
NAMES['properties']['note-1'] = {'type': 'string'}
M = usable('A2C-055 fields named date, from, class, event-id', 'invoice.json', NAMES)
if M:
    m = M.model_validate(EXAMPLE)
    check('A2C-055 the example round-trips with its own names',
          json.loads(m.model_dump_json(by_alias=True, exclude_unset=True)) == EXAMPLE, m.model_dump_json())
    check('A2C-055 the code uses safe names, and keeps a name that is safe', (m.from_, m.event_id, m.id, m.field_1st, m.str_)
          == ('a', 'e1', 'i', 1, 2) and str(m.date) == '2026-12-24' and m.field.from_ == 'b')
    check('A2C-055 rules still count', not accepts(M, {**EXAMPLE, 'event-id': 'x'}) and not accepts(M, {**EXAMPLE, 'str': 'x'})
          and not accepts(M, {**EXAMPLE, 'text': ''}) and not accepts(M, {k: v for k, v in EXAMPLE.items() if k != 'from'})
          and not accepts(M, {**EXAMPLE, 'class': 'done'}) and accepts(M, {**EXAMPLE, 'class': 'done', 'note-1': 'n'}))
    check('A2C-055 the name in the code is not accepted in a message', not accepts(M, {**EXAMPLE, 'from_': 'x'}))
errors = compiles(('invoice.json', NAMES))
check('A2C-055 Java compiles the same contract', not errors, errors)
check('A2C-055 Java keeps the names of the message', '@JsonProperty("class") Class class_' in java(
    Contract('invoice.json', NAMES), 'p')['Invoice.java'] if JAVAC is None or not errors else False)
plain = python(Contract('payment-event.v1.schema.json', event))
check('A2C-055 a contract without such names keeps its public names', 'alias' not in plain and ' as _' not in plain
      and 'from datetime import datetime\n' in plain and 'class PaymentEvent(BaseModel):' in plain)
text = {'type': 'string'}
for name, path, schema, for_java, words in (
        ('two fields with one safe name', 'x.json', obj({'event-id': text, 'event_id': text}), False, ('event-id', 'event_id')),
        ('two fields with one safe name, Java', 'x.json', obj({'event-id': text, 'event_id': text}), True, ('event-id', 'event_id')),
        ('two enum values with one constant, Java', 'x.json', obj({'s': {'enum': ['in-progress', 'in_progress']}}), True,
         ('in-progress', 'in_progress')),
        ('a field without a letter', 'x.json', obj({'$': text}), True, ('$',)),
        ('a file named class', 'class.json', obj({'a': text}), False, ('class',)),
        ('a file that starts with a digit', '2024-event.json', obj({'a': text}), False, ('2024-event.json',)),
        ('a class that hides String, Java', 'x.json', obj({'string': obj({'a': text})}), True, ('String',)),
        ('a description that ends the docstring', 'x.json', obj({'a': text}, description='a """ b'), False, ('x.json',))):
    check(f'A2C-055 {name}: refused by name before anything is written',
          refused(lambda: checked((path, schema), for_java=for_java), *words))
checked(('x.json', obj({'s': {'enum': ['in-progress', 'in_progress']}})))
check('A2C-055 Python has no constants, so both enum values stay allowed', True)
for name in ('aidlc-python', 'aidlc-java'):
    d, work, request = out(), out(), copy.deepcopy(scenario(name)['request'])
    (work / 'invoice.json').write_text(json.dumps(NAMES), encoding='utf-8')
    request['a2c_sdlc']['contracts'], request['_request_dir'] = ['invoice.json'], str(work)
    try:
        report = build(request, d)
    except ValueError as error:
        report = {'success': False, 'errors': [str(error)]}
    check(f'A2C-055 {name}: the build succeeds with such a contract', report['success'], report['errors'])
    if name == 'aidlc-python' and report['success']:
        run = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'tests/test_contracts.py'],
                             cwd=report['project_root'], capture_output=True, text=True, timeout=300,
                             env={**os.environ, 'PYTHONPATH': 'src'})
        check('A2C-055 and the generated contract test passes', run.returncode == 0, run.stdout[-800:])


# ---------------------------------------------------------------- A2C-056: defaults of app settings
def hcl_value(text):
    """What Terraform reads from a quoted template without expressions; None if there is an expression in it."""
    body = re.sub(r'\$\$\{|%%\{', '', text)
    return None if '${' in body or '%{' in body else json.loads(text).replace('$${', '${').replace('%%{', '%{')


def yaml_value(text):
    """A single-quoted YAML scalar on one line."""
    match = re.fullmatch(r"'((?:[^']|'')*)'", text)
    return match and match.group(1).replace("''", "'")


def env_value(text):
    """A .env value, as Docker Compose reads it (python-dotenv also replaces ${...} inside quotes)."""
    if text.startswith("'"):
        match = re.fullmatch(r"'((?:[^'\\]|\\.)*)'", text)
        return match and match.group(1).replace("\\'", "'")
    return None if re.search(r'''['"$#`]''', text) else text.strip()


VALUES = ('Hello ${name}', '100%{x}', "it's ready", "it's ${both}", 'plain', 'a b', '# no comment', 'a # b', '"quoted"',
          'http://localhost:8080/a?b=c', ' spaces ', '$HOME', 'Grüße', '{"a": 1}', '')
for value in VALUES:
    s = settings.normalize([{'name': 'GREETING', 'default': value, 'description': f'Say {value}'}])
    for cloud in ('aws', 'gcp', 'azure'):
        block = settings.terraform(cloud, s)['settings_variables']
        found = dict(re.findall(r'(?m)^  (default|description) +=\s(.*)$', block))
        check(f'A2C-056 {cloud}: Terraform reads {value!r} unchanged', hcl_value(found['default']) == value
              and hcl_value(found['description']) == f'Say {value}', found)
    line = settings.env_example(s).strip().split('\n')[-1]
    check(f'A2C-056 .env.example gives {value!r} unchanged', line.startswith('GREETING=')
          and env_value(line.partition('=')[2]) == value, line)
    scope = {}
    exec(settings.python_module(s), scope)
    check(f'A2C-056 settings.py gives {value!r} unchanged', scope['DECLARED']['GREETING'] == value)
    if '${' in value:
        check(f'A2C-056 Java: {value!r} is refused, because Spring reads a placeholder', refused(
            lambda: settings.java_yaml(s), 'GREETING', 'Spring'))
    else:
        entry = settings.java_yaml(s).rstrip('\n').split('\n')[-1].strip()
        check(f'A2C-056 application.yml gives {value!r} unchanged', entry.startswith('greeting: ')
              and yaml_value(entry.partition(': ')[2]) == f'${{GREETING:{value}}}', entry)
for value in ('a\nTOOL_RETRIES=99', 'a\r', 'a\x00b', 'a\u2028b', 'a $${b}', '%%{x}'):
    check(f'A2C-056 the default {value!r} is refused by name',
          refused(lambda: settings.normalize([{'name': 'GREETING', 'default': value}]), 'GREETING'))
# ---------------------------------------------------------------- A2C-096: the same request gives the same files
GENERATE = """
import json, logging, sys
from pathlib import Path
from a2c_cli import build
logging.disable(logging.CRITICAL)
requests, target = Path(sys.argv[1]), Path(sys.argv[2])
for file in sorted(requests.glob('*.json')):
    request = json.loads(file.read_text(encoding='utf-8'))
    request['_request_dir'] = str(requests)
    report = build(request, target)
    assert report['success'], (file.name, report['errors'])
"""


def generated(seed):
    d = out()
    run = subprocess.run([sys.executable, '-c', GENERATE, str(HERE / 'examples' / 'requests'), str(d)], cwd=HERE, capture_output=True,
                         text=True, timeout=500, env={**os.environ, 'PYTHONHASHSEED': seed, 'PYTHONPATH': os.pathsep.join(sys.path)})
    # without the report, which holds the folder's path, and what Python compiled
    return run.stderr[-600:], {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob('*') if p.is_file()
                               and p.name != 'build-report.json' and '__pycache__' not in p.parts}


(error, one), (_, two) = generated('1'), generated('2')
check('A2C-096 every example request gives the same files in every run', len(one) > 100 and one == two,
      error or [name for name in one if one[name] != two.get(name)])

for value in ('a}b', 'a{b'):
    check(f'A2C-056 Java: the unpaired brace in {value!r} is refused', refused(
        lambda: settings.java_yaml(settings.normalize([{'name': 'GREETING', 'default': value}])), 'GREETING'))
d, request = out(), copy.deepcopy(scenario('aidlc-java')['request'])
request['a2c_sdlc']['settings'] = [{'name': 'GREETING', 'default': 'Hello ${name}'}]
check('A2C-056 aidlc-java: such a default is refused before anything is written',
      refused(lambda: build(request, d), 'GREETING') and not list(d.iterdir()))

print(f'\n{passed} checks passed, {len(failures)} failed' + ('' if JAVAC else ' (no javac: Java was not compiled)'))
sys.exit(1 if failures else 0)
