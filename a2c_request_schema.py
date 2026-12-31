"""The input of A2C's public entry points, as one machine-readable document (A2C v1.11.0).

    python -m a2c_request_schema export [FILE]       write the document (default: stdout)
    python -m a2c_request_schema check ENTRY FILE    check a request file against one entry

Three entry points take a request a person writes:

  aidlc-build    AIDLCPipelineRequest: context (P0), harness (G2C), prompt and a2c_sdlc (A2C)
  g2c-generate   GeneratorRequest: one G2C generator (abstract or inherited class)
  p0-bootstrap   ScaffoldRequest: a P0 project scaffold

The document has four parts:

  $defs        a JSON Schema (draft 2020-12, a small subset) of each request, with UI hints:
               x-section (context | harness | prompt | delivery), x-derived (filled by the
               build, so read-only), x-suggestions (values to offer; others are allowed)
  x-rules      the cross-field rules, declarative: when a condition holds, a field is
               required, refused or limited. kind "error" rules are what the code refuses;
               kind "ui" rules only shape a form (hide, offer, derive) and the code never
               refuses on them
  x-scenarios  one ready request per supported variation, with the phases it runs
  entries      which $def each entry point takes, and the command that runs it
  x-commands   (v1.12.0) the commands that continue from a scaffold: aidlc-build --upgrade,
               aidlc-change, aidlc-session, aidlc-verify, aidlc-provenance. Their options are
               read from each command's own parser; x-command-rules are the checks between
               options each command makes; x-command-scenarios are ready command lines

Every enumerated value is read from the module that enforces it (the bootstrapper
registry, the generator factory, the governance stages, the NFR patterns), and
smoke_test_request_schema checks that the schema and the code agree: every example and
scenario request is valid for both, and every error rule's example is refused by both.

validate() implements the subset: type, enum, const, pattern, required, properties,
additionalProperties false, items, minItems, minimum, maximum, exclusiveMinimum, plus the
x-rules. The schema is stricter than the code in one way: unknown keys, which the build
ignores, are refused here, so a builder never writes one.
"""
import copy
import json
import re
import sys
from typing import Any, Dict, List, Optional

from a2c_base import MANDATORY_NFRS, NFR_PATTERNS
from a2c_convention import NONE, PROFILES
from a2c_evaluation import EVALUATION_KEYS
from a2c_layout import LAYOUTS
from a2c_settings import NAME as SETTING_NAME
from base_project_bootstrapper import (INCLUDE_PATH, PACKAGE_NAME, PROJECT_NAME, VERSION, BaseProjectBootstrapper,
                                       ProjectBootstrapperFactory)
from generator_factory import GeneratorFactory
import g2c_java12
import g2c_v12

SCHEMA_VERSION = '1.1'                  # 1.1 (A2C v1.12.0): x-commands, the continuing commands
_REGISTERED = sorted(ProjectBootstrapperFactory._REGISTRY)        # [(runtime, build_tool), ...]
RUNTIMES = sorted({r for r, _ in _REGISTERED})
BUILD_TOOL = {r: b for r, b in _REGISTERED}
PLATFORMS = list(BaseProjectBootstrapper.APPROVED_PLATFORMS)
GENERATOR_TYPES = list(GeneratorFactory._REGISTRY)
INHERITED = [t for t in GENERATOR_TYPES if t.endswith('_inherited')]
ABSTRACT = [t for t in GENERATOR_TYPES if t.endswith('_abstract')]
STAGES = list(g2c_v12.STAGES)
JAVA_STAGES = list(g2c_java12.STAGES)
NFR_SUGGESTIONS = list(dict.fromkeys(list(NFR_PATTERNS) + ['Audit', 'HumanApproval', 'TransactionalOutbox',
                                                             'SagaCompensation', 'DeadLetterQueue']))
PYTHON_PROJECT_TYPES = ['fastapi_microservice', 'lambda', 'library']
JAVA_PROJECT_TYPES = ['spring_boot']
PASCAL = r'^[A-Z][A-Za-z0-9]*$'


def _s(title, **kw):
    return {'type': 'string', 'title': title, **kw}


def _list(title, items=None, **kw):
    return {'type': 'array', 'title': title, 'items': items or {'type': 'string'}, **kw}


# ---------------------------------------------------------------------------- $defs
CONVENTION = {'type': 'object', 'title': 'Coding convention (Python and Java)', 'additionalProperties': False,
              'properties': {
                  'profile': _s('Profile', enum=[*PROFILES, NONE], default='e2a-default',
                                description='none: generate without a convention'),
                  'max_parameters': {'type': 'integer', 'title': 'Most parameters', 'minimum': 1, 'default': 5},
                  'enforcement': _s('Enforcement', enum=['warn', 'block'], default='warn'),
                  'block_from': _s('Block from (date)', pattern=r'^\d{4}-\d{2}-\d{2}$'),
                  'names': {'type': 'object', 'title': 'Name patterns', 'x-free': True}}}

SCAFFOLD_PROPERTIES = {
    'coding_convention': CONVENTION,
    'source': _s('Source', enum=['inline', 'json', 'prompt'], default='inline',
                 description='inline: the fields below; json: a scaffold-config.json; prompt: free text '
                             'resolved by a model'),
    'config_path': _s('scaffold-config.json path'),
    'prompt': _s('Describe the project', description='Used when source is "prompt"'),
    'project_name': _s('Project name', pattern=PROJECT_NAME),
    'runtime': _s('Runtime', enum=RUNTIMES, default='python'),
    'runtime_version': _s('Runtime version', pattern=VERSION, **{'x-suggestions': ['3.12', '21']}),
    'build_tool': _s('Build tool', enum=sorted(BUILD_TOOL.values())),
    'platform': _s('Cloud platform', enum=PLATFORMS),
    'project_type': _s('Project type', enum=PYTHON_PROJECT_TYPES + JAVA_PROJECT_TYPES + ['langgraph_agent']),
    'package_name': _s('Python package', pattern=PACKAGE_NAME),
    'group_id': _s('Maven group id', pattern=r'^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'),
    'artifact_id': _s('Maven artifact id', pattern=r'^[a-z][a-z0-9-]*$'),
    'spring_boot_version': _s('Spring Boot version', pattern=VERSION),
    'java_source_version': _s('Java source version', pattern=VERSION),
    'packaging': _s('Packaging', enum=['jar', 'war']),
    'adaptive': {'type': 'boolean', 'title': 'Adaptive starter (E2A orchestration)', 'default': False},
    'python_requires': _s('python_requires'),
    'dependencies': _list('Dependencies'),
    'dev_dependencies': _list('Dev dependencies'),
    'license': _s('Licence', enum=['Apache-2.0', 'MIT', 'PROPRIETARY'], default='Apache-2.0'),
    'git_init': {'type': 'boolean', 'title': '.gitignore and .gitattributes', 'default': True},
    'include_docker': {'type': 'boolean', 'title': 'Dockerfile', 'default': True},
    'include_makefile': {'type': 'boolean', 'title': 'Makefile', 'default': True},
    'authors': _list('Authors'),
    'port': {'type': 'integer', 'title': 'Service port', 'minimum': 1, 'maximum': 65535},
    'include_paths': _list('Extra folders in the image', {'type': 'string', 'pattern': INCLUDE_PATH}),
    'repository_layout': _s('Repository layout', enum=list(LAYOUTS), default='single'),
    'output_path': _s('Output folder', default='./'),
    'tenant_id': _s('Tenant'),
}

AGENT = {'type': 'object', 'title': 'Agent', 'x-def': 'agent', 'required': ['name'],
         'additionalProperties': False, 'properties': {
             'name': _s('Agent name', pattern=PASCAL),
             'kind': _s('Kind', enum=list(g2c_v12.KINDS), default='model',
                        description='model: the model answers; deterministic: code decides'),
             'output_schema': {'type': 'object', 'title': 'Model output schema (JSON Schema)',
                               'x-free': True},
             'reads': _list('Tools it reads'),
             'writes': _list('Tools it writes (material)')}}

