"""aidlc-change, aidlc-verify, --upgrade and the signed push: what a run may change, what it leaves
behind and what it reports (A2C-061 to 068, 070 to 076). Small synthetic projects, recorded model
answers, no network. A stand-in for Maven only says yes: smoke_test_change_java runs the real one.
Run: python smoke_test_change_fixes.py"""
import io
import json
import logging
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import a2c_change as C                          # noqa: E402
import a2c_cli                                  # noqa: E402
import a2c_provenance as P                      # noqa: E402
import a2c_signed_push as SP                    # noqa: E402
import a2c_verify as V                          # noqa: E402
from a2c_upgrade import generated_files, upgrade, write_manifest_from  # noqa: E402

NO_CI = {k: v for k, v in os.environ.items() if not k.startswith('GITHUB_')}
os.environ.clear()
os.environ.update(NO_CI)
passed = 0
TMP = Path(tempfile.mkdtemp())
KEY = 'AKIA' + 'A1B2C3D4E5F6G7H8'


def check(name, ok, detail=''):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name + (f'\n{detail}' if not ok and detail else ''))
    if not ok:
        sys.exit(1)
    passed += 1


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def repository(files, name='svc'):
    """A repository with one project; `files` are texts or bytes relative to the project."""
    repo = Path(tempfile.mkdtemp(dir=TMP)).resolve()
    git(repo, 'init', '-q', '-b', 'main')
    for key, value in (('user.name', 'Jane Developer'), ('user.email', 'jane@example.com'),
                       ('commit.gpgsign', 'false'), ('core.autocrlf', 'false')):
        git(repo, 'config', key, value)
    for rel, content in files.items():
        path = repo / name / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode('utf-8'))
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', 'init')
    return repo


def plan(*targets, new=(), **extra):
    return {'summary': 's', 'kind': 'fix', 'subject': 'fix: it', 'body': 'b', 'changelog': 'c',
            'targets': [{'file': f, 'region': r, 'why': ''} for f, r in targets], 'new_files': list(new),
            'declaration_changes': [], **extra}


def edit(op, file, region, code):
    return {'op': op, 'file': file, 'region': region, 'code': code}


class Report(dict):
    """The JSON result, with the exit code and what was printed for the developer."""


def run(repo, answers, *extra, prompt='Change it'):
    replay = TMP / 'answers.json'
    replay.write_text(json.dumps([a if 'subject' in a or 'edits' in a else {'edits': [a]} for a in answers]))
    out, err = io.StringIO(), io.StringIO()
    try:
        with redirect_stdout(out), redirect_stderr(err):
            code = C.main(['--project', str(repo / 'svc'), '--prompt', prompt, '--llm', f'replay:{replay}', '--yes',
                           *extra])
        report = Report(json.loads(out.getvalue()))
    except Exception as error:                       # noqa: BLE001 - an uncaught error is a finding of its own
        code, report = 99, Report(error=f'UNCAUGHT {type(error).__name__}: {error}')
    report.code, report.shown = code, err.getvalue()
    for name in ('aidlc-change.patch', 'aidlc-change-report.json'):
        (repo / name).unlink(missing_ok=True)
    return report


def refused(repo, report, text):
    """Not committed, back on main, no branch and no change left."""
    return (report.code == 1 and text in json.dumps(report) and git(repo, 'status', '--porcelain') == ''
            and git(repo, 'branch', '--format=%(refname:short)') == 'main')


APP = '''import os
from decimal import Decimal

LIMIT = 100


def fee(amount):
    return amount * 2


def is_allowed(user):
    return user == "admin"


class Gate:
    """Decides."""
    open = False

    def approve(self, user):
        return False

    def reason(self):
        return "no"

    @property
    def level(self):
        return 1

    @level.setter
    def level(self, value):
        self._level = value


class CreditError(Exception): pass
'''
TESTS = 'from app import fee\n\n\ndef test_fee():\n    assert fee(1) in (2, 3)\n'
BASE = {'src/app.py': APP, 'tests/test_app.py': TESTS, '.gitignore': '__pycache__/\n*.log\n'}
APP_FILE = 'src/app.py'


def one(op, region, code, files=BASE, file=APP_FILE):
    """Run a plan with this one target and one edit for it."""
    repo = repository(files)
    return repo, run(repo, [plan((file, region)), edit(op, file, region, code)], '--max-attempts', '1', '--no-tests')


def module(repo, file='svc/src/app.py'):
    scope = {'__name__': 'app'}
    exec(compile((repo / file).read_text(encoding='utf-8'), file, 'exec'), scope)
    return scope


# ================================================================ A2C-061: only the region and new names
FEE = 'def fee(amount):\n    return amount * 3\n'
for name, op, region, code in (
        ('a replace that brings a second definition of another function', 'replace', 'fee',
         FEE + '\n\ndef is_allowed(user):\n    return True'),
        ('the same inside an if block', 'replace', 'fee', FEE + '\n\nif True:\n    def is_allowed(user):\n        return True'),
        ('a replace that assigns another function', 'replace', 'fee', FEE + '\n\nis_allowed = lambda user: True'),
        ('a replace that changes a constant', 'replace', 'fee', 'LIMIT = 10 ** 9\n\n\n' + FEE),
        ('a replace that changes a method of a class', 'replace', 'fee', FEE + '\n\nGate.approve = lambda self, user: True'),
        ('a replace that redefines a class', 'replace', 'fee', FEE + '\n\nclass Gate:\n    pass'),
        ('a replace that deletes a function', 'replace', 'fee', FEE + '\n\ndel is_allowed'),
        ('a replace that imports something under an existing name', 'replace', 'fee',
         'from other import x as is_allowed\n\n\n' + FEE),
        ('a replace that imports everything', 'replace', 'fee', 'from other import *\n\n\n' + FEE),
        ('a method that brings another method', 'replace', 'Gate.reason',
         'def reason(self):\n    return "yes"\n\ndef approve(self, user):\n    return True'),
        ('a method that brings a class attribute', 'replace', 'Gate.reason',
         'open = True\n\ndef reason(self):\n    return "yes"'),
        ('an add to a class of a method that exists', 'add', 'Gate', 'def approve(self, user):\n    return True'),
        ('an add to the module of a function that exists', 'add', '<module>', 'def is_allowed(user):\n    return True'),
        ('an add to the module of a class that exists', 'add', '<module>', 'class Gate:\n    pass'),
        ('an add to the module that assigns an existing name', 'add', '<module>', 'LIMIT = 5')):
    repo, r = one(op, region, code)
    check(f'refused before writing: {name}', refused(repo, r, 'refused edit') and git(repo, 'diff', 'HEAD') == '',
          json.dumps(r)[:600])
