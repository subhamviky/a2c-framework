"""Smoke test: the manifest keeps the request in the order the user wrote it.
Generation follows that order (an output schema's properties become a model's fields), so an
upgrade that reads the request back from the manifest must see the same order.
Run: python smoke_test_manifest_order.py"""
import json, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from a2c_upgrade import dump_manifest, write_manifest_from   # noqa: E402

ok = 0
def check(name, cond):
    global ok
    assert cond, name
    ok += 1
    print('PASS', name)

request = {'tenant_id': 't1',
           'context': {'project_name': 'svc', 'source': 'inline'},
           'harness': {'agents': [{'name': 'ProposalAgent', 'output_schema': {
               'type': 'object', 'required': ['action', 'settlement_id', 'amount'],
               'properties': {'action': {'type': 'string'}, 'settlement_id': {'type': 'string'},
                              'amount': {'type': 'string'}}}}]}}
files = {'svc/z.py': 'b' * 64, 'svc/a.py': 'a' * 64}
origins = {'svc/z.py': {'by': 'x'}, 'svc/a.py': {'by': 'y'}}

project = Path(tempfile.mkdtemp()) / 'svc'
write_manifest_from(project, request, files, origins)
text = (project / '.a2c' / 'manifest.json').read_text(encoding='utf-8')
m = json.loads(text)
props = m['request']['harness']['agents'][0]['output_schema']['properties']
check('an output schema keeps its field order', list(props) == ['action', 'settlement_id', 'amount'])
check('the request keeps its own key order', list(m['request']) == ['tenant_id', 'context', 'harness'])
check('top-level keys are sorted', list(m) == sorted(m))
check('files and origins are sorted, so a diff of the manifest stays small',
      list(m['files']) == sorted(files) and list(m['origins']) == sorted(origins))
check('the request reads back equal to what was written', m['request'] == request)
check('the output is stable: dumping it again changes nothing', dump_manifest(m) == text)

print(f'\nsmoke_test_manifest_order: {ok} checks passed')
