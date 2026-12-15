import os
from unittest.mock import MagicMock

import pytest
import yaml
from click.core import ParameterSource
from click.testing import CliRunner

from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli.scaffold.constants import OPTIONS_FILE, WORKFLOW_RECORD_TYPE
from stoobly_agent.app.cli.scaffold.workflow_namespace import WorkflowNamespace
from stoobly_agent.app.cli.scaffold.workflow_namespace_options import (
  apply_workflow_namespace_option_defaults,
  build_shared_workflow_options,
  context_dir_path_for_options,
  prepare_workflow_namespace_options_for_save,
  read_workflow_namespace_options,
  resolve_context_dir_path,
  save_workflow_namespace_options,
)
from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.config.data_dir import DATA_DIR_NAME, DataDir
from stoobly_agent.test.app.cli.scaffold.local.cli_invoker import LocalScaffoldCliInvoker
from stoobly_agent.test.test_helper import reset


class TestBuildSharedWorkflowOptions:
  def test_keeps_shared_non_empty_values(self):
    options = build_shared_workflow_options({
      'app_dir_path': '/app',
      'context_dir_path': '/context',
      'service': ('api',),
      'script_path': '/tmp/run.sh',
      'user_id': 1000,
      'verbose': True,
      'dry_run': True,
      'log_level': 'info',
      'namespace': 'custom',
      'containerized': True,
    })

    assert options == {
      'app_dir_path': '/app',
      'context_dir_path': '/context',
      'service': ['api'],
      'script_path': '/tmp/run.sh',
      'user_id': 1000,
      'verbose': True,
    }

  def test_skips_empty_and_false_values(self):
    options = build_shared_workflow_options({
      'app_dir_path': None,
      'service': (),
      'verbose': False,
      'script_path': None,
    })
    assert options == {}


class TestContextDirPathPersistence:
  def test_context_under_app_is_stored_relative(self):
    assert context_dir_path_for_options(
      '/app',
      '/app/apps/app-1',
    ) == 'apps/app-1'

  def test_context_outside_app_is_stored_absolute(self):
    assert context_dir_path_for_options(
      '/app',
      '/other/context',
    ) == '/other/context'

  def test_symlinked_context_outside_app_keeps_path_as_given(self, tmp_path):
    # macOS temp dirs sit behind a symlink (/var -> /private/var)
    real_dir_path = tmp_path / 'real'
    (real_dir_path / 'app').mkdir(parents=True)
    (real_dir_path / 'context').mkdir()
    link_dir_path = tmp_path / 'link'
    link_dir_path.symlink_to(real_dir_path)

    assert context_dir_path_for_options(
      str(link_dir_path / 'app'),
      str(link_dir_path / 'context'),
    ) == str(link_dir_path / 'context')

  def test_symlinked_context_under_app_is_stored_relative(self, tmp_path):
    real_app_dir_path = tmp_path / 'real-app'
    (real_app_dir_path / 'apps' / 'app-1').mkdir(parents=True)
    link_app_dir_path = tmp_path / 'link-app'
    link_app_dir_path.symlink_to(real_app_dir_path)

    # Context given through the real path is still recognized as under the symlinked app
    assert context_dir_path_for_options(
      str(link_app_dir_path),
      str(real_app_dir_path / 'apps' / 'app-1'),
    ) == 'apps/app-1'

  def test_resolve_joins_relative_context_to_app(self):
    assert resolve_context_dir_path('/app', 'apps/app-1') == '/app/apps/app-1'

  def test_resolve_keeps_absolute_context(self):
    assert resolve_context_dir_path('/app', '/other/context') == '/other/context'