STEP = {'type': 'object', 'title': 'Workflow step', 'x-def': 'step', 'required': ['step'],
        'additionalProperties': False, 'properties': {
            'step': _s('Step name', pattern=r'^[a-z][a-z0-9_]*$'),
            'agent': _s('Agent'),
            'route_by': _s('Route by (a field of the previous agent\'s output)'),
            'agents': {'type': 'object', 'title': 'Agent per route value', 'x-free': True},
            'material': {'type': 'boolean', 'title': 'Material (needs approval)', 'default': False},
            'per_item': _s('List field whose items the step\'s agent writes one at a time')}}

GENERATOR_PROPERTIES = {
    'coding_convention': CONVENTION,
    'generator_type': _s('Generator', enum=GENERATOR_TYPES, default='e2a_inherited'),
    'source': _s('Source', enum=['inline', 'json'], default='inline'),
    'config_path': _s('generator-config.json path'),
    'runtime': _s('Runtime', enum=RUNTIMES, default='python'),
    'runtime_version': _s('Runtime version'),
    'platform': _s('Cloud platform', enum=PLATFORMS),
    'output_path': _s('Output folder'),
    'e2a_contract': _s('E2A contract', enum=['1.1', '1.2']),
    'idempotency': {'type': 'boolean', 'title': 'Idempotency pattern', 'default': True},
    'async_mode': {'type': 'boolean', 'title': 'Async', 'default': True},
    'domain': _s('Business domain'),
    'team': _s('Team'),
    'company': _s('Company'),
    'tenant_id': _s('Tenant'),
    'deadline_ms': {'type': 'integer', 'title': 'Deadline (ms)', 'minimum': 1},
    'system_prompt_additions': _s('System prompt additions', **{'x-section': 'prompt'}),
    'user_prompt': _s('User prompt', **{'x-section': 'prompt'}),
    'mandatory_nfrs': _list('Mandatory NFRs', **{'x-suggestions': NFR_SUGGESTIONS}),
    'optional_nfrs': _list('Optional NFRs', **{'x-suggestions': NFR_SUGGESTIONS}),
    'base_class_name': _s('Base class name', pattern=PASCAL),
    'abstract_methods': _list('Abstract methods'),
    'class_description': _s('Class description'),
    'agent_name': _s('Agent name', pattern=PASCAL),
    'abstract_class_source': _s('Abstract class from', enum=['generate', 'path', 'package'], default='generate',
                                description='generate: G2C writes it first; path: an existing file; package: '
                                            'an installed library'),
    'abstract_class_path': _s('Abstract class file'),
    'abstract_class_config': {'type': 'object', 'title': 'Abstract class request', 'x-free': True},
    'package_name': _s('Package with the abstract class'),
    'scaffold': {'$ref': '#/$defs/scaffold', 'title': 'P0 scaffold, run inline'},
    'model_id': _s('Model'),
    'critic_model_id': _s('Critic model'),
    'fingerprint_exclude': _list('Fields left out of the claim fingerprint'),
    'agents': _list('Agents (E2A v1.2)', {'$ref': '#/$defs/agent'}, minItems=1),
    'workflow': {'type': 'object', 'title': 'Workflow', 'additionalProperties': False, 'required': ['steps'],
                 'properties': {'name': _s('Workflow name', pattern=PASCAL),
                                'steps': _list('Steps', {'$ref': '#/$defs/step'}, minItems=1)}},
    'governance': {'type': 'object', 'title': 'Governance', 'additionalProperties': False, 'properties': {
        'stages': _list('Governance stages', {'type': 'string', 'enum': STAGES})}},
    'provider_profile': _s('Provider profile', pattern=r'^[A-Za-z0-9][A-Za-z0-9_.-]*$'),
}

SETTING = {'type': 'object', 'title': 'App setting', 'x-def': 'setting', 'required': ['name'],
           'additionalProperties': False, 'properties': {
               'name': _s('Name', pattern=SETTING_NAME.pattern),
               'default': _s('Default'),
               'secret': {'type': 'boolean', 'title': 'Secret (secret store)', 'default': False},
               'terraform': _s('From your Terraform (expression)'),
               'description': _s('Description')}}

EVALUATION = {'type': 'object', 'title': 'Evaluation set', 'x-def': 'evaluation', 'additionalProperties': False,
              'properties': {
                  'set': _s('Golden cases', pattern=r'^(?!/)(?!.*(^|/)\.\.(/|$)).*\.json$', default='evals/golden.json'),
                  'redteam': _s('Red-team cases', pattern=r'^(?!/)(?!.*(^|/)\.\.(/|$)).*\.json$'),
                  'threshold': {'type': 'number', 'title': 'Pass threshold', 'exclusiveMinimum': 0, 'maximum': 1}}}
assert set(EVALUATION['properties']) == EVALUATION_KEYS

A2C_SDLC = {'type': 'object', 'title': 'A2C delivery', 'x-def': 'a2c_sdlc', 'additionalProperties': False,
            'properties': {
                'enabled': {'type': 'boolean', 'title': 'Run A2C (Phase B)', 'default': False},
                'project_type': _s('Service type', enum=['FastAPI Microservice', 'Spring Boot', 'LangGraph Agent']),
                'target_cloud': _s('Target cloud', enum=PLATFORMS),
                'mandatory_nfrs': _list('Extra mandatory NFRs', **{
                    'x-suggestions': NFR_SUGGESTIONS,
                    'description': f'A2C always adds {", ".join(MANDATORY_NFRS)}'}),
                'provider_profile': _s('Model provider profile', pattern=r'^[A-Za-z0-9][A-Za-z0-9_.-]*$',
                                       default='simulated'),
                'provider_requirement': _s('Package that provides the profile'),
                'settings': _list('App settings', {'$ref': '#/$defs/setting'}),
                'evaluation': {'$ref': '#/$defs/evaluation'},
                'contracts': _list('Contract schemas (paths)')}}

HARNESS = {'type': 'object', 'title': 'Harness (G2C)', 'x-def': 'harness', 'x-section': 'harness',
           'required': ['generator_type'], 'additionalProperties': False,
           'properties': {**{k: v for k, v in GENERATOR_PROPERTIES.items()
                             if k not in ('scaffold', 'tenant_id', 'user_prompt', 'system_prompt_additions',
                                         'coding_convention')},          # a build sets it in `context`
                          'generator_type': _s('Generator', enum=INHERITED, default='e2a_inherited'),
                          'runtime': _s('Runtime', enum=RUNTIMES, **{'x-derived': 'from context.runtime'}),
                          'platform': _s('Cloud platform', enum=PLATFORMS,
                                         **{'x-derived': 'from a2c_sdlc.target_cloud or context.platform'}),
                          'output_path': _s('Output folder', **{'x-derived': 'from aidlc-build --output'})}}

DEFS = {
    'scaffold': {'type': 'object', 'title': 'Context (P0 scaffold)', 'x-def': 'scaffold', 'x-section': 'context',
                 'additionalProperties': False, 'properties': SCAFFOLD_PROPERTIES,
                 'required': ['project_name', 'runtime', 'build_tool']},
    'generator': {'type': 'object', 'title': 'G2C generator request', 'x-def': 'generator',
                  'x-section': 'harness', 'additionalProperties': False, 'properties': GENERATOR_PROPERTIES,
                  'required': ['generator_type', 'runtime', 'output_path']},
    'harness': HARNESS,
    'agent': AGENT,
    'step': STEP,
    'setting': SETTING,
    'evaluation': EVALUATION,
    'a2c_sdlc': {**A2C_SDLC, 'x-section': 'delivery'},
    'aidlc_request': {
        'type': 'object', 'title': 'AI-DLC build request', 'x-def': 'aidlc_request',
        'required': ['tenant_id', 'context', 'harness'], 'additionalProperties': False,
        'properties': {
            'tenant_id': _s('Tenant'),
            'context': {'$ref': '#/$defs/scaffold'},
            'harness': {'$ref': '#/$defs/harness'},
            'prompt': {'type': 'object', 'title': 'Prompt', 'x-section': 'prompt', 'additionalProperties': False,
                       'properties': {'user_prompt': _s('What should the service do?'),
                                      'system_prompt_additions': _s('System prompt additions')}},
            'a2c_sdlc': {'$ref': '#/$defs/a2c_sdlc'},
            'model_id': _s('Model (when a model is bound; aidlc-build runs template mode)'),
            'critic_model_id': _s('Critic model'),
            'deadline': {'type': 'number', 'title': 'Deadline (seconds)', 'exclusiveMinimum': 0}}},
}

