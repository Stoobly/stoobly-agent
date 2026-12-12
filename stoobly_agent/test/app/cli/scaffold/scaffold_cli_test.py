import logging
import os
import pathlib

import pytest
import yaml
import json

from click.testing import CliRunner

from stoobly_agent.app.cli.scaffold.constants import CONFIG_FILE, DOTENV_FILE, SERVICES_NAMESPACE, STOOBLY_HOME_DIR
from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli.scaffold.docker_runtime import scaffold_namespace_path_for_runtime_check
from stoobly_agent.app.cli.scaffold.env import Env
from stoobly_agent.app.cli.scaffold.workflow_namespace import WorkflowNamespace
from stoobly_agent.app.cli.scaffold.workflow_run_command import WorkflowRunCommand
from stoobly_agent.app.cli.scaffold_cli import LOG_ID, scaffold
from stoobly_agent.app.cli.scaffold_cli import __get_hostnames as get_hostnames
from stoobly_agent.cli import init as cli_init
from stoobly_agent.config.constants import env_vars
from stoobly_agent.config.data_dir import DataDir, DATA_DIR_NAME
from stoobly_agent.lib.logger import Logger
from stoobly_agent.test.test_helper import reset


@pytest.fixture(scope='module', autouse=True)
def settings():
  return reset()


@pytest.fixture(scope='module')
def runner():
  return CliRunner()


def _prepare_app_dir(app_dir_path: pathlib.Path) -> pathlib.Path:
  pathlib.Path(f"{app_dir_path}/{DATA_DIR_NAME}").mkdir(parents=True, exist_ok=True)
  docker_socket_path = app_dir_path / 'docker.sock'
  docker_socket_path.touch(exist_ok=True)
  return docker_socket_path


def _context_config_path(context_dir_path: pathlib.Path) -> pathlib.Path:
  return context_dir_path / DATA_DIR_NAME / CONFIG_FILE


def _read_config(path: pathlib.Path) -> dict:
  with open(path, 'r') as fp:
    return yaml.safe_load(fp)


def _read_settings(context_dir_path: pathlib.Path) -> dict:
  settings_path = context_dir_path / DATA_DIR_NAME / 'settings.yml'
  with open(settings_path, 'r') as fp:
    return yaml.safe_load(fp)


def _write_config(path: pathlib.Path, config: dict):
  path.parent.mkdir(parents=True, exist_ok=True)
  with open(path, 'w') as fp:
    yaml.dump(config, fp)


def _create_app_with_context(runner: CliRunner, app_dir_path: pathlib.Path, context_dir_path: pathlib.Path):
  app_dir_path.mkdir()
  context_dir_path.mkdir()
  _prepare_app_dir(app_dir_path)

  result = runner.invoke(scaffold, [
    'app', 'create',
    '--apply',
    '--docker-socket-path', str(app_dir_path / 'docker.sock'),
    '--app-dir-path', str(app_dir_path),
    '--context-dir-path', str(context_dir_path),
    '--quiet',
    'test-app',
  ])
  assert result.exit_code == 0


def _create_service(
  runner: CliRunner,
  app_dir_path: pathlib.Path,
  service_name: str,
  context_dir_path: pathlib.Path = None,
):
  command = [
    'service', 'create',
    '--apply',
    '--app-dir-path', str(app_dir_path),
    '--quiet',
    service_name,
  ]
  if context_dir_path:
    command.extend(['--context-dir-path', str(context_dir_path)])

  result = runner.invoke(scaffold, command)
  assert result.exit_code == 0


class TestScaffoldApplyOptionHidden:
  def test_apply_absent_from_app_create_help(self, runner: CliRunner):
    result = runner.invoke(scaffold, ['app', 'create', '--help'])
    assert result.exit_code == 0
    assert '--apply' not in result.output

  def test_app_create_apply_still_succeeds(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    app_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--quiet',
      'test-app',
    ])
    assert result.exit_code == 0


class TestScaffoldAppCreateValidation:
  def test_context_dir_path_must_exist(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    app_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    missing_context_dir = tmp_path / 'missing-context'

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(missing_context_dir),
      '--quiet',
      'test-app',
    ])

    assert result.exit_code != 0


