"""A2C-009, A2C-010: a new Python project of every type installs, and its own commands pass.

For each documented project_type, P0 writes the project; then `poetry install`, the commands of its CI workflow,
`make test` and `make lint` run in it. Needs Poetry, make and the package index, so it has its own CI step
(after `pipx install "poetry>=2.0,<3"`). Run: python smoke_test_project_commands.py"""
import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from a2c_request_schema import PYTHON_PROJECT_TYPES                # noqa: E402
from base_project_bootstrapper import ProjectBootstrapperFactory   # noqa: E402

logging.disable(logging.CRITICAL)
passed, failures = 0, []


def check(name, ok, detail=''):
    global passed
    print(('PASS ' if ok else 'FAIL ') + name + (f'\n{detail}' if detail and not ok else ''), flush=True)
    if ok:
        passed += 1
    else:
        failures.append(name)


def run(command, folder):
    env = {k: v for k, v in os.environ.items() if k not in ('VIRTUAL_ENV', 'PYTHONPATH', 'PYTHONHOME')}
    env['POETRY_VIRTUALENVS_IN_PROJECT'] = 'true'
    done = subprocess.run(command, shell=True, cwd=folder, env=env, capture_output=True, text=True, timeout=900)
    return done.returncode == 0, (done.stdout + done.stderr)[-1500:]


for kind in [*PYTHON_PROJECT_TYPES, 'langgraph_agent']:
    out = Path(tempfile.mkdtemp())
    request = {'project_name': f'{kind}-demo', 'package_name': f'{kind}_demo', 'runtime': 'python',
               'build_tool': 'poetry', 'platform': 'aws', 'project_type': kind, 'output_path': str(out)}
    result = ProjectBootstrapperFactory.create(request).bootstrap(request)
    root = Path(result['project_root'])
    workflow = (root / '.github/workflows/ci.yml').read_text(encoding='utf-8')
    commands = [c for c in re.findall(r'(?m)^      - run: (.+)$', workflow) if not c.startswith('pipx')]
    check(f'{kind}: the CI workflow installs and tests', len(commands) == 2, commands)
    for command in [*commands, 'make test', 'make lint']:
        check(f'{kind}: {command}', *run(command, root))
    if (root / 'Dockerfile').is_file():
        check(f'{kind}: the program that the container starts can be imported', *run(
            f'PYTHONPATH=src poetry run python -c "from {kind}_demo.main import app"', root))
        check(f'{kind}: so can the Lambda handler', *run(
            f'PYTHONPATH=src poetry run python -c "from {kind}_demo.lambda_entry import handler"', root))

print(f'\n{passed} checks passed, {len(failures)} failed')
sys.exit(1 if failures else 0)