ENTRIES = {
    'aidlc-build': {'title': 'AI-DLC build (G2C + P0, then A2C, then verification)',
                    'def': 'aidlc_request', 'command': 'aidlc-build --request request.json --output .'},
    'g2c-generate': {'title': 'G2C class generation', 'def': 'generator',
                     'command': 'POST /generate (generator_api_router), or '
                                'GeneratorFactory.create(request).generate(request, config)'},
    'p0-bootstrap': {'title': 'P0 project scaffold', 'def': 'scaffold', 'required': ['platform'],
                     'command': 'ProjectBootstrapperFactory.create(request, config).bootstrap(request, config)'},
}


# ---------------------------------------------------------------------------- x-rules
def _rule(rid, scope, when, then, message, kind='error', enforced_by=None, example=None):
    r = {'id': rid, 'scope': scope, 'kind': kind, 'when': when, 'then': then, 'message': message}
    if enforced_by:
        r['enforced_by'] = enforced_by
    if example:
        r['example'] = example
    return r


def _eq(path, value, default=None):
    c = {'path': path, 'eq': value}
    if default is not None:
        c['default'] = default
    return c


RULES = [
    # P0: a registered bootstrapper, and the fields it requires
    *[_rule(f'p0.{rt}_build_tool', 'scaffold', [_eq('runtime', rt, 'python')],
            [{'in': 'build_tool', 'values': [bt]}],
            f'a {rt} project is built with {bt} (the only registered {rt} bootstrapper)',
            enforced_by='ProjectBootstrapperFactory._REGISTRY',
            example={'scenario': f'p0-{rt}', 'set': {'build_tool': 'pip' if rt == 'python' else 'gradle'}})
      for rt, bt in _REGISTERED],
    _rule('p0.python_package', 'scaffold', [_eq('runtime', 'python', 'python')], [{'require': 'package_name'}],
          'a Python project needs package_name', enforced_by='PythonPoetryBootstrapper._validate_request',
          example={'scenario': 'p0-python', 'unset': ['package_name']}),
    _rule('p0.java_coordinates', 'scaffold', [_eq('runtime', 'java')],
          [{'require': 'group_id'}, {'require': 'artifact_id'}, {'require': 'project_type'}],
          'a Java project needs group_id, artifact_id and project_type',
          enforced_by='JavaMavenBootstrapper._validate_request',
          example={'scenario': 'p0-java', 'unset': ['group_id']}),
    _rule('p0.adaptive', 'scaffold', [_eq('adaptive', True)],
          [{'in': 'runtime', 'values': ['python']}, {'in': 'build_tool', 'values': ['poetry']},
           {'in': 'runtime_version', 'values': ['3.12'], 'default': '3.12'}],
          'adaptive scaffolds require Python 3.12 and Poetry', enforced_by='validate_adaptive',
          example={'scenario': 'p0-python', 'set': {'adaptive': True, 'runtime_version': '3.11'}}),
    _rule('p0.source_json', 'scaffold', [_eq('source', 'json')], [{'require': 'config_path'}],
          'source "json" reads config_path', kind='ui'),
    _rule('p0.source_prompt', 'scaffold', [_eq('source', 'prompt')], [{'require': 'prompt'}],
          'source "prompt" resolves the free text through a model', kind='ui'),
    _rule('p0.python_fields', 'scaffold', [_eq('runtime', 'python', 'python')],
          [{'hide': f} for f in ('group_id', 'artifact_id', 'spring_boot_version', 'java_source_version',
                                 'packaging')] + [{'options': 'project_type', 'values': PYTHON_PROJECT_TYPES}],
          'Java-only fields do not apply to a Python project', kind='ui'),
    _rule('p0.java_fields', 'scaffold', [_eq('runtime', 'java')],
          [{'hide': f} for f in ('package_name', 'adaptive', 'python_requires')]
          + [{'options': 'project_type', 'values': JAVA_PROJECT_TYPES}],
          'Python-only fields do not apply to a Java project', kind='ui'),
    _rule('p0.not_prompt', 'scaffold', [{'path': 'source', 'ne': 'prompt', 'default': 'inline'}], [{'hide': 'prompt'}],
          'the free-text prompt is read only when source is "prompt"', kind='ui'),
    # G2C: what each generator needs
    _rule('g2c.inherited_agent', 'generator', [{'path': 'generator_type', 'in': INHERITED}],
          [{'require_any': ['agent_name', 'agents']}], 'an inherited class needs agent_name (or agents)',
          enforced_by='BaseInheritedClassGenerator._validate_request',
          example={'scenario': 'g2c-a2c-inherited-from-file', 'unset': ['agent_name']}),
    _rule('g2c.source_path', 'generator', [{'path': 'generator_type', 'in': INHERITED},
                                           _eq('abstract_class_source', 'path')],
          [{'require': 'abstract_class_path'}], 'abstract_class_source "path" needs abstract_class_path',
          enforced_by='BaseInheritedClassGenerator._validate_request',
          example={'scenario': 'g2c-a2c-inherited-from-file', 'unset': ['abstract_class_path']}),
    _rule('g2c.source_package', 'generator', [_eq('generator_type', 'a2c_inherited'),
                                              _eq('abstract_class_source', 'package')],
          [{'require': 'package_name'}], 'abstract_class_source "package" needs package_name',
          enforced_by='BaseInheritedClassGenerator._validate_request',
          example={'scenario': 'g2c-a2c-inherited-from-file', 'set': {'abstract_class_source': 'package'}}),
    _rule('g2c.e2a_contract', 'generator', [_eq('generator_type', 'e2a_inherited', 'e2a_inherited')],
          [{'in': 'e2a_contract', 'values': ['1.2']}],
          'an E2A agent targets the E2A v1.2 contract ("1.1" was removed in A2C v1.3)',
          enforced_by='BaseInheritedClassGenerator._validate_request',
          example={'scenario': 'g2c-e2a-agent-with-scaffold', 'set': {'e2a_contract': '1.1'}}),
    _rule('g2c.a2c_contract', 'generator', [_eq('generator_type', 'a2c_inherited')],
          [{'in': 'e2a_contract', 'values': ['1.1']}],
          'an A2C SDLC agent keeps its own base (e2a_contract 1.2 is for E2A agents)',
          enforced_by='BaseInheritedClassGenerator._validate_request',
          example={'scenario': 'g2c-a2c-inherited-from-file', 'set': {'e2a_contract': '1.2'}}),
    _rule('g2c.e2a_agent_package', 'generator', [_eq('generator_type', 'e2a_inherited', 'e2a_inherited')],
          [{'derive': 'abstract_class_source', 'value': 'package'}],
          'an E2A v1.2 agent imports the installed e2a (or e2a-java), so its base is the package', kind='ui'),
    _rule('g2c.abstract_fields', 'generator', [{'path': 'generator_type', 'in': ABSTRACT}],
          [{'hide': f} for f in ('agent_name', 'agents', 'workflow', 'governance', 'scaffold',
                                 'abstract_class_config', 'provider_profile')],
          'an abstract class has no agents, workflow or scaffold', kind='ui'),
    _rule('g2c.inherited_fields', 'generator', [{'path': 'generator_type', 'in': INHERITED}],
          [{'hide': f} for f in ('base_class_name', 'abstract_methods', 'class_description')],
          'these describe an abstract class', kind='ui'),
    _rule('g2c.e2a_abstract_source', 'generator', [_eq('generator_type', 'e2a_abstract')],
          [{'hide': 'abstract_class_source'}, {'hide': 'abstract_class_path'}],
          'the E2A abstract class is the root: nothing to inherit from', kind='ui'),
    # G2C v1.2 declarations: agents, workflow, governance (harness or generator)
    _rule('decl.unique_agents', ['generator', 'harness'], [], [{'unique': 'agents[*].name'}],
          'each agent is declared once', enforced_by='g2c_v12.normalize',
          example={'scenario': 'aidlc-python', 'append': {'harness.agents': {'name': 'RouterAgent'}}}),
    _rule('decl.unique_steps', ['generator', 'harness'], [], [{'unique': 'workflow.steps[*].step'}],
          'each workflow step has a unique name', enforced_by='g2c_v12.normalize',
          example={'scenario': 'aidlc-python', 'append': {'harness.workflow.steps': {'step': 'route',
                                                                                     'agent': 'StatusAgent'}}}),
    _rule('decl.known_agents', ['generator', 'harness'], [],
          [{'within': 'workflow.steps[*].agent', 'of': 'agents[*].name'},
           {'within': 'workflow.steps[*].agents.*', 'of': 'agents[*].name'}],
          'a workflow step runs a declared agent', enforced_by='g2c_v12.normalize',
          example={'scenario': 'aidlc-python', 'set': {'harness.workflow.steps.0.agent': 'MissingAgent'}}),
    _rule('decl.output_schema_kind', 'agent', [{'path': 'kind', 'ne': 'model', 'default': 'model'}],
          [{'forbid': 'output_schema'}], 'only a model agent has an output schema',
          enforced_by='g2c_v12.normalize',
          example={'scenario': 'aidlc-python', 'set': {'harness.agents.0.kind': 'deterministic'}}),
    _rule('decl.routed_step', 'step', [{'path': 'route_by', 'present': True}], [{'require': 'agents'},
                                                                                 {'hide': 'agent'}],
          'a routed step names an agent per route value', kind='ui'),
    _rule('decl.plain_step', 'step', [{'path': 'route_by', 'present': False}], [{'require': 'agent'},
                                                                                 {'hide': 'agents'}],
          'a step without routing runs one agent', enforced_by='g2c_v12.normalize',
          example={'scenario': 'aidlc-python', 'unset': ['harness.workflow.steps.0.agent']}),
    # App settings
    _rule('settings.secret', 'setting', [_eq('secret', True)], [{'forbid': 'default'}],
          'a secret has no default: its value lives in the secret store', enforced_by='a2c_settings.normalize',
          example={'scenario': 'aidlc-python', 'set': {'a2c_sdlc.settings.1.default': 'x'}}),
    _rule('settings.terraform', 'setting', [{'path': 'terraform', 'present': True}],
          [{'forbid': 'default'}, {'not': 'secret', 'value': True}],
          'a value from your own Terraform excludes default and secret', enforced_by='a2c_settings.normalize',
          example={'scenario': 'aidlc-python', 'set': {'a2c_sdlc.settings.0.terraform': 'aws_dynamodb_table.t.name'}}),
    _rule('settings.unique', 'a2c_sdlc', [], [{'unique': 'settings[*].name'}], 'each setting is declared once',
          enforced_by='a2c_settings.normalize',
          example={'scenario': 'aidlc-python', 'append': {'a2c_sdlc.settings': {'name': 'ORDERS_TABLE'}}}),
    # The AI-DLC build: rules across the sections
    _rule('aidlc.inherited_for_a2c', 'aidlc_request', [_eq('a2c_sdlc.enabled', True, False)],
          [{'in': 'harness.generator_type', 'values': INHERITED}],
          'A2C (Phase B) needs an inherited generator in the harness',
          enforced_by='AIDLCPipelineOrchestrator (request check)',
          example={'scenario': 'aidlc-python', 'set': {'harness.generator_type': 'e2a_abstract'}}),
    _rule('aidlc.e2a_contract', 'aidlc_request', [_eq('harness.generator_type', 'e2a_inherited', 'e2a_inherited')],
          [{'in': 'harness.e2a_contract', 'values': ['1.2']}],
          'an E2A agent targets the E2A v1.2 contract ("1.1" was removed in A2C v1.3)',
          enforced_by='a2c_cli._prepare',
          example={'scenario': 'aidlc-python', 'set': {'harness.e2a_contract': '1.1'}}),
    _rule('aidlc.provider_profile', 'aidlc_request', [{'path': 'a2c_sdlc.provider_profile', 'present': True}],
          [{'in': 'context.runtime', 'values': ['python'], 'default': 'python'},
           {'in': 'harness.generator_type', 'values': ['e2a_inherited']}],
          'a provider profile needs a Python service on E2A (e2a-java has no bindings yet)',
          enforced_by='a2c_cli._prepare',
          example={'scenario': 'aidlc-java', 'set': {'a2c_sdlc.provider_profile': 'simulated'}}),
    _rule('aidlc.evaluation', 'aidlc_request', [{'path': 'a2c_sdlc.evaluation', 'present': True}],
          [{'in': 'context.runtime', 'values': ['python'], 'default': 'python'},
           {'in': 'harness.generator_type', 'values': ['e2a_inherited']}],
          'an evaluation set needs a Python service on E2A v1.2 (the gate is e2a.release.ProjectReleaseGate)',
          enforced_by='a2c_cli._prepare',
          example={'scenario': 'aidlc-java', 'set': {'a2c_sdlc.evaluation': {'set': 'evals/golden.json'}}}),
    *[_rule(f'aidlc.one_cloud_{cloud}', 'aidlc_request', [_eq('a2c_sdlc.target_cloud', cloud)],
            [{'in': 'context.platform', 'values': [cloud]}],
            'a build is for one cloud: context.platform and a2c_sdlc.target_cloud are the same',
            enforced_by='a2c_cli._prepare',
            example={'scenario': 'aidlc-python', 'set': {'a2c_sdlc.target_cloud': cloud,
                                                         'context.platform': 'aws' if cloud == 'gcp' else 'gcp'}})
      for cloud in PLATFORMS],
    _rule('aidlc.java_aws', 'aidlc_request', [_eq('context.runtime', 'java'), _eq('a2c_sdlc.enabled', True, False)],
          [{'in': field, 'values': [p for p in PLATFORMS if p != 'aws']}
           for field in ('context.platform', 'a2c_sdlc.target_cloud')],
          'a Java service on aws is not available yet: the AWS template runs a Python Lambda function',
          enforced_by='a2c_cli._prepare',
          example={'scenario': 'aidlc-java', 'set': {'context.platform': 'aws', 'a2c_sdlc.target_cloud': 'aws'}}),
    _rule('aidlc.java_stages', 'aidlc_request', [_eq('context.runtime', 'java')],
          [{'subset': 'harness.governance.stages', 'values': JAVA_STAGES}],
          f'e2a-java has the stages {", ".join(JAVA_STAGES)}', enforced_by='g2c_java12.normalize',
          example={'scenario': 'aidlc-java', 'set': {'harness.governance.stages': ['capacity', 'redaction']}}),
    _rule('aidlc.a2c_off', 'aidlc_request', [_eq('a2c_sdlc.enabled', False, False)],
          [{'hide': f'a2c_sdlc.{f}'} for f in A2C_SDLC['properties'] if f != 'enabled'],
          'Phase B (A2C) is skipped, not failed: delivery settings do not apply', kind='ui'),
    _rule('aidlc.derived', 'aidlc_request', [],
          [{'derive': 'harness.runtime', 'from': 'context.runtime'},
           {'derive': 'context.platform', 'from': 'a2c_sdlc.target_cloud'},
           {'derive': 'harness.platform', 'from': 'a2c_sdlc.target_cloud'}],
          'aidlc-build copies these from one place, so the sections cannot disagree', kind='ui'),
    _rule('aidlc.java_delivery', 'aidlc_request', [_eq('context.runtime', 'java')],
          [{'options': 'a2c_sdlc.project_type', 'values': ['Spring Boot']},
           {'options': 'harness.governance.stages', 'values': JAVA_STAGES}],
          'what a Java service offers', kind='ui'),
    _rule('aidlc.python_delivery', 'aidlc_request', [_eq('context.runtime', 'python', 'python')],
          [{'options': 'a2c_sdlc.project_type', 'values': ['FastAPI Microservice', 'LangGraph Agent']}],
          'what a Python service offers', kind='ui'),
]


