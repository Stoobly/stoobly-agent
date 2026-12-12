import os
import pdb
import pytest
import requests
import time
import yaml

from click.testing import CliRunner
from pathlib import Path

from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli.scaffold.constants import (
  WORKFLOW_MOCK_TYPE,
  WORKFLOW_DEVELOP_TYPE,
  WORKFLOW_RECORD_TYPE,
  WORKFLOW_TEST_TYPE,
)
from stoobly_agent.app.cli.scaffold.context_lock import ContextLock
from stoobly_agent.app.cli.scaffold.workflow_command import WorkflowCommand
from stoobly_agent.app.cli.scaffold.workflow_namespace import WorkflowNamespace
from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.app.settings import Settings
from stoobly_agent.config.constants import mode
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.test.api_server import JsonApiServer
from stoobly_agent.test.app.cli.scaffold.local.cli_invoker import LocalScaffoldCliInvoker
from stoobly_agent.test.app.cli.scaffold.log_test_helpers import wait_for_forward_proxy_ready
from stoobly_agent.test.test_helper import reset

@pytest.mark.e2e
class TestLocalScaffoldE2e():

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def settings(cls):
    return reset()

  @pytest.fixture(scope='module')
  @classmethod
  def runner(cls):
    yield CliRunner()

  @pytest.fixture(scope='class')
  @classmethod
  def app_name(cls):
    yield "local-test-app"

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def app_dir_path(cls):
    data_dir: DataDir = DataDir.instance()
    path = os.path.abspath(os.path.join(data_dir.tmp_dir_path, '..', '..'))
    yield path

  @pytest.fixture(scope='class')
  @classmethod
  def hostname(cls):
    yield "api.example.com"

  @pytest.fixture(scope='class')
  @classmethod
  def https_service_hostname(cls):
    yield "docs.stoobly.com"
  
  @pytest.fixture(scope='class')
  @classmethod
  def external_service_name(cls):
    yield "external-api"

  @pytest.fixture(scope='class')
  @classmethod
  def external_https_service_name(cls):
    yield "external-secure-api"

  @pytest.fixture(scope='class')
  @classmethod
  def local_hostname(cls):
    yield "local-service.dev"

  @pytest.fixture(scope='class')
  @classmethod
  def local_service_name(cls):
    yield "local-service"

  @pytest.fixture(scope="class", autouse=True)
  @classmethod
  def proxy_url(cls):
    return "http://localhost:8081"

  class TestRecordWorkflow():
    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def target_workflow_name(cls):
      yield WORKFLOW_RECORD_TYPE

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def api_server(cls):
      """Local JSON upstream so record works under scaffold --policy api."""
      with JsonApiServer() as server:
        yield server

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def create_scaffold_setup(cls, runner: CliRunner, app_dir_path: str, app_name: str, external_service_name: str, external_https_service_name: str, local_service_name: str, hostname: str, local_hostname: str, api_server: JsonApiServer):
      # Create app with local runtime
      LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)

      # Create external user defined services (HTTP hostname + local JSON API)
      LocalScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, external_service_name, False)
      LocalScaffoldCliInvoker.cli_service_create(
        runner, app_dir_path, api_server.host, external_https_service_name, False, port=api_server.port
      )

      # Create local user defined service
      LocalScaffoldCliInvoker.cli_service_create_local(runner, app_dir_path, local_hostname, local_service_name)

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def workflow_up(cls, runner: CliRunner, app_dir_path: str, target_workflow_name: str, settings: Settings, proxy_url: str, hostname: str):
      """Test workflow up command for local execution"""
      LocalScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
      assert wait_for_forward_proxy_ready(proxy_url, hostname), "Forward proxy did not become ready"
      settings.load()

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def test_workflow_down(cls, runner: CliRunner, app_dir_path: str, proxy_url: str, target_workflow_name: str):
      """Test workflow down command for local execution"""
      yield

      LocalScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)
      time.sleep(1)

      workflow_namespace = WorkflowNamespace(App(app_dir_path), target_workflow_name, mkdir=False)
      assert not os.path.exists(workflow_namespace.context_file_path(target_workflow_name)), "Context file should be removed on down"

      try:
        requests.get('https://docs.stoobly.com', proxies={'http': proxy_url, 'https': proxy_url}, verify=False)
        assert False, "Expected ProxyError"
      except requests.exceptions.ProxyError as e:
        assert True

    def test_request_proxied(self, proxy_url: str, api_server: JsonApiServer):
      # Use http send request with proxy, do this in python, make the following not check ssl cert
      res = requests.get(api_server.url, proxies={'http': proxy_url, 'https': proxy_url}, verify=False)
      assert res.status_code == 200, "HTTP request with HTTP_PROXY and HTTPS_PROXY set to the local service should succeed"

    def test_app_configuration(self, app_dir_path: str):
      """Test that the app is configured for local execution"""
      app = App(app_dir_path)
      assert app.valid, "App should be valid"
      
      # Verify app is configured for local execution
      from stoobly_agent.app.cli.scaffold.app_config import AppConfig
      app_config = AppConfig(app.scaffold_namespace_path)
      assert app_config.runtime_local, "App should be configured to run locally"

    def test_services_exist(self, app_dir_path: str, external_service_name: str, local_service_name: str):
      """Test that services are created and configured properly"""
      app = App(app_dir_path)
      services = app.services
      
      # Check that our services were created
      assert external_service_name in services, f"External service {external_service_name} should exist"
      assert local_service_name in services, f"Local service {local_service_name} should exist"

    def test_workflow_tail(self, runner: CliRunner, app_dir_path: str, target_workflow_name: str):
      """Test workflow tail command for local execution"""
      LocalScaffoldCliInvoker.cli_workflow_tail(runner, app_dir_path, target_workflow_name)

    def test_intercept_mode_record(self, settings: Settings):
      # Check stoobly-agent intercept show output starts with Mock
      assert settings.proxy.intercept.mode == mode.RECORD

    def test_intercept_mode_active(self, settings: Settings):
      assert settings.proxy.intercept.active

    def test_records(self, settings: Settings, proxy_url: str, api_server: JsonApiServer):
      before = len(Request.all())
      res = requests.get(api_server.url, proxies={'http': proxy_url, 'https': proxy_url}, verify=False)
      assert res.status_code == 200, "HTTP request with HTTP_PROXY and HTTPS_PROXY set to the local service should succeed"
      _requests = Request.all()
      assert len(_requests) == before + 1, "Expected 1 additional request to be recorded"

    def test_access_file_exists(self, app_dir_path: str, target_workflow_name: str):
      """Test that access count is correct after workflow up"""
      app = App(app_dir_path)
      context_lock = ContextLock(app)
      access_count = context_lock.access_count()
      
      assert access_count >= 1, f"Access count should be >= 1, got {access_count}"

    def test_workflow_show_context(self, runner: CliRunner, app_dir_path: str, target_workflow_name: str):
      """workflow show prints the context dir the workflow was started with"""
      result = runner.invoke(scaffold, ['workflow', 'show', '--app-dir-path', app_dir_path, target_workflow_name])
      assert result.exit_code == 0, result.output
      assert f"Context     {os.path.abspath(app_dir_path)}" in result.output


  class TestMockWorkflow():
    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def target_workflow_name(cls):
      yield WORKFLOW_MOCK_TYPE

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def create_scaffold_setup(cls, runner: CliRunner, app_dir_path: str, app_name: str, external_service_name: str, hostname: str, local_service_name: str, local_hostname: str):
      # Create app with local runtime
      LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)

      # Create external user defined service
      LocalScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, external_service_name, False)

      # Create local user defined service
      LocalScaffoldCliInvoker.cli_service_create_local(runner, app_dir_path, local_hostname, local_service_name)

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def workflow_up(cls, runner: CliRunner, app_dir_path: str, target_workflow_name: str, settings: Settings, proxy_url: str, hostname: str):
      """Test workflow up command for local execution"""
      LocalScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
      assert wait_for_forward_proxy_ready(proxy_url, hostname), "Forward proxy did not become ready"
      settings.load()

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def workflow_down(cls, runner, app_dir_path, proxy_url: str, target_workflow_name):
      yield

      """Test workflow down command for local execution"""
      LocalScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)
      time.sleep(1)

      try:
        requests.get('https://docs.stoobly.com', proxies={'http': proxy_url, 'https': proxy_url}, verify=False)
        assert False, "Expected ProxyError"
      except requests.exceptions.ProxyError as e:
        assert True

    def test_app_configuration(self, app_dir_path):
      """Test that the app is configured for local execution"""
      app = App(app_dir_path)
      assert app.valid, "App should be valid"
      
      # Verify app is configured for local execution
      from stoobly_agent.app.cli.scaffold.app_config import AppConfig
      app_config = AppConfig(app.scaffold_namespace_path)
      assert app_config.runtime_local, "App should be configured to run locally"

    def test_services_exist(self, app_dir_path, external_service_name, local_service_name):
      """Test that services are created and configured properly"""
      app = App(app_dir_path)
      services = app.services
      
      # Check that our services were created
      assert external_service_name in services, f"External service {external_service_name} should exist"
      assert local_service_name in services, f"Local service {local_service_name} should exist"

    def test_workflow_filter(self, proxy_url: str):
      """Test workflow up command for local execution"""
      # Use http send request with proxy, do this in python, make the following not check ssl cert
      res = requests.get('https://www.google.com', proxies={'http': proxy_url, 'https': proxy_url}, verify=False)
      assert res.status_code == 200, "Non-scaffold service should be accessible"

    def test_workflow_up(self, hostname, proxy_url: str):
      """Test workflow up command for local execution"""
      # Use http send request with proxy, do this in python, make the following not check ssl cert
      res = requests.get('http://' + hostname, proxies={'http': proxy_url, 'https': proxy_url}, verify=False)
      assert res.status_code == 499, "HTTP request with HTTP_PROXY and HTTPS_PROXY set to the local service should succeed"

    def test_public_directory(self, app_dir_path: str, local_service_name: str, proxy_url: str, target_workflow_name: str):
      """Test public directory is created"""
      app = App(app_dir_path)
      workflow_command = WorkflowCommand(app, service_name=local_service_name, workflow_name=target_workflow_name)
      assert os.path.exists(workflow_command.public_dir_path), "Public directory should be created"
      # Create an index.html file in the public directory
      with open(os.path.join(workflow_command.public_dir_path, 'index.html'), 'w') as f:
        f.write('Hello World!')
      res = requests.get(
        workflow_command.service_config.url, 
        headers={'Accept': 'text/html'},
        proxies={'http': proxy_url, 'https': proxy_url}, verify=False
      )
      assert res.status_code == 200
      assert res.text == 'Hello World!'

    def test_response_fixtures(self, app_dir_path: str, local_service_name: str, proxy_url: str, target_workflow_name: str):
      """Test response fixtures are created"""
      app = App(app_dir_path)
      workflow_command = WorkflowCommand(app, service_name=local_service_name, workflow_name=target_workflow_name)
      assert os.path.exists(workflow_command.response_fixtures_path), "Response fixtures should be created"

      contents = yaml.dump({'GET': {'/fixtures': {'path': os.path.basename(workflow_command.response_fixtures_path)}}})
      # Create a fixtures.yml file in the response fixtures directory
      with open(os.path.join(workflow_command.response_fixtures_path), 'w') as f:
        f.write(contents)

      res = requests.get(
        workflow_command.service_config.url + '/fixtures', 
        proxies={'http': proxy_url, 'https': proxy_url}, verify=False
      )
      assert res.status_code == 200
      assert res.text == contents

    def test_workflow_tail(self, runner, app_dir_path, target_workflow_name):
      """Test workflow tail command for local execution"""
      LocalScaffoldCliInvoker.cli_workflow_tail(runner, app_dir_path, target_workflow_name)

    def test_lifecycle_hooks(self, app_dir_path: str, local_service_name: str, proxy_url: str, target_workflow_name: str):
      """Write a lifecycle hooks file, send a request, and assert response mutated by hooks."""
      app = App(app_dir_path)
      workflow_command = WorkflowCommand(app, service_name=local_service_name, workflow_name=target_workflow_name)

      # Ensure public dir serves a simple page to trigger a 200 response
      if not os.path.exists(workflow_command.public_dir_path):
        os.makedirs(workflow_command.public_dir_path, exist_ok=True)

      with open(os.path.join(workflow_command.public_dir_path, 'index.html'), 'w') as f:
        f.write('Hello Hooks!')

      # Create a temporary lifecycle hooks file that mutates the response in after_mock
      hooks_file_path = workflow_command.lifecycle_hooks_path
      hooks_content = "\n".join([
        "AFTER_MOCK_RESPONSE_HEADER_NAME = 'X-After-Mock-Response-Header'",
        "AFTER_MOCK_RESPONSE_HEADER_VALUE = 'after-mock-response-value'",
        "def handle_after_mock(context):",
        "  context.flow.response.headers[AFTER_MOCK_RESPONSE_HEADER_NAME] = AFTER_MOCK_RESPONSE_HEADER_VALUE",
      ])
      with open(hooks_file_path, 'w') as f:
        f.write(hooks_content)

      res = requests.get(
        workflow_command.service_config.url,      
        proxies={'http': proxy_url, 'https': proxy_url}, verify=False
      )
      assert res.status_code == 200

      # After mock hook should add a response header
      assert res.headers.get('X-After-Mock-Response-Header') == 'after-mock-response-value'

    def test_intercept_mode_mock(self, settings: Settings):
      # Check starts with Mock
      assert settings.proxy.intercept.mode == mode.MOCK

    def test_intercept_mode_active(self, settings: Settings):
      assert settings.proxy.intercept.active

    def test_access_file_exists(self, app_dir_path: str, target_workflow_name: str):
      """Test that access count is correct after workflow up"""
      app = App(app_dir_path)
      context_lock = ContextLock(app)
      access_count = context_lock.access_count()
      
      assert access_count >= 1, f"Access count should be >= 1, got {access_count}"

  class TestDevelopWorkflow():
    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def target_workflow_name(cls):
      yield WORKFLOW_DEVELOP_TYPE

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def create_scaffold_setup(cls, runner: CliRunner, app_dir_path: str, app_name: str, external_service_name: str, external_https_service_name: str, local_service_name: str, hostname: str, https_service_hostname: str, local_hostname: str):
      # Create app with local runtime
      LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)

      # Create external user defined services
      LocalScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, external_service_name, False)
      LocalScaffoldCliInvoker.cli_service_create(runner, app_dir_path, https_service_hostname, external_https_service_name, True)

      # Create local user defined service
      LocalScaffoldCliInvoker.cli_service_create_local(runner, app_dir_path, local_hostname, local_service_name)

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def workflow_up(cls, runner: CliRunner, app_dir_path: str, target_workflow_name: str, settings: Settings, proxy_url: str, hostname: str):
      """Start the develop workflow"""
      LocalScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
      assert wait_for_forward_proxy_ready(proxy_url, hostname), "Forward proxy did not become ready"
      settings.load()

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def test_workflow_down(cls, runner: CliRunner, app_dir_path: str, proxy_url: str, target_workflow_name: str):
      yield

      LocalScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)
      time.sleep(1)

      try:
        requests.get('https://docs.stoobly.com', proxies={'http': proxy_url, 'https': proxy_url}, verify=False)
        assert False, "Expected ProxyError after workflow down"
      except requests.exceptions.ProxyError:
        assert True

    def test_request_proxied(self, proxy_url: str):
      """Develop mode forwards to the real upstream — expect a real 200"""
      res = requests.get('https://docs.stoobly.com', proxies={'http': proxy_url, 'https': proxy_url}, verify=False)
      assert res.status_code == 200, "Proxied request in develop mode should forward to the real upstream"

    def test_app_configuration(self, app_dir_path: str):
      """The app should be valid and configured for local execution"""
      app = App(app_dir_path)
      assert app.valid, "App should be valid"

      from stoobly_agent.app.cli.scaffold.app_config import AppConfig
      app_config = AppConfig(app.scaffold_namespace_path)
      assert app_config.runtime_local, "App should be configured to run locally"

    def test_services_exist(self, app_dir_path: str, external_service_name: str, local_service_name: str):
      """Services should be created and present in the app"""
      app = App(app_dir_path)
      services = app.services

      assert external_service_name in services, f"External service {external_service_name} should exist"
      assert local_service_name in services, f"Local service {local_service_name} should exist"

    def test_intercept_mode_develop(self, settings: Settings):
      """Workflow up should set the intercept mode to develop"""
      assert settings.proxy.intercept.mode == mode.DEVELOP

    def test_no_records(self, settings: Settings, proxy_url: str):
      """Develop mode rewrites and forwards; it does not persist Request records"""
      res = requests.get('https://docs.stoobly.com', proxies={'http': proxy_url, 'https': proxy_url}, verify=False)
      assert res.status_code == 200
      _requests = Request.all()
      assert len(_requests) == 0, "Develop mode should not record requests"

    def test_lifecycle_hooks(self, app_dir_path: str, external_https_service_name: str, https_service_hostname: str, proxy_url: str, target_workflow_name: str):
      """Write a handle_after_develop hook and assert the upstream response is mutated."""
      app = App(app_dir_path)
      workflow_command = WorkflowCommand(app, service_name=external_https_service_name, workflow_name=target_workflow_name)

      hooks_content = "\n".join([
        "HEADER_NAME = 'X-After-Develop-Header'",
        "HEADER_VALUE = 'after-develop-value'",
        "def handle_after_develop(context):",
        "  context.flow.response.headers[HEADER_NAME] = HEADER_VALUE",
      ])
      with open(workflow_command.lifecycle_hooks_path, 'w') as f:
        f.write(hooks_content)

      res = requests.get(
        'https://' + https_service_hostname,
        proxies={'http': proxy_url, 'https': proxy_url}, verify=False
      )
      assert res.status_code == 200
      assert res.headers.get('X-After-Develop-Header') == 'after-develop-value'

    def test_workflow_tail(self, runner: CliRunner, app_dir_path: str, target_workflow_name: str):
      """Workflow logs command should succeed"""
      LocalScaffoldCliInvoker.cli_workflow_tail(runner, app_dir_path, target_workflow_name)

    def test_access_file_exists(self, app_dir_path: str, target_workflow_name: str):
      """Access count should be >= 1 after workflow up"""
      app = App(app_dir_path)
      context_lock = ContextLock(app)
      access_count = context_lock.access_count()

      assert access_count >= 1, f"Access count should be >= 1, got {access_count}"


  class TestTestWorkflow():
    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def target_workflow_name(cls):
      yield WORKFLOW_TEST_TYPE

    @pytest.fixture(scope='class')
    @classmethod
    def assets_service_name(cls):
      yield "assets"
    
    @pytest.fixture(scope='class')
    @classmethod
    def assets_hostname(cls):
      yield "assets.local"

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def create_scaffold_setup(cls, runner: CliRunner, app_name: str, app_dir_path: str, external_service_name: str, hostname: str, local_service_name: str, local_hostname: str):
      # Create app with local runtime
      LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)

      # Create external user defined service
      LocalScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, external_service_name, False)

      # Create local user defined service
      LocalScaffoldCliInvoker.cli_service_create_local(runner, app_dir_path, local_hostname, local_service_name)

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def workflow_up(cls, runner: CliRunner, app_dir_path: str, target_workflow_name: str, settings: Settings, proxy_url: str, hostname: str):
      """Test workflow up command for local execution"""

      LocalScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
      assert wait_for_forward_proxy_ready(proxy_url, hostname), "Forward proxy did not become ready"
      settings.load()

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def workflow_down(cls, runner: CliRunner, app_dir_path: str, proxy_url: str, target_workflow_name: str):
      yield

      """Test workflow down command for local execution"""
      LocalScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)
      time.sleep(1)

      try:
        requests.get('https://docs.stoobly.com', proxies={'http': proxy_url, 'https': proxy_url}, verify=False)
        assert False, "Expected ProxyError"
      except requests.exceptions.ProxyError as e:
        assert True

    def test_app_configuration(self, app_dir_path: str):
      """Test that the app is configured for local execution"""
      app = App(app_dir_path)
      assert app.valid, "App should be valid"
      
      # Verify app is configured for local execution
      from stoobly_agent.app.cli.scaffold.app_config import AppConfig
      app_config = AppConfig(app.scaffold_namespace_path)
      assert app_config.runtime_local, "App should be configured to run locally"

    def test_services_exist(self, app_dir_path: str, external_service_name: str, local_service_name: str):
      """Test that services are created and configured properly"""
      app = App(app_dir_path)
      services = app.services
      
      # Check that our services were created
      assert external_service_name in services, f"External service {external_service_name} should exist"
      assert local_service_name in services, f"Local service {local_service_name} should exist"

    def test_workflow_up(self, hostname: str, proxy_url: str):
      """Test workflow up command for local execution"""
      # Use http send request with proxy, do this in python, make the following not check ssl cert
      res = requests.get('http://' + hostname, proxies={'http': proxy_url, 'https': proxy_url}, verify=False)
      assert res.status_code == 499, "HTTP request with HTTP_PROXY and HTTPS_PROXY set to the local service should succeed"

    def test_intercept_mode_test(self, settings: Settings):
      # Check starts with Test
      assert settings.proxy.intercept.mode == mode.TEST

    def test_intercept_mode_active(self, settings: Settings):
      assert settings.proxy.intercept.active

    def test_access_file_exists(self, app_dir_path: str, target_workflow_name: str):
      """Test that access count is correct after workflow up"""
      app = App(app_dir_path)
      context_lock = ContextLock(app)
      access_count = context_lock.access_count()
      
      assert access_count >= 1, f"Access count should be >= 1, got {access_count}"
