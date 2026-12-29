"""a2c_cli.py — `aidlc-build`: build one service through the E2A AI-DLC pipeline.

    aidlc-build --request aidlc-request.json [--output .] [--run-tests]

One command runs AIDLCPipelineOrchestrator.execute_pipeline():
  Phase A  G2C class generation + P0 scaffold (inline)
  Phase B  A2C SDLCWorkflow: spec, Terraform, CI/CD, NFR code, critic
  Phase C  E2A static verification (ProjectStaticPipeline below)

The model boundary is A2C template mode (build_template_llm): deterministic,
offline, no account. The request file is an AIDLCPipelineRequest:
  {"tenant_id", "context": <P0 ScaffoldRequest>, "harness": <G2C request>,
   "prompt": {"user_prompt"}, "a2c_sdlc": {enabled, project_type,
   mandatory_nfrs, target_cloud}}
"""
import argparse
import ast
import compileall
import copy
import json
import logging
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Set

from a2c_assets import read_template
from a2c_base import APPROVED_CLOUDS, MANDATORY_NFRS
import g2c_java12
import g2c_v12

E2A_REF = 'v1.28.0'         # the E2A version a generated Python project installs: A2C's own pin
from a2c_contracts import check as check_contracts, contracts_from
from a2c_generated import changed_since_build, record_outputs, recorded_files, refusal
from a2c_layout import GENERATED, LAYOUTS, foreign_root_files, move_workflows
from a2c_upgrade import MANIFEST, VOLATILE, UpgradeError, built_files, clean_request, upgrade, write_manifest
from a2c_provenance import CHANGES, Git, ProvenanceError, abandon_run, file_hash, finish_run, start_run
from a2c_settings import normalize as normalize_settings, terraform as settings_terraform
from a2c_template_llm import SETTINGS_PLACEHOLDERS, build_template_llm, code_artifact_paths
from ai_dlc_pipeline import AIDLCPipelineOrchestrator, AIDLCStaticPipeline
from e2a_inmemory_adapters import InMemoryIdempotencyStore, InMemoryTransactionalStore

from e2a.conformance import check_paths, failed          # v1.2.1 (C-04): Phase C uses E2A's checks
from e2a.release import SECRET_PATTERNS, load_cases        # one list of secret patterns, E2A's
from a2c_evaluation import normalize_evaluation
ENTRY_POINTS = {'run', 'execute', 'retrieve'}
SKIP_DIRS = {'.git', '.venv', 'node_modules', 'target', '.terraform', '__pycache__'}

# What each BasePipeline stage really does in a local build. The base class
# reports every stage that did not fail as PASSED; these notes keep the
# evidence honest.
STAGE_NOTES = {
    'static_security': 'checked: secret patterns in every project file; terraform fmt when terraform is installed',
    'test_execution': 'checked only with --run-tests; otherwise the project CI runs the tests',
    'scaffold_compliance': 'checked: required artifacts exist; generated agents keep the inherited entry point',
    'ragas_gate': 'not applicable: no evaluation set declared (a2c_sdlc.evaluation)',
    'artifact_compilation': 'not applicable: the project CI compiles (Python on E2A v1.2: compiled in scaffold_compliance)',
    'dynamic_security': 'not applicable: the project CI scans the image (Trivy)',
    'deployment_rollout': 'not performed: no deployment in a local build',
}