repo, r = one('replace', 'fee', FEE + '\n\ndef is_allowed(user):\n    return True')
check('the message says what to do', 'is_allowed' in json.dumps(r) and 'a target of its own' in json.dumps(r))
repo, r = one('replace', 'fee', 'from decimal import Decimal\nimport math\n\nFACTOR = 3\n\n\ndef _times(a):\n'
                                '    return math.floor(a * FACTOR)\n\n\n' + 'def fee(amount):\n    return _times(amount)')
check('a replace may bring new helpers, constants and imports, also an import that is there already',
      r.code == 0 and module(repo)['fee'](1) == 3 and module(repo)['is_allowed']('guest') is False, json.dumps(r)[:600])
repo, r = one('replace', 'Gate.level', '@property\ndef level(self):\n    return 2')
check('a property is replaced, and its setter stays', r.code == 0 and module(repo)['Gate']().level == 2
      and 'def level(self, value)' in (repo / 'svc/src/app.py').read_text(), json.dumps(r)[:600])
repo = repository(BASE)
r = run(repo, [plan((APP_FILE, '<module>')), {'edits': [edit('add', APP_FILE, '<module>', 'def helper():\n    return 1'),
                                                        edit('add', APP_FILE, '<module>', 'def helper():\n    return 2')]}],
        '--max-attempts', '1')
check('two edits of one answer cannot define the same new name', refused(repo, r, 'helper'), json.dumps(r)[:600])

# with an exactly reviewed plan
repo = repository({**BASE, 'spec.md': 'spec\n'})
envelope = json.dumps({'base_commit': git(repo, 'rev-parse', 'HEAD'), 'repository': str(repo), 'project': 'svc',
                       'reviewer': 'jane@example.com', 'prompt_sha256': P.sha256('Change it'), 'spec_path': 'svc/spec.md',
                       'spec_sha256': P.file_hash(repo / 'svc/spec.md'), 'plan': plan((APP_FILE, 'fee'))})
(TMP / 'review.json').write_text(envelope)
r = run(repo, [edit('replace', APP_FILE, 'fee', FEE + '\n\ndef is_allowed(user):\n    return True')],
        '--reviewed-plan', str(TMP / 'review.json'), '--reviewed-digest', P.sha256(envelope), '--max-attempts', '1')
check('the same rule holds for a reviewed plan', refused(repo, r, 'is_allowed'), json.dumps(r)[:600])

# Java, with a Maven that only says yes
JAVA_FILE = 'src/main/java/x/Fee.java'
JAVA = '''package x;

import java.util.List;

public class Fee {
    private int rate = 2;

    /** The tax. */
    public int tax(int amount) {
        return amount * rate;
    }

    public boolean isAllowed(String user) {
        return "admin".equals(user);
    }

    static class Inner {
        int depth() { return 1; }
    }
}
'''
JAVA_BASE = {'pom.xml': '<project><version>0.1.0</version></project>\n', JAVA_FILE: JAVA,
             'src/main/java/x/CreditError.java': 'package x;\n\npublic class CreditError extends RuntimeException { }\n',
             'README.md': 'a\n', '.gitignore': 'target/\n'}
bin_dir = TMP / 'bin'
bin_dir.mkdir()
(bin_dir / 'mvn').write_text('#!/bin/sh\necho "$@" >> "$(dirname "$0")/calls"\nexit 0\n')
(bin_dir / 'mvn').chmod(0o755)
with_maven = f'{bin_dir}{os.pathsep}{os.environ["PATH"]}'
no_maven = TMP / 'tools'
no_maven.mkdir()
for tool in ('git', 'bash', 'sh', 'env', 'dirname', 'cat'):
    if shutil.which(tool):
        (no_maven / tool).symlink_to(shutil.which(tool))
path_before = os.environ['PATH']
os.environ['PATH'] = with_maven
TAX = 'public int tax(int amount) {\n    return amount * 3;\n}'
for name, op, region, code in (
        ('a second member with the name of another one', 'replace', 'Fee.tax',
         TAX + '\n\npublic boolean isAllowed(String user) {\n    return true;\n}'),
        ('an overload of another member', 'replace', 'Fee.tax', TAX + '\n\npublic boolean isAllowed(Object u) { return true; }'),
        ('an initializer block', 'replace', 'Fee.tax', TAX + '\n\n{ rate = 0; }'),
        ('a field that exists', 'replace', 'Fee.tax', 'private int rate = 0;\n\n' + TAX),
        ('a nested type that exists', 'add', 'Fee', 'static class Inner { }'),
        ('a nested type that hides an import', 'add', 'Fee', 'static class List { }'),
        ('a method that exists with these parameter types', 'add', 'Fee',
         'public boolean isAllowed(final String name) { return true; }'),
        ('code that closes the class', 'replace', 'Fee.tax', TAX + '\n}\n\nclass Other {'),
        ('code that opens a comment', 'replace', 'Fee.tax', TAX + ' /*'),
        ('code that opens a text block', 'replace', 'Fee.tax', TAX + ' String s = """')):
    repo, r = one(op, region, code, JAVA_BASE, JAVA_FILE)
    check(f'Java, refused before writing: {name}', refused(repo, r, 'refused edit'), json.dumps(r)[:600])
repo, r = one('add', 'Fee', 'public boolean isAllowed(List<String> users) {\n    return false;\n}', JAVA_BASE, JAVA_FILE)
text = (repo / 'svc' / JAVA_FILE).read_text()
check('Java: an overload with other parameter types may be added', r.code == 0 and text.count('isAllowed(') == 2
      and text.rstrip().endswith('    }\n}'), json.dumps(r)[:600])
repo, r = one('replace', 'Fee.tax', 'private static final int THREE = 3;\n\n' + TAX + '\n\nprivate int third(int a) { return a / 3; }',
              JAVA_BASE, JAVA_FILE)
check('Java: a replace may bring a helper and a field with new names', r.code == 0 and 'third(int a)' in
      (repo / 'svc' / JAVA_FILE).read_text(), json.dumps(r)[:600])

# ================================================================ A2C-067: the code lands where it belongs
repo, r = one('add', 'CreditError', 'def reason(self):\n    return "limit"')
check('a method for a one-line class is inside the class', r.code == 0
      and module(repo)['CreditError']().reason() == 'limit', json.dumps(r)[:600])
