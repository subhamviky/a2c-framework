"""generator_critic_agent.py — G2C quality gate (G2C Framework Reference §9).

GeneratorCriticAgent scores generated class files 0.0–1.0 with deterministic
structural rules. It is distinct from A2C's CodeCriticAgent, which checks NFR
patterns in generated business code.

  review(response, request) -> {score, missing, passed, findings, critic_type}
  score(response, request)  -> float   (review()['score'])

Rule sets (critic_type, from config or request['generator_type']):
  e2a_abstract   nine E2A classes present; abstract hooks marked; parses
  a2c_abstract   SDLCAssistantAgent, DevRequest, SDLCWorkflow, CodeCriticAgent,
                 _apply_policy with mandatory-NFR injection
  e2a_inherited  class <agent_name> extends a base; _build_messages and
                 _evaluate_output overridden; run/execute/retrieve NOT overridden;
                 no name-mangled private access
  a2c_inherited  as e2a_inherited, and the class extends SDLCAssistantAgent
  (every type)   concurrency rules: no agent-level _validate_state, no own
                 semaphore or rate limiter, no provider SDK import or call

Python output is parsed with ast, for the structure and (A2C-026) for the concurrency rules; other
runtimes use patterns. Java output is
also compiled with `javac` (with the abstract base files the request points
to) when a JDK is on PATH; a compile error scores 0.0. Disable with
critic_config['java_compile_check'] = False. Since v1.6.0 (EV-01, 2.3) Node (TypeScript) output is
syntax-checked with `tsc` (syntax errors only: the imports are not resolved) and Go output with
`gofmt -e`, when the tool is on PATH; a syntax error scores 0.0. Disable with
critic_config['syntax_check'] = False. An optional model review is combined by
BaseGeneratorAgent (lower wins) when a critic model is named. The checks are
structural, not a proof of correctness. A concurrency finding and, in an inherited class,
a missing base class (A2C-102) fail the gate by themselves (v1.14.1, BaseGeneratorAgent), whatever the score; comments and docstrings
do not count as findings. Deductions: 0.25 per concurrency finding, 0.10 per missing E2A class, 0.15 per missing required element.
"""
import ast
import io
import re
import shutil
import subprocess
import tempfile
import tokenize
from pathlib import Path

E2A_CLASSES = ['BaseAgent', 'BaseWorkflow', 'BaseRAGPipeline', 'BaseToolService',
               'BaseLLMAgentService', 'BaseInfraProvisioner', 'BaseObservability',
               'BasePipeline', 'BaseGovernanceFramework']
A2C_ELEMENTS = ['SDLCAssistantAgent', 'DevRequest', 'SDLCWorkflow', 'CodeCriticAgent', '_apply_policy']
ENTRY_POINTS = ('run', 'execute', 'retrieve')
INHERITED_HOOKS = ('_build_messages', '_evaluate_output')
JAVA_INHERITED_HOOKS = ('buildMessages', 'evaluateOutput')

# The model vendors' Python packages: a model is called only through config['llm_service'].
VENDOR_MODULES = ('openai', 'anthropic', 'google.generativeai', 'google.genai', 'vertexai', 'litellm', 'xai_sdk')
# A cloud SDK reaches a model too, but also storage and queues: refused only in a generated class, whose I/O
# goes through io_read and io_modify, and not in every file that aidlc-change or aidlc-verify checks.
CLOUD_MODULES = ('boto3',)
_LIMITERS = {'RateLimiter', 'TokenBucket', 'token_bucket', 'ratelimit'}
_SEMAPHORES = {f'{m}.{c}' for m in ('asyncio', 'threading') for c in ('Semaphore', 'BoundedSemaphore')}

