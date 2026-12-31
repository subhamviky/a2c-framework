"""coding_convention.toml and its check, alone and inside aidlc-verify.

    python smoke_test_convention.py
"""
import contextlib
import datetime as dt
import io
import subprocess
import sys
import tempfile
from pathlib import Path

from a2c_convention import PROFILES, ConventionError, load_convention, parse_convention
from a2c_convention_check import CheckError, check_branch, main as check_main
from a2c_verify import gate

passed, failures = 0, []


def check(name, ok, detail=''):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else f'\n     {str(detail)[:900]}'))
    passed, _ = passed + bool(ok), None if ok else failures.append(name)


def refused(data):
    try:
        parse_convention(data)
    except ConventionError as error:
        return str(error)
    return None


def conventions():
    default = parse_convention({})
    names = [default.render(role, 'order', 'id') for role in ('table', 'table_by_key', 'changing', 'class_attribute', 'constant')]
    check('default names', names == ['order_list', 'orders_by_id', 'order_draft', '_order', 'ORDER']
          and default.render('keys', key='order') == 'order_keys', names)
    check('default: warn, five parameters', (default.enforcement, default.max_parameters) == ('warn', 5))
    check('Java says the same in camelCase', [default.render(r, 'order', 'id', 'java') for r in ('table', 'table_by_key', 'constant')]
          == ['orderList', 'ordersById', 'ORDER'])
    check('the profiles are the default and your own', list(PROFILES) == ['e2a-default', 'custom'])
    check('refused: the removed profile', refused({'profile': 'prefix-style'}))
    check('refused: a role that only that profile had', refused({'names': {'local': 'lv_{name}'}}))
    own = parse_convention({'profile': 'custom', 'names': {'table': 'tab_{name}', 'java': {'table': '{name}Rows'}}})
    check('custom patterns, per language', (own.render('table', 'order'), own.render('table', 'order', language='java'),
                                            own.render('keys', key='order')) == ('tab_order', 'orderRows', 'order_keys'))
    for label, data in (('two roles with one pattern', {'names': {'table': '{name}_draft'}}),
                        ('an unknown placeholder', {'names': {'table': '{thing}_list'}}),
                        ('no identifier', {'names': {'table': '{name}-list'}}),
                        ('a keyword', {'names': {'structure': 'class'}}),
                        ('an unknown role', {'names': {'tables': '{name}'}}),
                        ('an unknown setting', {'max_params': 3}),
                        ('an unknown profile', {'profile': 'none'}),
                        ('a wrong limit', {'max_parameters': 0}),
                        ('a wrong enforcement', {'enforcement': 'off'}),
                        ('a wrong date', {'block_from': 'soon'})):
        check(f'refused: {label}', refused(data))
    block = parse_convention({'enforcement': 'block', 'block_from': dt.date(2027, 2, 1)})
    check('block_from warns before the date', not block.blocks(dt.date(2027, 1, 31)) and block.blocks(dt.date(2027, 2, 1)))


OLD = '''from typing import Dict, List


class Service:
    def __init__(self, store):
        self._store = store

    def untouched(self, a, b, c, d, e, f, g):
        self.last = a
'''

NEW = '''from dataclasses import dataclass
from typing import Dict, List

from e2a.agents import BaseAgent


@dataclass
class Order:
    order_id: str


class Service:
    def __init__(self, store):
        self._store = store

    def untouched(self, a, b, c, d, e, f, g):
        self.last = a

    def keep(self, request: Dict) -> None:
        first = request['id']
        self._last = first

    def cache(self, key: str, order: Order) -> None:
        self._store[key] = order
        self._count = self._count + 1

    def wide(self, ctx: object, a1: str, b1: str, c1: str, d1: str, e1: str, f1: str) -> None:
        pass

    def vague(self, data: Dict, items: List[Order], p: str) -> None:
        pass

    def wrong_role(self, order_draft: List[Order], order_list: Dict, tenant: str) -> None:
        pass

    def good(self, order_list: List[Order], order_keys: List[str], orders_by_key: Dict, policies: List[Order]) -> None:
        pass

    def helper(self, data: Dict, raw: str) -> None:
        pass

    def untyped(self, order_id):
        return order_id

    # convention: allow the payment SDK calls this with these names
    def on_event(self, data, raw, result, tmp, item, obj):
        pass

    # convention: allow
    def no_reason(self, data: str, raw: str, obj: str) -> None:
        pass


class Agent(BaseAgent):
    def _act(self, state: dict, ctx: object, io_modify: object, data: dict, raw: str, item: str, obj: str) -> dict:
        return state
'''