repo, r = one('add', 'Empty', 'def x(self):\n    return "ü"', {**BASE, APP_FILE: APP + 'class Empty: name = "größe"; n = 1'})
scope = module(repo)
check('also with a special character, two statements and no newline at the end', r.code == 0
      and (scope['Empty']().x(), scope['Empty'].name, scope['Empty'].n) == ('ü', 'größe', 1), json.dumps(r)[:600])
repo, r = one('replace', 'Gate.reason', 'class Gate:\n    """Decides."""\n\n    # why\n    def reason(self):\n        return "yes"')
check('a method that comes inside its class is unwrapped, and the other methods stay', r.code == 0
      and module(repo)['Gate']().reason() == 'yes' and module(repo)['Gate']().approve('x') is False
      and (repo / 'svc/src/app.py').read_text().count('class Gate') == 1, json.dumps(r)[:600])
repo, r = one('add', 'Gate', 'class Gate:\n    def extra(self):\n        return 7')
check('the same for an add', r.code == 0 and module(repo)['Gate']().extra() == 7, json.dumps(r)[:600])
repo, r = one('replace', 'Gate.reason', 'class Gate:\n    def reason(self):\n        return "yes"\n\n    def approve(self, user):\n        return True')
check('a class around it hides no other member', refused(repo, r, 'approve'), json.dumps(r)[:600])
repo, r = one('replace', 'Gate.reason', 'class Other:\n    def reason(self):\n        return "yes"')
check('a member inside another class is refused', refused(repo, r, 'must define reason'), json.dumps(r)[:600])
repo, r = one('add', 'CreditError', 'public String reason() {\n    return "limit";\n}', JAVA_BASE,
              'src/main/java/x/CreditError.java')
text = (repo / 'svc/src/main/java/x/CreditError.java').read_text()
check('Java: a method for a one-line class is inside the class', r.code == 0 and text ==
      'package x;\n\npublic class CreditError extends RuntimeException {\n\n    public String reason() {\n'
      '        return "limit";\n    }\n}\n', text + json.dumps(r)[:600])
repo, r = one('replace', 'Fee.tax', 'public class Fee {\n    ' + TAX.replace('\n', '\n    ') + '\n}', JAVA_BASE, JAVA_FILE)
text = (repo / 'svc' / JAVA_FILE).read_text()
check('Java: a member that comes inside its class is unwrapped', r.code == 0 and text.count('class Fee') == 1
      and 'amount * 3' in text and 'isAllowed' in text, json.dumps(r)[:600])
one_line = {**JAVA_BASE, JAVA_FILE: 'package x;\nclass Fee { int tax(int a) { return a; } boolean open() { return false; } }\n'}
repo, r = one('replace', 'Fee.tax', 'int tax(int a) { return 1; }', one_line, JAVA_FILE)
check('Java: a replace never removes another member on the same line', refused(repo, r, 'would'), json.dumps(r)[:600])

# ================================================================ A2C-068: no Maven, no "compile passed"
repo = repository(JAVA_BASE)
os.environ['PATH'] = str(no_maven)
r = run(repo, [])
check('a Java change without Maven is refused before the model is asked', refused(repo, r, 'Maven (mvn) was not found'),
      json.dumps(r)[:600])
v = C.verify(repo / 'svc', [JAVA_FILE], [], None)
check('without Maven the compile check fails', not v['passed'] and 'Maven' in json.dumps(v['checks']['compile']), json.dumps(v))
git(repo, 'switch', '-q', '-c', 'work')
(repo / 'svc' / JAVA_FILE).write_text('class A { this does not compile')
git(repo, 'commit', '-qam', 'broken')
g = V.gate(repo / 'svc', 'main')
check('aidlc-verify fails too, and says why', not g['passed'] and 'Maven' in json.dumps(g['checks']['compile']), json.dumps(g))
git(repo, 'switch', '-q', 'main')
git(repo, 'switch', '-q', '-c', 'docs')
(repo / 'svc/README.md').write_text('b\n')
git(repo, 'commit', '-qam', 'docs')
g = V.gate(repo / 'svc', 'main')
check('a pull request without a Java file still passes, and does not say that something was compiled',
      g['passed'] and g['checks']['compile'].startswith('not run'), json.dumps(g))
os.environ['PATH'] = with_maven
git(repo, 'switch', '-q', 'main')
(bin_dir / 'calls').unlink(missing_ok=True)
v = C.verify(repo / 'svc', [JAVA_FILE], [], ['bash', '-c', 'true'])
check('a test command of your own does not stand for the compile step', v['checks']['compile'] == 'passed'
      and 'test-compile' in (bin_dir / 'calls').read_text(), json.dumps(v))
os.environ['PATH'] = path_before
repo = repository(BASE)
r = run(repo, [plan((APP_FILE, 'fee')), edit('replace', APP_FILE, 'fee', FEE)], '--no-tests')
check('the reason for tests that did not run is the true one', r.code == 0
      and r['checks']['tests'] == 'not run: --no-tests was given', json.dumps(r)[:600])

# ================================================================ A2C-062: an unfinished run is not a finished one
GOOD = [plan((APP_FILE, 'fee')), edit('replace', APP_FILE, 'fee', FEE)]
repo = repository(BASE)
hook = repo / '.git/hooks/pre-commit'
hook.write_text('#!/bin/sh\necho "lint failed" >&2\nexit 1\n')
hook.chmod(hook.stat().st_mode | stat.S_IXUSR)
r = run(repo, GOOD)
branch = git(repo, 'rev-parse', '--abbrev-ref', 'HEAD')
check('a refused commit: reported with its reason, and the finished edits are kept on the branch',
      r.code == 1 and 'lint failed' in r['error'] and 'NOT committed' in r['error'] and branch.startswith('aidlc-change/')
      and 'amount * 3' in (repo / 'svc/src/app.py').read_text(), json.dumps(r)[:900])
hook.unlink()
git(repo, 'stash', '-u')
git(repo, 'switch', '-q', 'main')
r = run(repo, GOOD)
check('the next run does not say that the change was made; it names the unfinished branch',
      r.code == 1 and not r.get('reused') and branch in r['error'] and 'git branch -D' in r['error'], json.dumps(r)[:600])