class TestScaffoldWorkflowUpCopy:
  def test_copy_on_workflow_up_creates_denormalized_path(self, runner: CliRunner, tmp_path):
    _prepare_app_dir(tmp_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(tmp_path / 'docker.sock'),
      '--app-dir-path', str(tmp_path),
      '--runtime', 'local',
      '--quiet',
      'test-app',
    ])
    assert result.exit_code == 0

    _create_service(runner, tmp_path, 'my-service')

    result = runner.invoke(scaffold, [
      'workflow', 'up',
      '--app-dir-path', str(tmp_path),
      '--ca-certs-install-confirm', 'n',
      '--copy-on-workflow-up',
      '--dry-run',
      '--hostname-install-confirm', 'n',
      'mock',
    ])
    assert result.exit_code == 0

    app = App(str(tmp_path))
    assert app.is_denormalized(WorkflowNamespace(app, 'mock', mkdir=False))

    config_path = tmp_path / DATA_DIR_NAME / 'services' / CONFIG_FILE
    config = _read_config(config_path)
    assert 'APP_COPY_ON_WORKFLOW_UP' not in config


class TestScaffoldAppCreateEnv:
  def test_writes_env_to_services_dotenv(self, runner: CliRunner, tmp_path):
    _prepare_app_dir(tmp_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(tmp_path / 'docker.sock'),
      '--app-dir-path', str(tmp_path),
      '--env', 'FOO=bar',
      '--env', 'BAZ=qux',
      '--quiet',
      'test-app',
    ])

    assert result.exit_code == 0

    dotenv_path = tmp_path / DATA_DIR_NAME / 'services' / DOTENV_FILE
    assert dotenv_path.exists()
    assert Env(str(dotenv_path)).read() == {'FOO': 'bar', 'BAZ': 'qux'}

    config_path = tmp_path / DATA_DIR_NAME / 'services' / CONFIG_FILE
    config = _read_config(config_path)
    assert 'APP_ENV' not in config

  def test_rejects_env_without_equals(self, runner: CliRunner, tmp_path):
    _prepare_app_dir(tmp_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(tmp_path / 'docker.sock'),
      '--app-dir-path', str(tmp_path),
      '--env', 'FOO',
      '--quiet',
      'test-app',
    ])

    assert result.exit_code != 0

  def test_write_env_merges_services_dotenv(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    app_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--env', 'FOO=bar',
      '--env', 'APP_NAME=custom-name',
      '--quiet',
      'test-app',
    ])
    assert result.exit_code == 0

    _create_service(runner, app_dir_path, 'my-service')

    command = WorkflowRunCommand(App(str(app_dir_path)), service_name='my-service', workflow_name='mock')
    env_vars = command.write_env()

    assert env_vars['FOO'] == 'bar'
    # services/.env takes precedence over generated config
    assert env_vars['APP_NAME'] == 'custom-name'
    assert Env(command.workflow_dotenv_path).read()['FOO'] == 'bar'


