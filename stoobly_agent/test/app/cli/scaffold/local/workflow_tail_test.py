import os
import pytest

from click.testing import CliRunner

from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli.scaffold.workflow_namespace import WorkflowNamespace
from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.test.app.cli.scaffold.local.cli_invoker import LocalScaffoldCliInvoker
from stoobly_agent.test.test_helper import reset

WORKFLOW_NAME = 'record'


class TestLocalWorkflowTail:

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
  def app_dir_path(self, runner: CliRunner, tmp_path):
    app_dir_path = str(tmp_path / 'myapp')
    LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, 'myapp')
    LocalScaffoldCliInvoker.cli_service_create(
      runner, app_dir_path, 'docs.stoobly.com', 'test-api', True
    )
    return app_dir_path

  @pytest.fixture
  def log_file_path(self, app_dir_path: str):
    """Log of a workflow that looks up, using this process as the running one."""
    namespace = WorkflowNamespace(App(app_dir_path), WORKFLOW_NAME)
    with open(namespace.pid_file_path(WORKFLOW_NAME), 'w') as f:
      f.write(str(os.getpid()))

    log_file_path = namespace.log_file_path(WORKFLOW_NAME)
    with open(log_file_path, 'w') as f:
      f.writelines(f"line {i}\n" for i in range(1, 31))
    return log_file_path

  def _tail(self, runner: CliRunner, app_dir_path: str, *options: str):
    return runner.invoke(scaffold, [
      'workflow', 'tail', '--app-dir-path', app_dir_path, *options, WORKFLOW_NAME
    ])

  def test_shows_whole_log_by_default(self, runner, app_dir_path, log_file_path, capfd):
    result = self._tail(runner, app_dir_path)

    assert result.exit_code == 0, result.output
    assert len(capfd.readouterr().out.splitlines()) == 30

  def test_tail_limits_lines(self, runner, app_dir_path, log_file_path, capfd):
    result = self._tail(runner, app_dir_path, '--tail', '2')

    assert result.exit_code == 0, result.output
    assert capfd.readouterr().out.splitlines() == ['line 29', 'line 30']

  def test_tail_zero_shows_no_lines(self, runner, app_dir_path, log_file_path, capfd):
    result = self._tail(runner, app_dir_path, '--tail', '0')

    assert result.exit_code == 0, result.output
    assert capfd.readouterr().out == ''

  @pytest.mark.parametrize('options, expected', [
    (['--follow'], 'tail -f'),
    (['--follow', '--tail', '50'], 'tail -n 50 -f'),
  ])
  def test_follow_command(self, runner, app_dir_path, log_file_path, options, expected):
    result = self._tail(runner, app_dir_path, '--dry-run', *options)

    assert result.exit_code == 0, result.output
    assert f"{expected} {log_file_path}" in result.output.splitlines()

  @pytest.mark.parametrize('value', ['-1', 'abc'])
  def test_rejects_invalid_tail(self, runner, app_dir_path, value):
    result = self._tail(runner, app_dir_path, '--tail', value)

    assert result.exit_code == 2, result.output
    assert "Invalid value for '--tail'" in result.output
