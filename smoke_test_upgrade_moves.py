"""Smoke test (v1.10.1): an upgrade does not add a moved file beside yours, nor a new file that
needs a generated file you deleted. Found in the finance rollout: a Java agent the new version
generates in `agents/` beside the completed one in `service/`, its contract test, and a test for
`generated/nfr.py`, which the project had deleted. Synthetic projects, no network.
Run: python smoke_test_upgrade_moves.py"""
import json, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from a2c_standing_context import RULES, agents_md          # noqa: E402
from a2c_upgrade import _references, generated_files, sha, upgrade, write_manifest_from  # noqa: E402

ok = 0
def check(name, cond):
    global ok
    assert cond, name
    ok += 1
    print('PASS', name)

J = 'svc/src/main/java/com/acme/svc'
T = 'svc/src/test/java/com/acme/svc'
OLD = {  # what the old A2C version generated
    f'{J}/service/PolicyAgent.java': 'package com.acme.svc.service;\npublic class PolicyAgent {}\n',
    'svc/src/svc_py/generated/nfr.py': 'def call():\n    return 1\n',
    'svc/src/svc_py/generated/obs.py': 'X = 1\n',
    'svc/src/svc_py/__init__.py': '',
    'svc/README.md': 'old\n',
}
NEW = {  # what the new version generates
    f'{J}/agents/PolicyAgent.java': 'package com.acme.svc.agents;\npublic class PolicyAgent {}\n',
    f'{T}/agents/PolicyAgentContractTest.java':
        'package com.acme.svc.agents;\nclass PolicyAgentContractTest { PolicyAgent a; }\n',
    f'{J}/governance/Governance.java': 'package com.acme.svc.governance;\npublic class Governance {}\n',
    'svc/src/svc_py/generated/nfr.py': 'def call():\n    return 2\n',
    'svc/src/svc_py/generated/obs.py': 'X = 2\n',
    'svc/src/svc_py/__init__.py': '',
    'svc/tests/test_nfr_contract.py':
        'from pathlib import Path\nP = Path(__file__).parents[1] / "src/svc_py/generated/nfr.py"\n',
    'svc/tests/test_obs.py': 'from svc_py.generated import obs\n',
    'svc/tests/test_new.py': 'from svc_py.services import bindings\n',
    'svc/src/svc_py/services/bindings.py': 'B = 1\n',
    'svc/README.md': 'new\n',
}

def write(root, files):
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding='utf-8')

def build(request, output):
    write(Path(output), NEW)
    return {'success': True}

repo = Path(tempfile.mkdtemp())
write(repo, OLD)
request = {'context': {'project_name': 'svc'}}
write_manifest_from(repo / 'svc', request, generated_files(repo, 'svc'))
# the project after the build: the agent completed, nfr.py and obs.py deleted
(repo / f'{J}/service/PolicyAgent.java').write_text(
    'package com.acme.svc.service;\npublic class PolicyAgent { /* completed */ }\n', encoding='utf-8')
(repo / 'svc/src/svc_py/generated/nfr.py').unlink()
(repo / 'svc/src/svc_py/generated/obs.py').unlink()
(repo / 'svc/src/svc_py/__init__.py').unlink()

report = upgrade(repo / 'svc', build)
print(json.dumps({k: report[k] for k in ('added', 'moved', 'needs_missing_file', 'kept_deleted')}, indent=1))
check('the moved agent is reported, not added beside yours',
      report['moved'] == [{'to': f'{J}/agents/PolicyAgent.java', 'from': f'{J}/service/PolicyAgent.java',
                           'yours_kept': True}] and not (repo / f'{J}/agents/PolicyAgent.java').exists())
check('your completed agent is untouched',
      'completed' in (repo / f'{J}/service/PolicyAgent.java').read_text(encoding='utf-8'))
needs = {n['file']: n['needs'] for n in report['needs_missing_file']}
check('the moved agent\'s contract test is held (same package, uses the class)',
      needs.get(f'{T}/agents/PolicyAgentContractTest.java') == f'{J}/agents/PolicyAgent.java')
check('a test that loads a deleted module by path is held',
      needs.get('svc/tests/test_nfr_contract.py') == 'svc/src/svc_py/generated/nfr.py')
check('a test that imports a deleted module is held',
      needs.get('svc/tests/test_obs.py') == 'svc/src/svc_py/generated/obs.py')
check('held files are not written', not any((repo / f).exists() for f in needs))
check('a deleted __init__.py holds nothing back (namespace package)',
      all(n != 'svc/src/svc_py/__init__.py' for n in needs.values()))
check('genuinely new files are added',
      sorted(report['added']) == sorted([f'{J}/governance/Governance.java', 'svc/src/svc_py/services/bindings.py',
                                         'svc/tests/test_new.py']))
manifest = json.loads((repo / 'svc/.a2c/manifest.json').read_text(encoding='utf-8'))
check('held and moved files stay in the manifest',
      all(f in manifest['files'] for f in list(needs) + [f'{J}/agents/PolicyAgent.java']))

again = upgrade(repo / 'svc', build)
check('the next upgrade keeps them out as files you deleted',
      not again['added'] and not again['moved'] and not again['needs_missing_file']
      and set(needs) | {f'{J}/agents/PolicyAgent.java'} <= set(again['kept_deleted']))

check('Java import form', _references('package x;\nimport com.acme.svc.agents.PolicyAgent;\n',
                                      f'{J}/agents/PolicyAgent.java'))
check('Java: another package naming the class is not a reference',
      not _references('package com.other;\nclass A { PolicyAgent p; }\n', f'{J}/agents/PolicyAgent.java'))
check('Python: a sibling module of the same parent is not a reference',
      not _references('from svc_py.generated import observability\n', 'svc/src/svc_py/generated/obs.py'))

java = agents_md({'context': {'project_name': 'svc', 'runtime': 'java'}}, '1.10.1')
py = agents_md({'context': {'project_name': 'svc', 'runtime': 'python'}}, '1.10.1')
check('Java AGENTS.md: no Python-only rules',
      '_infer' not in java and '_validate_state' not in java and 'Python file' not in java)
check('Java AGENTS.md: the Java rules the gate checks',
      'BaseAgent.run' in java and 'buildMessages' in java and 'Semaphore' in java and 'mvn test' in java)
check('Java AGENTS.md: same rule count and names as Python', java.count('. **') == py.count('. **') == len(RULES))
check('Python AGENTS.md unchanged', '_infer()' in py and 'every changed Python file' in py)
print(f'{ok} checks passed')
