import os

import pytest
import yaml
from click.testing import CliRunner

from stoobly_agent import COMMAND
from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.config.data_dir import DATA_DIR_NAME, DataDir
from stoobly_agent.test.test_helper import reset


def _scaffold_path(app_dir: str) -> str:
  return os.path.join(app_dir, DATA_DIR_NAME, 'scaffold.yml')


def _read_scaffold(path: str) -> dict:
  with open(path) as fp:
    return yaml.safe_load(fp)


def _assert_scaffold_yml_updated_message(output: str, scaffold_path: str):
  relative_path = os.path.relpath(scaffold_path)
  expected = (
    f"Updated {relative_path}, run `{COMMAND} scaffold apply {relative_path}` "
    "to apply the changes"
  )
  assert expected in output


def _create_app(runner: CliRunner, app_dir: str, *extra_args):
  os.makedirs(app_dir, exist_ok=True)
  os.makedirs(os.path.join(app_dir, DATA_DIR_NAME), exist_ok=True)
  docker_socket_path = os.path.join(app_dir, 'docker.sock')
  if not os.path.exists(docker_socket_path):
    open(docker_socket_path, 'a').close()
  result = runner.invoke(scaffold, [
    'app', 'create',
    '--app-dir-path', app_dir,
    '--docker-socket-path', docker_socket_path,
    '--quiet',
    *extra_args,
    'test-app',
  ])
  assert result.exit_code == 0, result.output
  return result


def _create_service(runner: CliRunner, app_dir: str, service_name: str, *extra_args):
  result = runner.invoke(scaffold, [
    'service', 'create',
    '--app-dir-path', app_dir,
    '--quiet',
    *extra_args,
    service_name,
  ])
  assert result.exit_code == 0, result.output
  return result


def _apply_scaffold(runner: CliRunner, scaffold_path: str):
  result = runner.invoke(scaffold, ['apply', scaffold_path])
  assert result.exit_code == 0, result.output
  return result


