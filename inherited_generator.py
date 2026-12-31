"""inherited_generator.py — shared phases of the inherited-class generators
(G2C Framework Reference §7.2, §8): one call from request to an inherited
class inside a P0-scaffolded project.

  Setup                 1–4   resolve · validate · policy · claim   (base)
  Abstract resolution   5–6   generate | path | package; base copied into
                              the project's common/ directory      (_prepare)
  P0 scaffold           7–8   ProjectBootstrapperFactory.create(scaffold)
                              .bootstrap() when request['scaffold'] is set
  Logic generation      9–11  prompts with the base as context; _infer()
  Quality gate          12    GeneratorCriticAgent
  Output                13–14 class file written into the scaffold; SLO; log

The abstract-class chain and P0 run after the claim, so a replay of a
settled generator_key returns the stored result without generating or
scaffolding again (the idempotent no-op). Both steps are idempotent in
their own right (claim or directory check), so they are not treated as the
first side effect: a later model failure still settles retryable.
"""
import json
import re
import shutil
from pathlib import Path

from a2c_generated import changed_targets, record_outputs, refusal
from base_generator_agent import BaseGeneratorAgent
import generator_templates as T
import g2c_java12
import g2c_v12

_BUILD_TOOL = {'python': 'poetry', 'java': 'maven', 'node': 'npm', 'go': 'go_modules'}
_FINAL = ('failed_final', 'conflict', 'critic_threshold_not_met')


