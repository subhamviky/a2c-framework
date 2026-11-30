"""Smoke test for A2C v1.7 dispositions (aidlc-provenance report / mark, kept across --upgrade).
Run: python smoke_test_dispositions.py"""
import json, logging, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
for cand in (os.getenv('E2A_REFERENCE_PATH'), str(HERE.parent / 'e2a-framework' / 'reference')):
    if cand and os.path.isfile(os.path.join(cand, 'e2a_base.py')):
        sys.path.insert(0, cand)
        break
logging.disable(logging.CRITICAL)
from a2c_cli import build                                       # noqa: E402
import a2c_dispositions as D                                    # noqa: E402

ok = 0
def check(name, cond):
    global ok
    assert cond, name
    ok += 1
    print('PASS', name)

request = {'tenant_id': 't1',
           'context': {'source': 'inline', 'project_name': 'py-svc', 'package_name': 'py_svc',
                       'runtime': 'python', 'build_tool': 'poetry', 'platform': 'gcp',
                       'project_type': 'fastapi_microservice'},
           'harness': {'generator_type': 'e2a_inherited', 'agent_name': 'DemoAgent',
                       'abstract_class_source': 'package', 'package_name': 'e2a_base'},
           'prompt': {'user_prompt': 'demo'},
           'a2c_sdlc': {'enabled': True, 'project_type': 'FastAPI Microservice',
                        'target_cloud': 'gcp', 'mandatory_nfrs': ['Audit']}}
out = Path(tempfile.mkdtemp())
report = build(json.loads(json.dumps(request)), out)
project = Path(report['project_root'])
repo = project.parent

r = D.classify(project)
check('fresh build: every generated file is unchanged', r['modified'] == 0 and len(r['unchanged']) == r['total'] > 5)
check('--require-disposition passes on a fresh build', D.main(['report', '--project', str(project), '--require-disposition']) == 0)

main_py = project / 'src' / 'py_svc' / 'main.py'
nfr = project / 'src' / 'py_svc' / 'generated' / 'nfr.py'
main_rel, nfr_rel = main_py.relative_to(repo).as_posix(), nfr.relative_to(repo).as_posix()
main_py.write_text('"""Completed by hand: the endpoint body."""\n' + main_py.read_text())
nfr.write_text(nfr.read_text() + '\n# fixed a retry bug\n')
r = D.classify(project)
check('two modified files are unclassified, the hint is a suggestion only',
      set(r['unclassified']) == {main_rel, nfr_rel} and r['suggested_completed'] == [main_rel]
      and not r['completed'])
check('--require-disposition fails while files are unclassified',
      D.main(['report', '--project', str(project), '--require-disposition']) == 1)

for bad in (dict(rel_paths=[main_rel], disposition='nonsense', reason='x'),
            dict(rel_paths=[main_rel], disposition='completed', reason='  '),
            dict(rel_paths=['no/such.py'], disposition='completed', reason='x')):
    try:
        D.mark(project, **bad); check('bad mark refused', False)
    except D.DispositionError:
        check('bad mark refused: ' + bad['disposition'] + '/' + bad['rel_paths'][0], True)
untouched = next(iter(r['unchanged']))
try:
    D.mark(project, [untouched], 'completed', 'x'); check('unchanged file refused', False)
except D.DispositionError:
    check('an unchanged file cannot be classified', True)

check('mark via the CLI', D.main(['mark', '--project', str(project), '--as', 'completed',
                                   '--reason', 'endpoint body', main_rel]) == 0)
D.mark(project, [nfr_rel], 'corrected', 'retry of non-idempotent work', by='dev@example.com')
r = D.classify(project)
check('completed and corrected are counted apart', r['completed'] == [main_rel] and r['corrected'] == [nfr_rel]
      and not r['unclassified'])
check('--require-disposition passes once classified',
      D.main(['report', '--project', str(project), '--require-disposition']) == 0)
rec = json.loads((project / '.a2c' / 'manifest.json').read_text())['dispositions'][nfr_rel]
check('the record keeps who, why, when and the hash',
      rec['by'] == 'dev@example.com' and rec['reason'] and rec['at'].endswith('Z') and len(rec['sha256']) == 64)

nfr.write_text(nfr.read_text() + '\n# edited again\n')
r = D.classify(project)
check('a file changed after classification goes back to unclassified (stale)',
      nfr_rel in r['unclassified'] and nfr_rel in r['stale'] and nfr_rel not in r['corrected'])
nfr.write_text(nfr.read_text().replace('\n# edited again\n', '\n'))
D.mark(project, [nfr_rel], 'corrected', 'retry of non-idempotent work')

main_py.unlink()
check('a deleted generated file is reported', D.classify(project)['deleted'] == [main_rel])
check('JSON report works', D.main(['report', '--project', str(project), '--json']) == 0)
check('the repository root works when it holds one project',
      D.main(['report', '--project', str(repo)]) == 0)

from a2c_upgrade import write_manifest_from                     # noqa: E402
m = json.loads((project / '.a2c' / 'manifest.json').read_text())
write_manifest_from(project, m['request'], m['files'], m.get('origins'), m.get('dispositions'))
check('dispositions survive a manifest rewrite (upgrade)',
      nfr_rel in json.loads((project / '.a2c' / 'manifest.json').read_text()).get('dispositions', {}))
print(f'\n{ok} checks passed')