class TestScaffoldSaveCli:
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
  def app_dir(self, tmp_path):
    return os.path.join(str(tmp_path), 'test-app')

  def test_app_create_saves_by_default(self, runner: CliRunner, app_dir: str):
    scaffold_path = _scaffold_path(app_dir)
    assert not os.path.exists(scaffold_path)

    result = _create_app(runner, app_dir)
    assert os.path.exists(scaffold_path)
    _assert_scaffold_yml_updated_message(result.output, scaffold_path)
    assert not os.path.exists(os.path.join(app_dir, DATA_DIR_NAME, 'services'))

    data = _read_scaffold(scaffold_path)
    assert data['version'] == 1
    assert len(data['commands']) == 1
    step = data['commands'][0]
    assert step['resource'] == 'app'
    assert step['action'] == 'create'
    assert step['options']['app_name'] == 'test-app'
    # Paths are stored relative to scaffold.yml (under .stoobly/).
    assert step['options']['app_dir_path'] == '..'
    assert step['options']['docker_socket_path'] == '../docker.sock'
    assert 'apply' not in step['options']
    assert 'save' not in step['options']

  def test_app_create_saves_cwd_relative_paths_relative_to_scaffold_yml(
    self, runner: CliRunner, tmp_path, monkeypatch
  ):
    """Typed cwd-relative paths must be rewritten relative to .stoobly/ (#965/#992)."""
    project = tmp_path / 'project'
    app_dir = project / 'my-project'
    context_dir = project / 'apps' / 'web'
    project.mkdir()
    app_dir.mkdir()
    context_dir.mkdir(parents=True)
    os.makedirs(app_dir / DATA_DIR_NAME, exist_ok=True)
    (app_dir / 'docker.sock').touch()

    monkeypatch.chdir(project)
    DataDir.handle_chdir()

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--app-dir-path', 'my-project',
      '--context-dir-path', 'apps/web',
      '--docker-socket-path', 'my-project/docker.sock',
      '--quiet',
      'test-app',
    ])
    assert result.exit_code == 0, result.output

    scaffold_path = _scaffold_path(str(app_dir))
    data = _read_scaffold(scaffold_path)
    step = data['commands'][0]
    assert step['options']['app_dir_path'] == '..'
    assert step['options']['context_dir_path'] == ['../../apps/web']
    assert step['options']['docker_socket_path'] == '../docker.sock'

    # Apply from the saved file must resolve against .stoobly/, not recreate under it.
    apply_result = runner.invoke(scaffold, ['apply', scaffold_path])
    assert apply_result.exit_code == 0, apply_result.output
    assert os.path.isdir(os.path.join(str(app_dir), DATA_DIR_NAME, 'services'))
    assert not os.path.exists(os.path.join(str(app_dir), DATA_DIR_NAME, 'my-project'))
    assert not os.path.exists(os.path.join(str(app_dir), DATA_DIR_NAME, 'apps'))

  def test_app_create_rerun_keeps_options_not_passed(self, runner: CliRunner, app_dir: str, tmp_path):
    """Re-running app create to switch runtime must not drop or reset saved options (#964)."""
    context_dir = tmp_path / 'context'
    context_dir.mkdir()
    _create_app(
      runner, app_dir,
      '--context-dir-path', str(context_dir),
      '--env', 'FOO=bar',
      '--plugin', 'playwright',
      '--proxy-port', '9090',
    )
    _create_app(runner, app_dir, '--runtime', 'docker')

    data = _read_scaffold(_scaffold_path(app_dir))
    assert len(data['commands']) == 1
    options = data['commands'][0]['options']
    assert options['runtime'] == 'docker'
    assert options['context_dir_path'] == ['../../context']
    assert options['env'] == ['FOO=bar']
    assert options['plugin'] == ['playwright']
    assert options['proxy_port'] == 9090
    assert options['ui_port'] == 4200

  def test_app_create_rerun_validates_saved_docker_socket_path(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir)
    result = runner.invoke(scaffold, [
      'app', 'create', '--app-dir-path', app_dir, '--runtime', 'docker', '--quiet', 'test-app',
    ])
    assert result.exit_code == 0, result.output

    options = _read_scaffold(_scaffold_path(app_dir))['commands'][0]['options']
    assert options['runtime'] == 'docker'
    assert options['docker_socket_path'] == '../docker.sock'

  def test_app_create_rerun_rejects_local_with_saved_reverse_proxy(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir, '--runtime', 'docker', '--proxy-mode', 'reverse')
    result = runner.invoke(scaffold, [
      'app', 'create', '--app-dir-path', app_dir, '--runtime', 'local', '--quiet', 'test-app',
    ])
    assert result.exit_code == 1
    assert 'Reverse proxy mode is only supported for docker runtime' in result.output
    assert 'pass --proxy-mode forward' in result.output

    options = _read_scaffold(_scaffold_path(app_dir))['commands'][0]['options']
    assert options['runtime'] == 'docker'

  def test_app_create_without_scaffold_yml_keeps_applied_options(self, runner: CliRunner, app_dir: str):
    """Apps with no scaffold.yml must keep their applied options on re-run (#1027)."""
    _create_app(
      runner, app_dir,
      '--apply',
      '--plugin', 'playwright',
      '--proxy-mode', 'reverse',
      '--runtime', 'docker',
    )
    assert not os.path.exists(_scaffold_path(app_dir))

    result = runner.invoke(scaffold, [
      'app', 'create', '--app-dir-path', app_dir, '--proxy-port', '7070', '--quiet', 'test-app',
    ])
    assert result.exit_code == 0, result.output

    options = _read_scaffold(_scaffold_path(app_dir))['commands'][0]['options']
    assert options['docker_socket_path'] == '../docker.sock'
    assert options['plugin'] == ['playwright']
    assert options['proxy_mode'] == 'reverse'
    assert options['proxy_port'] == 7070
    assert options['runtime'] == 'docker'
    assert options['ui_port'] == 4200

  def test_app_create_without_scaffold_yml_keeps_context_services(
    self, runner: CliRunner, app_dir: str, tmp_path
  ):
    """Re-running app create and applying must not empty a context dir's service list (#1027)."""
    context_dir = tmp_path / 'context'
    context_dir.mkdir()
    _create_app(runner, app_dir, '--apply', '--context-dir-path', str(context_dir))
    _create_service(
      runner, app_dir, 'api', '--apply', '--context-dir-path', str(context_dir),
      '--hostname', 'api.example.com', '--scheme', 'http', '--port', '80',
    )

    _create_app(runner, app_dir, '--proxy-port', '7070')
    _apply_scaffold(runner, _scaffold_path(app_dir))

    config = _read_scaffold(str(context_dir / DATA_DIR_NAME / '.config.yml'))
    assert config['scaffold']['services'] == ['api']

  def test_app_create_missing_applied_socket_says_to_pass_option(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir, '--apply', '--runtime', 'docker')
    os.remove(os.path.join(app_dir, 'docker.sock'))
    result = runner.invoke(scaffold, [
      'app', 'create', '--app-dir-path', app_dir, '--proxy-port', '7070', '--quiet', 'test-app',
    ])
    assert result.exit_code == 1
    assert "saved in the app's current config, pass --docker-socket-path" in result.output

  def test_app_create_saved_socket_outside_project_works_in_deeper_clone(self, runner: CliRunner, tmp_path):
    """A host socket path must not be saved relative to scaffold.yml (#1006)."""
    import shutil

    socket = tmp_path / 'docker.sock'
    socket.touch()
    app_dir = tmp_path / 'app'
    os.makedirs(app_dir / DATA_DIR_NAME)
    result = runner.invoke(scaffold, [
      'app', 'create', '--app-dir-path', str(app_dir), '--docker-socket-path', str(socket),
      '--quiet', 'test-app',
    ])
    assert result.exit_code == 0, result.output
    assert _read_scaffold(_scaffold_path(str(app_dir)))['commands'][0]['options']['docker_socket_path'] == str(socket)

    # A teammate's clone sits deeper in their file tree
    clone_dir = tmp_path / 'a' / 'b' / 'app'
    shutil.copytree(str(app_dir), str(clone_dir))
    result = runner.invoke(scaffold, [
      'app', 'create', '--app-dir-path', str(clone_dir), '--runtime', 'docker', '--quiet', 'test-app',
    ])
    assert result.exit_code == 0, result.output

    options = _read_scaffold(_scaffold_path(str(clone_dir)))['commands'][0]['options']
    assert options['runtime'] == 'docker'
    assert options['docker_socket_path'] == str(socket)

  def test_app_create_missing_saved_socket_says_to_pass_option(self, runner: CliRunner, app_dir: str):
    """A saved socket from another machine can be missing; say how to fix it."""
    _create_app(runner, app_dir)
    os.remove(os.path.join(app_dir, 'docker.sock'))
    result = runner.invoke(scaffold, [
      'app', 'create', '--app-dir-path', app_dir, '--runtime', 'docker', '--quiet', 'test-app',
    ])
    assert result.exit_code == 1
    assert 'pass --docker-socket-path to set the socket on this machine' in result.output

  def test_app_create_does_not_save_quiet(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir)
    assert 'quiet' not in _read_scaffold(_scaffold_path(app_dir))['commands'][0]['options']

  def test_app_create_rerun_overwrites_options_passed(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir, '--plugin', 'playwright', '--proxy-port', '9090', '--env', 'FOO=bar')
    _create_app(runner, app_dir, '--plugin', 'cypress', '--proxy-port', '7070')

    options = _read_scaffold(_scaffold_path(app_dir))['commands'][0]['options']
    assert options['plugin'] == ['cypress']
    assert options['proxy_port'] == 7070
    assert options['env'] == ['FOO=bar']
    assert options['runtime'] == 'local'

  def test_app_create_apply_creates_without_save(self, runner: CliRunner, app_dir: str):
    scaffold_path = _scaffold_path(app_dir)

    result = _create_app(runner, app_dir, '--apply')
    assert os.path.exists(os.path.join(app_dir, DATA_DIR_NAME, 'services'))
    assert not os.path.exists(scaffold_path)
    assert 'Updated' not in result.output or 'scaffold.yml' not in result.output

  def test_service_create_saves_by_default(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir, '--apply')
    scaffold_path = _scaffold_path(app_dir)
    assert not os.path.exists(scaffold_path)

    result = _create_service(
      runner, app_dir, 'api',
      '--hostname', 'api.example.com',
      '--scheme', 'https',
      '--port', '443',
    )
    _assert_scaffold_yml_updated_message(result.output, scaffold_path)
    assert not os.path.exists(os.path.join(app_dir, DATA_DIR_NAME, 'services', 'api'))

    data = _read_scaffold(scaffold_path)
    assert len(data['commands']) == 1
    step = data['commands'][0]
    assert step['resource'] == 'service'
    assert step['action'] == 'create'
    assert step['options']['service_name'] == 'api'
    assert step['options']['hostname'] == 'api.example.com'
    assert 'apply' not in step['options']

  def test_service_create_saves_without_applied_scaffold(self, runner: CliRunner, app_dir: str):
    # Declare-only app create leaves no services/.config.yml; service create must
    # still pin scaffold.yml to app_dir instead of falling back to cwd data dir.
    _create_app(runner, app_dir)
    scaffold_path = _scaffold_path(app_dir)
    services_path = os.path.join(app_dir, DATA_DIR_NAME, 'services')
    assert os.path.exists(scaffold_path)
    assert not os.path.exists(services_path)

    result = _create_service(
      runner, app_dir, 'api',
      '--hostname', 'api.example.com',
      '--scheme', 'https',
      '--port', '443',
    )
    _assert_scaffold_yml_updated_message(result.output, scaffold_path)
    assert not os.path.exists(services_path)

    data = _read_scaffold(scaffold_path)
    assert len(data['commands']) == 2
    step = data['commands'][1]
    assert step['resource'] == 'service'
    assert step['action'] == 'create'
    assert step['options']['service_name'] == 'api'
    assert step['options']['hostname'] == 'api.example.com'

  def test_service_create_apply_creates_without_save(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir, '--apply')
    scaffold_path = _scaffold_path(app_dir)

    _create_service(
      runner, app_dir, 'api',
      '--hostname', 'api.example.com',
      '--scheme', 'https',
      '--port', '443',
      '--apply',
    )
    assert os.path.exists(os.path.join(app_dir, DATA_DIR_NAME, 'services', 'api'))
    assert not os.path.exists(scaffold_path)

  def test_service_update_rewrites_existing_absolute_paths(
    self, runner: CliRunner, app_dir: str, monkeypatch
  ):
    """Update must relativize absolute paths already on the create step (#992).

    When --app-dir-path is omitted, it is absent from the update patch; without
    post-merge absolute normalization those paths would remain absolute.
    """
    _create_app(runner, app_dir, '--apply')
    _create_service(
      runner, app_dir, 'api',
      '--hostname', 'api.example.com',
      '--scheme', 'https',
      '--port', '443',
      '--apply',
    )
    scaffold_path = _scaffold_path(app_dir)
    with open(scaffold_path, 'w') as fp:
      yaml.safe_dump({
        'version': 1,
        'commands': [{
          'resource': 'service',
          'action': 'create',
          'options': {
            'service_name': 'api',
            'app_dir_path': app_dir,
            'hostname': 'api.example.com',
            'port': 443,
          },
        }],
      }, fp, default_flow_style=False, sort_keys=False)

    monkeypatch.chdir(app_dir)
    DataDir.handle_chdir()

    result = runner.invoke(scaffold, [
      'service', 'update',
      '--port', '8443',
      'api',
    ])
    assert result.exit_code == 0, result.output

    data = _read_scaffold(scaffold_path)
    step = data['commands'][0]
    assert step['options']['port'] == 8443
    assert step['options']['app_dir_path'] == '..'
    assert not os.path.isabs(step['options']['app_dir_path'])

  def test_service_update_rewrites_tilde_paths_on_all_commands(
    self, runner: CliRunner, tmp_path, monkeypatch
  ):
    """Home-relative ~/ paths on sibling steps must rewrite on any update write."""
    home = tmp_path / 'home'
    app_dir = home / 'github' / 'scaffold' / '2.8.0-rc'
    context_dir = app_dir / 'apps' / 'app-1'
    services = app_dir / DATA_DIR_NAME / 'services'
    google = services / 'google'
    google.mkdir(parents=True)
    context_dir.mkdir(parents=True)
    (services / '.config.yml').write_text('uid: test\n')
    (google / '.config.yml').write_text('hostname: www.google.com\nport: 443\n')

    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setattr(
      os.path,
      'expanduser',
      lambda path: path.replace('~', str(home), 1) if path.startswith('~') else path,
    )

    tilde_app = '~/github/scaffold/2.8.0-rc'
    tilde_ctx = '~/github/scaffold/2.8.0-rc/apps/app-1'
    scaffold_path = _scaffold_path(str(app_dir))
    with open(scaffold_path, 'w') as fp:
      yaml.safe_dump({
        'version': 1,
        'commands': [
          {
            'resource': 'app',
            'action': 'create',
            'options': {
              'app_name': '2.8.0-rc',
              'app_dir_path': tilde_app,
              'context_dir_path': [tilde_ctx],
            },
          },
          {
            'resource': 'service',
            'action': 'create',
            'options': {
              'service_name': 'dashboard',
              'app_dir_path': tilde_app,
              'context_dir_path': [tilde_ctx],
              'hostname': 'local.stoobly.com',
              'port': 80,
            },
          },
          {
            'resource': 'service',
            'action': 'create',
            'options': {
              'service_name': 'google',
              'app_dir_path': tilde_app,
              'context_dir_path': [tilde_ctx],
              'hostname': 'www.google.com',
              'port': 443,
            },
          },
        ],
      }, fp, default_flow_style=False, sort_keys=False)

    monkeypatch.chdir(app_dir)
    DataDir._instances = None
    DataDir.handle_chdir()

    result = runner.invoke(scaffold, [
      'service', 'update',
      '--port', '8443',
      'google',
    ])
    assert result.exit_code == 0, result.output

    data = _read_scaffold(scaffold_path)
    assert len(data['commands']) == 3
    for step in data['commands']:
      options = step['options']
      assert options['app_dir_path'] == '..'
      assert options['context_dir_path'] == ['../apps/app-1']
      assert not str(options['app_dir_path']).startswith('~')
      for ctx in options['context_dir_path']:
        assert not str(ctx).startswith('~')
        assert not os.path.isabs(ctx)
    google_step = next(
      step for step in data['commands']
      if step['options'].get('service_name') == 'google'
    )
    assert google_step['options']['port'] == 8443

  def test_service_update_merges_into_create(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir, '--apply')
    _create_service(
      runner, app_dir, 'api',
      '--hostname', 'api.example.com',
      '--scheme', 'https',
      '--port', '443',
    )
    scaffold_path = _scaffold_path(app_dir)
    _apply_scaffold(runner, scaffold_path)

    result = runner.invoke(scaffold, [
      'service', 'update',
      '--app-dir-path', app_dir,
      '--port', '8443',
      'api',
    ])
    assert result.exit_code == 0, result.output
    # service update always applies on disk; still reports scaffold.yml update
    assert f'Updated {scaffold_path}' in result.output or os.path.relpath(scaffold_path) in result.output

    data = _read_scaffold(scaffold_path)
    assert len(data['commands']) == 1
    step = data['commands'][0]
    assert step['resource'] == 'service'
    assert step['action'] == 'create'
    assert step['options']['service_name'] == 'api'
    assert step['options']['hostname'] == 'api.example.com'
    assert step['options']['scheme'] == 'https'
    assert step['options']['port'] == 8443
    assert 'apply' not in step['options']
    assert 'service_path' not in step['options']
    assert 'name' not in step['options']

  def test_service_update_without_create_appends_create(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir, '--apply')
    _create_service(
      runner, app_dir, 'api',
      '--hostname', 'api.example.com',
      '--scheme', 'https',
      '--port', '443',
      '--apply',
    )
    scaffold_path = _scaffold_path(app_dir)
    assert not os.path.exists(scaffold_path)

    result = runner.invoke(scaffold, [
      'service', 'update',
      '--app-dir-path', app_dir,
      '--port', '8443',
      'api',
    ])
    assert result.exit_code == 0, result.output
    assert os.path.exists(scaffold_path)

    data = _read_scaffold(scaffold_path)
    assert len(data['commands']) == 1
    step = data['commands'][0]
    assert step['resource'] == 'service'
    assert step['action'] == 'create'
    assert step['options']['service_name'] == 'api'
    assert step['options']['port'] == 8443

  def test_service_update_rename_updates_create_name(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir, '--apply')
    _create_service(
      runner, app_dir, 'api',
      '--hostname', 'api.example.com',
      '--scheme', 'https',
      '--port', '443',
    )
    scaffold_path = _scaffold_path(app_dir)
    _apply_scaffold(runner, scaffold_path)

    result = runner.invoke(scaffold, [
      'service', 'update',
      '--app-dir-path', app_dir,
      '--name', 'api-v2',
      'api',
    ])
    assert result.exit_code == 0, result.output

    data = _read_scaffold(scaffold_path)
    assert len(data['commands']) == 1
    step = data['commands'][0]
    assert step['action'] == 'create'
    assert step['options']['service_name'] == 'api-v2'
    assert step['options']['hostname'] == 'api.example.com'
    assert 'name' not in step['options']

  def test_service_delete_removes_matching_create(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir, '--apply')
    _create_service(
      runner, app_dir, 'api',
      '--hostname', 'api.example.com',
      '--scheme', 'https',
      '--port', '443',
    )
    scaffold_path = _scaffold_path(app_dir)
    _apply_scaffold(runner, scaffold_path)

    result = runner.invoke(scaffold, [
      'service', 'delete',
      '--app-dir-path', app_dir,
      'api',
    ])
    assert result.exit_code == 0, result.output
    assert f'Updated {scaffold_path}' in result.output or os.path.relpath(scaffold_path) in result.output
    assert not os.path.exists(os.path.join(app_dir, DATA_DIR_NAME, 'services', 'api'))

    data = _read_scaffold(scaffold_path)
    assert data['commands'] == []

  def test_workflow_create_saves_by_default(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir, '--apply')
    scaffold_path = _scaffold_path(app_dir)

    result = runner.invoke(scaffold, [
      'workflow', 'create',
      '--app-dir-path', app_dir,
      '--service', 'api',
      '--template', 'mock',
      '--quiet',
      'ci',
    ])
    assert result.exit_code == 0, result.output

    data = _read_scaffold(scaffold_path)
    assert len(data['commands']) == 1
    step = data['commands'][0]
    assert step['resource'] == 'workflow'
    assert step['action'] == 'create'
    assert step['options']['workflow_name'] == 'ci'
    assert step['options']['template'] == 'mock'
    assert step['options']['service'] == ['api']
    assert 'apply' not in step['options']

  def test_workflow_create_saves_without_applied_scaffold(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir)
    scaffold_path = _scaffold_path(app_dir)
    services_path = os.path.join(app_dir, DATA_DIR_NAME, 'services')
    assert os.path.exists(scaffold_path)
    assert not os.path.exists(services_path)

    result = runner.invoke(scaffold, [
      'workflow', 'create',
      '--app-dir-path', app_dir,
      '--service', 'api',
      '--template', 'mock',
      '--quiet',
      'ci',
    ])
    assert result.exit_code == 0, result.output
    assert not os.path.exists(services_path)

    data = _read_scaffold(scaffold_path)
    assert len(data['commands']) == 2
    step = data['commands'][1]
    assert step['resource'] == 'workflow'
    assert step['action'] == 'create'
    assert step['options']['workflow_name'] == 'ci'
    assert step['options']['template'] == 'mock'
    assert step['options']['service'] == ['api']

  @pytest.mark.parametrize('runtime', ['local', 'docker'])
  def test_workflow_copy_saves_by_default(self, runner: CliRunner, app_dir: str, runtime: str):
    _create_app(runner, app_dir, '--apply', '--runtime', runtime)
    _create_service(
      runner, app_dir, 'api', '--apply',
      '--hostname', 'api.example.com',
      '--scheme', 'http',
      '--port', '80',
    )
    scaffold_path = _scaffold_path(app_dir)

    result = runner.invoke(scaffold, [
      'workflow', 'copy',
      '--app-dir-path', app_dir,
      '--service', 'api',
      'record',
      'staging',
    ])
    assert result.exit_code == 0, result.output

    services_path = os.path.join(app_dir, DATA_DIR_NAME, 'services', 'api')
    assert sorted(os.listdir(os.path.join(services_path, 'staging'))) == \
      sorted(os.listdir(os.path.join(services_path, 'record')))

    compose_path = os.path.join(services_path, 'staging', '.docker-compose.yml')
    if runtime == 'docker':
      with open(os.path.join(services_path, 'record', '.docker-compose.yml'), 'rb') as src, \
          open(compose_path, 'rb') as dest:
        assert dest.read() == src.read()
    else:
      assert not os.path.exists(compose_path)

    data = _read_scaffold(scaffold_path)
    assert len(data['commands']) == 1
    step = data['commands'][0]
    assert step['resource'] == 'workflow'
    assert step['action'] == 'copy'
    assert step['options']['workflow_name'] == 'record'
    assert step['options']['destination_workflow_name'] == 'staging'
    assert step['options']['service'] == ['api']

  def test_workflow_copy_keeps_compose_file_unchanged(self, runner: CliRunner, app_dir: str):
    # The source name "base" also appears in the compose file's base file and
    # service names, which must not be rewritten.
    _create_app(runner, app_dir, '--apply', '--runtime', 'docker')
    _create_service(
      runner, app_dir, 'api', '--apply',
      '--hostname', 'api.example.com',
      '--scheme', 'http',
      '--port', '80',
    )
    result = runner.invoke(scaffold, [
      'workflow', 'create',
      '--app-dir-path', app_dir,
      '--service', 'api',
      '--template', 'mock',
      '--apply',
      '--quiet',
      'base',
    ])
    assert result.exit_code == 0, result.output

    services_path = os.path.join(app_dir, DATA_DIR_NAME, 'services', 'api')
    with open(os.path.join(services_path, 'base', '.docker-compose.yml'), 'rb') as fp:
      source = fp.read()
    assert b'.docker-compose.base.yml' in source

    result = runner.invoke(scaffold, [
      'workflow', 'copy',
      '--app-dir-path', app_dir,
      '--service', 'api',
      'base',
      'qa',
    ])
    assert result.exit_code == 0, result.output

    with open(os.path.join(services_path, 'qa', '.docker-compose.yml'), 'rb') as fp:
      assert fp.read() == source

  def test_service_create_upserts_same_name(self, runner: CliRunner, app_dir: str):
    _create_app(runner, app_dir, '--apply')
    scaffold_path = _scaffold_path(app_dir)

    _create_service(
      runner, app_dir, 'api',
      '--hostname', 'api.example.com',
      '--scheme', 'https',
      '--port', '443',
    )
    result = _create_service(
      runner, app_dir, 'api',
      '--hostname', 'api.updated.com',
      '--scheme', 'https',
      '--port', '8443',
    )
    assert result.exit_code == 0, result.output

    data = _read_scaffold(scaffold_path)
    assert len(data['commands']) == 1
    step = data['commands'][0]
    assert step['resource'] == 'service'
    assert step['action'] == 'create'
    assert step['options']['service_name'] == 'api'
    assert step['options']['hostname'] == 'api.updated.com'
    assert step['options']['port'] == 8443

  def test_scaffold_apply_does_not_reappend(self, runner: CliRunner, tmp_path):
    app_dir = os.path.join(str(tmp_path), 'apply-app')
    _create_app(runner, app_dir, '--apply')

    config_path = os.path.join(str(tmp_path), 'scaffold.yml')
    with open(config_path, 'w') as fp:
      yaml.safe_dump({
        'version': 1,
        'commands': [
          {
            'resource': 'service',
            'action': 'create',
            'options': {
              'service_name': 'api',
              'app_dir_path': app_dir,
              'hostname': 'api.example.com',
              'scheme': 'https',
              'port': 443,
              'quiet': True,
            },
          },
        ],
      }, fp, default_flow_style=False, sort_keys=False)

    before = _read_scaffold(config_path)
    result = runner.invoke(scaffold, ['apply', config_path])
    assert result.exit_code == 0, result.output

    after = _read_scaffold(config_path)
    assert after == before
    assert len(after['commands']) == 1

    app_scaffold = _scaffold_path(app_dir)
    assert not os.path.exists(app_scaffold)
