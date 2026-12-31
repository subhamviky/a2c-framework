"""compensate() without a config uses the claim store of its own request, not that of the last generate().

    python smoke_test_compensate_mixup.py
"""
import sys
import tempfile
from pathlib import Path

from a2c_concurrency import InMemoryArtifactRegistry, InMemoryClaimStore
from developer_platform_workflow import DeveloperPlatformWorkflow

failures = []


def check(name, ok, detail=''):
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else f'\n     {str(detail)[:600]}'))
    if not ok:
        failures.append(name)


def order(out):
    return {'generator_type': 'a2c_inherited', 'runtime': 'python', 'agent_name': 'RefundAssistant', 'platform': 'aws',
            'tenant_id': 't1', 'output_path': out, 'scaffold': {'project_name': 'Refunds', 'package_name': 'refunds'}}


def main():
    first, second = {'idempotency_store': InMemoryClaimStore()}, {'idempotency_store': InMemoryClaimStore()}
    workflow = DeveloperPlatformWorkflow(artifact_registry=InMemoryArtifactRegistry())
    with tempfile.TemporaryDirectory() as first_out, tempfile.TemporaryDirectory() as second_out:
        made = workflow.generate(order(first_out), first)
        other = workflow.generate(order(second_out), second)
        check('both orders are built', made['success'] and other['success'], (made.get('errors'), other.get('errors')))
        done = workflow.compensate(order(first_out), made)          # no config: the one of the first order
        check('the files of the first order are removed', done['removed'], done)
        again = workflow.generate(order(first_out), first)
        check('its claims are freed in its own store, so the same order is built again',
              again['success'] and all(Path(path).is_file() for path in done.get('removed_paths', [])), again)
    print(f'{len(failures)} failed')
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()