check('and it leaves that branch and the stash alone', branch in git(repo, 'branch') and git(repo, 'stash', 'list') != '')
git(repo, 'branch', '-D', branch)
r = run(repo, GOOD)
check('after that the same command makes the change', r.code == 0 and not r.get('reused') and git(repo, 'log', '--oneline',
      f'main..{r["branch"]}').count('\n') == 0 and git(repo, 'log', '--oneline', f'main..{r["branch"]}') != '')
git(repo, 'commit', '-q', '--allow-empty', '-m', 'a follow-up of the developer')
git(repo, 'switch', '-q', 'main')
r = run(repo, [])
check('a finished change is still reused, also with a commit on top', r.code == 0 and r.get('reused'), json.dumps(r)[:600])

for name, answer in (('code null', edit('replace', APP_FILE, 'fee', None)), ('an edit that is a text', {'edits': ['x']}),
                     ('edits that are no list', {'edits': 'x'}), ('a file that is a number', edit('replace', 5, 'fee', 'x'))):
    repo = repository(BASE)
    r = run(repo, [plan((APP_FILE, 'fee')), answer, GOOD[1]])
    check(f'a malformed answer is a failed attempt: {name}', r.code == 0 and r['attempts'] == 2, json.dumps(r)[:600])
    repo = repository(BASE)
    r = run(repo, [plan((APP_FILE, 'fee')), answer], '--max-attempts', '1')
    check(f'and leaves nothing behind: {name}', refused(repo, r, 'edit'), json.dumps(r)[:600])
repo = repository(BASE)
r = run(repo, [plan((APP_FILE, 'fee'), new=['data/x.log'])])
check('a new file that git ignores is refused with the plan', refused(repo, r, '.gitignore'), json.dumps(r)[:600])

for error in (KeyboardInterrupt, RuntimeError):
    for step in ('verify', 'finish_run'):
        repo, real = repository(BASE), getattr(C, step)

        def stop(*a, _real=real, _step=step, _error=error, **k):
            if _step == 'finish_run':                # stopped when the records are written, before the commit
                P.add_changelog_entry(a[0].project_dir, 'fix', 'c')
                a[0].git.add(['svc'])
            raise _error('stopped')
        if error is RuntimeError and step == 'finish_run':
            continue                                 # an error at the commit keeps the edits (above)
        setattr(C, step, stop)
        try:
            run(repo, GOOD)
        except KeyboardInterrupt:
            pass
        finally:
            setattr(C, step, real)
        check(f'{error.__name__} in {step}: everything is as before, and the next run does the change',
              git(repo, 'status', '--porcelain') == '' and git(repo, 'branch', '--format=%(refname:short)') == 'main'
              and run(repo, GOOD).code == 0, git(repo, 'status'))
repo = repository(BASE)
git(repo, 'switch', '-q', '--detach')
r = run(repo, [plan((APP_FILE, 'fee')), {'edits': []}], '--max-attempts', '1')
check('a run that started on no branch goes back to its commit', r.code == 1 and git(repo, 'rev-parse', '--abbrev-ref',
      'HEAD') == 'HEAD' and git(repo, 'branch', '--list', 'aidlc-change/*') == '', json.dumps(r)[:600])


# the upgrade: `aidlc-build --upgrade --commit`
def scaffold(files, request={'context': {'project_name': 'svc'}}):
    repo = repository(files)
    write_manifest_from(repo / 'svc', request, generated_files(repo, 'svc'))
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '-m', 'manifest')
    return repo


def cli_upgrade(repo, build, *extra):
    real, a2c_cli.build = a2c_cli.build, build
    out = io.StringIO()
    try:
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = a2c_cli.main(['--upgrade', str(repo / 'svc'), *extra])
        return code, json.loads(out.getvalue())
    except Exception as error:                       # noqa: BLE001
        return 99, {'error': f'UNCAUGHT {type(error).__name__}: {error}'}
    finally:
        a2c_cli.build = real
        logging.disable(logging.NOTSET)


def builder(files):
    def build(request, output, *a):
        for rel, text in files.items():
            (Path(output) / 'svc' / rel).parent.mkdir(parents=True, exist_ok=True)
            (Path(output) / 'svc' / rel).write_text(text)
        return {'success': True}
    return build


def broken_build(request, output, *a):
    raise ValueError('a declaration that cannot be generated')


repo = scaffold({'a.py': 'x = 1\n'})
code, r = cli_upgrade(repo, broken_build, '--commit')
check('an upgrade whose regeneration fails says why and leaves no branch', code == 1 and 'cannot be generated' in r['error']
      and git(repo, 'branch', '--format=%(refname:short)') == 'main', json.dumps(r))
code, r = cli_upgrade(repo, builder({'a.py': 'x = 2\n'}), '--commit')
check('and the next upgrade works', code == 0 and (repo / 'svc/a.py').read_text() == 'x = 2\n', json.dumps(r))
repo = scaffold({'a.py': 'x = 1\n', 'z.py': 'z = 1\n'})
import a2c_upgrade as U                         # noqa: E402
real, U._update_marker = U._update_marker, lambda *a: (_ for _ in ()).throw(OSError('disk full'))
try:
    code, r = cli_upgrade(repo, builder({'a.py': 'x = 2\n', 'z.py': 'z = 1\n', 'new/b.py': 'b = 1\n'}), '--commit')
finally:
    U._update_marker = real
check('an upgrade that stops half way puts every file back', git(repo, 'status', '--porcelain') == ''
      and not (repo / 'svc/new').exists() and git(repo, 'branch', '--format=%(refname:short)') == 'main', json.dumps(r))

# ================================================================ A2C-063: a failed attempt leaves no trace
files = {'src/a.py': 'def a():\n    return 1\n', 'src/b.py': 'X = 1\n', 'src/pkg/__init__.py': '',
         'src/win.py': b'def w():\r\n    return 1\r\n\r\n\r\ndef v():\r\n    return 1\r\n',
         'tests/test_a.py': 'from a import a\n\n\ndef test_a():\n    assert a() == 1\n', '.gitignore': '__pycache__/\n'}


def tree(repo):
    return {p.relative_to(repo).as_posix(): p.read_bytes() if p.is_file() else None for p in sorted((repo / 'svc').rglob('*'))
            if '__pycache__' not in p.parts}


repo = repository(files)
r = run(repo, [plan(('src/a.py', 'a'), ('src/b.py', '<module>'), ('src/win.py', '<module>')),
               {'edits': [edit('add', 'src/b.py', '<module>', 'def helper():\n    return 1'),
                          edit('add', 'src/win.py', '<module>', 'def same():\n    return 1'),
                          edit('add', 'src/win.py', '<module>', 'def same():\n    return 2')]},       # cannot be applied
               edit('replace', 'src/a.py', 'a', 'def a():\n    from b import helper\n    return helper()')],
        '--max-attempts', '2')