# ---------------------------------------------------------------------------- x-scenarios
def _py_context(name='orders-service', platform='gcp'):
    return {'source': 'inline', 'project_name': name, 'runtime': 'python', 'runtime_version': '3.12',
            'build_tool': 'poetry', 'platform': platform, 'project_type': 'fastapi_microservice',
            'package_name': name.replace('-', '_')}


def _java_context(name='orders-java-service', platform='azure'):
    return {'source': 'inline', 'project_name': name, 'runtime': 'java', 'runtime_version': '21',
            'build_tool': 'maven', 'platform': platform, 'project_type': 'spring_boot',
            'group_id': 'com.example.orders', 'artifact_id': name}


def _declarations(stages):
    return {
        'agents': [{'name': 'RouterAgent', 'kind': 'model', 'output_schema': {
                       'type': 'object', 'required': ['intent'],
                       'properties': {'intent': {'enum': ['ORDER', 'STATUS']}}}},
                   {'name': 'OrderAgent', 'kind': 'deterministic', 'reads': ['get_price'],
                    'writes': ['submit_payment']},
                   {'name': 'StatusAgent', 'kind': 'model', 'reads': ['get_order']}],
        'workflow': {'name': 'OrderWorkflow', 'steps': [
            {'step': 'route', 'agent': 'RouterAgent'},
            {'step': 'act', 'route_by': 'intent', 'agents': {'ORDER': 'OrderAgent', 'STATUS': 'StatusAgent'},
             'material': True}]},
        'governance': {'stages': stages}}


