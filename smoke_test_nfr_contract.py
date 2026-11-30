"""Smoke test for A2C v1.7.0: generated NFR contract tests.
Builds a Python service in template mode, checks the contract tests are generated and pass,
and proves they FAIL against the old unsafe module that retried every action.
Needs e2a-framework importable (pip install, or E2A_REFERENCE_PATH). Run: python smoke_test_nfr_contract.py"""
import json, logging, os, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
for cand in (os.getenv('E2A_REFERENCE_PATH'), str(HERE.parent / 'e2a-framework' / 'reference')):
    if cand and os.path.isfile(os.path.join(cand, 'e2a_base.py')):
        sys.path.insert(0, cand)
        os.environ['E2A_REFERENCE_PATH'] = cand
        break
logging.disable(logging.CRITICAL)
from a2c_cli import build                                       # noqa: E402

ok = 0
def check(name, cond):
    global ok
    assert cond, name
    ok += 1
    print('PASS', name)

OLD_RETRY = '''
        except Exception:
            breaker.record_failure()
            attempt += 1
            if attempt > retries or not budget.withdraw():
                raise
            sleep(base_delay * (2 ** (attempt - 1)) * (0.5 + random.random()))
'''
def pytest_run(root, target):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(
        [os.environ.get('E2A_REFERENCE_PATH', ''), str(HERE)]))
    return subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', target],
                          cwd=root, env=env, capture_output=True, text=True)

request = {'tenant_id': 't1',
           'context': {'source': 'inline', 'project_name': 'py-svc', 'package_name': 'py_svc',
                       'runtime': 'python', 'build_tool': 'poetry', 'platform': 'gcp',
                       'project_type': 'fastapi_microservice'},
           'harness': {'generator_type': 'e2a_inherited', 'agent_name': 'DemoAgent',
                       'abstract_class_source': 'package', 'package_name': 'e2a_base'},
           'prompt': {'user_prompt': 'demo'},
           'a2c_sdlc': {'enabled': True, 'project_type': 'FastAPI Microservice',
                        'target_cloud': 'gcp', 'mandatory_nfrs': ['Audit']}}
report = build(json.loads(json.dumps(request)), Path(tempfile.mkdtemp()))
root = Path(report['project_root'])
tests = root / 'tests' / 'test_nfr_contract.py'
nfr = root / 'src' / 'py_svc' / 'generated' / 'nfr.py'
check('build succeeds', report['success'])
check('contract tests are generated next to the nfr module', tests.is_file() and nfr.is_file())
check('contract tests are in the manifest',
      any(k.endswith('/tests/test_nfr_contract.py')
          for k in json.loads((root / '.a2c' / 'manifest.json').read_text())['files']))
check('generated nfr module is safe by contract', 'idempotent: bool = False' in nfr.read_text())

res = pytest_run(root, 'tests/test_nfr_contract.py')
check('contract tests pass against the generated module', res.returncode == 0)

unsafe = nfr.read_text()
a = unsafe.index('        except Exception as error:')
b = unsafe.index('def run_idempotent')
nfr.write_text(unsafe[:a] + OLD_RETRY.lstrip('\n') + '\n\n' + unsafe[b:])
res = pytest_run(root, 'tests/test_nfr_contract.py')
check('contract tests FAIL against a module that retries every action',
      res.returncode != 0 and 'test_non_idempotent_action_is_never_retried' in res.stdout)
nfr.write_text(unsafe)
print(f'\n{ok} checks passed')