class ProjectStaticPipeline(AIDLCStaticPipeline):
    """Phase C with real checks against the generated project. Only the
    protected stage hooks are overridden; run_pipeline() stays inherited."""

    def __init__(self, project_root: Path, language: str, cloud: str, run_tests: bool = False,
                 settings: List[Dict[str, Any]] = (), e2a_contract: str = '1.1',
                 evaluation: Dict[str, Any] = None, *, adaptive: bool = False, a2c_enabled: bool = True,
                 library: bool = False, monorepo: bool = False):
        super().__init__()
        self.project_root, self.language, self.cloud = Path(project_root), language, cloud
        self.settings = list(settings)
        self.e2a_contract, self.evaluation = e2a_contract, evaluation
        self.evaluation_cases: Dict[str, int] = {}
        self.run_tests = run_tests
        self.adaptive = adaptive
        self.a2c_enabled = a2c_enabled               # v1.11.1: with A2C off, Phase B wrote nothing to require
        self.library = library                       # v1.18.0: a library has no container
        self.monorepo = monorepo                     # P0's workflow may be at the repository root already
        self.findings: List[str] = []

    def _add_iac_tests(self) -> None:
        """Terraform tests ship with the A2C template, so `terraform test`
        works on day zero (Phase B wrote infra/main.tf before Phase C)."""
        test = self.project_root / 'infra' / 'tests' / f'{self.cloud}.tftest.hcl'
        if (self.project_root / 'infra' / 'main.tf').is_file() and not test.exists():
            test.parent.mkdir(parents=True, exist_ok=True)
            values = settings_terraform(self.cloud, self.settings)      # v1.2 (A-3): one assertion per setting
            text = read_template(f'terraform/tests/{self.cloud}.tftest.hcl')
            for key in SETTINGS_PLACEHOLDERS:
                text = text.replace('{{' + key + '}}', values.get(key, ''))
            test.write_text(text, encoding='utf-8')
            record_outputs(self.project_root, [test.relative_to(self.project_root).as_posix()])

    def _files(self):
        for path in self.project_root.rglob('*'):
            # the folders inside the project: the output folder itself may lie in one named target (A2C-073)
            if path.is_file() and not (SKIP_DIRS & set(path.relative_to(self.project_root).parts)):
                yield path

    def _run_static_security_scans(self, config, **kwargs) -> bool:
        scanned = 0
        for path in self._files():
            try:
                text = path.read_text(encoding='utf-8')
            except (UnicodeDecodeError, OSError):
                continue
            scanned += 1
            for name, pattern in SECRET_PATTERNS:
                if pattern.search(text):
                    self.findings.append(f'secret scan: {name} in {path.relative_to(self.project_root)}')
        if not scanned:
            self.findings.append(f'secret scan: no file was scanned in {self.project_root}')
        if shutil.which('terraform') and (self.project_root / 'infra').is_dir():
            proc = subprocess.run(['terraform', 'fmt', '-check', '-recursive'],
                                  cwd=self.project_root / 'infra', capture_output=True, text=True)
            if proc.returncode != 0:
                self.findings.append(f'terraform fmt: {proc.stdout.strip() or proc.stderr.strip()}')
        return not self.findings

    def _verify_scaffold_contracts(self, config, **kwargs) -> bool:
        self._add_iac_tests()
        root, name = self.project_root.parent, self.project_root.name
        moved = self.monorepo and (root / '.github' / 'workflows' / f'{name}-ci.yml').is_file()
        required = ([] if moved else ['.github/workflows/ci.yml']) + ([] if self.library else ['Dockerfile'])
        if self.a2c_enabled:                          # Phase B's own artifacts; standalone has no Terraform
            required += ['.github/workflows/a2c-ci.yml', 'docs/a2c/spec.md']
            required += [] if self.cloud == 'standalone' else ['infra/main.tf']
        required.append('pyproject.toml' if self.language == 'python' else 'pom.xml')
        missing = [r for r in required if not (self.project_root / r).is_file()]
        self.findings += [f'missing artifact: {m}' for m in missing]
        if self.language == 'python' and self.e2a_contract == '1.2':
            self._check_v12_project()                 # v1.2.1 (C-04): E2A's conformance, strict, and compile
            return not self.findings
        for path in self._files():
            if path.suffix == '.py' and '/agents/' in path.as_posix():
                tree = ast.parse(path.read_text(encoding='utf-8'))
                for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
                    own = {f.name for f in cls.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
                    if own & ENTRY_POINTS:
                        self.findings.append(f'{path.name}: {cls.name} overrides {sorted(own & ENTRY_POINTS)}')
            elif path.suffix == '.java' and '/service/' in path.as_posix():
                text = path.read_text(encoding='utf-8')
                if re.search(r'extends\s+Base\w+', text) and re.search(
                        r'(?m)^\s*public\s+[\w<>, ]+\s+(run|execute|retrieve)\s*\(', text):
                    self.findings.append(f'{path.name}: overrides a template-method entry point')
        return not self.findings

    def _check_v12_project(self) -> None:
        src = self.project_root / 'src'
        findings = check_paths([str(src)]) if src.is_dir() else []
        if failed(findings, strict=True):
            self.findings += [f'conformance: {f}' for f in findings if f.rule in ('R1', 'R2', 'D1')]
        if src.is_dir() and not compileall.compile_dir(str(src), quiet=1):
            self.findings.append('compile: src/ does not byte-compile')
        for key in ('set', 'redteam'):                # the cases are scored by the project CI, not here
            name = (self.evaluation or {}).get(key)
            if not name:
                continue
            try:
                self.evaluation_cases[name] = len(load_cases(self.project_root / name))
            except ValueError as error:
                self.findings.append(f'evaluation: {error}')

    def _execute_test_suite(self, config, **kwargs) -> bool:
        if not self.run_tests:
            return True
        if self.language == 'python':
            extra = ' -E adaptive' if self.adaptive else ''
            cmd = f'poetry install{extra} --no-interaction -q && poetry run pytest -q'
        else:
            cmd = 'mvn -B -q verify'
        proc = subprocess.run(cmd, shell=True, cwd=self.project_root, capture_output=True, text=True)
        if proc.returncode != 0:
            self.findings.append('tests failed:\n' + (proc.stdout + proc.stderr)[-2000:])
        return proc.returncode == 0


def _prepare(request: Dict[str, Any], output: Path) -> Dict[str, Any]:
    """Resolve paths and give the template LLM the facts it reads."""
    ctx, harness = request.setdefault('context', {}), request.setdefault('harness', {})
    a2c = request.setdefault('a2c_sdlc', {})
    runtime = ctx.get('runtime') or harness.get('runtime', 'python')
    ctx.setdefault('runtime', runtime)
    harness.setdefault('runtime', runtime)
    # v1.15.0 (A2C-048): --output alone names the folder. The check for changed files and the manifest use it, so
    # a request that writes somewhere else would overwrite changes that nobody looked for
    for name, part in (('context', ctx), ('harness', harness), ('harness.scaffold', harness.get('scaffold') or {})):
        own = part.get('output_path')
        if own and Path(own).resolve() != Path(output).resolve():
            raise ValueError(f'{name}.output_path is {own!r}, but --output is {str(output)!r}: remove output_path '
                             'from the request and use --output')
        if name != 'harness.scaffold' or own:
            part['output_path'] = str(output)
    cloud = a2c.get('target_cloud') or ctx.get('platform', 'aws')
    # v1.18.0 (A2C-037, A2C-057): one approved cloud for the whole build, before any phase writes
    if ctx.get('platform', cloud) != cloud:
        raise ValueError(f"context.platform is {ctx['platform']!r}, but a2c_sdlc.target_cloud is {cloud!r}: a build is "
                         'for one cloud. Give both the same value, or leave one out')
    if cloud not in APPROVED_CLOUDS:
        raise ValueError(f'cloud {cloud!r} is not approved: use {", ".join(APPROVED_CLOUDS)}')
    if a2c.get('enabled') and runtime == 'java' and cloud == 'aws':
        raise ValueError('a Java service on aws is not available yet: the AWS template runs a Python Lambda function, '
                         'not a container. Use gcp or azure, or standalone and your own Terraform')
    ctx.setdefault('platform', cloud)
    harness.setdefault('platform', cloud)
    from base_project_bootstrapper import ADAPTIVE_CORE, check_values, validate_adaptive
    validate_adaptive(ctx)
    # v1.3: an E2A agent (Python or Java, e2a-java) targets the E2A v1.2 contract; "1.1" was removed
    e2a_agent = harness.get('generator_type', 'e2a_inherited') == 'e2a_inherited'
    harness.setdefault('e2a_contract', '1.2' if e2a_agent and runtime in ('python', 'java') else '1.1')
    if e2a_agent and harness['e2a_contract'] == '1.1':
        raise ValueError('e2a_contract 1.1 was removed in A2C v1.3: E2A v1.3 refuses the v1.1 hooks, and Java '
                         'agents are generated against e2a-java; use "1.2" (the default)')
    if harness['e2a_contract'] == '1.2' and runtime not in ('python', 'java'):
        raise ValueError(f'e2a_contract 1.2 is available for Python and Java (e2a-java), not {runtime}')
    if a2c.get('provider_profile') and not (harness['e2a_contract'] == '1.2' and runtime == 'python'):
        raise ValueError('a2c_sdlc.provider_profile needs a Python service on E2A: profiles and bindings are '
                         'e2a.bindings (e2a-java has no bindings yet)')
    if harness['e2a_contract'] == '1.2' and runtime == 'java':
        g2c_java12.normalize(harness)               # D-01: agents / workflow / governance, e2a-java's stages
        deps = ctx.setdefault('dependencies', [])   # Maven coordinates (P-5): the generated code and tests
        v = g2c_java12.E2A_JAVA_VERSION
        for coord in (f'com.subhamviky.e2a:e2a-core:{v}', f'com.subhamviky.e2a:e2a-test:{v}@test'):
            if coord not in deps:
                deps.append(coord)
        ctx['e2a_java'] = v                         # P0: the CI and the Dockerfile install e2a-java first
    elif harness['e2a_contract'] == '1.2':
        g2c_v12.normalize(harness)                  # agents / workflow / governance checked up front
        harness['project_package'] = ctx.get('package_name')
        deps = ctx.setdefault('dependencies', [])   # the generated code and tests import e2a
        if not any(str(d).replace('_', '-').startswith('e2a-framework') for d in deps):
            deps.append(ADAPTIVE_CORE if ctx.get('adaptive') else
                        f'e2a-framework @ git+https://github.com/subhamviky/e2a-framework.git@{E2A_REF}')
        # v1.4 (MP-03, P27): the service binds its model from a profile; "simulated" ships with E2A.
        # A profile of a provider package needs that package: a2c_sdlc.provider_requirement adds it
        harness['provider_profile'] = a2c.get('provider_profile') or harness.get('provider_profile') or 'simulated'
        requirement = a2c.get('provider_requirement')
        if requirement and requirement not in deps:
            deps.append(requirement)
    # v1.2 (A-3): app settings are declared once, in a2c_sdlc; P0 and A2C both read them
    ctx['settings'] = normalize_settings(a2c.get('settings') or ctx.get('settings'))
    a2c['settings'] = ctx['settings']
    # v1.2.1 (C-04, D-2): evaluation sets, and E2A's release gate in the CI of an E2A v1.2 service
    evaluation = normalize_evaluation(a2c.get('evaluation') or ctx.get('evaluation'))
    if evaluation and (runtime != 'python' or harness['e2a_contract'] != '1.2'):
        raise ValueError('a2c_sdlc.evaluation needs a Python service on E2A v1.2: the gate is '
                         'e2a.release.ProjectReleaseGate')
    if evaluation:
        ctx['evaluation'] = a2c['evaluation'] = evaluation
        # v1.6.0 (EV-01): the declared agents and workflow, so P0 writes runnable evaluation cases
        ctx['evaluation_harness'] = g2c_v12.normalize(copy.deepcopy(harness))
    ctx['release_gate'] = harness['e2a_contract'] == '1.2' and runtime == 'python'
    # v1.2 (A-5): contracts are read (and checked) once, relative to the working directory or the request
    base = Path(request.get('_request_dir', '.'))
    contracts = contracts_from(a2c.get('contracts', []), base)
    check_contracts(contracts, runtime == 'java')
    ctx['contract_schemas'] = [{'path': c.path, 'schema': c.schema} for c in contracts]
    if ctx.get('source', 'inline') == 'inline':       # v1.18.0 (A2C-007): P0 checks these too, but after G2C began
        check_values(ctx)
    nfrs = list(dict.fromkeys(a2c.get('mandatory_nfrs', []) + MANDATORY_NFRS))
    lines = [request.get('prompt', {}).get('user_prompt', '').strip(),
             f"Project: {ctx['project_name']}; Cloud: {cloud}",
             f'Mandatory NFRs: {nfrs}']
    if runtime == 'java' and ctx.get('group_id'):
        lines.append(f"Java package: {ctx['group_id']}.generated")
    request.setdefault('prompt', {})['user_prompt'] = '\n'.join(l for l in lines if l)
    return {'runtime': runtime, 'cloud': cloud,
            'project_root': Path(ctx['output_path']).resolve() / ctx['project_name']}


def build(request: Dict[str, Any], output: Path, run_tests: bool = False) -> Dict[str, Any]:
    original = clean_request(request)                 # v1.2 (A-6): what the manifest records
    facts = _prepare(request, output)
    root, runtime, cloud = facts['project_root'], facts['runtime'], facts['cloud']
    ctx = request['context']
    changed = changed_since_build(Path(output), ctx['project_name'])
    if changed:                       # v1.14.0 (A2C-014): stop before any phase writes
        return {'success': False, 'phase_reached': 'REFUSED_CHANGED_FILES', 'project_root': str(root),
                'errors': [refusal(changed)], 'retryable': False,
                'next_step': (f'use aidlc-build --upgrade {root}: it keeps your changes'
                              if (root / MANIFEST).is_file() else          # A2C-018: no build has finished here
                              'no build of this project has finished yet: keep a copy of your changes, delete the '
                              'named files, run aidlc-build again, and then put your changes back')}
    monorepo = ctx.get('repository_layout', 'single') == 'monorepo'
    a2c_enabled = bool((request.get('a2c_sdlc') or {}).get('enabled'))
    foreign = foreign_root_files(Path(output), ctx['project_name'], a2c_enabled) if monorepo else []
    if foreign:                       # v1.18.0 (A2C-059): somebody else's files at the repository root
        return {'success': False, 'phase_reached': 'REFUSED_FOREIGN_FILES', 'project_root': str(root),
                'errors': [f'nothing was written, because this build would replace files that it did not write: '
                           f'{", ".join(foreign)}'], 'retryable': False,
                'next_step': 'rename or delete these files, then run aidlc-build again'}
    llm = build_template_llm()
    pipeline = ProjectStaticPipeline(root, runtime, cloud, run_tests, request['context'].get('settings', []),
                                     request['harness'].get('e2a_contract', '1.1'), ctx.get('evaluation'),
                                     adaptive=ctx.get('adaptive', False),
                                     a2c_enabled=a2c_enabled, library=ctx.get('project_type') == 'library',
                                     monorepo=monorepo)
    config = {
        'llm_service': llm,
        'idempotency_store': InMemoryIdempotencyStore(),
        'artifact_store': InMemoryTransactionalStore(),
        'static_pipeline': pipeline,
        'secret_scan_paths': [],                   # ProjectStaticPipeline scans the project; E2A's own scan (v1.28.0) reads .venv too
        'tenant_id': request.get('tenant_id', 'local'),
        'abstract_class_output_path': str(Path(output).resolve() / '.aidlc' / 'g2c-cache'),
        'a2c_artifact_paths': code_artifact_paths(runtime, ctx['project_name'],
                                                  ctx.get('package_name'), ctx.get('group_id')),
    }

    result = AIDLCPipelineOrchestrator(config=config).execute_pipeline(request, config)
    generator = result.get('generator_result') or {}
    report = {
        'success': bool(result.get('success')),
        'phase_reached': result.get('phase_reached'),
        'project_root': str(root),
        'critic_score': ((result.get('sdlc_result') or {}).get('critic_report') or {}).get('score'),
        # A2C-038: requirements the critic has no pattern for, so no check says anything about them
        'nfrs_not_checked': ((result.get('sdlc_result') or {}).get('critic_report') or {}).get('not_checked', []),
        'g2c_files': (result.get('generator_result') or {}).get('generated_files', []),
        'pipeline_stages': (result.get('pipeline_report') or {}).get('stages', {}),
        'stage_notes': dict(STAGE_NOTES, test_execution=(
            'checked: project tests ran' if run_tests else STAGE_NOTES['test_execution']), **(
            {'scaffold_compliance': 'checked: required artifacts exist; e2a.conformance (strict) over src/; '
                                    'src/ byte-compiles'} if pipeline.e2a_contract == '1.2' and runtime == 'python'
            else {}), **({'ragas_gate': 'checked: the evaluation set is well formed ('
                          f'{pipeline.evaluation_cases}); the project CI scores it on every commit'}
                         if ctx.get('evaluation') else {})),
        'findings': pipeline.findings,
        'evaluation_cases': pipeline.evaluation_cases,
        'warnings': list(request.get('_warnings', [])),
        # v1.13.0: also why P0 or G2C refused; v1.18.0: and A2C, e.g. a misspelled a2c_sequence
        'errors': (result.get('errors') or generator.get('errors')
                   or (result.get('sdlc_result') or {}).get('errors') or []),
        'llm_usage': llm.usage_summary(),
    }
    if not report['success']:       # v1.6.0 (E2A v1.9.1, EV-01 2.4): can the same request simply be run again?
        report['retryable'] = (bool(result.get('retryable', True))
                               and (generator.get('scaffold_result') or {}).get('status')
                               not in ('conflict', 'recovery_required'))
        if not report['retryable']:
            report['next_step'] = ('this request fails the same way every time: fix what the errors and findings '
                                   'name, then run aidlc-build again')
    if root.is_dir() and report['success'] and monorepo:  # v1.2 (P-6): workflows run from the repository root
        from base_project_bootstrapper import SCAFFOLD_MARKER       # without it, ci.yml is not P0's
        names = GENERATED if (root / SCAFFOLD_MARKER).is_file() else ('a2c-ci.yml',)
        report['root_workflows'] = move_workflows(Path(output), request['context']['project_name'], names)
        if report['root_workflows']:                     # A2C-018: known also to the next build
            record_outputs(root, [f'../{rel}' for rel in report['root_workflows']])
    if root.is_dir() and report['success']:              # B-4: coding agents read the rules the gate enforces
        from a2c_standing_context import move_instructions, write_standing_context
        from a2c_upgrade import a2c_version
        report['standing_context'] = write_standing_context(root, original, a2c_version(),
                                                            monorepo=monorepo)
        record_outputs(root, report['standing_context'])
        if monorepo:
            instructions = move_instructions(Path(output), request['context']['project_name'])
            report['standing_context'] += instructions
            record_outputs(root, [f'../{rel}' for rel in instructions])
    if root.is_dir() and report['success']:              # v1.2 (A-6): the manifest --upgrade works from
        report['manifest'] = str(write_manifest(Path(output), request['context']['project_name'], original))
    if root.is_dir():
        out = root / 'docs' / 'aidlc' / 'build-report.json'
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, default=str) + '\n', encoding='utf-8')
    return report