PROMPT = {'user_prompt': 'Take orders and answer order-status questions; a payment needs approval.'}


def _aidlc(context, cloud, service_type, stages, **a2c):
    return {'tenant_id': 'demo', 'context': context,
            'harness': {'generator_type': 'e2a_inherited', 'e2a_contract': '1.2', 'domain': 'orders',
                        **_declarations(stages)},
            'prompt': dict(PROMPT),
            'a2c_sdlc': {'enabled': True, 'project_type': service_type, 'target_cloud': cloud,
                         'mandatory_nfrs': ['Audit'], **a2c}}


_PHASES_FULL = [{'phase': 'A', 'name': 'G2C classes and P0 scaffold', 'runs': True},
                {'phase': 'B', 'name': 'A2C: spec, Terraform, CI/CD, NFR code, critic', 'runs': True},
                {'phase': 'C', 'name': 'E2A static verification', 'runs': True}]

SCENARIOS = [
    {'id': 'aidlc-python', 'entry': 'aidlc-build', 'title': 'Full AI-DLC build: a Python service on E2A',
     'summary': 'Three declared agents, a routed workflow with a material step, governance stages and '
                'app settings, then A2C\'s infrastructure, CI/CD and NFR code.',
     'phases': _PHASES_FULL,
     'request': _aidlc(_py_context(), 'gcp', 'FastAPI Microservice', ['capacity', 'firewall', 'approval', 'redaction'],
                       settings=[{'name': 'ORDERS_TABLE', 'default': 'orders'},
                                 {'name': 'PAYMENT_API_TOKEN', 'secret': True}])},
    {'id': 'aidlc-java', 'entry': 'aidlc-build', 'title': 'Full AI-DLC build: a Java service on e2a-java',
     'summary': 'The same declarations on Spring Boot and e2a-java, which has three of the governance stages.',
     'phases': _PHASES_FULL,
     'request': _aidlc(_java_context(), 'azure', 'Spring Boot', ['capacity', 'firewall', 'approval'])},
    {'id': 'aidlc-python-evaluated', 'entry': 'aidlc-build',
     'title': 'AI-DLC build with an evaluation set and a provider profile',
     'summary': 'Adds golden and red-team cases scored by E2A\'s release gate in the generated CI, and binds the '
                'model from a profile.',
     'phases': _PHASES_FULL,
     'request': _aidlc(_py_context('assistant-service'), 'gcp', 'FastAPI Microservice',
                       ['capacity', 'token_budget', 'firewall', 'redaction'], provider_profile='simulated',
                       evaluation={'set': 'evals/golden.json', 'redteam': 'evals/redteam.json', 'threshold': 0.85})},
    {'id': 'aidlc-without-a2c', 'entry': 'aidlc-build', 'title': 'G2C and P0 only (A2C off)',
     'summary': 'The classes and the scaffold, without A2C\'s infrastructure, CI/CD and spec: Phase B is skipped, '
                'not failed, and Phase C checks what Phases A wrote.',
     'phases': [_PHASES_FULL[0], {**_PHASES_FULL[1], 'runs': False}, _PHASES_FULL[2]],
     'request': {**_aidlc(_py_context('orders-core'), 'gcp', 'FastAPI Microservice', ['capacity']),
                 'a2c_sdlc': {'enabled': False}}},
    {'id': 'g2c-e2a-abstract', 'entry': 'g2c-generate', 'title': 'E2A abstract class only',
     'summary': 'The root of the hierarchy: an abstract base class with the hooks a team declares.',
     'phases': [{'phase': '1', 'name': 'E2A abstract class', 'runs': True}],
     'request': {'generator_type': 'e2a_abstract', 'runtime': 'python', 'platform': 'gcp',
                 'output_path': './generated', 'base_class_name': 'BaseSettlementAgent',
                 'abstract_methods': ['_build_messages', '_evaluate_output', '_fallback'],
                 'class_description': 'Settlement agents share one governed run.'}},
    {'id': 'g2c-a2c-abstract', 'entry': 'g2c-generate', 'title': 'A2C abstract class (generates its E2A base first)',
     'summary': 'A2C\'s SDLC base class; with source "generate" G2C writes the E2A abstract class it builds on.',
     'phases': [{'phase': '1', 'name': 'E2A abstract class', 'runs': True},
                {'phase': '2', 'name': 'A2C abstract class', 'runs': True}],
     'request': {'generator_type': 'a2c_abstract', 'runtime': 'python', 'platform': 'gcp',
                 'output_path': './generated', 'abstract_class_source': 'generate'}},
    {'id': 'g2c-a2c-inherited-from-file', 'entry': 'g2c-generate',
     'title': 'Inherited class only, from an existing abstract class',
     'summary': 'The abstract class already exists in the repository; G2C writes only the subclass.',
     'phases': [{'phase': '1-2', 'name': 'Abstract classes', 'runs': False, 'note': 'reused from the file'},
                {'phase': '5', 'name': 'A2C inherited class', 'runs': True}],
     'request': {'generator_type': 'a2c_inherited', 'runtime': 'python', 'platform': 'gcp',
                 'output_path': './generated', 'agent_name': 'SettlementCodeGenAgent',
                 'abstract_class_source': 'path', 'abstract_class_path': 'common/a2c_base.py'}},
    {'id': 'g2c-a2c-abstract-and-inherited', 'entry': 'g2c-generate',
     'title': 'Abstract and inherited classes in one call',
     'summary': 'Source "generate": G2C writes the abstract classes first, then the subclass on them.',
     'phases': [{'phase': '1-2', 'name': 'Abstract classes', 'runs': True},
                {'phase': '5', 'name': 'A2C inherited class', 'runs': True}],
     'request': {'generator_type': 'a2c_inherited', 'runtime': 'python', 'platform': 'gcp',
                 'output_path': './generated', 'agent_name': 'SettlementCodeGenAgent',
                 'abstract_class_source': 'generate'}},
    {'id': 'g2c-e2a-agent-with-scaffold', 'entry': 'g2c-generate', 'title': 'G2C and P0 in one call: an E2A agent',
     'summary': 'An E2A v1.2 agent on the installed e2a package, with a P0 scaffold run inline.',
     'phases': [{'phase': '3', 'name': 'P0 scaffold', 'runs': True},
                {'phase': '4', 'name': 'E2A inherited class', 'runs': True}],
     'request': {'generator_type': 'e2a_inherited', 'e2a_contract': '1.2', 'runtime': 'python', 'platform': 'gcp',
                 'output_path': './generated', 'agent_name': 'OrderAgent',
                 'agents': [{'name': 'OrderAgent', 'kind': 'model', 'reads': ['get_order']}],
                 'scaffold': _py_context('order-agent-service')}},
    {'id': 'p0-python', 'entry': 'p0-bootstrap', 'title': 'P0 only: a Python project',
     'summary': 'A Poetry project with Docker, Makefile and CI, no classes and no infrastructure.',
     'phases': [{'phase': '3', 'name': 'P0 scaffold', 'runs': True}],
     'request': _py_context('ledger-service', 'aws')},
    {'id': 'p0-java', 'entry': 'p0-bootstrap', 'title': 'P0 only: a Java project',
     'summary': 'A Maven Spring Boot project.',
     'phases': [{'phase': '3', 'name': 'P0 scaffold', 'runs': True}],
     'request': _java_context('ledger-java-service', 'aws')},
    {'id': 'p0-then-a2c', 'entry': 'p0-bootstrap', 'title': 'P0, handing off to A2C',
     'summary': 'The same scaffold request; with config["a2c"]["enabled"] the bootstrapper fills a dev_request '
                'that A2C\'s SDLCWorkflow takes next.',
     'config': {'a2c': {'enabled': True}},
     'phases': [{'phase': '3', 'name': 'P0 scaffold', 'runs': True},
                {'phase': 'B', 'name': 'A2C SDLCWorkflow on the dev_request', 'runs': True}],
     'request': _py_context('payments-service', 'azure')},
]