def git(repo, *args):
    subprocess.run(['git', '-C', str(repo), '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args],
                   check=True, capture_output=True)


def repository(root, convention=None):
    repo = Path(root)
    git(repo, 'init', '-q', '-b', 'main')
    (repo / 'svc').mkdir()
    (repo / 'svc' / 'service.py').write_text(OLD)
    if convention is not None:
        (repo / 'svc' / 'coding_convention.toml').write_text(convention)
    git(repo, 'add', '-A')
    git(repo, 'commit', '-qm', 'base')
    git(repo, 'checkout', '-qb', 'change')
    (repo / 'svc' / 'service.py').write_text(NEW)
    (repo / 'svc' / 'tests').mkdir()
    (repo / 'svc' / 'tests' / 'test_service.py').write_text('def test_x(data, raw, obj):\n    assert data\n')
    git(repo, 'add', '-A')
    git(repo, 'commit', '-qm', 'change')
    return repo


def quiet(call, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return call(*args)


def branches():
    with tempfile.TemporaryDirectory() as root:
        repo = repository(root)
        check('without the file nothing is checked', check_branch(repo / 'svc', 'main') is None)
        report = gate(repo / 'svc', 'main')
        check('without the file the gate report has no convention check', 'convention' not in report['checks'], report['checks'])
    with tempfile.TemporaryDirectory() as root:
        repo = repository(root, 'profile = "e2a-default"\n')
        report = check_branch(repo / 'svc', 'main')
        found = '\n'.join(report['findings'])

        def reported(function, kind):
            return any(f' {function}: [{kind}]' in line for line in report['findings'])

        check('an unchanged function is not reported', 'untouched' not in found, found)
        check('the constructor and a test file are not reported', '__init__' not in found and 'test_service' not in found, found)
        check('request data on self', reported('Service.keep', 'state'), found)
        check('a store entry and a counter are no request data', 'Service.cache' not in found, found)
        check('too many parameters, ctx not counted', '6 parameters' in found and reported('Service.wide', 'parameters'), found)
        check('generic names and single letters', sum(' Service.vague: [names]' in line for line in report['findings']) == 3, found)
        check('a prefix or ending of another role', sum(' Service.wrong_role: [names]' in line for line in report['findings']) == 2, found)
        check('good plain names are no finding', 'Service.good' not in found, found)
        check('a helper with two parameters may say data and raw', 'Service.helper' not in found, found)
        check('missing types', reported('Service.untyped', 'types'), found)
        check('an exemption with a reason', 'on_event' not in found and len(report['exemptions']) == 1, (found, report['exemptions']))
        check('an exemption without a reason', reported('Service.no_reason', 'exemption') and reported('Service.no_reason', 'names'), found)
        check('an E2A hook keeps its names and parameters', 'Agent._act' not in found, found)
        check('warn: findings, and the check passes', report['passed'] and report['findings'])
        verified = gate(repo / 'svc', 'main')
        check('the gate warns and passes', verified['checks']['convention'].startswith('warning only')
              and not [f for f in verified['failures'] if f.startswith('convention')], verified['checks'])
        check('the command exits 0', quiet(check_main, ['--project', str(repo / 'svc'), '--base', 'main']) == 0)
        try:
            check_branch(repo / 'svc', 'no-such-branch')
            check('a missing base is an error', False)
        except CheckError:
            check('a missing base is an error', True)
        git(repo, 'checkout', '-q', '--orphan', 'alone')
        git(repo, 'commit', '-qm', 'no common commit')
        check('no merge base: the command exits 2', quiet(check_main, ['--project', str(repo / 'svc'), '--base', 'main']) == 2)
    with tempfile.TemporaryDirectory() as root:
        repo = repository(root, 'enforcement = "block"\n')
        verified = gate(repo / 'svc', 'main')
        check('block: the gate fails', not verified['passed'] and any(f.startswith('convention:') for f in verified['failures']),
              verified['failures'])
        check('block: the command exits 1', quiet(check_main, ['--project', str(repo / 'svc'), '--base', 'main']) == 1)
    with tempfile.TemporaryDirectory() as root:
        repo = repository(root, 'profile = "custom"\n[names]\ntable = "tab_{name}"\n')
        found = '\n'.join(check_branch(repo / 'svc', 'main')['findings'])
        check('custom: a typed table that does not match its pattern', '`policies`' in found and 'tab_{name}' in found, found)
    with tempfile.TemporaryDirectory() as root:
        repo = repository(root, 'profile = "nope"\n')
        verified = gate(repo / 'svc', 'main')
        check('a wrong convention file fails the gate', not verified['passed'] and 'unknown profile' in str(verified['failures']),
              verified['failures'])
        check('load_convention says so too', _raises(lambda: load_convention(repo / 'svc')))


def _raises(call):
    try:
        call()
    except ConventionError:
        return True
    return False


if __name__ == '__main__':
    conventions()
    branches()
    print(f'{len(failures)} failed, {passed} checks passed')
    sys.exit(1 if failures else 0)