class TestWorkflowNamespaceOptionsPersistence:
  @pytest.fixture(autouse=True)
  def settings(self):
    return reset()

  @pytest.fixture
  def workflow_namespace(self, tmp_path):
    app_dir = tmp_path / 'app'
    app_dir.mkdir()
    (app_dir / DATA_DIR_NAME / 'services').mkdir(parents=True)
    app = App(str(app_dir), dry_run=True)
    return WorkflowNamespace(app, 'record')

  def test_save_read_round_trip(self, workflow_namespace):
    save_workflow_namespace_options(workflow_namespace, {
      'app_dir_path': '/app',
      'context_dir_path': '/context',
      'service': ('api', 'web'),
      'user_id': 42,
      'verbose': True,
      'dry_run': True,
    })

    options_path = os.path.join(workflow_namespace.path, OPTIONS_FILE)
    assert os.path.exists(options_path)
    with open(options_path) as fp:
      written = yaml.safe_load(fp)

    assert written['service'] == ['api', 'web']
    assert 'dry_run' not in written

    loaded = read_workflow_namespace_options(workflow_namespace)
    assert loaded['service'] == ('api', 'web')
    assert loaded['app_dir_path'] == '/app'
    assert loaded['user_id'] == 42
    assert loaded['verbose'] is True

  def test_apply_fills_defaults_without_context(self, workflow_namespace):
    save_workflow_namespace_options(workflow_namespace, {
      'service': ('api',),
      'context_dir_path': '/context',
      'verbose': True,
    })

    kwargs = {
      'service': (),
      'context_dir_path': None,
      'verbose': False,
      'user_id': 1,
    }
    applied = apply_workflow_namespace_option_defaults(workflow_namespace, kwargs)

    assert applied['service'] == ('api',)
    assert applied['context_dir_path'] == '/context'
    assert applied['verbose'] is True
    assert kwargs['service'] == ('api',)
    assert 'user_id' not in applied

  def test_apply_resolves_relative_context_against_app(self, workflow_namespace):
    save_workflow_namespace_options(workflow_namespace, {
      'app_dir_path': '/app',
      'context_dir_path': 'apps/app-1',
      'service': ('api',),
    })

    kwargs = {
      'app_dir_path': None,
      'context_dir_path': None,
      'service': (),
    }
    applied = apply_workflow_namespace_option_defaults(workflow_namespace, kwargs)

    assert applied['app_dir_path'] == '/app'
    assert applied['context_dir_path'] == '/app/apps/app-1'
    assert kwargs['context_dir_path'] == '/app/apps/app-1'

  def test_cli_flags_override_saved_defaults(self, workflow_namespace):
    save_workflow_namespace_options(workflow_namespace, {
      'service': ('api',),
      'context_dir_path': '/saved-context',
    })

    ctx = MagicMock()
    ctx.get_parameter_source.side_effect = lambda key: (
      ParameterSource.COMMANDLINE if key == 'service' else ParameterSource.DEFAULT
    )

    kwargs = {
      'service': ('other',),
      'context_dir_path': None,
    }
    applied = apply_workflow_namespace_option_defaults(workflow_namespace, kwargs, ctx=ctx)

    assert kwargs['service'] == ('other',)
    assert kwargs['context_dir_path'] == '/saved-context'
    assert 'service' not in applied
    assert applied['context_dir_path'] == '/saved-context'