def build_parser() -> argparse.ArgumentParser:
    """aidlc-build's options (v1.12.0: a function, so a2c_request_schema can describe them)."""
    parser = argparse.ArgumentParser(prog='aidlc-build', description=__doc__.split('\n')[0])
    parser.add_argument('--request', help='AIDLCPipelineRequest JSON file (optional with --upgrade: the manifest has it)')
    parser.add_argument('--upgrade', metavar='PROJECT_DIR',
                        help='bring an existing scaffold to this A2C version (replaces untouched files, '
                             'writes a2c-upgrade.patch for files you changed)')
    parser.add_argument('--baseline', metavar='DIR',
                        help='with --upgrade: the same request built by the A2C version that scaffolded the project')
    parser.add_argument('--output', default='.', help='directory the project folder is created in')
    parser.add_argument('--run-tests', action='store_true', help='run the generated tests in Phase C')
    parser.add_argument('--repository-layout', choices=LAYOUTS,
                        help='monorepo: move the generated workflows to the repository root, scoped to the service')
    parser.add_argument('--commit', action='store_true',
                        help='v1.5 (AD-01): commit the result on a new branch, authored by you, with the '
                             'Assisted-by trailer and a change record (needs a clean git working tree)')
    parser.add_argument('--author', help='with --commit, locally: "Name <email>"; the email must be your git identity')
    parser.add_argument('--signoff', action='store_true',
                        help='with --commit: add your Signed-off-by (the tool never adds it on its own)')
    parser.add_argument('--verbose', action='store_true')
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if (args.author or args.signoff) and not args.commit:
        parser.error('--author and --signoff go with --commit')
    logging.basicConfig(level=logging.INFO if args.verbose else logging.ERROR, force=True)
    if not args.verbose:
        logging.disable(logging.WARNING)
    if args.upgrade:
        return _upgrade(args)
    if not args.request:
        parser.error('--request is required (except with --upgrade)')
    request = json.loads(Path(args.request).read_text(encoding='utf-8'))
    request['_request_dir'] = str(Path(args.request).resolve().parent)
    if args.repository_layout:
        request.setdefault('context', {})['repository_layout'] = args.repository_layout
    run = None
    if args.commit:
        try:
            run = _start_create(request, Path(args.output), args.author)
        except ProvenanceError as error:
            print(json.dumps({'success': False, 'errors': [str(error)]}, indent=2))
            return 1
    try:
        report = build(request, Path(args.output), args.run_tests)
        if run:
            report['provenance'] = _finish_create(run, request, Path(args.output), report, args.signoff)
    except BaseException as error:
        if run:                                       # A2C-108: an error or Ctrl-C leaves no empty branch
            _stop_create(run, error)
        if not isinstance(error, (ValueError, ProvenanceError)):
            raise
        print(json.dumps({'success': False, 'errors': [str(error)]}, indent=2))      # e.g. a declaration that cannot be
        return 1                                                                     # generated, or a hook's refusal
    finally:
        if run and run.lock:
            run.lock.close()
    print(json.dumps({k: report[k] for k in ('success', 'phase_reached', 'project_root', 'critic_score',
                                             'nfrs_not_checked', 'findings', 'errors', 'retryable', 'next_step', 'llm_usage', 'root_workflows',
                                             'provenance')
                      if k in report}, indent=2, default=str))
    return 0 if report['success'] else 1