class BaseInheritedClassGenerator(BaseGeneratorAgent):
    """Intermediate base for E2A/A2C inherited generators. Not registered."""
    kind = ''                           # 'e2a_inherited' | 'a2c_inherited'

    def _v12(self, request) -> bool:
        """An E2A agent (Python, or Java on e2a-java) targets the E2A v1.2 contract; "1.1" was removed
        in A2C v1.3 (_validate_request refuses it). A2C's own SDLC agents keep their kind's default."""
        v12_possible = request.get('runtime', 'python') in ('python', 'java') and self.kind == 'e2a_inherited'
        default = '1.2' if v12_possible else '1.1'
        return request.setdefault('e2a_contract', default) == '1.2'

    def _validate_request(self, request, config=None, **kwargs):
        if not request.get('agent_name') and request.get('agents'):
            first = request['agents'][0]
            request['agent_name'] = first if isinstance(first, str) else first.get('name')
        if not all(k in request for k in ("runtime", "agent_name", "output_path")):
            return False
        if self.kind == 'e2a_inherited' and not self._v12(request):
            return False                # v1.3: e2a_contract 1.1 was removed (E2A v1.3 refuses v1.1 hooks)
        if self._v12(request):
            if request.get('runtime', 'python') not in ('python', 'java') or self.kind != 'e2a_inherited':
                return False            # E2A v1.2 exists for Python and (e2a-java) Java
            request['abstract_class_source'] = 'package'      # v1.2 code imports the installed e2a / e2a-java
            request['package_name'] = 'e2a' if request.get('runtime', 'python') == 'python' else 'com.subhamviky.e2a'
        src = request.get('abstract_class_source', 'generate')
        if src == 'path' and not request.get('abstract_class_path'):
            return False
        if src == 'package' and not request.get('package_name'):
            return False
        if src not in ('generate', 'path', 'package'):
            return False
        g2c_v12.class_name(request['agent_name'], 'agent_name')       # A2C-050: it names a class and a file
        for key in ('e2a_abstract_class_path', 'abstract_class_path') if src == 'path' else ():
            if request.get(key) and not Path(request[key]).is_file():                          # A2C-031
                raise ValueError(f'{key} {str(request[key])!r} is not a file: the class would extend a base that is not there')
        if self._v12(request):
            self._check_declaration(request)
        else:
            self._check_nothing_ignored(request)
        return True

    @staticmethod
    def _check_nothing_ignored(request):
        """A2C-109: this generator writes one class, so a declaration would have no effect."""
        agents = request.get('agents') or []
        lost = (['agents'] if any(a not in (request['agent_name'], {'name': request['agent_name']}) for a in agents)
                else []) + [k for k in ('workflow', 'governance') if request.get(k)]
        if lost:
            raise g2c_v12.HarnessError(f"generator_type 'a2c_inherited' writes the class {request['agent_name']} only and "
                                       f"would ignore {', '.join(lost)}; use generator_type 'e2a_inherited' for them")

    @staticmethod
    def _check_declaration(request):
        """Refuse a wrong declaration here, before the claim and before P0 writes the project (A2C-034)."""
        java = request.get('runtime') == 'java'
        spec = (g2c_java12 if java else g2c_v12).normalize(request)
        names = [a['name'] for a in spec['agents']]
        if request['agent_name'] not in names:
            raise g2c_v12.HarnessError(f"agent_name {request['agent_name']!r} is not one of the declared agents {names}")
        project = request.get('scaffold') is not None or (
            not java and request.get('project_root') and request.get('project_package'))
        if not project:                 # A2C-051: only the class of agent_name could be written
            lost = ([f'agents {[n for n in names if n != request["agent_name"]]}'] if len(names) > 1 else []) + (
                ['the workflow'] if spec['workflow'] else []) + (['the governance stages'] if spec['stages'] else [])
            if lost:
                raise g2c_v12.HarnessError(f"{', '.join(lost)} cannot be written without a project: add a scaffold "
                                           'section (project_name, ...) to the request')
        if not java:
            g2c_v12.check_sources(request)

    def _order(self, request):
        """With the scaffold as its file describes it. A prompt stays as it is: reading it needs the model. A file
        that cannot be read is reported when the project is written."""
        from base_project_bootstrapper import resolve_scaffold_request
        order = super()._order(request)
        scaffold = order.get('scaffold')
        if isinstance(scaffold, dict) and scaffold.get('source', 'inline') in ('inline', 'json'):
            try:
                order['scaffold'] = super()._order(resolve_scaffold_request(scaffold))
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
        return order

    def _project_name(self, request):
        if request.get('scaffold') is None:
            return ''
        return str(request['scaffold'].get('project_name') or f"{request.get('agent_name')}Service")

    # ----------------------------------------------------- phases 5–8
    def _prepare(self, request, config=None, **kwargs):
        config = config or {}
        request.setdefault('abstract_class_source', 'generate')
        scaffold = None
        if request.get('scaffold') is not None:             # v1.19.0 (A2C-090): before the shared classes are written
            try:
                scaffold = self._scaffold_request(request, config)
            except (OSError, ValueError, KeyError, RuntimeError) as e:
                errors = [f'scaffold: {e}']
                return {'result': {'scaffold_result': {'success': False, 'status': 'failed', 'errors': errors}},
                        'abort': {'status': 'scaffold_failed', 'errors': errors, 'retryable': True}}
        if request['abstract_class_source'] == 'generate':
            abort = self._generate_abstracts(request, config)
            if abort:
                return abort
        out = {'result': {}, 'files_before': []}
        if request.get('runtime') in ('node', 'go') and g2c_v12.chosen_convention(request):
            request.setdefault('foundation_warnings', []).append(
                f"coding_convention is not followed for {request['runtime']}: Python and Java only")
        if request.get('foundation_warnings'):
            out['result']['warnings'] = list(request['foundation_warnings'])
        if scaffold is not None:
            sr = self._scaffold(request, scaffold, config)
            out['result']['scaffold_result'] = sr
            if not sr.get('success'):
                return {'result': out['result'], 'abort': {
                    'status': 'scaffold_failed', 'errors': sr.get('errors') or [sr.get('status')],
                    'retryable': sr.get('status') not in ('conflict', 'failed_final')}}
            request['project_root'] = sr.get('project_root')
            changed = self._place_java_abstracts(request)
            if changed:
                return {'result': out['result'], 'abort': {
                    'status': 'conflict', 'errors': [refusal(changed)], 'retryable': True}}
        root = request.get('project_root')
        if root and request.get('java_common_package'):
            # Java abstracts already live in the Maven source tree.
            out['files_before'] += [str(Path(request[k]).resolve())
                                    for k in ('e2a_abstract_class_path', 'abstract_class_path')
                                    if request.get(k) and Path(request[k]).is_file()]
        elif root and request['abstract_class_source'] == 'path':
            copies = {}
            for key in ('e2a_abstract_class_path', 'abstract_class_path'):
                src = request.get(key)
                if src and Path(src).is_file():
                    dst = Path(root) / 'common' / Path(src).name
                    if dst.resolve() != Path(src).resolve():
                        copies[f'common/{Path(src).name}'] = src
                    out['files_before'].append(str(dst.resolve()))
            changed = changed_targets(root, {rel: Path(src).read_text(encoding='utf-8', errors='replace')
                                             for rel, src in copies.items()})
            if changed:                 # A2C-029: as with the Java copies, nothing is written
                return {'result': out['result'], 'abort': {
                    'status': 'conflict', 'errors': [refusal(changed)], 'retryable': True}}
            for rel, src in copies.items():
                (Path(root) / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, Path(root) / rel)
            if copies:
                record_outputs(root, copies)
        return out

    def foundation_orders(self, request, config):
        """[(generator class, request)] for the abstract classes this request is built on, E2A first. The
        abstract output is shared across projects of a tenant (output_path is excluded from its fingerprint)."""
        from e2a_abstract_class_generator import E2AAbstractClassGenerator
        from a2c_abstract_class_generator import A2CAbstractClassGenerator
        base_dir = config.get('abstract_class_output_path') or \
            str(Path(request['output_path']) / 'common')
        common = {k: request[k] for k in ('runtime', 'runtime_version', 'platform', 'tenant_id',
                                         'deadline_ms', 'model_id', 'domain') if k in request}
        common.update(output_path=base_dir, fingerprint_exclude=['output_path'])
        steps = [(E2AAbstractClassGenerator, {**request.get('abstract_class_config', {}),
                                             **common, 'generator_type': 'e2a_abstract'})]
        if self.kind == 'a2c_inherited':
            steps.append((A2CAbstractClassGenerator, {**common, 'generator_type': 'a2c_abstract',
                                                     'abstract_class_source': 'path'}))
        return steps

    def _generate_abstracts(self, request, config):
        """Run the abstract generator(s) first; the result becomes a 'path'
        source. Several generator_keys may reference one generated file."""
        prev = None
        for gen_cls, sub in self.foundation_orders(request, config):
            if prev:
                sub['abstract_class_path'] = prev
            r = gen_cls(config).generate(sub, config)
            if not r.get('success'):
                return {'abort': {'status': r.get('status', 'failed'), 'errors': r.get('errors', []),
                                  # a changed file (A2C-029) closes nothing: undo the change and order again
                                  'retryable': r.get('status') not in _FINAL or bool(r.get('changed_files'))}}
            request.setdefault('foundation_warnings', []).extend(r.get('warnings') or [])
            if prev is None and self.kind == 'a2c_inherited':
                request['e2a_abstract_class_path'] = r['generated_files'][0]
            prev = r['generated_files'][0]
            request['abstract_class_generated_fresh'] = not r.get('replayed', False)
        request['abstract_class_path'] = prev
        request['abstract_class_source'] = 'path'
        return None

    def _place_java_abstracts(self, request):
        """Java only: copy the generated abstract files into the Maven source
        tree as <group_id>.common, so the scaffolded project compiles. Returns the
        copies somebody changed; then nothing is written."""
        sc = request.get('scaffold_resolved') or {}
        gid, root = sc.get('group_id'), request.get('project_root')
        if request.get('runtime') != 'java' or not (gid and root):
            return
        package = f'{gid}.common'
        target = Path('src') / 'main' / 'java' / Path(*package.split('.'))
        copies = {}
        for key in ('e2a_abstract_class_path', 'abstract_class_path'):
            src = request.get(key)
            if not (src and Path(src).is_file()):
                continue
            text = Path(src).read_text(encoding='utf-8')
            lines = text.splitlines()
            if lines and lines[0].startswith('package '):
                lines[0] = f'package {package};'
            else:
                lines = [f'package {package};', ''] + lines
            copies[key] = ((target / Path(src).name).as_posix(), '\n'.join(lines) + '\n')
        outputs = dict(copies.values())
        changed = changed_targets(root, outputs)
        if changed:
            return changed
        for key, (rel, text) in copies.items():
            request[key] = self._write_file(root, rel, text)
        record_outputs(root, outputs)
        request['java_common_package'] = package
        request['java_package'] = f'{gid}.service'

    def _scaffold_request(self, request, config):
        """The request for P0, resolved and with its values checked. A field given in the scaffold or the generator
        request wins, then the scaffold's file or prompt, then the default (A2C-104); runtime-specific identity (package_name, group_id,
        artifact_id, project_type for Java) comes from request['scaffold']."""
        from base_project_bootstrapper import ProjectBootstrapperFactory, check_values, resolve_scaffold_request
        sc = dict(request['scaffold'])
        rt = request.get('runtime', 'python')
        sc.setdefault('runtime', rt)
        if request.get('platform'):
            sc.setdefault('platform', request['platform'])
        sc.setdefault('output_path', request['output_path'])
        if request.get('tenant_id'):
            sc.setdefault('tenant_id', request['tenant_id'])
        if sc.get('source', 'inline') != 'inline':          # the dependencies may be in the file or the prompt
            sc = resolve_scaffold_request(sc, config)
        sc.setdefault('platform', 'standalone')
        sc.setdefault('build_tool', _BUILD_TOOL.get(rt))
        sc.setdefault('project_name', request['agent_name'] + 'Service')
        if rt == 'python':
            name = T.snake(str(sc['project_name']))
            sc.setdefault('package_name', re.sub('[-_]+', '_', name) if '-' in name else name)      # A2C-027
        check_values(sc)
        bootstrapper = ProjectBootstrapperFactory._REGISTRY.get((sc['runtime'], sc['build_tool']))
        if bootstrapper:
            bootstrapper(config)._generate_license(sc, config)       # refuses an unknown licence (A2C-099)
        return sc

    def _scaffold(self, request, sc, config):
        """P0 inline, with what the generated code needs."""
        from base_project_bootstrapper import ProjectBootstrapperFactory
        complete = self._with_needs(request, sc)
        try:
            bootstrapper = ProjectBootstrapperFactory.create(complete, config)
        except ValueError as e:
            return {'success': False, 'status': 'failed_final', 'errors': [str(e)]}
        request['scaffold_resolved'] = complete
        result = bootstrapper.bootstrap(complete, config)
        if result.get('status') == 'conflict' and complete != sc:
            # built by an earlier version, from the request without these additions: still the same project
            earlier = ProjectBootstrapperFactory.create(sc, config).bootstrap(sc, config)
            if earlier.get('success'):
                added = [f'{k}: {complete[k]}' for k in complete if complete[k] != sc.get(k)]
                earlier['warnings'] = list(earlier.get('warnings') or []) + [
                    'this project was scaffolded by an earlier version, and its files are kept. Its build files and '
                    f'its Dockerfile may lack what the generated code needs ({"; ".join(added)}): check them']
                return earlier
        return result

    def _with_needs(self, request, sc):
        """The scaffold request with what the generated code needs from the project: the E2A library at the
        version aidlc-build uses (A2C-015), and common/ in the image (A2C-030). The request's own entries win."""
        from base_project_bootstrapper import ADAPTIVE_CORE
        sc, deps = dict(sc), list(sc.get('dependencies') or [])
        if request.get('runtime') == 'java' and self._v12(request):
            core = next((d for d in deps if d.startswith('com.subhamviky.e2a:e2a-core:')), None)
            version = re.split('[:@]', core)[2] if core else g2c_java12.E2A_JAVA_VERSION
            deps += [d for d in (f'com.subhamviky.e2a:e2a-core:{version}', f'com.subhamviky.e2a:e2a-test:{version}@test')
                     if not any(own.startswith(d.rsplit(':', 1)[0] + ':') for own in deps)]
            sc.setdefault('e2a_java', version)
        elif request.get('runtime') == 'python' and (self._v12(request) or request['abstract_class_source'] == 'path'):
            if not any(str(d).replace('_', '-').startswith('e2a-framework') for d in deps):
                deps.append(ADAPTIVE_CORE)
            if request['abstract_class_source'] == 'path':
                sc['include_paths'] = list(sc.get('include_paths') or [])
                if 'common' not in [str(p).strip('/') for p in sc['include_paths']]:
                    sc['include_paths'].append('common')
        if deps:
            sc['dependencies'] = deps
        return sc

    # ----------------------------------------------------- phases 9–14
    def _abstract_context(self, request):
        if request.get('abstract_class_source') == 'package':
            return f"# Package: {request.get('package_name')} -- import from the installed library"
        parts = []
        for key in ('e2a_abstract_class_path', 'abstract_class_path'):
            p = request.get(key)
            if p and Path(p).is_file():
                parts.append(Path(p).read_text(encoding='utf-8')[:20000])
        return '\n\n'.join(parts)

    def _convention_text(self, request) -> str:
        """AC-G10: the model is told the same rules as AGENTS.md states; nothing without a convention."""
        section = g2c_v12.chosen_convention(request)
        if not section:
            return ''
        from a2c_standing_context import _convention_lines
        return '\n'.join(_convention_lines(request, section)) + '\n'

    def _build_user_prompt(self, request, config=None, **kwargs):
        base = 'SDLCAssistantAgent' if self.kind == 'a2c_inherited' else 'the E2A base class'
        if self._v12(request) and request.get('runtime') == 'java':
            spec = next(a for a in g2c_java12.normalize(request)['agents'] if a['name'] == request['agent_name'])
            return (f"Generate class {request['agent_name']} extending the E2A v1.2 BaseAgent of e2a-java "
                    "(com.subhamviky.e2a.agent.BaseAgent) for runtime java. Hooks: prepare(state, ctx, io), "
                    "buildMessages(state, ctx) returning null for no model step, evaluateOutput(response, state, "
                    "ctx), fallback(state, ctx), act(state, ctx, io).\n"
                    f"Java package: {self._java12_package(request)}\n"
                    f"Agent declaration: {json.dumps(spec)}\n"
                    f"{self._convention_text(request)}"
                    f"Domain: {request.get('domain', 'general')}. Requirement: {request.get('user_prompt', '')}\n"
                    "Return only the source file.")
        types = ('Annotate every parameter and return value: the project runs mypy --strict.\n'
                 if request.get('runtime', 'python') == 'python' else '')
        if self._v12(request):
            spec = next(a for a in g2c_v12.normalize(request)['agents'] if a['name'] == request['agent_name'])
            return (f"Generate class {request['agent_name']} extending the E2A v1.2 BaseAgent (from e2a import "
                    "BaseAgent) for runtime python. Each hook declares only what it uses: "
                    "_prepare(state, ctx, io_read), _build_messages(state, ctx) returning None for no model "
                    "step, _evaluate_output(response, state, ctx), _fallback(state, ctx), "
                    "_act(state, ctx, io_modify), _handle_error(error, state, ctx).\n"
                    f"Agent declaration: {json.dumps(spec)}\n"
                    f"Domain: {request.get('domain', 'general')}. Requirement: {request.get('user_prompt', '')}\n"
                    f"{self._convention_text(request)}{types}Return only the source file.")
        package = (f"Java package: {request['java_package']}\n"
                   if request.get('java_package') else '')
        return (f"Generate class {request['agent_name']} extending {base} for runtime "
                f"{request['runtime']}. Import line: {self._import(request)}\n{package}"
                f"Domain: {request.get('domain', 'general')}. Requirement: {request.get('user_prompt', '')}\n"
                f"Mandatory NFRs: {request.get('mandatory_nfrs', [])}\n"
                f"{types}Return only the source file.")

    def _evaluate_output(self, response, request, config=None, **kwargs):
        return self._critic_review(response, request, config)

    def _outputs(self, response, request):
        """(root, {path relative to root: text}): every file this run writes."""
        rt, agent = request['runtime'], request['agent_name']
        root = request.get('project_root')
        sc = request.get('scaffold_resolved') or {}
        pkg = sc.get('package_name') or request.get('project_package')
        if self._v12(request) and rt == 'java' and root and sc.get('group_id'):
            # D-01: the same declaration, generated against e2a-java
            jpkg = self._java12_package(request)
            primary = f"src/main/java/{jpkg.replace('.', '/')}/agents/{agent}.java"
            return root, {primary: response, **{rel: text for rel, text in g2c_java12.files(request, jpkg).items()
                                                if rel != primary}}
        if self._v12(request) and root and pkg:
            # G-1/G-2: the primary agent is the model's (or template's) output; the other agents,
            # the workflow, governance, validation, tools and tests come from the declaration
            primary = f"src/{pkg}/agents/{T.snake(agent)}.py"
            name = g2c_v12.typed_state(request)
            if name and response:        # the model's own agent too: its state is the workflow's
                response = g2c_v12.with_state_type(response, '..workflow.state', name)
            return root, {primary: response, **{rel: text for rel, text in g2c_v12.files(request, pkg).items()
                                                if rel != primary}}
        if rt == 'python':
            pkg = sc.get('package_name')
            rel = f"src/{pkg}/agents/{T.snake(agent)}.py" if root and pkg else f"{T.snake(agent)}.py"
            if self._v12(request):          # A2C-101: the class imports the model of its answer from beside it
                spec = next(a for a in g2c_v12.normalize(request)['agents'] if a['name'] == agent)
                model = g2c_v12.output_model(spec)
                if model:
                    return root or request['output_path'], {rel: response, f"{rel[:-3]}_output.py": model}
        elif rt == 'java':
            gid = sc.get('group_id')
            rel = (f"src/main/java/{gid.replace('.', '/')}/service/{agent}.java"
                   if root and gid else f"{agent}.java")
        elif rt == 'node':
            rel = f"src/agents/{agent}.ts" if root else f"{agent}.ts"
        else:
            rel = f"internal/agents/{T.snake(agent)}.go" if root else f"{T.snake(agent)}.go"
        return root or request['output_path'], {rel: response}

    def _changed_output(self, response, request, config=None):
        return changed_targets(*self._outputs(response, request))

    def _write_output(self, response, request, config=None, **kwargs):
        root, outputs = self._outputs(response, request)
        written = [self._write_file(root, rel, text) for rel, text in outputs.items()]
        record_outputs(root, outputs)
        return written

    def _template_output(self, request, config=None, **kwargs):
        if self._v12(request) and request.get('runtime') == 'java':
            spec = g2c_java12.normalize(request)
            primary = next(a for a in spec['agents'] if a['name'] == request['agent_name'])
            return g2c_java12.agent_source(primary, self._java12_package(request))
        if self._v12(request):
            spec = g2c_v12.normalize(request)
            primary = next(a for a in spec['agents'] if a['name'] == request['agent_name'])
            sc = request.get('scaffold_resolved') or {}
            return g2c_v12.agent_source(primary, sc.get('package_name') or 'app')
        return T.inherited(self.kind, request.get('runtime', 'python'), request['agent_name'],
                           self._import(request), request.get('mandatory_nfrs'),
                           package=request.get('java_package'))

    @staticmethod
    def _java12_package(request):
        """The Java package of the generated v1.2 code: <group_id> (agents, workflow, governance, tools below it)."""
        return (request.get('scaffold_resolved') or {}).get('group_id') or request.get('group_id') or 'com.example'

    def _import(self, request):
        return T.import_line(self.kind, request.get('runtime', 'python'),
                             request.get('abstract_class_source', 'generate'),
                             request.get('package_name'), request.get('java_common_package'))