# ---------------------------------------------------------------------------- x-commands (v1.12.0)
# The commands that continue from a scaffold. Their options are read from each command's own argparse
# parser, so they cannot drift; the cross-option checks the commands make are x-command-rules.
COMMAND_SOURCES = {
    'aidlc-build': ('a2c_cli', 'build_parser', None,
                    'Create a scaffold from a request, or bring an existing one to this A2C version (--upgrade).'),
    'aidlc-change': ('a2c_change', 'parser', None,
                     'Change an existing project from a prompt: a plan, edits, the tests, a commit with a change '
                     'record (and a pull request with --pr).'),
    'aidlc-session': ('a2c_interactive', 'build_parser', None,
                      'A local, read-only engineering session over a committed snapshot: it reads only the files '
                      'granted; requests are typed on stdin (/read PATH, /refresh, /quit, or a question).'),
    'aidlc-verify': ('a2c_verify', 'build_parser', None,
                     'The AI-DLC gate for a pull request, whoever or whatever wrote it.'),
    'aidlc-provenance report': ('a2c_dispositions', 'build_parser', 'report',
                                'Split the generated files by what happened to them since A2C wrote them.'),
    'aidlc-provenance mark': ('a2c_dispositions', 'build_parser', 'mark',
                              'Record why generated files were changed (completed or corrected).'),
}


def _parser_for(name: str):
    import importlib
    import argparse
    module, factory, sub, _ = COMMAND_SOURCES[name]
    parser = getattr(importlib.import_module(module), factory)()
    if sub:
        action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
        parser = action.choices[sub]
    return parser


def _options(parser) -> List[Dict[str, Any]]:
    import argparse
    out = []
    for a in parser._actions:
        if isinstance(a, (argparse._HelpAction, argparse._SubParsersAction)):
            continue
        flag = max(a.option_strings, key=len) if a.option_strings else None
        if isinstance(a, argparse._StoreTrueAction):
            kind = 'flag'
        elif isinstance(a, argparse._AppendAction) or a.nargs in ('+', '*'):
            kind = 'list'
        else:
            kind = 'value'
        entry = {'dest': a.dest, 'flag': flag, 'kind': kind, 'type': 'integer' if a.type is int else (
            'boolean' if kind == 'flag' else 'string'), 'required': bool(a.required or not a.option_strings),
            'help': a.help or ''}
        if a.metavar:
            entry['metavar'] = a.metavar
        if a.choices:
            entry['choices'] = list(a.choices)
        if kind != 'flag' and a.default not in (None, [], ''):
            entry['default'] = a.default
        if kind == 'list' and not a.option_strings:
            entry['min_items'] = 1 if a.nargs == '+' else 0
        out.append(entry)
    return out


def commands() -> Dict[str, Any]:
    return {name: {'summary': summary, 'program': name.split()[0],
                   'subcommand': sub, 'options': _options(_parser_for(name))}
            for name, (_, _, sub, summary) in COMMAND_SOURCES.items()}


def _crule(rid, command, when, then, message, kind='error', enforced_by=None, example=None):
    return _rule(rid, f'command:{command}', when, then, message, kind, enforced_by, example)


def _session_patterns():
    from a2c_interactive import CHANGE_ID, PROJECT_PATH
    return f'^{PROJECT_PATH.pattern}:{CHANGE_ID.pattern}$'


COMMAND_RULES = [
    _crule('build.request_or_upgrade', 'aidlc-build', [{'path': 'upgrade', 'present': False}],
           [{'require': 'request'}], 'aidlc-build needs --request, except with --upgrade (the manifest has it)',
           enforced_by='aidlc-build (argument check)', example={'scenario': 'build-create', 'unset': ['request']}),
    _crule('build.author_needs_commit', 'aidlc-build', [{'path': 'author', 'present': True}],
           [{'in': 'commit', 'values': [True], 'default': False}], '--author goes with --commit',
           enforced_by='aidlc-build (argument check)',
           example={'scenario': 'build-create', 'unset': ['commit', 'signoff'],
                    'set': {'author': 'Dev <dev@example.com>'}}),
    _crule('build.signoff_needs_commit', 'aidlc-build', [{'path': 'signoff', 'eq': True}],
           [{'in': 'commit', 'values': [True], 'default': False}], '--signoff goes with --commit',
           enforced_by='aidlc-build (argument check)', example={'scenario': 'build-create', 'unset': ['commit']}),
    _crule('build.baseline_with_upgrade', 'aidlc-build', [{'path': 'upgrade', 'present': False}],
           [{'hide': 'baseline'}], '--baseline is read only with --upgrade', kind='ui'),
    _crule('change.prompt', 'aidlc-change', [], [{'require_any': ['prompt', 'prompt_file']}],
           'a change needs --prompt or --prompt-file', enforced_by='aidlc-change (change)',
           example={'scenario': 'change-feature', 'unset': ['prompt']}),
    _crule('change.reviewed_pair', 'aidlc-change', [{'path': 'reviewed_digest', 'present': True}],
           [{'require': 'reviewed_plan'}], 'a reviewed change gives both --reviewed-plan and --reviewed-digest',
           enforced_by='aidlc-change (reviewed_plan)',
           example={'scenario': 'change-reviewed', 'unset': ['reviewed_plan']}),
    _crule('change.reviewed_digest', 'aidlc-change', [{'path': 'reviewed_plan', 'present': True}],
           [{'require': 'reviewed_digest'}], 'a reviewed change gives both --reviewed-plan and --reviewed-digest',
           enforced_by='aidlc-change (reviewed_plan)',
           example={'scenario': 'change-reviewed', 'unset': ['reviewed_digest']}),
    _crule('change.reviewed_local', 'aidlc-change', [{'path': 'reviewed_plan', 'present': True}],
           [{'forbid': 'pr'}, {'forbid': 'allow_infra'}, {'forbid': 'no_tests'}, {'forbid': 'test_command'}],
           'a reviewed change runs locally with the normal tests: no --pr, --allow-infra, --no-tests or --test-command',
           enforced_by='aidlc-change (reviewed_plan)', example={'scenario': 'change-reviewed', 'set': {'pr': True}}),
    _crule('change.reviewed_scope', 'aidlc-change', [{'path': 'reviewed_plan', 'present': True}],
           [{'forbid': 'target'}, {'forbid': 'kind'}, {'in': 'max_attempts', 'values': [1, 2, 3], 'default': 3}],
           'a reviewed change uses the reviewed targets and kind, with at most 3 attempts',
           enforced_by='aidlc-change (reviewed_plan)',
           example={'scenario': 'change-reviewed', 'set': {'kind': 'fix'}}),
    _crule('change.unattended', 'aidlc-change', [{'path': 'reviewed_plan', 'present': False}],
           [{'note': 'yes'}], 'without a terminal (a workflow) the plan is confirmed with --yes; the pull request '
                              'review is the confirmation there', kind='ui'),
    _crule('change.reviewed_fields', 'aidlc-change', [{'path': 'reviewed_plan', 'present': True}],
           [{'hide': f} for f in ('target', 'kind', 'pr', 'allow_infra', 'no_tests', 'test_command', 'yes')],
           'the reviewed plan fixes the targets and the kind, and runs locally', kind='ui'),
    _crule('session.allow_change', 'aidlc-session', [], [{'match': 'allow_change[*]', 'pattern': _session_patterns()}],
           '--allow-change is PROJECT:CHANGE_ID (a change id is chg- and 8 hex digits)',
           enforced_by='aidlc-session (argument check)',
           example={'scenario': 'session-read-only', 'set': {'allow_change': ['orders-service:42']}}),
    _crule('session.policy_factory', 'aidlc-session', [], [{'match': 'policy_factory', 'pattern': r'^[^:]+:.+$'}],
           '--policy-factory is MODULE:CALLABLE', enforced_by='aidlc-session (argument check)',
           example={'scenario': 'session-read-only', 'set': {'policy_factory': 'mypolicy'}}),
]