def _stderr(line: str) -> None:
    print(line, file=sys.stderr)


def _start_create(request, output: Path, author):
    """AD-01: a new scaffold is committed like a developer's first commit of it."""
    project = request.get('context', {}).get('project_name')
    if not project:
        raise ProvenanceError('the request has no context.project_name')
    target, branch, locks = Path(output).resolve() / project, f'aidlc/{project}', []

    def take_over(git: Git) -> Set[str]:
        locks.append(git.lock(f'aidlc-build-{project}.lock'))
        return _take_over(git, target, branch, alone=locks[0] is not None)

    try:
        run = start_run(target, kind='create', branch=branch, author=author, take_over=take_over,
                        change_parts=[project, json.dumps(clean_request(request), sort_keys=True, default=str)])
        run.git.note_start(project, run.start_branch, run.base_commit)
        run.git.switch_new(run.branch)
    except BaseException:
        if locks and locks[0]:
            locks[0].close()
        raise
    run.lock = locks[0]
    return run


def _take_over(git: Git, target: Path, branch: str, alone: bool) -> Set[str]:
    """A2C-108: what an interrupted `aidlc-build --commit` of this project left behind. Its empty branch is removed,
    and the files it wrote may stay: this run goes on with them. Returns those files. Nothing that may be a
    person's is touched: a branch with a commit stays, and files that no build recorded stop this run."""
    project, folder = target.name, target.relative_to(git.path).as_posix()
    noted = git.noted_start(project)
    if target.exists() and (not noted or git.run('ls-tree', 'HEAD', '--', folder)):
        raise ProvenanceError(f'{target} already exists: use --upgrade for an existing project')
    if not noted:
        return set()
    if not alone:
        raise ProvenanceError(f'another aidlc-build --commit for {project} is still at work in this repository')
    start, base = noted
    stays = git.branch_exists(branch)
    if stays and git.run('rev-parse', f'refs/heads/{branch}') != base:
        raise ProvenanceError(f'branch {branch} already exists, and it has commits: merge it, or rename or delete it')
    changed, left = git.changed(), set()
    if target.exists():
        parent = target.parent.relative_to(git.path)
        own = set(recorded_files(target.parent, project)) - set(changed_since_build(target.parent, project))
        own |= {f'{project}/{rel}' for rel in (*VOLATILE, *(f'.a2c/{n}.json' for n in ('scaffold', 'generated', 'manifest')))}
        left = changed & {(parent / rel).as_posix() for rel in own}
        others = sorted(path for path in changed - left if path.startswith(f'{folder}/'))
        if others:
            raise ProvenanceError(f'an earlier aidlc-build --commit for {project} was interrupted, and these files in its '
                                  f'folder may be yours: {", ".join(others[:10])}{", ..." if len(others) > 10 else ""}. Keep '
                                  f'a copy of what you need, delete the folder {folder} and run the command again')
    if changed - left or not stays:
        return left                                   # start_run refuses other work that is not committed
    if git.current_branch() == branch:
        git.switch_back(start if git.branch_exists(start) else 'HEAD', base)
    if not git.held_elsewhere(base, branch):
        raise ProvenanceError(f'branch {branch} already exists, and no other branch holds its commit {base[:12]}')
    git.delete_branch(branch)
    return left