class TestScaffoldAppCreateContextDirPaths:
  def test_writes_scaffold_app_dir_path_to_context_config(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    app_dir_path.mkdir()
    context_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'test-app',
    ])

    assert result.exit_code == 0

    config = _read_config(_context_config_path(context_dir_path))
    assert config['scaffold']['app_dir_path'] == os.path.relpath(str(app_dir_path), str(context_dir_path))
    assert config['scaffold']['services'] == []
    assert not os.path.isabs(config['scaffold']['app_dir_path'])

  def test_writes_context_dir_paths_to_app_context_config(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    app_dir_path.mkdir()
    context_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'test-app',
    ])

    assert result.exit_code == 0

    config = _read_config(_context_config_path(app_dir_path))
    assert config['scaffold']['context_dir_paths'] == [os.path.relpath(str(context_dir_path), str(app_dir_path))]
    assert not os.path.isabs(config['scaffold']['context_dir_paths'][0])

  def test_writes_config_for_multiple_context_dirs(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_a = tmp_path / 'context-a'
    context_b = tmp_path / 'context-b'
    app_dir_path.mkdir()
    context_a.mkdir()
    context_b.mkdir()
    _prepare_app_dir(app_dir_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_a),
      '--context-dir-path', str(context_b),
      '--quiet',
      'test-app',
    ])

    assert result.exit_code == 0

    for context_dir_path in (context_a, context_b):
      config = _read_config(_context_config_path(context_dir_path))
      assert config['scaffold']['app_dir_path'] == os.path.relpath(str(app_dir_path), str(context_dir_path))
      assert config['scaffold']['services'] == []
      assert (context_dir_path / DATA_DIR_NAME / 'settings.yml').exists()

    app_config = _read_config(_context_config_path(app_dir_path))
    assert app_config['scaffold']['context_dir_paths'] == [
      os.path.relpath(str(context_a), str(app_dir_path)),
      os.path.relpath(str(context_b), str(app_dir_path)),
    ]

  def test_writes_empty_context_dir_paths_when_no_context_dirs(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    app_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--quiet',
      'test-app',
    ])

    assert result.exit_code == 0

    config = _read_config(_context_config_path(app_dir_path))
    assert config['scaffold']['context_dir_paths'] == []

  def test_rerun_preserves_existing_config_properties(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    app_dir_path.mkdir()
    context_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    config_path = _context_config_path(context_dir_path)
    _write_config(config_path, {'workflow': {'name': 'record'}})

    runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'test-app',
    ])

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'test-app',
    ])

    assert result.exit_code == 0

    config = _read_config(config_path)
    assert config['workflow']['name'] == 'record'
    assert config['scaffold']['app_dir_path'] == os.path.relpath(str(app_dir_path), str(context_dir_path))

  def test_rerun_preserves_existing_app_config_properties(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    app_dir_path.mkdir()
    context_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    app_config_path = _context_config_path(app_dir_path)
    _write_config(app_config_path, {'workflow': {'name': 'mock'}})

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'test-app',
    ])

    assert result.exit_code == 0

    config = _read_config(app_config_path)
    assert config['workflow']['name'] == 'mock'
    assert config['scaffold']['context_dir_paths'] == [os.path.relpath(str(context_dir_path), str(app_dir_path))]

  def test_rerun_resets_services_to_empty(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    app_dir_path.mkdir()
    context_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'test-app',
    ])

    runner.invoke(scaffold, [
      'service', 'create',
      '--apply',
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'api',
    ])

    assert _read_config(_context_config_path(context_dir_path))['scaffold']['services'] == ['api']

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'test-app',
    ])

    assert result.exit_code == 0
    assert _read_config(_context_config_path(context_dir_path))['scaffold']['services'] == []

  def test_rerun_preserves_existing_context_settings(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    app_dir_path.mkdir()
    context_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'test-app',
    ])

    settings_path = context_dir_path / DATA_DIR_NAME / 'settings.yml'
    settings = _read_settings(context_dir_path)
    settings['remote']['api_key'] = 'preserve-me'
    with open(settings_path, 'w') as fp:
      yaml.dump(settings, fp)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'test-app',
    ])

    assert result.exit_code == 0

    updated_settings = _read_settings(context_dir_path)
    assert updated_settings['remote']['api_key'] == 'preserve-me'

  def test_init_does_not_write_context_config(self, runner: CliRunner, tmp_path):
    context_dir_path = tmp_path / 'context'
    context_dir_path.mkdir()

    cwd = os.getcwd()
    try:
      os.chdir(context_dir_path)
      result = runner.invoke(cli_init, [])
    finally:
      os.chdir(cwd)

    assert result.exit_code == 0
    assert not _context_config_path(context_dir_path).exists()


class TestScaffoldServiceCreateContextDirPaths:
  def test_adds_service_to_context_config(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    app_dir_path.mkdir()
    context_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'test-app',
    ])

    result = runner.invoke(scaffold, [
      'service', 'create',
      '--apply',
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'api',
    ])

    assert result.exit_code == 0

    config = _read_config(_context_config_path(context_dir_path))
    assert config['scaffold']['services'] == ['api']

  def test_adds_service_without_explicit_app_dir_path(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    app_dir_path.mkdir()
    context_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--quiet',
      'test-app',
    ])

    result = runner.invoke(scaffold, [
      'service', 'create',
      '--apply',
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'api',
    ], env={**os.environ, env_vars.APP_DIR: str(app_dir_path)})

    assert result.exit_code == 0

    config = _read_config(_context_config_path(context_dir_path))
    assert config['scaffold']['services'] == ['api']
    assert config['scaffold']['app_dir_path'] == os.path.relpath(str(app_dir_path), str(context_dir_path))

  def test_appends_services_for_multiple_context_dirs(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_a = tmp_path / 'context-a'
    context_b = tmp_path / 'context-b'
    app_dir_path.mkdir()
    context_a.mkdir()
    context_b.mkdir()
    _prepare_app_dir(app_dir_path)

    runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_a),
      '--context-dir-path', str(context_b),
      '--quiet',
      'test-app',
    ])

    runner.invoke(scaffold, [
      'service', 'create',
      '--apply',
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_a),
      '--quiet',
      'api',
    ])

    result = runner.invoke(scaffold, [
      'service', 'create',
      '--apply',
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_a),
      '--context-dir-path', str(context_b),
      '--quiet',
      'assets',
    ])

    assert result.exit_code == 0

    assert _read_config(_context_config_path(context_a))['scaffold']['services'] == ['api', 'assets']
    assert _read_config(_context_config_path(context_b))['scaffold']['services'] == ['assets']

  def test_does_not_duplicate_service_on_rerun(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    app_dir_path.mkdir()
    context_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--quiet',
      'test-app',
    ])

    for _ in range(2):
      runner.invoke(scaffold, [
        'service', 'create',
        '--apply',
        '--app-dir-path', str(app_dir_path),
        '--context-dir-path', str(context_dir_path),
        '--quiet',
        'api',
      ])

    config = _read_config(_context_config_path(context_dir_path))
    assert config['scaffold']['services'] == ['api']

  def test_context_dir_path_must_exist(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    app_dir_path.mkdir()
    context_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--quiet',
      'test-app',
    ])

    result = runner.invoke(scaffold, [
      'service', 'create',
      '--apply',
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(tmp_path / 'missing-context'),
      '--quiet',
      'api',
    ])

    assert result.exit_code != 0