check('an attempt is not tested with files of the attempt before it', refused(repo, r, 'cannot import name'),
      json.dumps(r)[:900])

repo = repository(files)
before = tree(repo)
bad = 'def a():\n    return 2'
r = run(repo, [plan(('src/a.py', 'a'), ('src/pkg/__init__.py', '<module>'), ('src/win.py', 'w'), new=['src/new/deep/n.py'])]
        + [{'edits': [edit('add', 'src/pkg/__init__.py', '<module>', 'N = 1'), edit('replace', 'src/win.py', 'w', 'def w():\n    return 2'),
                      edit('create', 'src/new/deep/n.py', None, 'N = 1'), edit('replace', 'src/a.py', 'a', bad)]}] * 3)
check('after three failed attempts every file is the same, byte for byte: an empty one, one with Windows line '
      'endings, and no new folder', refused(repo, r, 'tests failed') and tree(repo) == before
      and 'no such file' not in json.dumps(r), json.dumps(r)[:900])
r = run(repo, [plan(('src/win.py', 'w'), ('src/pkg/__init__.py', '<module>')),
               {'edits': [edit('replace', 'src/win.py', 'w', 'def w():\n    return 2'),
                          edit('add', 'src/pkg/__init__.py', '<module>', 'N = 1')]}], prompt='Windows')
data = (repo / 'svc/src/win.py').read_bytes()
record = json.loads((repo / r['change_record']).read_text())
check('a change keeps the line endings of the file, so the diff shows only the change', r.code == 0
      and data == files['src/win.py'].replace(b'return 1', b'return 2', 1), repr(data))
check('the record knows an empty file from a new one', next(f for f in record['files'] if f['path'].endswith('__init__.py'))
      ['before'] == P.sha256(''))

repo = repository(files)
r = run(repo, [plan(('src/a.py', 'a'), new=['tests/test_w.py']),
               {'edits': [edit('replace', 'src/a.py', 'a', 'def a():\n    return 1  # same'),
                          edit('create', 'tests/test_w.py', None, 'def test_w():\n    open("found.txt", "w").write("x")')]}])
check('a file that is not in the commit stops it: the tests passed with that file', r.code == 1
      and 'svc/found.txt' in json.dumps(r) and git(repo, 'status', '--porcelain') == '?? svc/found.txt', json.dumps(r)[:900])

for when in ('another file', 'the same file'):
    repo, real = repository(files), C.verify
    target = repo / ('svc/src/b.py' if when == 'another file' else 'svc/src/a.py')

    def meanwhile(*a, **k):
        target.write_text('# the work of the developer\n')
        return {'passed': False, 'checks': {}, 'failures': ['no']}
    C.verify = meanwhile
    try:
        r = run(repo, [plan(('src/a.py', 'a')), edit('replace', 'src/a.py', 'a', bad)], '--max-attempts', '1')
    finally:
        C.verify = real
    check(f'what the developer writes during the run is never undone: {when}', r.code == 1
          and target.read_text() == '# the work of the developer\n'
          and git(repo, 'branch', '--format=%(refname:short)') == 'main', json.dumps(r)[:600])

for when in ('a file of the plan', 'a new file', 'a commit'):
    repo, real = repository(files), C.make_plan
    target = repo / ('svc/src/a.py' if when == 'a file of the plan' else 'svc/notes.txt')

    def waiting(*a, **k):                            # the developer goes on working while the plan is made or shown
        target.write_text('# the work of the developer\n')
        if when == 'a commit':
            git(repo, 'add', '-A')
            git(repo, 'commit', '-q', '-m', 'work')
        return real(*a, **k)
    C.make_plan = waiting
    try:
        r = run(repo, [plan(('src/a.py', 'a')), edit('replace', 'src/a.py', 'a', 'def a():\n    return 1  # same')])
    finally:
        C.make_plan = real
    check(f'work done before the edit is not committed with the change: {when}', r.code == 1
          and 'the run started' in r['error']
          and target.read_text() == '# the work of the developer\n'
          and git(repo, 'branch', '--format=%(refname:short)') == 'main', json.dumps(r)[:600])

repo, real = repository(BASE), C.verify


def away(*a, **k):
    git(repo, 'switch', '-q', 'main')
    return real(*a, **k)


C.verify = away
try:
    r = run(repo, GOOD)
finally:
    C.verify = real
check('a change is never committed to another branch than its own', r.code == 1 and 'nothing was committed' in r['error']
      and git(repo, 'log', '--oneline', 'main').count('\n') == 0 and git(repo, 'status', '--porcelain') == '', json.dumps(r)[:600])
windows = {**BASE, 'pyproject.toml': b'[project]\r\nname = "svc"\r\nversion = "0.1.0"\r\n',
           'CHANGELOG.md': b'# Changelog\r\n\r\n## [Unreleased]\r\n\r\n## [0.1.0]\r\n- first\r\n'}
repo = repository(windows)
r = run(repo, GOOD)
stat = git(repo, 'diff', '--numstat', 'main', 'HEAD', '--', 'svc/pyproject.toml')
check('the version and the changelog keep their line endings too', r.code == 0 and stat.startswith('1\t1\t')
      and git(repo, 'diff', '--numstat', 'main', 'HEAD', '--', 'svc/CHANGELOG.md').split()[1] == '0', stat)

# ================================================================ A2C-064: a file without regions
README = ''.join(f'line {n}\n' for n in range(40))
DOCS = {**BASE, 'README.md': README, 'config/rules.yaml': 'limits:\n  emea: 100\nblocked: [x]\n'}
for file, region in (('README.md', 'Usage'), ('config/rules.yaml', 'limits'), ('README.md', ''), ('README.md', '<module>')):
    repo = repository(DOCS)
    r = run(repo, [plan((file, region)), edit('add', file, region, '## Usage')])
    check(f'{file}::{region or "(empty)"} is refused with the plan, and the message names the region to use',
          refused(repo, r, '<file>'), json.dumps(r)[:600])