def _stop_create(run, error: BaseException) -> None:
    """Back to the starting branch. The files stay, not committed: the next run goes on with them."""
    if run.git.current_branch() == run.branch and run.git.head() == run.base_commit:
        run.git.run('reset', '-q')                    # the tree was clean, so only this run staged something
        (run.project_dir / CHANGES / f'{run.change}.json').unlink(missing_ok=True)      # of a commit that is not there
    abandon_run(run, model='template', outcome='refused' if isinstance(error, ValueError) else 'stopped',
                reason=str(error) if isinstance(error, ValueError) else f'{type(error).__name__}: {error}', stream=_stderr)
    if not run.project_dir.exists():
        run.git.forget_start(run.project_dir.name)


def _finish_create(run, request, output: Path, report, signoff: bool):
    project = run.project_dir.name
    if not report.get('success'):
        abandon_run(run, model='template', outcome='failed verification',
                    reason='; '.join(map(str, report.get('errors') or report.get('findings') or [])), stream=_stderr)
        return {'committed': False, 'reason': 'the build did not pass; nothing was committed'}
    files = [run.rel(Path(output).resolve() / rel) for rel in built_files(Path(output), project)]
    extra = [run.rel(run.project_dir)] + [run.rel(Path(output).resolve() / p) for p in report.get('root_workflows') or []]
    prompt = (request.get('prompt') or {}).get('user_prompt', '')
    made = finish_run(
        run, subject=f'feat({project}): scaffold {project} with AI-DLC',
        body=f'Generated by aidlc-build (P0, G2C and A2C) from the request for {project}; '
             f"phase reached {report.get('phase_reached')}, critic score {report.get('critic_score')}.",
        model='template', files=files, extra_paths=extra, origin='generated', prompt=prompt or None,
        plan={'request': clean_request(request)},
        verification={'phase_reached': report.get('phase_reached'), 'critic_score': report.get('critic_score'),
                      'pipeline_stages': report.get('pipeline_stages'), 'findings': report.get('findings')},
        signoff=signoff, stream=_stderr)
    run.git.forget_start(project)
    return made