_SERVICE = 'services/orders-service'
COMMAND_SCENARIOS = [
    {'id': 'build-create', 'command': 'aidlc-build', 'title': 'Create a scaffold, committed like a first commit',
     'summary': 'Build from a request file on a new branch, with a provenance trailer and your sign-off.',
     'options': {'request': 'request.json', 'output': 'services', 'commit': True, 'signoff': True}},
    {'id': 'build-upgrade', 'command': 'aidlc-build', 'title': 'Upgrade a project to this A2C version',
     'summary': 'The manifest holds the request. Untouched files are replaced; files you changed get a patch, '
                'files you deleted stay deleted.',
     'options': {'upgrade': _SERVICE, 'output': 'services'}},
    {'id': 'build-upgrade-baseline', 'command': 'aidlc-build', 'title': 'Upgrade against a baseline build',
     'summary': 'For a project scaffolded before manifests: compare with the same request built by the old version.',
     'options': {'upgrade': _SERVICE, 'baseline': 'baseline/orders-service', 'request': 'request.json',
                 'output': 'services'}},
    {'id': 'change-feature', 'command': 'aidlc-change', 'title': 'Change a project from a prompt',
     'summary': 'A model plans and edits through an E2A provider profile; the tests run; a commit with a change '
                'record follows.',
     'options': {'project': _SERVICE, 'prompt': 'Add a refund-status question to the status agent.',
                 'kind': 'feature', 'llm': 'profile:simulated', 'yes': True}},
    {'id': 'change-replay', 'command': 'aidlc-change', 'title': 'Replay a recorded change, offline',
     'summary': 'Answers recorded with --record are replayed, so the change runs without a model.',
     'options': {'project': _SERVICE, 'prompt_file': 'changes/refund-status.md', 'llm': 'replay:answers.json',
                 'yes': True}},
    {'id': 'change-pr', 'command': 'aidlc-change', 'title': 'Change in a workflow, with a pull request',
     'summary': 'Unattended: the plan is confirmed by --yes and the pull request review.',
     'options': {'project': _SERVICE, 'prompt_file': 'changes/refund-status.md', 'llm': 'profile:simulated',
                 'yes': True, 'pr': True}},
    {'id': 'change-reviewed', 'command': 'aidlc-change', 'title': 'Carry out a reviewed plan',
     'summary': 'A plan a reviewer approved locally, fixed by its digest: same targets and kind, local, normal tests.',
     'options': {'project': _SERVICE, 'prompt_file': 'changes/refund-status.md', 'llm': 'profile:simulated',
                 'reviewed_plan': 'review/plan.json',
                 'reviewed_digest': '0' * 64}},
    {'id': 'session-read-only', 'command': 'aidlc-session', 'title': 'A read-only engineering session',
     'summary': 'Questions about granted files and a change record, over one committed snapshot.',
     'options': {'repository': '.', 'allow': [f'{_SERVICE}/src/orders_service/agents/router_agent.py'],
                 'allow_spec': [f'{_SERVICE}/docs/a2c/spec.md'], 'allow_change': ['orders-service:chg-1a2b3c4d']}},
    {'id': 'verify-pr', 'command': 'aidlc-verify', 'title': 'Gate a pull request',
     'summary': 'Paths, compile, conformance, secret scan, critic concurrency and the project tests.',
     'options': {'project': _SERVICE, 'base': 'origin/main', 'test_command': 'pytest -q'}},
    {'id': 'provenance-report', 'command': 'aidlc-provenance report', 'title': 'What happened to the generated files',
     'summary': 'Unchanged, completed, corrected or unclassified; fail while any change has no disposition.',
     'options': {'project': _SERVICE, 'json': True, 'require_disposition': True}},
    {'id': 'provenance-mark', 'command': 'aidlc-provenance mark', 'title': 'Record why generated files changed',
     'summary': 'A developer completed generated code (or corrected it); the reason is kept with the manifest.',
     'options': {'files': [f'{_SERVICE}/src/orders_service/agents/order_agent.py'], 'disposition': 'completed',
                 'reason': 'Order agent logic written by the team.', 'project': _SERVICE}},
]


def command_line(name: str, options: Dict[str, Any]) -> str:
    """The command line for these options, in the parser's order (values quoted for a POSIX shell)."""
    import shlex
    spec = commands()[name]
    parts = name.split()
    for o in spec['options']:
        v = options.get(o['dest'])
        if v is None or v is False or v == [] or v == '':
            continue
        if o['flag'] is None:
            parts += [shlex.quote(str(x)) for x in (v if isinstance(v, list) else [v])]
        elif o['kind'] == 'flag':
            parts.append(o['flag'])
        elif o['kind'] == 'list':
            for x in v:
                parts += [o['flag'], shlex.quote(str(x))]
        else:
            parts += [o['flag'], shlex.quote(str(v))]
    return ' '.join(parts)


def argv(name: str, options: Dict[str, Any]) -> List[str]:
    """The same, as the argument list the program's main() takes (a subcommand's name first)."""
    import shlex
    return shlex.split(command_line(name, options))[1:]


def validate_command(name: str, options: Dict[str, Any]) -> List[Dict[str, str]]:
    """Problems with these options: unknown, missing, a value outside its choices or type, and the rules."""
    spec = {o['dest']: o for o in commands()[name]['options']}
    errors = []
    for dest, value in options.items():
        o = spec.get(dest)
        if o is None:
            errors.append({'path': dest, 'rule': 'unknown', 'message': 'not an option of this command'})
        elif o['kind'] == 'list' and not isinstance(value, list):
            errors.append({'path': dest, 'rule': 'type', 'message': 'a list'})
        elif o.get('choices') and value is not None and value not in o['choices']:
            errors.append({'path': dest, 'rule': 'enum', 'message': f'one of {o["choices"]}'})
        elif o['type'] == 'integer' and value is not None and not (isinstance(value, int) and not isinstance(value, bool)):
            errors.append({'path': dest, 'rule': 'type', 'message': 'an integer'})
    for dest, o in spec.items():
        if o['required'] and not _present(options.get(dest, _MISSING)):
            errors.append({'path': dest, 'rule': 'required', 'message': 'required'})
    for rule in COMMAND_RULES:
        if rule['kind'] != 'error' or rule['scope'] != f'command:{name}':
            continue
        if all(_holds(c, options) for c in rule['when']):
            for effect in rule['then']:
                bad = _broken(effect, options)
                if bad:
                    errors.append({'path': bad, 'rule': rule['id'], 'message': rule['message']})
    return errors


def command_scenario(scenario_id: str) -> Dict[str, Any]:
    for s in COMMAND_SCENARIOS:
        if s['id'] == scenario_id:
            return copy.deepcopy(s)
    raise KeyError(scenario_id)


def document() -> Dict[str, Any]:
    return {'$schema': 'https://json-schema.org/draft/2020-12/schema',
            'title': 'A2C request schema', 'schema_version': SCHEMA_VERSION, 'since': 'a2c-framework v1.11.0',
            'description': __doc__.split('\n\n')[0],
            'entries': ENTRIES, '$defs': DEFS, 'x-rules': RULES, 'x-scenarios': SCENARIOS,
            'x-commands': commands(), 'x-command-rules': COMMAND_RULES, 'x-command-scenarios': COMMAND_SCENARIOS}


# ---------------------------------------------------------------------------- evaluation
_MISSING = object()


def _tokens(path: str) -> List[str]:
    return [t for t in re.split(r'\.(?![^\[]*\])', path) if t] if path else []