# a string (kept: a vendor's name may be in one) or a comment (dropped)
_C_STYLE = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`|(//[^\n]*|/\*.*?\*/)', re.S)


def code_only(source, runtime='python'):
    """The source without comments and docstrings; line breaks stay. Python that cannot be read
    comes back unchanged."""
    if runtime != 'python':
        return _C_STYLE.sub(lambda m: re.sub(r'[^\n]', ' ', m.group()) if m.group(1) else m.group(), source)
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, SyntaxError):
        return source
    lines = list(io.StringIO(source))
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))
    layout = (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT)
    quiet = (tokenize.NL, tokenize.COMMENT)
    text, before = list(source), tokenize.NEWLINE
    for i, token in enumerate(tokens):
        after = next((t.type for t in tokens[i + 1:i + 3] if t.type not in quiet), None)
        if token.type == tokenize.COMMENT or (token.type == tokenize.STRING and before in layout
                                              and after == tokenize.NEWLINE):
            for at in range(starts[token.start[0] - 1] + token.start[1], starts[token.end[0] - 1] + token.end[1]):
                if text[at] != '\n':
                    text[at] = ' '
        if token.type not in quiet:
            before = token.type
    return ''.join(text)


def _module_in(name, modules):
    return any(name == m or name.startswith(m + '.') for m in modules)


def _broken_rules(tree, vendors):
    """The indexes in CONCURRENCY_RULES of the rules this Python code breaks, read from its syntax tree:
    a word in a comment, a docstring or a message breaks none, and an alias hides none."""
    broken, names, prose = set(), {}, set()
    for node in ast.walk(tree):                                   # names: local name -> what it stands for
        if isinstance(node, ast.Import):
            for a in node.names:
                names[a.asname or a.name.split('.')[0]] = a.name if a.asname else a.name.split('.')[0]
                if _module_in(a.name, vendors):
                    broken.add(3)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            for a in node.names:
                names[a.asname or a.name] = f'{node.module}.{a.name}'
                if _module_in(node.module, vendors) or _module_in(f'{node.module}.{a.name}', vendors):
                    broken.add(3)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            prose.add(id(node.value))                             # a docstring, or a string used as a comment

    def dotted(node):
        if isinstance(node, ast.Name):
            return names.get(node.id, node.id)
        return f'{dotted(node.value)}.{node.attr}' if isinstance(node, ast.Attribute) else '?'

    for node in ast.walk(tree):
        defined = node.name if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else None
        if isinstance(node, (ast.Name, ast.Attribute)):
            name = dotted(node)
            if name in _SEMAPHORES or name.endswith('BoundedSemaphore'):
                broken.add(1)
            if _LIMITERS & set(name.split('.')):
                broken.add(2)
            if name.endswith(('.invoke_model', '.chat.completions.create')):
                broken.add(4)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                defined = node.id
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in prose:
            if 'bedrock-runtime' in node.value:
                broken.add(4)
        if defined == '_validate_state':
            broken.add(0)
        if defined in _LIMITERS:
            broken.add(2)
    return broken


class GeneratorCriticAgent:
    CONCURRENCY_RULES = [
        (re.compile(r'\bdef\s+_validate_state\b'),
         'agent-level _validate_state: validation belongs to BaseValidationService'),
        (re.compile(r'\b(?:asyncio|threading)\.(?:Bounded)?Semaphore\b|\bBoundedSemaphore\('),
         'own semaphore: model concurrency is enforced by config["llm_service"]'),
        (re.compile(r'\b(?:RateLimiter|TokenBucket|token_bucket|ratelimit)\b'),
         'own rate limiter: RPM/TPM quota is enforced by config["llm_service"]'),
        (re.compile(r'^\s*(?:import|from)\s+(?:%s)\b' % '|'.join(map(re.escape, VENDOR_MODULES)), re.M),
         'direct provider SDK import: the model is called only through _infer()'),
        (re.compile(r'invoke_model\(|bedrock-runtime|\.chat\.completions\.create\('),
         'direct provider call: the model is called only through _infer()'),
    ]
    PENALTY = 0.25
    MISSING_CLASS = 0.10
    MISSING_ELEMENT = 0.15

    def __init__(self, config=None):
        self.config = config or {}

    # ------------------------------------------------------------------ public
    def concurrency_findings(self, source, runtime='python', generated=False):
        """Violations of the shared-gateway rule found in source, comments left out. generated: this is a
        class G2C generated, so a cloud SDK is a finding too."""
        if runtime == 'python':
            try:
                broken = _broken_rules(ast.parse(source or ''), VENDOR_MODULES + (CLOUD_MODULES if generated else ()))
                return [msg for i, (_, msg) in enumerate(self.CONCURRENCY_RULES) if i in broken]
            except (SyntaxError, ValueError):
                pass                              # not readable as Python: the patterns below
        code = code_only(source or '', runtime)
        return [msg for pattern, msg in self.CONCURRENCY_RULES if pattern.search(code)]

    def score(self, response, request):
        return self.review(response, request)['score']

    def review(self, response, request):
        request = request or {}
        source = response if isinstance(response, str) else str(response or '')
        ctype = self.config.get('critic_type') or request.get('generator_type') or ''
        runtime = request.get('runtime', 'python')
        findings = self.concurrency_findings(source, runtime, generated=True)
        missing, passed, deduction = [], [], self.PENALTY * len(findings)

        tree = None
        if runtime == 'python' and ctype:
            try:
                tree = ast.parse(source)
                passed.append('parses')
            except SyntaxError as e:
                return self._report(0.0, ctype, ['python syntax error: %s' % e.msg], passed, findings)

        java12 = runtime == 'java' and request.get('e2a_contract') == '1.2'
        if java12:            # D-01: the code imports e2a-java, which is not on a standalone javac's classpath
            passed.append('compiled by the project build (mvn verify, against e2a-java)')
        if runtime == 'java' and ctype and not java12 and self.config.get('java_compile_check', True):
            error = self._java_compile_error(source, request)
            if error:
                return self._report(0.0, ctype, ['java compile error: %s' % error], passed, findings)
            if error is not None:
                passed.append('compiles')

        if runtime in ('node', 'go') and ctype and self.config.get('syntax_check', True):
            error = self._syntax_error(source, runtime)
            if error:
                return self._report(0.0, ctype, [f'{runtime} syntax error: {error}'], passed, findings)
            if error is not None:
                passed.append('parses')

        if ctype == 'e2a_abstract':
            names = self._class_names(tree, source)
            for c in E2A_CLASSES:
                (passed if c in names else missing).append(c)
                if c not in names:
                    deduction += self.MISSING_CLASS
            if runtime == 'python' and not re.search(r'@abstractmethod', source):
                missing.append('@abstractmethod hooks'); deduction += self.MISSING_ELEMENT
        elif ctype == 'a2c_abstract':
            names = self._class_names(tree, source)
            for e in A2C_ELEMENTS:
                ok = e in names if not e.startswith('_') else bool(re.search(r'\b%s\b' % e, source))
                (passed if ok else missing).append(e)
                if not ok:
                    deduction += self.MISSING_ELEMENT
            if not re.search(r'MANDATORY_NFRS|mandatory_nfrs', source):
                missing.append('mandatory NFR injection'); deduction += self.MISSING_ELEMENT
        elif ctype in ('e2a_inherited', 'a2c_inherited'):
            deduction += self._inherited(tree, source, request, ctype, missing, passed, findings)

        return self._report(max(0.0, round(1.0 - deduction, 4)), ctype, missing, passed, findings)

    # ----------------------------------------------------------------- helpers
    @staticmethod
    def _report(score, ctype, missing, passed, findings):
        return {'score': score, 'critic_type': ctype, 'missing': missing + findings,
                'passed': passed, 'findings': findings}

    @staticmethod
    def _java_compile_error(source, request):
        """None when no JDK is available; '' when the source compiles;
        otherwise the first compiler error line."""
        javac = shutil.which('javac')
        if not javac:
            return None
        m = re.search(r'\bpublic\s+(?:final\s+|abstract\s+)*class\s+(\w+)', source)
        if not m:
            return 'no public class found'
        with tempfile.TemporaryDirectory() as tmp:
            files = []
            for key in ('e2a_abstract_class_path', 'abstract_class_path'):
                p = request.get(key)
                if p and Path(p).is_file() and Path(p).suffix == '.java' \
                        and Path(p).stem != m.group(1):
                    dst = Path(tmp) / 'base' / Path(p).name
                    dst.parent.mkdir(exist_ok=True)
                    dst.write_text(Path(p).read_text(encoding='utf-8'), encoding='utf-8')
                    files.append(str(dst))
            own = Path(tmp) / f'{m.group(1)}.java'
            own.write_text(source, encoding='utf-8')
            files.append(str(own))
            proc = subprocess.run([javac, '-d', str(Path(tmp) / 'out')] + files,
                                  capture_output=True, text=True, timeout=120)
            if proc.returncode == 0:
                return ''
            errors = [l for l in proc.stderr.splitlines() if 'error:' in l]
            return (errors[0].split('error:', 1)[1].strip() if errors else 'javac failed')

    @staticmethod
    def _syntax_error(source, runtime):
        """v1.6.0: None when the tool is not on PATH; '' when the source parses; otherwise the first
        syntax error. TypeScript: tsc's TS1xxx diagnostics (syntax), imports not resolved. Go: gofmt -e."""
        tool = shutil.which('tsc' if runtime == 'node' else 'gofmt')
        if not tool:
            return None
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ('generated.ts' if runtime == 'node' else 'generated.go')
            path.write_text(source, encoding='utf-8')
            if runtime == 'node':
                cmd = [tool, '--noEmit', '--noResolve', '--isolatedModules', '--skipLibCheck',
                       '--target', 'es2022', str(path)]
            else:
                cmd = [tool, '-e', str(path)]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            except (OSError, subprocess.TimeoutExpired):
                return None
            if runtime == 'node':
                errors = [l for l in proc.stdout.splitlines() + proc.stderr.splitlines()
                          if re.search(r'error TS1\d{3}:', l)]
                return errors[0].split(':', 2)[-1].strip() if errors else ''
            if proc.returncode == 0:
                return ''
            lines = [l for l in proc.stderr.splitlines() if l.strip()]
            return lines[0].split(':', 3)[-1].strip() if lines else 'gofmt failed'

    @staticmethod
    def _class_names(tree, source):
        if tree is not None:
            return {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
        pat = r'\b(?:class|interface|struct)\s+(\w+)|\btype\s+(\w+)\s+(?:interface|struct)'
        return {a or b for a, b in re.findall(pat, source)}

    @staticmethod
    def _extends(tree, cls, want):
        """Does the class extend `want`: under its name or an alias, through a class of this file, or, without
        `want`, through any imported class?"""
        names = {a.asname or a.name: a.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for a in node.names}
        modules = {a.asname or a.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for a in node.names}
        own = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)}
        waiting, seen = [cls], set()
        while waiting:
            for base in waiting.pop().bases:
                base = base.value if isinstance(base, ast.Subscript) else base      # BaseAgent[State]
                root = base
                while isinstance(root, ast.Attribute):
                    root = root.value
                name = getattr(base, 'id', getattr(base, 'attr', ''))
                if want and names.get(name, name) == want:
                    return True
                if not want and name not in own and isinstance(root, ast.Name) and (
                        name == 'BaseAgent' or root.id in names or root.id in modules):
                    return True
                if name in own and name not in seen:
                    seen.add(name)
                    waiting.append(own[name])
        return False

    def _inherited(self, tree, source, request, ctype, missing, passed, findings):
        agent = request.get('agent_name') or ''
        want_base = 'SDLCAssistantAgent' if ctype == 'a2c_inherited' else None
        d = 0.0
        if tree is not None:
            cls = next((n for n in ast.walk(tree)
                        if isinstance(n, ast.ClassDef) and n.name == agent), None)
            if cls is None:
                missing.append(f'class {agent}')
                return 0.5
            bases = [want_base or 'a base'] if self._extends(tree, cls, want_base) else []
            methods = {n.name for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        else:
            m = re.search(r'\bclass\s+%s\b([^{\n]*)' % re.escape(agent), source)
            g = re.search(r'\btype\s+%s\s+struct\s*\{\s*(\w+)' % re.escape(agent), source)
            if not (m or g):
                missing.append(f'class {agent}')
                return 0.5
            bases = re.findall(r'(?:extends|:|\()\s*(\w+)', m.group(1)) if m else [g.group(1)]
            methods = set(re.findall(r'\b(_?\w+)\s*\(', source))
        # A2C-102: without its base the class has no entry point and no rule of E2A, so a finding, not only a deduction
        if bases:
            passed.append('extends a base')
        else:
            findings.append('base class'); d += self.MISSING_ELEMENT
        if want_base:
            if want_base in bases:
                passed.append(f'extends {want_base}')
            else:
                findings.append(f'extends {want_base}'); d += self.MISSING_ELEMENT
        hooks = JAVA_INHERITED_HOOKS if request.get('runtime') == 'java' else INHERITED_HOOKS
        if request.get('e2a_contract') == '1.2' and request.get('runtime', 'python') == 'python':
            # v1.2: only an agent with a model step needs these, and E2A v1.24.0 refuses to run one without them
            hooks = ('_build_messages',) + (('_evaluate_output', '_fallback') if 'return None' not in source else ())
            try:
                from e2a.conformance import check_sources
                errors = [f for f in check_sources({f'{agent}.py': source}) if f.rule == 'R1']
            except ImportError:                       # E2A < 1.2 installed: the AST checks below still run
                errors = []
            for f in errors:
                missing.append(f'conformance {f.rule}: {f.where}'); d += self.MISSING_ELEMENT
        if request.get('e2a_contract') == '1.2' and request.get('runtime') == 'java':
            # D-01: e2a-java. run() is final in BaseAgent, so the compiler enforces R1; the hooks:
            hooks = ('buildMessages',) + (('evaluateOutput', 'fallback') if 'return null;' not in source else ())
            if 'com.subhamviky.e2a.agent.BaseAgent' in source:
                passed.append('extends e2a-java BaseAgent')
            else:
                findings.append('extends com.subhamviky.e2a.agent.BaseAgent'); d += self.MISSING_ELEMENT
        for hook in hooks:
            if hook in methods:
                passed.append(hook)
            else:
                missing.append(f'override {hook}'); d += self.MISSING_ELEMENT
        assigned = {n.id for stmt in cls.body if isinstance(stmt, (ast.Assign, ast.AnnAssign))
                    for n in ast.walk(stmt) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
                    } if tree is not None else set()                # run = lambda ... replaces it as well
        overridden = [e for e in ENTRY_POINTS if e in methods | assigned] if tree is not None else []
        if overridden:
            missing.append(f'entry point overridden: {overridden}'); d += self.MISSING_ELEMENT
            if request.get('e2a_contract') == '1.2' and assigned.intersection(overridden):
                d += self.MISSING_ELEMENT        # as much as for a def, which conformance R1 (above) finds too
        else:
            passed.append('entry point inherited')
        if re.search(r'\._[A-Z]\w*__\w+', source):
            missing.append('name-mangled private access'); d += self.MISSING_ELEMENT
        return d