def _upgrade(args) -> int:
    project = Path(args.upgrade).resolve()
    request = json.loads(Path(args.request).read_text(encoding='utf-8')) if args.request else None
    if request is not None and args.repository_layout:
        request.setdefault('context', {})['repository_layout'] = args.repository_layout

    def rebuild(req, output):
        req['_request_dir'] = str(project.parent)          # contracts resolve from the repository root
        try:
            return build(req, output)
        except ValueError as error:                        # a refused request is an answer, not a crash
            raise UpgradeError(str(error)) from error

    run, before = None, {}
    if args.commit:
        try:
            from a2c_provenance import a2c_version
            run = start_run(project, kind='upgrade', branch=f'aidlc-upgrade/{project.name}/{{change}}',
                            author=args.author, change_parts=[project.name, a2c_version()])
            manifest = project / '.a2c' / 'manifest.json'
            if manifest.is_file():
                before = {run.rel(project.parent / rel): file_hash(project.parent / rel)
                          for rel in json.loads(manifest.read_text(encoding='utf-8')).get('files', {})}
            run.git.switch_new(run.branch)
        except ProvenanceError as error:
            print(json.dumps({'success': False, 'error': str(error)}, indent=2))
            return 1
    try:
        report = upgrade(project, rebuild, request, Path(args.baseline).resolve() if args.baseline else None)
    except UpgradeError as error:
        if run:
            abandon_run(run, model='template', outcome='refused', reason=str(error), stream=_stderr)
        print(json.dumps({'success': False, 'error': str(error)}, indent=2))
        return 1
    except BaseException as error:                   # upgrade() has put its files back: no empty branch stays
        if run:
            abandon_run(run, model='template', outcome='stopped', reason=f'{type(error).__name__}: {error}',
                        stream=_stderr)
        if not isinstance(error, ValueError):
            raise
        print(json.dumps({'success': False, 'error': str(error)}, indent=2))
        return 1
    if run:
        changed = [run.rel(project.parent / rel) for rel in report['replaced'] + report['added']]
        try:
            report['provenance'] = finish_run(
                run, subject=f"chore({project.name}): upgrade the scaffold to a2c-framework {report['to']}",
                body=(f"aidlc-build --upgrade from {report['from']} to {report['to']}: {len(report['replaced'])} files "
                      f"replaced, {len(report['added'])} added; {len(report['yours'])} of your files have a patch to "
                      'review (a2c-upgrade.patch, not committed).'),
                model='template', files=changed, before=before, origin='generated',
                changelog_line=f"Scaffold upgraded to a2c-framework {report['to']} (from {report['from']}).",
                plan={'yours': report['yours'], 'no_longer_generated': report['no_longer_generated'],
                      'moved': report['moved'], 'needs_missing_file': report['needs_missing_file']},
                signoff=args.signoff, stream=_stderr)
        except ProvenanceError as error:             # e.g. a hook refused the commit: the upgraded files are kept
            print(json.dumps({'success': False, 'error': f'{error}. The upgrade is in your working tree on '
                              f'{run.branch}, but it is NOT committed: correct the cause and commit it there, or go back '
                              f'to {run.start_branch}, delete the branch and run the command again'}, indent=2))
            return 1
    print(json.dumps({'success': True, **{k: v for k, v in report.items() if k != 'unchanged'},
                      'unchanged': len(report['unchanged'])}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