def resolve(data: Any, path: str) -> List[Any]:
    """Every value at path: "a.b", "list[*].name" (each item), "map.*" (each value), "list.0"."""
    values = [data]
    for tok in _tokens(path):
        nxt = []
        each = tok.endswith('[*]')
        key = tok[:-3] if each else tok
        for v in values:
            if key == '*':
                nxt += list(v.values()) if isinstance(v, dict) else []
                continue
            if isinstance(v, dict) and key in v:
                v = v[key]
            elif isinstance(v, list) and key.isdigit() and int(key) < len(v):
                v = v[int(key)]
            else:
                continue
            if each:
                nxt += v if isinstance(v, list) else []
            else:
                nxt.append(v)
        values = nxt
    return values


def _get(data, path, default=_MISSING):
    found = resolve(data, path)
    return found[0] if found else default


def _present(v) -> bool:
    return v is not _MISSING and v is not None and v != '' and v != [] and v != {}


def _holds(cond, data) -> bool:
    v = _get(data, cond['path'], cond.get('default', _MISSING))
    if 'present' in cond:
        return _present(v) == cond['present']
    if 'eq' in cond:
        return v == cond['eq']
    if 'ne' in cond:
        return v != cond['ne']
    if 'in' in cond:
        return v in cond['in']
    raise ValueError(f'unknown condition {cond}')


def _broken(effect, data) -> Optional[str]:
    """The path an error effect finds broken, or None."""
    if 'require' in effect:
        return None if _present(_get(data, effect['require'])) else effect['require']
    if 'require_any' in effect:
        return None if any(_present(_get(data, p)) for p in effect['require_any']) else '|'.join(effect['require_any'])
    if 'forbid' in effect:
        return effect['forbid'] if _present(_get(data, effect['forbid'])) else None
    if 'not' in effect:
        return effect['not'] if _get(data, effect['not']) == effect['value'] else None
    if 'in' in effect:
        v = _get(data, effect['in'], effect.get('default', _MISSING))
        return effect['in'] if v is not _MISSING and v not in effect['values'] else None
    if 'subset' in effect:
        v = _get(data, effect['subset'])
        return effect['subset'] if isinstance(v, list) and set(v) - set(effect['values']) else None
    if 'unique' in effect:
        v = resolve(data, effect['unique'])
        return effect['unique'] if len(v) != len(set(map(str, v))) else None
    if 'within' in effect:
        known = set(map(str, resolve(data, effect['of'])))
        return effect['within'] if any(str(v) not in known for v in resolve(data, effect['within'])) else None
    if 'match' in effect:                               # v1.12.0: every value at the path matches the pattern
        values = resolve(data, effect['match'])
        return effect['match'] if any(not (isinstance(v, str) and re.search(effect['pattern'], v))
                                      for v in values if v is not None) else None
    return None                                         # hide, options, derive, note: UI only


def _instances(node, schema_node, path, out):
    """Collect (def name, path, value) for every $def instance in the request."""
    if '$ref' in schema_node:
        name = schema_node['$ref'].split('/')[-1]
        target = DEFS[name]
        out.append((name, path, node))
        return _instances(node, target, path, out)
    if isinstance(node, dict) and schema_node.get('type') == 'object':
        for key, sub in (schema_node.get('properties') or {}).items():
            if key in node:
                _instances(node[key], sub, f'{path}.{key}' if path else key, out)
    if isinstance(node, list) and schema_node.get('type') == 'array':
        for i, item in enumerate(node):
            _instances(item, schema_node.get('items', {}), f'{path}.{i}', out)
    return out


_TYPES = {'object': dict, 'array': list, 'string': str, 'boolean': bool, 'integer': int, 'number': (int, float)}


def _structure(node, schema_node, path, errors, extra_required=()):
    if '$ref' in schema_node:
        return _structure(node, DEFS[schema_node['$ref'].split('/')[-1]], path, errors, extra_required)
    where = path or '(request)'
    expected = schema_node.get('type')
    if expected:
        ok = isinstance(node, _TYPES[expected]) and not (expected in ('integer', 'number') and isinstance(node, bool))
        if not ok:
            errors.append({'path': where, 'rule': 'type', 'message': f'must be {expected}'})
            return
    if 'enum' in schema_node and node not in schema_node['enum']:
        errors.append({'path': where, 'rule': 'enum', 'message': f'one of {schema_node["enum"]}'})
    if 'pattern' in schema_node and isinstance(node, str) and not re.search(schema_node['pattern'], node):
        errors.append({'path': where, 'rule': 'pattern', 'message': f'must match {schema_node["pattern"]}'})
    for key, test in (('minimum', lambda v, m: v >= m), ('maximum', lambda v, m: v <= m),
                      ('exclusiveMinimum', lambda v, m: v > m)):
        if key in schema_node and isinstance(node, (int, float)) and not test(node, schema_node[key]):
            errors.append({'path': where, 'rule': key, 'message': f'{key} {schema_node[key]}'})
    if isinstance(node, dict) and expected == 'object' and not schema_node.get('x-free'):
        props = schema_node.get('properties') or {}
        for key in list(schema_node.get('required', [])) + list(extra_required):
            if not _present(node.get(key, _MISSING)):
                errors.append({'path': f'{path}.{key}' if path else key, 'rule': 'required', 'message': 'required'})
        for key, value in node.items():
            sub = f'{path}.{key}' if path else key
            if key in props:
                _structure(value, props[key], sub, errors)
            elif schema_node.get('additionalProperties') is False:
                errors.append({'path': sub, 'rule': 'unknown', 'message': 'not a field of this request'})
    if isinstance(node, list) and expected == 'array':
        if len(node) < schema_node.get('minItems', 0):
            errors.append({'path': where, 'rule': 'minItems', 'message': f'at least {schema_node["minItems"]}'})
        for i, item in enumerate(node):
            _structure(item, schema_node.get('items', {}), f'{path}.{i}', errors)


def validate(request: Dict[str, Any], entry: str) -> List[Dict[str, str]]:
    """Errors for a request at one entry point; [] when the request is valid."""
    spec = ENTRIES[entry]
    root = {'$ref': f'#/$defs/{spec["def"]}'}
    errors: List[Dict[str, str]] = []
    _structure(request, root, '', errors, spec.get('required', ()))
    for name, path, value in _instances(request, root, '', []):
        for rule in RULES:
            scopes = rule['scope'] if isinstance(rule['scope'], list) else [rule['scope']]
            if rule['kind'] != 'error' or name not in scopes or not isinstance(value, dict):
                continue
            if all(_holds(c, value) for c in rule['when']):
                for effect in rule['then']:
                    bad = _broken(effect, value)
                    if bad:
                        errors.append({'path': f'{path}.{bad}' if path else bad, 'rule': rule['id'],
                                       'message': rule['message']})
    return errors


def ui_effects(request: Dict[str, Any], entry: str) -> List[Dict[str, Any]]:
    """The UI effects that apply now (hide, options, derive, require), with absolute paths."""
    spec = ENTRIES[entry]
    out = []
    for name, path, value in _instances(request, {'$ref': f'#/$defs/{spec["def"]}'}, '', []):
        for rule in RULES:
            scopes = rule['scope'] if isinstance(rule['scope'], list) else [rule['scope']]
            if name in scopes and isinstance(value, dict) and all(_holds(c, value) for c in rule['when']):
                for effect in rule['then']:
                    out.append({'rule': rule['id'], 'base': path, **effect})
    return out


def scenario(scenario_id: str) -> Dict[str, Any]:
    for s in SCENARIOS:
        if s['id'] == scenario_id:
            return copy.deepcopy(s)
    raise KeyError(scenario_id)


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ['export']:
        text = json.dumps(document(), indent=2) + '\n'
        if len(args) > 1:
            with open(args[1], 'w', encoding='utf-8') as f:
                f.write(text)
        else:
            sys.stdout.write(text)
        return 0
    if args[:1] == ['check'] and len(args) == 3:
        with open(args[2], encoding='utf-8') as f:
            errors = validate(json.load(f), args[1])
        for e in errors:
            print(f"{e['path']}: {e['message']} [{e['rule']}]")
        return 1 if errors else 0
    print(__doc__.split('\n\n')[1])
    return 2


if __name__ == '__main__':
    sys.exit(main())