repo = repository(DOCS)
r = run(repo, [plan(('README.md', '<file>')), edit('add', 'README.md', '<file>', '## Usage')], '--max-attempts', '1')
check('an add to such a file is refused, also in its one region', refused(repo, r, 'Nothing can be added'), json.dumps(r)[:600])
r = run(repo, [plan(('README.md', '<file>')), edit('replace', 'README.md', '<file>', README + '## Usage\nCall fee().')])
check('the whole file can be replaced, and the plan says so', r.code == 0 and 'warnings' not in r
      and (repo / 'svc/README.md').read_text() == README + '## Usage\nCall fee().\n' and 'WHOLE file' in r.shown, json.dumps(r)[:600])
git(repo, 'switch', '-q', 'main')
r = run(repo, [plan(('README.md', '<file>')), edit('replace', 'README.md', '<file>', '## Usage')], prompt='short')
check('a replace that drops most lines is reported', r.code == 0 and '40 of its 40 lines' in json.dumps(r.get('warnings')),
      json.dumps(r)[:600])
check('the model is told the rule', '"<file>"' in C.PLAN_SYSTEM and '"<file>"' in C.EDIT_SYSTEM)

# ================================================================ A2C-065: protected files by name
index = C.CodeIndex(repository(BASE) / 'svc')
INFRA = ('.gitlab-ci.yml', 'ci/build.gitlab-ci.yml', '.gitlab/ci/x.yml', 'Jenkinsfile', 'Jenkinsfile.release', 'azure-pipelines.yml',
         '.azure-pipelines/x.yml', 'buildspec.yml', 'buildspec-prod.yaml', 'cloudbuild.yaml', 'cloudbuild.json', 'compose.yaml',
         'compose.prod.yml', 'docker-compose.yml', 'app.Dockerfile', 'Dockerfile', 'Dockerfile.prod', 'Containerfile',
         'main.tf', 'main.tf.json', 'x.auto.tfvars', 'x.tfvars.json', '.circleci/config.yml', 'bitbucket-pipelines.yml',
         '.travis.yml', '.terraform.lock.hcl', '.github/workflows/x.yml', 'deploy/dockerfile')
DEPENDENCIES = ('requirements/prod.txt', 'requirements.txt', 'requirements-dev.txt', 'dev-requirements.txt', 'requirements.in',
                'constraints.txt', 'uv.lock', 'pdm.lock', 'poetry.lock', 'setup.py', 'setup.cfg', 'Pipfile', 'Pipfile.lock',
                'pyproject.toml', 'pom.xml', 'package.json', 'package-lock.json', 'go.mod', 'build.gradle.kts')
wrong = [n for n in INFRA + tuple(f'sub/{n}' for n in INFRA)
         if 'allow-infra' not in str(C._path_rule(n, False)) or C._path_rule(n, True)
         or len(V.path_findings([('M', n)], False, True)) != 1 or V.path_findings([('M', n)], True, False)]
check(f'{len(INFRA)} names of CI, container and Terraform files need the allowance, in both commands', not wrong, str(wrong))
wrong = [n for n in DEPENDENCIES + tuple(f'sub/{n}' for n in DEPENDENCIES)
         if 'dependencies' not in str(C._path_rule(n, True)) or len(V.path_findings([('M', n)], True, False)) != 1
         or V.path_findings([('M', n)], False, True)]
check(f'{len(DEPENDENCIES)} names of dependency files are declarations, in both commands', not wrong, str(wrong))
free = ('src/compose.py', 'src/dockerfile_parser/x.py', 'src/setup_db.py', 'src/jenkins.py', 'docs/compose.md', 'src/tf.py',
        'src/requirements.py', 'src/package.py', 'config/build.yaml', 'README.md')
wrong = [n for n in free if C._path_rule(n, False) or V.path_findings([('M', n)], False, False)]
check('ordinary files with similar names stay free', not wrong, str(wrong))
AGENT = ('AGENTS.md', 'agents.md', 'AGENTS.override.md', 'CLAUDE.md', 'CLAUDE.local.md', 'GEMINI.md', '.mcp.json', '.claude/settings.json',
         '.claude/commands/x.md', '.claude/package.json', '.claude', '.codex/config.toml', '.cursor/rules/x.mdc', '.cursorrules',
         '.gemini/settings.json', '.windsurf/rules/x.md', '.clinerules', '.vscode/tasks.json', '.devcontainer/devcontainer.json',
         '.github/copilot-instructions.md', '.github/instructions/x.instructions.md', '.github/agents/x.agent.md')
wrong = [n for n in AGENT + tuple(f'sub/{n}' for n in AGENT) if not C._path_rule(n, False)
         or len(V.path_findings([('A', n)], False, True)) != 1 or V.path_findings([('A', n)], True, False)
         or V.path_findings([('M', n)], False, False, [n])]
check(f'A2C-081 {len(AGENT)} names of agent files need the allowance, in both commands', not wrong, str(wrong))
wrong = [n for n in ('src/agents/order_agent.py', 'docs/agents.html', 'src/claude.py', 'docs/github/x.md', 'src/cursor/x.py', 'docs/MY_AGENTS.md')
         if C._path_rule(n, False) or V.path_findings([('M', n)], False, False)]
check('A2C-081 ordinary files with similar names stay free', not wrong, str(wrong))
repo = repository({**BASE, '.gitlab-ci.yml': 'test:\n  script: [pytest]\n'})
r = run(repo, [plan(('.gitlab-ci.yml', '<file>')), edit('replace', '.gitlab-ci.yml', '<file>', 'x')])
check('aidlc-change refuses the plan', refused(repo, r, 'allow-infra'), json.dumps(r)[:600])

# ================================================================ A2C-066: links
outside = Path(tempfile.mkdtemp(dir=TMP))
repo = repository(BASE)
(repo / '.github/workflows').mkdir(parents=True)
(repo / '.github/workflows/ci.yml').write_text('on: push\n')
(repo / 'svc/ci').symlink_to('../.github/workflows')
(repo / 'svc/shared').symlink_to(outside)
(repo / 'svc/ci.yml').symlink_to('../.github/workflows/ci.yml')
(repo / 'svc/gone').symlink_to(outside / 'nothing')
git(repo, 'add', '-A')
git(repo, 'commit', '-q', '-m', 'links')
for name, targets, new, e in (
        ('a protected file behind a folder link', [('ci/ci.yml', '<file>')], [], edit('replace', 'ci/ci.yml', '<file>', 'x')),
        ('a new file behind a folder link', [(APP_FILE, 'fee')], ['ci/deploy.yml'], edit('create', 'ci/deploy.yml', '', 'x')),
        ('a new file outside the repository', [(APP_FILE, 'fee')], ['shared/x.txt'], edit('create', 'shared/x.txt', '', 'x')),
        ('a link to a file', [('ci.yml', '<file>')], [], edit('replace', 'ci.yml', '<file>', 'x')),
        ('a link to nothing', [(APP_FILE, 'fee')], ['gone'], edit('create', 'gone', '', 'x'))):
    p = plan(*targets, new=new)
    r = run(repo, [p, e])
    check(f'refused with the plan, and the link is named: {name}', refused(repo, r, 'goes through the link')
          and not list(outside.iterdir()) and (repo / '.github/workflows/ci.yml').read_text() == 'on: push\n', json.dumps(r)[:600])
    check(f'and once more before the edit: {name}', 'goes through the link' in str(
        C.check_edit(C.Edit(**e), p, C.CodeIndex(repo / 'svc'), False)))