class TestContextServiceDefaults:
  def test_service_list_defaults_to_context_services(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    _create_app_with_context(runner, app_dir_path, context_dir_path)
    _create_service(runner, app_dir_path, 'svc-api', context_dir_path)
    _create_service(runner, app_dir_path, 'svc-assets', context_dir_path)

    config = _read_config(_context_config_path(context_dir_path))
    config['scaffold']['services'] = ['svc-api']
    _write_config(_context_config_path(context_dir_path), config)

    result = runner.invoke(scaffold, [
      'service', 'list',
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
    ])

    assert result.exit_code == 0
    assert 'svc-api' in result.output
    assert 'svc-assets' not in result.output

  def test_service_list_explicit_service_overrides_context(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    _create_app_with_context(runner, app_dir_path, context_dir_path)
    _create_service(runner, app_dir_path, 'svc-api', context_dir_path)
    _create_service(runner, app_dir_path, 'svc-assets', context_dir_path)

    config = _read_config(_context_config_path(context_dir_path))
    config['scaffold']['services'] = ['svc-api']
    _write_config(_context_config_path(context_dir_path), config)

    result = runner.invoke(scaffold, [
      'service', 'list',
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--service', 'svc-assets',
    ])

    assert result.exit_code == 0
    assert 'svc-assets' in result.output
    assert 'svc-api' not in result.output

  def test_empty_context_services_lists_all(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    _create_app_with_context(runner, app_dir_path, context_dir_path)
    _create_service(runner, app_dir_path, 'svc-api')
    _create_service(runner, app_dir_path, 'svc-assets')

    assert _read_config(_context_config_path(context_dir_path))['scaffold']['services'] == []

    result = runner.invoke(scaffold, [
      'service', 'list',
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
    ])

    assert result.exit_code == 0
    assert 'svc-api' in result.output
    assert 'svc-assets' in result.output


class TestScaffoldDescribe:
  def test_describe_with_context_config(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'e2e'
    _create_app_with_context(runner, app_dir_path, context_dir_path)
    _create_service(runner, app_dir_path, 'svc-api', context_dir_path)

    result = runner.invoke(scaffold, [
      'describe',
      '--context-dir-path', str(context_dir_path),
    ])

    assert result.exit_code == 0
    assert str(app_dir_path) in result.output
    assert 'svc-api' in result.output
    assert 'test-app' in result.output

    data = json.loads(result.output)
    assert 'scaffold' in data['context_config']
    assert 'context_dir_paths' not in data['context_config']['scaffold']
    assert 'APP_NAME' in data['app_config']
    assert data['app_config']['scaffold']['context_dir_paths'] == [
      os.path.relpath(str(context_dir_path), os.getcwd())
    ]
    assert data['app_dir_path'] == str(app_dir_path)
    assert data['context_dir_path'] == str(context_dir_path)

  def test_describe_without_context_dirs(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    app_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    create_result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--quiet',
      'my-app',
    ])
    assert create_result.exit_code == 0

    result = runner.invoke(scaffold, [
      'describe',
      '--context-dir-path', str(app_dir_path),
    ])

    assert result.exit_code == 0
    assert str(app_dir_path) in result.output
    assert 'my-app' in result.output

    data = json.loads(result.output)
    assert data['context_config']['scaffold']['context_dir_paths'] == []
    assert data['app_config']['scaffold']['context_dir_paths'] == []
    assert data['app_dir_path'] == str(app_dir_path)
    assert data['context_dir_path'] == str(app_dir_path)

  def test_describe_split_layout(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'e2e'
    _create_app_with_context(runner, app_dir_path, context_dir_path)

    result = runner.invoke(scaffold, [
      'describe',
      '--context-dir-path', str(context_dir_path),
    ])

    assert result.exit_code == 0
    assert str(app_dir_path) in result.output
    assert os.path.relpath(str(app_dir_path), os.getcwd()) in result.output

    data = json.loads(result.output)
    assert data['context_config']['scaffold']['app_dir_path'] == os.path.relpath(
      str(app_dir_path), os.getcwd()
    )
    assert 'context_dir_paths' not in data['context_config']['scaffold']
    assert data['app_config']['scaffold']['context_dir_paths'] == [
      os.path.relpath(str(context_dir_path), os.getcwd())
    ]
    assert data['app_dir_path'] == str(app_dir_path)
    assert data['context_dir_path'] == str(context_dir_path)

  def test_describe_context_dir_paths_relative_to_cwd(self, runner: CliRunner, tmp_path):
    """context_dir_paths are stored relative to the app/context dir; describe rewrites them to cwd."""
    app_dir_path = tmp_path / 'app'
    apps_dir = app_dir_path / 'apps'
    context_a = apps_dir / 'app-1'
    context_b = apps_dir / 'app-2'
    app_dir_path.mkdir()
    apps_dir.mkdir()
    context_a.mkdir()
    context_b.mkdir()
    _prepare_app_dir(app_dir_path)

    create_result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_a),
      '--context-dir-path', str(context_b),
      '--quiet',
      'test-app',
    ])
    assert create_result.exit_code == 0

    # Stored relative to app dir (as written on disk).
    assert _read_config(_context_config_path(app_dir_path))['scaffold']['context_dir_paths'] == [
      'apps/app-1',
      'apps/app-2',
    ]

    prev = os.getcwd()
    os.chdir(str(apps_dir))
    try:
      result = runner.invoke(scaffold, [
        'describe',
        '--context-dir-path', str(app_dir_path),
      ])
    finally:
      os.chdir(prev)

    assert result.exit_code == 0
    data = json.loads(result.output)
    expected = ['app-1', 'app-2']
    assert data['context_config']['scaffold']['context_dir_paths'] == expected
    assert data['app_config']['scaffold']['context_dir_paths'] == expected

    # Leaf context: scaffold.app_dir_path is stored as ../.. relative to app-1;
    # from apps/ that should display as ...
    prev = os.getcwd()
    os.chdir(str(apps_dir))
    try:
      leaf_result = runner.invoke(scaffold, [
        'describe',
        '--context-dir-path', str(context_a),
      ])
    finally:
      os.chdir(prev)

    assert leaf_result.exit_code == 0
    leaf_data = json.loads(leaf_result.output)
    assert leaf_data['context_config']['scaffold']['app_dir_path'] == '..'


class TestScaffoldDescribeAppDirPathAlone:
  """`scaffold describe --app-dir-path` must not hijack context resolution."""

  @pytest.fixture(autouse=True)
  def isolate_data_dir_cache(self):
    DataDir._instances = None
    yield
    DataDir._instances = None

  @pytest.fixture
  def layout(self, runner, tmp_path):
    app_dir_path = tmp_path / 'app'          # shared scaffold app (has .stoobly/services)
    context_dir_path = tmp_path / 'context'  # per-app context (has .stoobly/.config.yml)
    _create_app_with_context(runner, app_dir_path, context_dir_path)
    _create_service(runner, app_dir_path, 'svc-api', context_dir_path)
    return app_dir_path, context_dir_path

  def _run_describe_from(self, runner: CliRunner, cwd: pathlib.Path, args: list):
    prev = os.getcwd()
    os.chdir(str(cwd))
    # invalidate cwd-based DataDir cache after chdir (reset() leaves a stale None entry)
    DataDir.handle_chdir()
    try:
      return runner.invoke(scaffold, ['describe', *args])
    finally:
      os.chdir(prev)
      DataDir.handle_chdir()

  def test_app_dir_path_alone_resolves_local_context(self, runner: CliRunner, layout):
    app_dir_path, context_dir_path = layout

    result = self._run_describe_from(
      runner, context_dir_path, ['--app-dir-path', str(app_dir_path)]
    )

    assert result.exit_code == 0
    data = json.loads(result.output)
    # Will fail with context_dir_path == app_dir_path if the bug regressed.
    assert data['context_dir_path'] == str(context_dir_path)
    assert data['app_dir_path'] == str(app_dir_path)
    assert 'svc-api' in data['context_config']['scaffold']['services']
    assert data['context_config']['scaffold']['app_dir_path'] == os.path.relpath(
      str(app_dir_path), str(context_dir_path)
    )
    assert data['app_config']['scaffold']['context_dir_paths'] == ['.']

  def test_app_dir_path_alone_matches_flagless(self, runner: CliRunner, layout):
    app_dir_path, context_dir_path = layout

    flagless = json.loads(
      self._run_describe_from(runner, context_dir_path, []).output
    )
    with_app_dir_path = json.loads(
      self._run_describe_from(
        runner, context_dir_path, ['--app-dir-path', str(app_dir_path)]
      ).output
    )

    assert with_app_dir_path['context_dir_path'] == flagless['context_dir_path']
    assert with_app_dir_path['context_config'] == flagless['context_config']


class TestScaffoldServiceFilterWarnings:
  @pytest.fixture(autouse=True)
  def reset_scaffold_logger(self):
    # Logger binds its StreamHandler to the first CliRunner's captured stderr, drop it so each test captures its own
    logging.getLogger(LOG_ID).handlers.clear()
    Logger._instances.pop(LOG_ID, None)

  @pytest.fixture
  def local_app_dir(self, runner: CliRunner, tmp_path):
    _prepare_app_dir(tmp_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(tmp_path / 'docker.sock'),
      '--app-dir-path', str(tmp_path),
      '--runtime', 'local',
      '--quiet',
      'test-app',
    ])
    assert result.exit_code == 0

    result = runner.invoke(scaffold, [
      'service', 'create',
      '--apply',
      '--app-dir-path', str(tmp_path),
      '--hostname', 'api.example.com',
      '--scheme', 'https',
      '--port', '443',
      '--quiet',
      'my-service',
    ])
    assert result.exit_code == 0

    return tmp_path

  def test_local_runtime_does_not_warn_about_docker_core_services(self, runner: CliRunner, local_app_dir):
    result = runner.invoke(scaffold, [
      'service', 'list',
      '--app-dir-path', str(local_app_dir),
      '--service', 'my-service',
    ])

    assert result.exit_code == 0
    assert 'are not found' not in result.output
    assert 'gateway' not in result.output
    assert 'stoobly_ui' not in result.output

  def test_local_runtime_warns_only_about_unknown_service(self, runner: CliRunner, local_app_dir):
    result = runner.invoke(scaffold, [
      'service', 'list',
      '--app-dir-path', str(local_app_dir),
      '--service', 'my-service',
      '--service', 'bogus',
    ])

    assert result.exit_code == 0
    assert 'Service(s) bogus are not found' in result.output
    assert 'gateway' not in result.output
    assert 'stoobly_ui' not in result.output

  @pytest.fixture
  def docker_app_dir(self, runner: CliRunner, tmp_path):
    docker_socket_path = tmp_path / 'docker.sock'
    docker_socket_path.touch()
    _prepare_app_dir(tmp_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--app-dir-path', str(tmp_path),
      '--docker-socket-path', str(docker_socket_path),
      '--runtime', 'docker',
      '--quiet',
      'test-app',
    ])
    assert result.exit_code == 0

    result = runner.invoke(scaffold, [
      'service', 'create',
      '--apply',
      '--app-dir-path', str(tmp_path),
      '--hostname', 'api.example.com',
      '--scheme', 'https',
      '--port', '443',
      '--quiet',
      'my-service',
    ])
    assert result.exit_code == 0

    return tmp_path

  def test_docker_runtime_keeps_all_core_services_without_warning(self, runner: CliRunner, docker_app_dir):
    result = runner.invoke(scaffold, [
      'service', 'list',
      '--app-dir-path', str(docker_app_dir),
      '--service', 'my-service',
      '--all',
      '--select', 'name',
    ])

    assert result.exit_code == 0
    assert 'are not found' not in result.output

    listed = result.output.split()
    for service_name in ['build', 'entrypoint', 'stoobly_ui', 'gateway', 'my-service']:
      assert service_name in listed


