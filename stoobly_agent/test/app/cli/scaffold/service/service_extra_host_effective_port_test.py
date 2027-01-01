"""--extra-host is compared to the primary and to other extra hosts by effective host:port."""

import os
import shutil
import tempfile

import pytest
import yaml
from click.testing import CliRunner

from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli.scaffold.service import Service
from stoobly_agent.app.cli.scaffold.service_config import ServiceConfig
from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.test.app.cli.scaffold.local.cli_invoker import LocalScaffoldCliInvoker
from stoobly_agent.test.test_helper import reset

# (id, primary hostname, primary port, extra hosts, expected error or None)
CASES = [
  (
    'same-host-default-port', 'api.myapp.com', None, ['api.myapp.com'],
    "extra-host 'api.myapp.com' matches the primary service host.",
  ),
  (
    'explicit-default-port-matches-primary', 'api.myapp.com', None, ['api.myapp.com:443'],
    "extra-host 'api.myapp.com:443' matches the primary service host.",
  ),
  (
    'explicit-custom-port-matches-primary', 'api2.myapp.com', 8443, ['api2.myapp.com:8443'],
    "extra-host 'api2.myapp.com:8443' matches the primary service host.",
  ),
  (
    'inherited-custom-port-matches-primary', 'api2.myapp.com', 8443, ['api2.myapp.com'],
    "extra-host 'api2.myapp.com' matches the primary service host.",
  ),
  (
    'duplicate-with-and-without-port', 'api.myapp.com', None, ['o.com', 'o.com:443'],
    "duplicate extra-host 'o.com:443' after normalization.",
  ),
  (
    'duplicate-case-only', 'api.myapp.com', None, ['o.com', 'O.com'],
    "duplicate extra-host 'o.com' after normalization.",
  ),
]

# Still allowed: a different port than the primary, or other hosts.
ALLOWED = [
  ('same-host-other-port', 'api.myapp.com', None, ['api.myapp.com:8443']),
  ('inherited-port-differs-from-explicit', 'api2.myapp.com', 8443, ['o.com', 'o.com:443']),
]


def _ids(cases):
  return [case[0] for case in cases]


def _primary_options(hostname, port):
  options = ['--hostname', hostname, '--scheme', 'https']
  if port is not None:
    options += ['--port', str(port)]
  return options


def _extra_host_options(extra_hosts):
  options = []
  for extra_host in extra_hosts:
    options += ['--extra-host', extra_host]
  return options


class TestExtraHostEffectivePort:

  @pytest.fixture(scope='module', autouse=True)
  @classmethod
  def settings(cls):
    return reset()

  @pytest.fixture(scope='class')
  @classmethod
  def runner(cls):
    return CliRunner()

  @pytest.fixture(scope='class')
  @classmethod
  def app_dir_path(cls, runner: CliRunner):
    temp_dir = tempfile.mkdtemp()
    app_dir_path = os.path.join(temp_dir, 'extra-host-app')
    LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, 'extra-host-app')
    yield app_dir_path
    shutil.rmtree(temp_dir)

  @pytest.mark.parametrize('case_id,hostname,port,extra_hosts,error', CASES, ids=_ids(CASES))
  def test_create_rejects(
    self, runner: CliRunner, app_dir_path: str, case_id, hostname, port, extra_hosts, error
  ):
    service_name = f'create-{case_id}'
    result = runner.invoke(scaffold, [
      'service', 'create', '--apply', '--quiet',
      '--app-dir-path', app_dir_path,
      *_primary_options(hostname, port),
      *_extra_host_options(extra_hosts),
      service_name,
    ])
    assert result.exit_code == 1
    assert f'Error: {error}' in result.output
    assert not os.path.exists(Service(service_name, App(app_dir_path)).dir_path)

  @pytest.mark.parametrize('case_id,hostname,port,extra_hosts,error', CASES, ids=_ids(CASES))
  def test_update_rejects(
    self, runner: CliRunner, app_dir_path: str, case_id, hostname, port, extra_hosts, error
  ):
    service_name = f'update-{case_id}'
    result = runner.invoke(scaffold, [
      'service', 'create', '--apply', '--quiet',
      '--app-dir-path', app_dir_path,
      *_primary_options(hostname, port),
      service_name,
    ])
    assert result.exit_code == 0, result.output

    result = runner.invoke(scaffold, [
      'service', 'update',
      '--app-dir-path', app_dir_path,
      *_extra_host_options(extra_hosts),
      service_name,
    ])
    assert result.exit_code == 1
    assert f'Error: {error}' in result.output

    service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
    assert service_config.aliases == []

  @pytest.mark.parametrize('case_id,hostname,port,extra_hosts', ALLOWED, ids=_ids(ALLOWED))
  def test_create_and_update_allow(
    self, runner: CliRunner, app_dir_path: str, case_id, hostname, port, extra_hosts
  ):
    service_name = f'allowed-{case_id}'
    result = runner.invoke(scaffold, [
      'service', 'create', '--apply', '--quiet',
      '--app-dir-path', app_dir_path,
      *_primary_options(hostname, port),
      *_extra_host_options(extra_hosts),
      service_name,
    ])
    assert result.exit_code == 0, result.output

    result = runner.invoke(scaffold, [
      'service', 'update',
      '--app-dir-path', app_dir_path,
      *_extra_host_options(extra_hosts),
      service_name,
    ])
    assert result.exit_code == 0, result.output

    service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
    assert service_config.aliases == [extra_host.lower() for extra_host in extra_hosts]


