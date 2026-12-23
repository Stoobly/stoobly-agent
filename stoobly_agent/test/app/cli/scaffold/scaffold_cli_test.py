import logging
import os
import pathlib
import signal
import socket
import subprocess
import time

import pytest
import yaml
import json

from click.testing import CliRunner

from stoobly_agent.app.cli.scaffold.constants import CONFIG_FILE, DOTENV_FILE, SERVICES_NAMESPACE, STOOBLY_HOME_DIR
from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli.scaffold.docker_runtime import scaffold_namespace_path_for_runtime_check
from stoobly_agent.app.cli.scaffold.env import Env
from stoobly_agent.app.cli.scaffold.local.workflow import run_command as local_run_command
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


def _free_port() -> int:
  with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
    sock.bind(('127.0.0.1', 0))
    return sock.getsockname()[1]


def _wait_for_exit(pid: int, timeout: float = 10) -> bool:
  """Wait for an orphaned process to exit and be reaped by init."""
  deadline = time.monotonic() + timeout
  while time.monotonic() < deadline:
    try:
      os.kill(pid, 0)
    except ProcessLookupError:
      return True
    time.sleep(0.1)
  return False


class TestScaffoldWorkflowUpStartup:
  """Local runtime `workflow up` must not report success when the detached process cannot start."""

  @pytest.fixture(autouse=True)
  def reset_run_command_logger(self):
    # Logger binds its StreamHandler to the first CliRunner's captured stderr, drop it so each test captures its own
    logging.getLogger(local_run_command.LOG_ID).handlers.clear()
    Logger._instances.pop(local_run_command.LOG_ID, None)

  @pytest.fixture
  def ports(self):
    return _free_port(), _free_port()

  @pytest.fixture
  def local_app_dir(self, runner: CliRunner, tmp_path, ports):
    proxy_port, ui_port = ports
    _prepare_app_dir(tmp_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--docker-socket-path', str(tmp_path / 'docker.sock'),
      '--app-dir-path', str(tmp_path),
      '--proxy-port', str(proxy_port),
      '--ui-port', str(ui_port),
      '--runtime', 'local',
      '--quiet',
      'test-app',
    ])
    assert result.exit_code == 0, result.output

    _create_service(runner, tmp_path, 'my-service')
    return tmp_path

  @pytest.fixture
  def run_commands(self, monkeypatch):
    """Stub process execution; `stoobly-agent run --detached` prints the pid stored in `detached_pid`."""
    state = { 'detached_pid': None, 'runs': [] }

    def fake_exec_command(self, command, **kwargs):
      if command[:2] == ['stoobly-agent', 'run']:
        state['runs'].append(command)
        return subprocess.CompletedProcess(command, 0, stdout=f"{state['detached_pid']}\n", stderr='')
      return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(local_run_command.LocalWorkflowRunCommand, 'exec_command', fake_exec_command)
    monkeypatch.setattr(local_run_command, 'STARTUP_POLL_INTERVAL', 0.01)
    return state

  def _up(self, runner: CliRunner, app_dir_path: pathlib.Path, *args):
    return runner.invoke(scaffold, [
      'workflow', 'up',
      '--app-dir-path', str(app_dir_path),
      '--ca-certs-install-confirm', 'n',
      *args,
      'record',
    ])

  def _pid_file_path(self, app_dir_path: pathlib.Path, namespace: str = 'record') -> str:
    return WorkflowNamespace(App(str(app_dir_path)), namespace, mkdir=False).pid_file_path('record')

  def test_fails_when_proxy_port_in_use(self, runner: CliRunner, local_app_dir, ports, run_commands):
    proxy_port, _ = ports

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other:
      other.bind(('127.0.0.1', proxy_port))
      other.listen()

      result = self._up(runner, local_app_dir, '--namespace', 'alt')

    assert result.exit_code == 1, result.output
    assert f"Proxy port {proxy_port} is already in use" in result.output
    # The fixture app is created with --apply, so it has no scaffold.yml
    scaffold_file_path = App(str(local_app_dir)).app_data_dir.scaffold_file_path
    assert not os.path.exists(scaffold_file_path)
    assert (
      f"run `stoobly-agent scaffold app create --app-dir-path {local_app_dir} --proxy-port <port> --ui-port <port> test-app`"
      f" and then `stoobly-agent scaffold apply {scaffold_file_path}`"
    ) in result.output
    assert '.config.yml' not in result.output
    assert 'Started record' not in result.output
    assert run_commands['runs'] == []
    assert not os.path.exists(self._pid_file_path(local_app_dir, 'alt'))

  def test_port_in_use_hint_points_to_scaffold_file(self, runner: CliRunner, local_app_dir, ports, run_commands):
    proxy_port, ui_port = ports

    # Without --apply, app create writes the app's scaffold.yml
    result = runner.invoke(scaffold, [
      'app', 'create',
      '--app-dir-path', str(local_app_dir),
      '--proxy-port', str(proxy_port),
      '--ui-port', str(ui_port),
      '--quiet',
      'test-app',
    ])
    assert result.exit_code == 0, result.output
    scaffold_file_path = App(str(local_app_dir)).app_data_dir.scaffold_file_path
    assert os.path.exists(scaffold_file_path)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other:
      other.bind(('127.0.0.1', ui_port))
      other.listen()

      result = self._up(runner, local_app_dir, '--namespace', 'alt')

    assert result.exit_code == 1, result.output
    assert f"UI port {ui_port} is already in use" in result.output
    assert f"change proxy_port/ui_port in {scaffold_file_path} and run `stoobly-agent scaffold apply {scaffold_file_path}`" in result.output
    assert '.config.yml' not in result.output
    assert run_commands['runs'] == []

  def test_fails_when_process_exits_during_startup(self, runner: CliRunner, local_app_dir, run_commands, monkeypatch):
    # Like `stoobly-agent run --detached`, orphan the process so it is reaped when it exits.
    # It outlives the old fixed 0.5s startup check, then dies before binding its ports.
    spawned = subprocess.run(['sh', '-c', 'sleep 1 >/dev/null 2>&1 & echo $!'], capture_output=True, text=True, check=True)
    pid = int(spawned.stdout.strip())
    run_commands['detached_pid'] = pid
    monkeypatch.setattr(local_run_command, 'is_port_listening', lambda port: False)

    log_file_path = WorkflowNamespace(App(str(local_app_dir)), 'record').log_file_path('record')
    with open(log_file_path, 'w') as fp:
      fp.write('Error logged during startup, exiting...\n')

    result = self._up(runner, local_app_dir)

    assert result.exit_code == 1, result.output
    assert f"exited during startup (PID: {pid})" in result.output
    assert 'Error logged during startup, exiting...' in result.output
    assert 'Started record' not in result.output
    assert len(run_commands['runs']) == 1
    assert not os.path.exists(self._pid_file_path(local_app_dir))

  def test_fails_and_stops_process_when_ports_never_listen(self, runner: CliRunner, local_app_dir, run_commands, monkeypatch):
    # An orphaned process that ignores SIGTERM, so stopping it needs the SIGKILL escalation
    spawned = subprocess.run(
      ['sh', '-c', '(trap "" TERM; exec sleep 30) >/dev/null 2>&1 & echo $!'],
      capture_output=True, text=True, check=True,
    )
    pid = int(spawned.stdout.strip())
    run_commands['detached_pid'] = pid
    monkeypatch.setattr(local_run_command, 'is_port_listening', lambda port: False)
    monkeypatch.setattr(local_run_command, 'STARTUP_TIMEOUT', 0.1)
    monkeypatch.setattr(local_run_command, 'STOP_GRACE_PERIOD', 0.2)

    signals_sent = []
    kill_process = local_run_command.LocalWorkflowRunCommand._kill_process
    def spy_kill_process(self, target_pid, signal_type):
      signals_sent.append(signal_type)
      return kill_process(self, target_pid, signal_type)
    monkeypatch.setattr(local_run_command.LocalWorkflowRunCommand, '_kill_process', spy_kill_process)

    try:
      result = self._up(runner, local_app_dir)

      assert result.exit_code == 1, result.output
      assert 'did not listen on ports' in result.output
      assert signals_sent == [signal.SIGTERM, signal.SIGKILL]
      assert _wait_for_exit(pid)
      assert not os.path.exists(self._pid_file_path(local_app_dir))
    finally:
      try:
        os.kill(pid, 9)
      except ProcessLookupError:
        pass

  def test_succeeds_once_process_is_listening(self, runner: CliRunner, local_app_dir, run_commands, monkeypatch):
    alive = subprocess.Popen(['sleep', '30'])
    run_commands['detached_pid'] = alive.pid
    # Ports are free before the run starts and listening once it has
    monkeypatch.setattr(local_run_command, 'is_port_listening', lambda port: bool(run_commands['runs']))

    try:
      result = self._up(runner, local_app_dir)

      assert result.exit_code == 0, result.output
      with open(self._pid_file_path(local_app_dir)) as fp:
        assert fp.read() == str(alive.pid)
    finally:
      alive.kill()
      alive.wait()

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

  def test_write_env_serializes_aliases_as_comma_separated(
    self, runner: CliRunner, tmp_path
  ):
    """SERVICE_EXTRA_HOSTS must be bash-sourcable for workflow .init mkcert."""
    app_dir_path = tmp_path / 'app'
    app_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--runtime', 'docker',
      '--proxy-mode', 'reverse',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--quiet',
      'test-app',
    ])
    assert result.exit_code == 0

    result = runner.invoke(scaffold, [
      'service', 'create',
      '--apply',
      '--app-dir-path', str(app_dir_path),
      '--hostname', 'www.google.com',
      '--scheme', 'https',
      '--port', '443',
      '--extra-host', 'google.com',
      '--extra-host', 'google.com:8443',
      '--quiet',
      'my-service',
    ])
    assert result.exit_code == 0, result.output

    command = WorkflowRunCommand(
      App(str(app_dir_path)), service_name='my-service', workflow_name='record'
    )
    env_vars = command.write_env()

    assert env_vars['SERVICE_EXTRA_HOSTS'] == 'google.com,google.com:8443'
    assert isinstance(env_vars['SERVICE_EXTRA_HOSTS'], str)
    assert Env(command.workflow_dotenv_path).read()['SERVICE_EXTRA_HOSTS'] == (
      'google.com,google.com:8443'
    )

  def test_services_mkcert_signs_alias_hostnames(
    self, runner: CliRunner, tmp_path, monkeypatch
  ):
    """Host-side mkcert must create alias joined.pem files for reverse proxies."""
    from stoobly_agent.app.cli import scaffold_cli as scaffold_cli_module
    from stoobly_agent.app.cli.scaffold.service import Service
    from stoobly_agent.app.cli.scaffold.service_config import ServiceConfig

    app_dir_path = tmp_path / 'app'
    app_dir_path.mkdir()
    _prepare_app_dir(app_dir_path)

    result = runner.invoke(scaffold, [
      'app', 'create',
      '--apply',
      '--runtime', 'docker',
      '--proxy-mode', 'reverse',
      '--docker-socket-path', str(app_dir_path / 'docker.sock'),
      '--app-dir-path', str(app_dir_path),
      '--quiet',
      'test-app',
    ])
    assert result.exit_code == 0

    result = runner.invoke(scaffold, [
      'service', 'create',
      '--apply',
      '--app-dir-path', str(app_dir_path),
      '--hostname', 'www.google.com',
      '--scheme', 'https',
      '--port', '443',
      '--extra-host', 'google.com',
      '--quiet',
      'my-service',
    ])
    assert result.exit_code == 0, result.output

    app = App(str(app_dir_path))
    service_config = ServiceConfig(Service('my-service', app).dir_path)
    assert service_config.https_hostnames() == ['www.google.com', 'google.com']

    signed = []

    class FakeCA:
      def __init__(self, _ca_certs_dir_path):
        pass

      def signed(self, hostname, _certs_dir):
        return False

      def sign(self, hostname, _certs_dir):
        signed.append(hostname)
        return True

    monkeypatch.setattr(scaffold_cli_module, 'CertificateAuthority', FakeCA)
    services_mkcert = getattr(scaffold_cli_module, '__services_mkcert')
    services_mkcert(app, ['my-service'])
    assert signed == ['www.google.com', 'google.com']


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