class TestDockerRuntimeCheckContainerized:
  def test_containerized_uses_stoobly_home_not_host_app_dir(self):
    host_app_dir = '/home/jvlarble/github/stoobly-agent-scaffold/missing-host-path'
    argv = [
      'stoobly-agent', 'scaffold', 'workflow', 'up',
      '--containerized',
      '--app-dir-path', host_app_dir,
      'record',
    ]

    path = scaffold_namespace_path_for_runtime_check(argv)
    assert path == os.path.join(STOOBLY_HOME_DIR, DATA_DIR_NAME, SERVICES_NAMESPACE)
    assert not os.path.exists(host_app_dir)
    # Must not attempt to create the host app/.stoobly path inside the container
    assert not os.path.exists(os.path.join(host_app_dir, DATA_DIR_NAME))

  def test_non_containerized_uses_app_dir_path(self, tmp_path):
    app_dir = tmp_path / 'app'
    services_dir = app_dir / DATA_DIR_NAME / SERVICES_NAMESPACE
    services_dir.mkdir(parents=True)
    (services_dir / '.config.yml').write_text('')

    argv = [
      'stoobly-agent', 'scaffold', 'workflow', 'up',
      '--app-dir-path', str(app_dir),
      'record',
    ]

    path = scaffold_namespace_path_for_runtime_check(argv)
    assert path == str(services_dir)


