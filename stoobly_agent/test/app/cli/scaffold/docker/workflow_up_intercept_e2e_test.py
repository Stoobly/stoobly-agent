import subprocess

import pytest

from click.testing import CliRunner

from stoobly_agent.app.cli.scaffold.constants import WORKFLOW_RECORD_TYPE
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.test.app.cli.scaffold.docker.cli_invoker import ScaffoldCliInvoker
from stoobly_agent.test.test_helper import reset


def _intercept_in_container(container_name: str, action: str) -> subprocess.CompletedProcess:
  return subprocess.run(
    ['docker', 'exec', '--user', 'stoobly', container_name,
     'stoobly-agent', 'intercept', action],
    capture_output=True,
    text=True,
    timeout=30,
  )


@pytest.mark.e2e
class TestWorkflowUpInterceptE2e():
  """Regression test for #1074.

  `workflow up` used to return while build.init was still resetting the
  intercept settings, so enabling intercept right after `up` was silently
  undone. `up` now waits for build.init, so the enable must stick.
  """

  @pytest.fixture(scope='module', autouse=True)
  @classmethod
  def settings(cls):
    return reset('stoobly-agent-test-workflow-up-intercept')

  @pytest.fixture(scope='module')
  @classmethod
  def runner(cls):
    yield CliRunner()

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def app_dir_path(cls):
    data_dir_path = DataDir.instance().path
    yield data_dir_path[:data_dir_path.rfind('/')]

  def test_intercept_enable_right_after_up_stays_enabled(self, runner, app_dir_path):
    app_name = 'docker-workflow-up-intercept'
    service_name = 'external-service'
    workflow_name = WORKFLOW_RECORD_TYPE

    ScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
    ScaffoldCliInvoker.cli_service_create(
      runner, app_dir_path, 'http.badssl.com', service_name, False
    )

    try:
      ScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, workflow_name)

      proxy_container = f'{workflow_name}-{service_name}.proxy-1'
      result = _intercept_in_container(proxy_container, 'enable')
      assert result.returncode == 0, result.stderr

      result = _intercept_in_container(proxy_container, 'show')
      assert result.returncode == 0, result.stderr
      assert 'disabled' not in result.stdout.lower(), result.stdout
    finally:
      ScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, workflow_name)
