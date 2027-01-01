import io

import pytest

from unittest.mock import MagicMock, patch

from stoobly_agent.app.cli.scaffold.docker.workflow import run_command as run_command_module
from stoobly_agent.app.cli.scaffold.docker.workflow.run_command import (
  DockerWorkflowRunCommand,
)


@pytest.fixture
def run_command():
  command = DockerWorkflowRunCommand.__new__(DockerWorkflowRunCommand)
  # workflow_name is a read-only property backed by a name-mangled attribute
  command._WorkflowCommand__workflow_name = 'record'
  command.script = io.StringIO()
  command.app = MagicMock(containerized=False)
  # dry_run is a read-only property backed by a name-mangled attribute
  command._WorkflowRunCommand__dry_run = False
  return command


class TestBuildInitWaitCommand:

  def test_waits_for_build_init_in_workflow_namespace(self, run_command):
    assert run_command.build_init_wait_command() == (
      'build_init_exit_code=$(docker wait record-build.init-1) '
      '&& test "$build_init_exit_code" -eq 0'
    )

  def test_waits_for_build_init_in_custom_namespace(self, run_command):
    assert run_command.build_init_wait_command(namespace='my-namespace') == (
      'build_init_exit_code=$(docker wait my-namespace-build.init-1) '
      '&& test "$build_init_exit_code" -eq 0'
    )

  def test_exec_succeeds_when_build_init_exits_zero(self, run_command):
    with patch.object(
      run_command_module.subprocess, 'run', return_value=MagicMock(returncode=0)
    ) as mock_run:
      run_command.exec(run_command.build_init_wait_command())

    mock_run.assert_called_once_with(
      run_command.build_init_wait_command(), shell=True
    )
    # The wait is also written to the run script
    assert 'docker wait record-build.init-1' in run_command.script.getvalue()

  def test_exec_fails_when_build_init_exits_non_zero(self, run_command):
    # `docker wait` prints the container exit code; the shell `test` turns a
    # non-zero build.init exit into a non-zero command result
    with patch.object(
      run_command_module.subprocess, 'run', return_value=MagicMock(returncode=1)
    ):
      with pytest.raises(SystemExit) as excinfo:
        run_command.exec(run_command.build_init_wait_command())

    assert excinfo.value.code == 1