class TestHostnameHelpersPreserveContext:
  """Hostname helpers must use the caller's App, not rebuild from app_dir_path alone."""

  @pytest.fixture(autouse=True)
  def isolate_data_dir_cache(self):
    DataDir._instances = None
    yield
    DataDir._instances = None

  @pytest.fixture
  def layout(self, runner, tmp_path):
    app_dir_path = tmp_path / 'app'
    context_dir_path = tmp_path / 'context'
    outside = tmp_path / 'outside'
    outside.mkdir()

    _create_app_with_context(runner, app_dir_path, context_dir_path)

    result = runner.invoke(scaffold, [
      'service', 'create',
      '--apply',
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(context_dir_path),
      '--hostname', 'api.example.com',
      '--scheme', 'https',
      '--port', '443',
      '--quiet',
      'svc-api',
    ])
    assert result.exit_code == 0

    return app_dir_path, context_dir_path, outside

  def test_get_hostnames_with_resolved_app_from_non_context_cwd(
    self, layout, monkeypatch
  ):
    app_dir_path, context_dir_path, outside = layout
    monkeypatch.chdir(outside)
    monkeypatch.delenv(env_vars.APP_DIR, raising=False)
    # Force a context with no .stoobly (cwd alone may walk up to ~/.stoobly).
    monkeypatch.setenv(env_vars.CONTEXT_DIR, str(outside))
    DataDir._instances = None

    # Old helpers rebuilt App(app_dir_path) and inherited CONTEXT_DIR / cwd context.
    with pytest.raises(ValueError, match=r'\.stoobly.*does not exist'):
      App(str(app_dir_path)).valid

    # Passing the command-resolved App keeps --context-dir-path.
    app = App(str(app_dir_path), context_dir_path=str(context_dir_path))
    hostnames = get_hostnames(app, service=(), workflow=())

    assert app.context_dir_path == str(context_dir_path)
    assert any(hostname == 'api.example.com' for hostname in hostnames)