# (id, saved extra hosts, hosts left after dropping the redundant ones)
SAVED = [
  ('duplicate', ['o.com', 'o.com:443'], ['o.com']),
  ('matches-primary', ['api.myapp.com:443', 'o.com'], ['o.com']),
  ('only-matches-primary', ['api.myapp.com:443'], []),
  # Compared before the check that HTTPS IP hosts cannot share a port
  ('duplicate-ip', ['10.0.0.1', '10.0.0.1:443'], ['10.0.0.1']),
]


class TestSavedRedundantExtraHosts:
  """Hosts saved by an older version are dropped with a warning, not rejected."""

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def settings(cls):
    return reset()

  @pytest.fixture()
  def runner(self):
    return CliRunner()

  @pytest.fixture()
  def app_dir_path(self, runner: CliRunner, tmp_path):
    app_dir_path = str(tmp_path / 'saved-hosts-app')
    LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, 'saved-hosts-app')
    return app_dir_path

  def _create(self, runner: CliRunner, app_dir_path: str, *options):
    result = runner.invoke(scaffold, [
      'service', 'create', '--apply', '--quiet',
      '--app-dir-path', app_dir_path,
      *_primary_options('api.myapp.com', None),
      *options,
      'api',
    ])
    assert result.exit_code == 0, result.output

  def _config(self, app_dir_path: str) -> ServiceConfig:
    return ServiceConfig(Service('api', App(app_dir_path)).dir_path)

  def _save_hosts(self, app_dir_path: str, extra_hosts: list):
    service_config = self._config(app_dir_path)
    service_config.aliases = extra_hosts
    service_config.write()

  def _update(self, runner: CliRunner, app_dir_path: str, *options):
    return runner.invoke(scaffold, [
      'service', 'update', '--app-dir-path', app_dir_path, *options, 'api',
    ])

  @pytest.mark.parametrize('case_id,saved,kept', SAVED, ids=_ids(SAVED))
  def test_apply_drops(
    self, runner: CliRunner, app_dir_path: str, case_id, saved, kept
  ):
    self._create(runner, app_dir_path, *_extra_host_options(['old.com']))
    scaffold_path = os.path.join(app_dir_path, '.stoobly', 'scaffold.yml')
    with open(scaffold_path, 'w') as fp:
      yaml.safe_dump({'version': 1, 'commands': [
        {'resource': 'service', 'action': 'create', 'options': {
          'service_name': 'api', 'hostname': 'api.myapp.com', 'scheme': 'https',
          'extra_host': saved,
        }},
        {'resource': 'service', 'action': 'create', 'options': {
          'service_name': 'next', 'hostname': 'next.com', 'scheme': 'https',
        }},
      ]}, fp)

    result = runner.invoke(scaffold, ['apply', scaffold_path])

    assert result.exit_code == 0, result.output
    assert 'Warning: ignoring extra-host' in result.output
    assert self._config(app_dir_path).aliases == kept
    assert os.path.exists(Service('next', App(app_dir_path)).dir_path)

  @pytest.mark.parametrize('case_id,saved,kept', SAVED, ids=_ids(SAVED))
  def test_update_drops(
    self, runner: CliRunner, app_dir_path: str, case_id, saved, kept
  ):
    self._create(runner, app_dir_path)
    self._save_hosts(app_dir_path, saved)

    result = self._update(runner, app_dir_path, '--priority', '3')

    assert result.exit_code == 0, result.output
    assert 'Warning: ignoring extra-host' in result.output
    assert self._config(app_dir_path).aliases == kept

  def test_update_port_rejects_newly_redundant(
    self, runner: CliRunner, app_dir_path: str
  ):
    self._create(runner, app_dir_path, *_extra_host_options(['o.com', 'o.com:8443']))

    result = self._update(runner, app_dir_path, '--port', '8443')

    assert result.exit_code == 1
    assert "duplicate extra-host 'o.com:8443'" in result.output
    assert self._config(app_dir_path).aliases == ['o.com', 'o.com:8443']

  @pytest.mark.parametrize('saved', [
    ['o.com', 'o.com:443'],
    ['api.myapp.com:443'],
  ], ids=['duplicate', 'matches-primary'])
  def test_update_port_keeps_hosts_it_makes_distinct(
    self, runner: CliRunner, app_dir_path: str, saved
  ):
    self._create(runner, app_dir_path)
    self._save_hosts(app_dir_path, saved)

    result = self._update(runner, app_dir_path, '--port', '8443')

    assert result.exit_code == 0, result.output
    assert 'Warning' not in result.output
    assert self._config(app_dir_path).aliases == saved

  def test_typed_hosts_are_rejected_over_saved_duplicates(
    self, runner: CliRunner, app_dir_path: str
  ):
    self._create(runner, app_dir_path)
    self._save_hosts(app_dir_path, ['o.com', 'o.com:443'])

    result = self._update(
      runner, app_dir_path, *_extra_host_options(['p.com', 'p.com:443'])
    )

    assert result.exit_code == 1
    assert "duplicate extra-host 'p.com:443'" in result.output