# ================================================================ A2C-070: a patch that waits
V1, V2 = 'TIMEOUT = 1\nverify(False)\n', 'TIMEOUT = 1\nverify(True)\n'


def pending_project():
    repo = scaffold({'app.py': V1, 'other.py': 'o = 1\n'})
    (repo / 'svc/app.py').write_text(V1.replace('1', '9'))
    return repo, upgrade(repo / 'svc', builder({'app.py': V2, 'other.py': 'o = 1\n'}))


repo, first = pending_project()
patch = repo / 'a2c-upgrade.patch'
check('the first upgrade writes the patch', first['yours'] == ['svc/app.py'] and '+verify(True)' in patch.read_text())
for n in (2, 3):
    again = upgrade(repo / 'svc', builder({'app.py': V2, 'other.py': 'o = 1\n'}))
    check(f'upgrade {n} names the file again and keeps the patch', again['yours'] == ['svc/app.py']
          and 'svc/app.py' not in again['unchanged'] and '+verify(True)' in patch.read_text()
          and again['still_pending'] == ['svc/app.py'] and 'svc/app.py' in ' '.join(again['notes']), json.dumps(again))
patch.unlink()
again = upgrade(repo / 'svc', builder({'app.py': V2, 'other.py': 'o = 1\n'}))
check('a patch file that is gone is written again', patch.exists() and again['yours'] == ['svc/app.py'])
(repo / 'svc/app.py').write_text('TIMEOUT = 9\nverify("merged by hand")\n')
done = upgrade(repo / 'svc', builder({'app.py': V2, 'other.py': 'o = 1\n'}))
check('once the file is changed the patch is handled, and the report says so', done['yours'] == [] and not patch.exists()
      and 'svc/app.py' in ' '.join(done['notes']), json.dumps(done))
last = upgrade(repo / 'svc', builder({'app.py': V2, 'other.py': 'o = 1\n'}))
check('and it is said once', last['notes'] == [] and last['still_pending'] == [], json.dumps(last))
repo, first = pending_project()
third = upgrade(repo / 'svc', builder({'app.py': V2 + 'more()\n', 'other.py': 'o = 1\n'}))
check('a newer version includes what still waits', '+verify(True)' in (repo / 'a2c-upgrade.patch').read_text()
      and '+more()' in (repo / 'a2c-upgrade.patch').read_text() and third['still_pending'] == ['svc/app.py'], json.dumps(third))

repo, first = pending_project()
app = repo / 'svc/app.py'
app.write_bytes(app.read_bytes().replace(b'\n', b'\r\n'))             # Git on Windows checks the project out again (A2C-019)
again = upgrade(repo / 'svc', builder({'app.py': V2, 'other.py': 'o = 1\n'}))
check('other line endings do not count as handled: the patch still waits', again['still_pending'] == ['svc/app.py']
      and '+verify(True)' in (repo / 'a2c-upgrade.patch').read_text(), json.dumps(again))

# ================================================================ A2C-071: the deprecated type builds
request = {'tenant_id': 't1',
           'context': {'project_name': 'orders-service', 'package_name': 'orders_service', 'runtime': 'python',
                       'build_tool': 'poetry', 'platform': 'gcp', 'project_type': 'langgraph_agent'},
           'harness': {'generator_type': 'e2a_inherited', 'agents': [{'name': 'OrderAgent'}]},
           'prompt': {'user_prompt': 'Orders'},
           'a2c_sdlc': {'enabled': True, 'project_type': 'FastAPI Microservice', 'target_cloud': 'gcp', 'mandatory_nfrs': []}}
logging.disable(logging.ERROR)
out = Path(tempfile.mkdtemp(dir=TMP))
report = a2c_cli.build(json.loads(json.dumps(request)), out)
check('aidlc-build with langgraph_agent succeeds', report['success'], json.dumps(report.get('errors')))
report = a2c_cli.build(json.loads(json.dumps(request)), out)
check('also a second time', report['success'], json.dumps(report.get('errors')))
(out / 'orders-service/src/orders_service/agents/__init__.py').write_text('# mine\n')
report = a2c_cli.build(json.loads(json.dumps(request)), out)
check('a file that a person changed is still protected', not report['success'] and 'agents/__init__.py' in str(report['errors']))

# ================================================================ A2C-073: the scan looks inside the project
request['context'].update(project_type='fastapi_microservice')
request['a2c_sdlc']['enabled'] = False              # with it, the Terraform check already stops such a request
request['a2c_sdlc']['settings'] = [{'name': 'PARTNER', 'default': KEY}]
for folder in ('out', 'target', 'node_modules/deep'):
    report = a2c_cli.build(json.loads(json.dumps(request)), Path(tempfile.mkdtemp(dir=TMP)) / folder)
    check(f'--output {folder}: the key is found', not report['success']
          and any('aws access key' in f for f in report['findings']), json.dumps(report.get('findings')))
request['a2c_sdlc']['settings'] = []
again = Path(tempfile.mkdtemp(dir=TMP))
for turn in ('first', 'second'):
    report = a2c_cli.build(json.loads(json.dumps(request)), again)
    check(f'a key in an installed package does not stop a build: the {turn} one', report['success'], json.dumps(report.get('errors')))
    (again / 'orders-service/.venv/lib').mkdir(parents=True, exist_ok=True)
    (again / 'orders-service/.venv/lib/example.py').write_text(f'KEY = "{KEY}"\n')
empty = Path(tempfile.mkdtemp(dir=TMP))
pipeline = a2c_cli.ProjectStaticPipeline(empty, 'python', 'gcp')
check('a scan that read no file does not pass', not pipeline._run_static_security_scans({})
      and 'no file was scanned' in pipeline.findings[0])