class TestScaffoldWorkflowShowContext:
  """workflow show prints the context dir saved by workflow up"""

  def _create_app(self, runner: CliRunner, app_dir_path: pathlib.Path, runtime: str):
    _prepare_app_dir(app_dir_path)
    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--runtime', runtime,
      '--quiet',
      'test-app',
    ])
    assert result.exit_code == 0, result.output
    return WorkflowNamespace(App(str(app_dir_path)), 'record')

  def _show(self, runner: CliRunner, app_dir_path: pathlib.Path):
    result = runner.invoke(scaffold, ['workflow', 'show', '--app-dir-path', str(app_dir_path), 'record'])
    assert result.exit_code == 0, result.output
    return result.output

  def test_local_shows_context(self, runner: CliRunner, tmp_path):
    workflow_namespace = self._create_app(runner, tmp_path, 'local')
    with open(workflow_namespace.pid_file_path('record'), 'w') as f:
      f.write(str(os.getpid()))
    workflow_namespace.write_context_file('record', '/path/to/context')

    output = self._show(runner, tmp_path)

    assert "Context     /path/to/context" in output

  def test_local_shows_unknown_context_when_not_saved(self, runner: CliRunner, tmp_path):
    workflow_namespace = self._create_app(runner, tmp_path, 'local')
    with open(workflow_namespace.pid_file_path('record'), 'w') as f:
      f.write(str(os.getpid()))

    output = self._show(runner, tmp_path)

    assert "Context     unknown" in output

  def test_docker_shows_context(self, runner: CliRunner, tmp_path, monkeypatch):
    import stoobly_agent.app.cli.scaffold_cli as scaffold_cli
    monkeypatch.setattr(scaffold_cli, '__is_docker_workflow_running', lambda namespace: True)

    workflow_namespace = self._create_app(runner, tmp_path, 'docker')
    with open(workflow_namespace.timestamp_file_path('record'), 'w') as f:
      f.write('0')
    workflow_namespace.write_context_file('record', '/path/to/context')

    output = self._show(runner, tmp_path)

    assert "Context     /path/to/context" in output
    assert "Runtime     docker" in output

  def test_context_file_round_trip(self, runner: CliRunner, tmp_path):
    workflow_namespace = self._create_app(runner, tmp_path, 'local')

    assert workflow_namespace.read_context_file('record') is None

    workflow_namespace.write_context_file('record', '/path/to/context')
    assert workflow_namespace.read_context_file('record') == '/path/to/context'

    workflow_namespace.remove_context_file('record')
    assert workflow_namespace.read_context_file('record') is None

  def test_up_script_quotes_context_paths(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'my app'
    app_dir_path.mkdir()
    workflow_namespace = self._create_app(runner, app_dir_path, 'local')
    script_path = tmp_path / 'run.sh'

    result = runner.invoke(scaffold, [
      'workflow', 'up',
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(app_dir_path),
      '--dry-run',
      '--script-path', str(script_path),
      'record',
    ])
    assert result.exit_code == 0, result.output

    context_file_path = workflow_namespace.context_file_path('record')
    assert f"echo '{app_dir_path}' > '{context_file_path}'" in script_path.read_text()

  def test_down_script_quotes_context_paths(self, runner: CliRunner, tmp_path):
    app_dir_path = tmp_path / 'my app'
    app_dir_path.mkdir()
    workflow_namespace = self._create_app(runner, app_dir_path, 'local')
    with open(workflow_namespace.pid_file_path('record'), 'w') as f:
      f.write(str(os.getpid()))
    script_path = tmp_path / 'run.sh'

    result = runner.invoke(scaffold, [
      'workflow', 'down',
      '--app-dir-path', str(app_dir_path),
      '--context-dir-path', str(app_dir_path),
      '--dry-run',
      '--script-path', str(script_path),
      'record',
    ])
    assert result.exit_code == 0, result.output

    script = script_path.read_text()
    assert f"rm -f '{workflow_namespace.pid_file_path('record')}'" in script
    assert f"rm -f '{workflow_namespace.context_file_path('record')}'" in script

  def test_local_up_removes_stale_context_file(self, runner: CliRunner, tmp_path):
    import subprocess
    from stoobly_agent.app.cli.scaffold.local.workflow.run_command import LocalWorkflowRunCommand

    workflow_namespace = self._create_app(runner, tmp_path, 'local')
    process = subprocess.Popen(['true'])
    process.wait()
    with open(workflow_namespace.pid_file_path('record'), 'w') as f:
      f.write(str(process.pid))
    workflow_namespace.write_context_file('record', '/path/to/context')

    command = LocalWorkflowRunCommand(workflow_namespace.app, workflow_name='record', workflow_namespace=workflow_namespace)
    command._LocalWorkflowRunCommand__iterate_active_workflows(handle_stale=command._LocalWorkflowRunCommand__handle_up_stale)

    assert not os.path.exists(workflow_namespace.pid_file_path('record'))
    assert not os.path.exists(workflow_namespace.context_file_path('record'))

  def test_docker_up_writes_and_down_removes_context_file(self, runner: CliRunner, tmp_path):
    from stoobly_agent.app.cli.scaffold.docker.workflow.run_command import DockerWorkflowRunCommand

    workflow_namespace = self._create_app(runner, tmp_path, 'docker')
    app = App(str(tmp_path), context_dir_path=str(tmp_path))
    command = DockerWorkflowRunCommand(app, workflow_name='record', workflow_namespace=workflow_namespace)

    command._DockerWorkflowRunCommand__create_timestamp_file()
    assert workflow_namespace.read_context_file('record') == str(tmp_path)

    command._DockerWorkflowRunCommand__release()
    assert not os.path.exists(workflow_namespace.timestamp_file_path('record'))
    assert not os.path.exists(workflow_namespace.context_file_path('record'))

  def test_context_file_write_failure_does_not_abort_up(self, runner: CliRunner, tmp_path):
    from stoobly_agent.app.cli.scaffold.docker.workflow.run_command import DockerWorkflowRunCommand
    from stoobly_agent.app.cli.scaffold.local.workflow.run_command import LocalWorkflowRunCommand

    workflow_namespace = self._create_app(runner, tmp_path, 'docker')
    # A directory at the context file path makes the write fail
    os.makedirs(workflow_namespace.context_file_path('record'))
    app = App(str(tmp_path), context_dir_path=str(tmp_path))

    docker_command = DockerWorkflowRunCommand(app, workflow_name='record', workflow_namespace=workflow_namespace)
    docker_command._DockerWorkflowRunCommand__create_timestamp_file()
    assert os.path.exists(workflow_namespace.timestamp_file_path('record'))

    local_command = LocalWorkflowRunCommand(app, workflow_name='record', workflow_namespace=workflow_namespace)
    local_command._LocalWorkflowRunCommand__create_pid_file(os.getpid())
    assert os.path.exists(workflow_namespace.pid_file_path('record'))

    assert workflow_namespace.read_context_file('record') is None