class TestWorkflowNamespaceOptionsCli:
  @pytest.fixture(autouse=True)
  def settings(self):
    return reset()

  @pytest.fixture(autouse=True)
  def isolate_data_dir_cache(self):
    DataDir._instances = None
    yield
    DataDir._instances = None

  @pytest.fixture
  def runner(self):
    return CliRunner()

  @pytest.fixture
  def scaffold_app(self, tmp_path, runner):
    app_dir = os.path.join(str(tmp_path), 'myapp')
    LocalScaffoldCliInvoker.cli_app_create(runner, app_dir, 'myapp')
    LocalScaffoldCliInvoker.cli_service_create(
      runner, app_dir, 'docs.stoobly.com', 'test-api', True
    )
    return app_dir

  def test_workflow_up_persists_shared_options(self, runner, scaffold_app, monkeypatch):
    app_dir = scaffold_app

    monkeypatch.setattr(
      'stoobly_agent.app.cli.scaffold.local.workflow.run_command.LocalWorkflowRunCommand.up',
      lambda self, **options: None,
    )

    result = runner.invoke(scaffold, [
      'workflow', 'up', WORKFLOW_RECORD_TYPE,
      '--app-dir-path', app_dir,
      '--context-dir-path', app_dir,
      '--service', 'test-api',
      '--detached',
    ])
    assert result.exit_code == 0, result.output

    namespace = WorkflowNamespace(App(app_dir), WORKFLOW_RECORD_TYPE, mkdir=False)
    saved = read_workflow_namespace_options(namespace)
    assert saved['service'] == ('test-api',)
    assert saved['app_dir_path'] == app_dir
    # Context under the app is stored relative to app_dir_path (`.` when same dir).
    assert saved['context_dir_path'] == '.'
    assert 'detached' not in saved

  def test_prepare_persists_nested_context_relative_to_app(self, scaffold_app):
    app_dir = scaffold_app
    context_dir = os.path.join(app_dir, 'apps', 'app-1')
    os.makedirs(os.path.join(context_dir, DATA_DIR_NAME), exist_ok=True)
    app = App(app_dir, context_dir_path=context_dir)

    prepared = prepare_workflow_namespace_options_for_save(app, {
      'service': ('test-api',),
      'context_dir_path': 'apps/app-1',
    })
    assert prepared['app_dir_path'] == app.dir_path
    assert prepared['context_dir_path'] == 'apps/app-1'

  def test_workflow_down_applies_saved_service_default(self, runner, scaffold_app, monkeypatch):
    app_dir = scaffold_app
    app = App(app_dir)
    namespace = WorkflowNamespace(app, WORKFLOW_RECORD_TYPE)
    save_workflow_namespace_options(namespace, {
      'app_dir_path': app_dir,
      'context_dir_path': app_dir,
      'service': ('test-api',),
    })
    # Marker so down thinks the workflow is running enough to proceed into command construction.
    open(namespace.pid_file_path(WORKFLOW_RECORD_TYPE), 'w').close()

    captured = {}

    def fake_down(self, **options):
      captured['service'] = options.get('service')
      captured['context_dir_path'] = options.get('context_dir_path')

    monkeypatch.setattr(
      'stoobly_agent.app.cli.scaffold.local.workflow.run_command.LocalWorkflowRunCommand.down',
      fake_down,
    )
    monkeypatch.setattr(
      'stoobly_agent.app.cli.scaffold.local.workflow.run_command.LocalWorkflowRunCommand._LocalWorkflowRunCommand__find_and_verify_workflow_pid',
      lambda self: None,
    )

    result = runner.invoke(scaffold, [
      'workflow', 'down', WORKFLOW_RECORD_TYPE,
      '--app-dir-path', app_dir,
    ])
    assert result.exit_code == 0, result.output
    assert captured['service'] == ('test-api',)
    assert captured['context_dir_path'] == app_dir

  def test_workflow_down_cli_service_overrides_saved_default(self, runner, scaffold_app, monkeypatch):
    app_dir = scaffold_app
    app = App(app_dir)
    namespace = WorkflowNamespace(app, WORKFLOW_RECORD_TYPE)
    save_workflow_namespace_options(namespace, {
      'service': ('test-api',),
    })
    open(namespace.pid_file_path(WORKFLOW_RECORD_TYPE), 'w').close()

    captured = {}

    def fake_down(self, **options):
      captured['service'] = options.get('service')

    monkeypatch.setattr(
      'stoobly_agent.app.cli.scaffold.local.workflow.run_command.LocalWorkflowRunCommand.down',
      fake_down,
    )
    monkeypatch.setattr(
      'stoobly_agent.app.cli.scaffold.local.workflow.run_command.LocalWorkflowRunCommand._LocalWorkflowRunCommand__find_and_verify_workflow_pid',
      lambda self: None,
    )

    result = runner.invoke(scaffold, [
      'workflow', 'down', WORKFLOW_RECORD_TYPE,
      '--app-dir-path', app_dir,
      '--service', 'other-service',
    ])
    assert result.exit_code == 0, result.output
    # Invalid service is filtered out by __get_services; override still wins over saved default.
    assert 'test-api' not in (captured.get('service') or ())