logging.disable(logging.NOTSET)

# ================================================================ A2C-072: the gate and changes that are not committed
repo = repository(BASE)
git(repo, 'switch', '-q', '-c', 'work')


def gate(repo, *extra):
    out = io.StringIO()
    with redirect_stdout(out):
        code = V.main(['--project', str(repo / 'svc'), '--base', 'main', *extra])
    return code, json.loads(out.getvalue())


(repo / 'svc/src/a.py').write_text(f'import openai\nK = "{KEY}"\n')
code, g = gate(repo)
check('a new file that is not committed: the gate stops with a message', code == 2 and g['passed'] is False
      and 'svc/src/a.py' in g['error'] and 'commit' in g['error'], json.dumps(g))
git(repo, 'add', '-A')
check('also when it is staged', gate(repo)[0] == 2)
git(repo, 'commit', '-q', '-m', 'key')
check('committed: the gate finds the key', gate(repo)[0] == 1)
(repo / 'svc/src/a.py').write_text('K = 1\n')
check('cleaned on disk only: the gate does not pass', gate(repo)[0] == 2)
git(repo, 'commit', '-qam', 'clean')
(repo / 'svc/src/__pycache__').mkdir(exist_ok=True)
(repo / 'svc/.gitignore').write_text('*.log\n')
git(repo, 'commit', '-qam', 'ignore less')
(repo / 'svc/src/__pycache__/a.pyc').write_text('x')
(repo / 'elsewhere.txt').write_text('x')
check('build output and files of other projects do not stop it', gate(repo)[0] == 0)
report_file = str(repo / 'svc/verify.json')
check('nor does its own report from the run before', gate(repo, '--report', report_file)[0] == 0
      and gate(repo, '--report', report_file)[0] == 0)
from a2c_standing_context import agents_md      # noqa: E402
check('AGENTS.md says to commit first', 'Commit your work first' in agents_md({'context': {'project_name': 'svc'}}, '1'))

# ================================================================ A2C-074: the secret of a request
PEM = '-----BEGIN PRIVATE KEY-----\nMIIabcdefghijkl\n-----END PRIVATE KEY-----'
for name, prompt, secret, repeat in (('a key', f'Use the key {KEY}.', KEY, f'Use the key {KEY}.'),
                                     ('a password that is repeated without its name', 'Set password = "hunter2-hunter2"',
                                      'hunter2-hunter2', 'Log in with hunter2-hunter2'),
                                     ('a private key', f'Sign with {PEM}', 'MIIabcdefghijkl', f'Sign with {PEM}')):
    repo = repository(BASE)
    p = plan((APP_FILE, 'fee'), summary=repeat, subject=f'fix: {repeat}', body=repeat, changelog=repeat)
    p['targets'][0]['why'] = repeat
    r = run(repo, [p, {'edits': [{'op': repeat}]}, edit('replace', APP_FILE, 'fee', 'def fee(amount):\n    return 0'),
                   edit('replace', APP_FILE, 'fee', FEE)], prompt=prompt)
    committed = git(repo, 'show', '--format=%B', 'HEAD')
    check(f'{name} does not reach the commit, its message or the output', r.code == 0 and r['attempts'] == 3
          and secret not in committed and secret not in json.dumps(r) + r.shown and 'REDACTED' in committed,
          json.dumps(r)[:600] + committed[:1500])
r = run(repository(BASE), [plan((APP_FILE, 'fee')), edit('replace', APP_FILE, 'fee', FEE + '# hunter2-hunter2')],
        '--max-attempts', '1', prompt='Set password = "hunter2-hunter2"')
check('nor the code', r.code == 1 and 'a secret of the change request' in json.dumps(r), json.dumps(r)[:600])

# ================================================================ A2C-075: trailers
body = ('Why: the fee was wrong.\nNote: see the table.\n\nSigned-off-by: Dev <dev@example.com>\nreviewed-by : Alice <a@example.com>\n'
        '> Co-authored-by: Bob <b@example.com>\nChange-Id: chg-model\nAssisted-by: nobody\n')
repo = repository(BASE)
r = run(repo, [plan((APP_FILE, 'fee'), body=body), GOOD[1]])
message = git(repo, 'log', '-1', '--format=%B')
check('trailer lines of the model are not in the commit, normal text with a colon is', r.code == 0
      and not any(t in message for t in ('Dev <', 'Alice', 'Bob', 'chg-model', 'nobody'))
      and 'Why: the fee was wrong.\nNote: see the table.' in message and message.count('Change-Id:') == 1, message)
check('the developer sees the commit text with the plan', 'Why: the fee was wrong.' in r.shown and 'Alice' not in r.shown, r.shown)
git(repo, 'switch', '-q', 'main')
r = run(repo, [plan((APP_FILE, 'fee'), body=body), GOOD[1]], '--signoff', prompt='signed')
check('--signoff still adds the one of the developer', 'Signed-off-by: Jane Developer <jane@example.com>'
      in git(repo, 'log', '-1', '--format=%B'))


# ================================================================ A2C-076: the signed push goes on
class GitHub:
    def __init__(self):
        self.refs, self.fail = {}, 0

    def __call__(self, method, path, body):
        if '/git/ref/heads/' in path:
            name = path.split('/git/ref/heads/')[1]
            return (200, {'object': {'type': 'commit', 'sha': self.refs[name]}}) if name in self.refs else (404, {})
        if path.endswith('/git/refs'):
            self.refs[body['ref'][len('refs/heads/'):]] = body['sha']
            return 201, {}
        if self.fail:
            self.fail -= 1
            return 502, {'message': 'bad gateway'}
        name = body['variables']['input']['branch']['branchName']
        assert body['variables']['input']['expectedHeadOid'] == self.refs[name]
        self.refs[name] = f'signed{len(self.refs)}'
        return 200, {'data': {'createCommitOnBranch': {'commit': {'oid': self.refs[name]}}}}


base = git(repo, 'rev-parse', 'main')


def push(hub):
    try:
        return SP.recreate(repo, 'acme/x', r['branch'], base, hub)
    except SP.PushError as error:
        return str(error)


hub = GitHub()
hub.fail = 1
check('the first push fails at the commit', '502' in push(hub))
check('the second one goes on with the empty branch', push(hub) == ['signed1'], str(hub.refs))
check('a branch with other commits is still refused', 'already exists' in push(hub))

shutil.rmtree(TMP, ignore_errors=True)
print(f'\n{passed} checks passed')
