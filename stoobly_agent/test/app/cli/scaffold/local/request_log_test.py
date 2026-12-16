import json
import os
import pytest
import requests
import shutil
import tempfile
import time

from click.testing import CliRunner
from unittest.mock import PropertyMock, patch

from stoobly_agent.app.cli.helpers.certificate_authority import CertificateAuthority
from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.app.cli.scaffold.constants import (
    WORKFLOW_MOCK_TYPE,
    WORKFLOW_DEVELOP_TYPE,
    WORKFLOW_RECORD_TYPE,
    WORKFLOW_TEST_TYPE,
)
from stoobly_agent.test.app.cli.scaffold.helpers import set_test_workflow_policy_found
from stoobly_agent.app.settings import Settings
from stoobly_agent.app.proxy.constants.custom_response_codes import NOT_FOUND
from stoobly_agent.config.app_data_dir import SERVICES_CONFIG_FILE_PATH
from stoobly_agent.config.data_dir import DATA_DIR_NAME, DataDir
from stoobly_agent.lib.intercepted_requests.logger import InterceptedRequestsLogger
from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli.scaffold.workflow_namespace import WorkflowNamespace
from stoobly_agent.lib.intercepted_requests.scaffold_logger import ScaffoldInterceptedRequestsLogger
from stoobly_agent.test.api_server import JsonApiServer
from stoobly_agent.test.app.cli.scaffold.local.cli_invoker import LocalScaffoldCliInvoker
from stoobly_agent.test.app.cli.scaffold.log_test_helpers import wait_for_forward_proxy_intercept
from stoobly_agent.test.test_helper import (
    DETERMINISTIC_GET_REQUEST_HOST,
    DETERMINISTIC_GET_REQUEST_URL,
    reset,
)
from typing import Optional


def find_log_entry(output: str, message: str, method: str = None) -> Optional[dict]:
    """Find a log entry matching the given message and optional method."""
    for line in output.strip().split('\n'):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
            if entry.get('message') == message:
                if method is None or entry.get('method') == method:
                    return entry
        except json.JSONDecodeError:
            continue
    return None


@pytest.fixture
def deterministic_get_request_unknown_url():
    return DETERMINISTIC_GET_REQUEST_URL.rstrip('/') + '/unknown-endpoint'


@pytest.mark.e2e
class TestRequestLogE2e():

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
        yield "request-log-test-app"

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def app_dir_path(cls):
        data_dir: DataDir = DataDir.instance()
        path = os.path.abspath(os.path.join(data_dir.tmp_dir_path, '..', '..'))
        yield path

    @pytest.fixture(scope='class')
    @classmethod
    def hostname(cls):
        yield "docs.stoobly.com"

    @pytest.fixture(scope='class')
    @classmethod
    def service_name(cls):
        yield "test-api"

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def target_workflow_name(cls):
        yield WORKFLOW_MOCK_TYPE

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def proxy_url(cls):
        return "http://localhost:8081"

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def create_scaffold_setup(cls, settings, runner: CliRunner, app_dir_path: str, app_name: str, service_name: str, hostname: str):
        LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
        LocalScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, True)

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def workflow_up(cls, create_scaffold_setup, runner: CliRunner, app_dir_path: str, target_workflow_name: str, settings: Settings, proxy_url: str, hostname: str):
        """Start mock workflow for testing."""
        LocalScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
        time.sleep(1)
        settings.load()

        wait_for_forward_proxy_intercept(proxy_url, hostname)

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def workflow_down(cls, workflow_up, runner: CliRunner, app_dir_path: str, proxy_url: str, target_workflow_name: str):
        yield

        LocalScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)
        time.sleep(1)

    def test_log_list_shows_mock_failures(self, app_dir_path, hostname, runner: CliRunner, proxy_url: str, target_workflow_name: str):
        """Test that 499 mock failures are logged and visible via scaffold request log list."""
        # Make an unrecorded request through proxy - should trigger 499
        # curl -x http://localhost:8081 -k 'https://docs.stoobly.com/test-unrecorded'
        res = requests.get(
            f'https://{hostname}/test-unrecorded',
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        assert res.status_code == NOT_FOUND

        # Give time for async logging to complete
        time.sleep(0.5)

        # Invoke scaffold request log list
        result = runner.invoke(scaffold, ['request', 'log', 'list', target_workflow_name, '--app-dir-path', app_dir_path])
        assert result.exit_code == 0

        output = result.output
        assert output, "Log output should not be empty"

        entry = find_log_entry(output, 'Mock failure')
        assert entry is not None, f"Expected to find 'Mock failure' log entry in output:\n{output}"

        # Check specific field values
        assert entry['level'] == 'ERROR'
        assert entry['method'] == 'GET'
        assert hostname in entry.get('url', '')
        assert entry['status_code'] == NOT_FOUND
        assert 'scenario_key' in entry

        # Assert these fields exist and are not null
        assert entry.get('timestamp'), "timestamp should exist and not be empty"
        assert entry.get('user_agent'), "user_agent should exist and not be empty"
        assert entry.get('latency_ms') is not None, "latency_ms should exist"

    def test_log_truncate_clears_log_entries(self, app_dir_path, runner: CliRunner, proxy_url: str, hostname, target_workflow_name: str):
        """Test that scaffold request log truncate clears all log entries."""
        # Make another request to ensure we have log entries
        requests.get(
            f'https://{hostname}/another-unrecorded',
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )
        time.sleep(0.5)
        InterceptedRequestsLogger.shutdown()

        # Verify log has entries
        result = runner.invoke(scaffold, ['request', 'log', 'list', target_workflow_name, '--app-dir-path', app_dir_path])
        assert result.exit_code == 0
        assert result.output.strip(), "Log should have entries before truncate"

        # Truncate log entries
        truncate_result = runner.invoke(scaffold, ['request', 'log', 'truncate', target_workflow_name, '--app-dir-path', app_dir_path])
        assert truncate_result.exit_code == 0

        # Verify log is now empty
        list_result = runner.invoke(scaffold, ['request', 'log', 'list', target_workflow_name, '--app-dir-path', app_dir_path])
        assert list_result.exit_code == 0
        assert not list_result.output.strip(), f"Log should be empty after truncate, got: {list_result.output}"

@pytest.mark.e2e
class TestRequestLogWithRecordedRequestsE2e():
    """Test logging behavior when we have both recorded and unrecorded requests."""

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
        yield "request-log-recorded-app"

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def app_dir_path(cls):
        data_dir: DataDir = DataDir.instance()
        path = os.path.abspath(os.path.join(data_dir.tmp_dir_path, '..', '..'))
        yield path

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def api_server(cls):
        with JsonApiServer() as server:
            yield server

    @pytest.fixture(scope='class')
    @classmethod
    def hostname(cls, api_server: JsonApiServer):
        yield api_server.host

    @pytest.fixture(scope='class')
    @classmethod
    def request_url(cls, api_server: JsonApiServer):
        yield api_server.url

    @pytest.fixture(scope='class')
    @classmethod
    def unknown_request_url(cls, api_server: JsonApiServer):
        yield f'{api_server.base_url}/unknown-endpoint'

    @pytest.fixture(scope='class')
    @classmethod
    def service_name(cls):
        yield "local-json-api"

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def proxy_url(cls):
        return "http://localhost:8081"

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def create_scaffold_setup(cls, settings, runner: CliRunner, app_dir_path: str, app_name: str, service_name: str, api_server: JsonApiServer):
        LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
        LocalScaffoldCliInvoker.cli_service_create(
            runner, app_dir_path, api_server.host, service_name, False, port=api_server.port
        )

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def record_then_mock_workflow(cls, create_scaffold_setup, runner: CliRunner, app_dir_path: str, proxy_url: str, settings: Settings, request_url: str):
        """Record a request, then switch to mock workflow for testing."""
        # Pre-generate CA certs so workflow up skips sudo cert install
        CertificateAuthority(certs_dir=DataDir.instance().ca_certs_dir_path).generate_certs()

        # Start record workflow
        LocalScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, WORKFLOW_RECORD_TYPE)
        time.sleep(1)
        settings.load()

        # Record a request
        requests.get(
            request_url,
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        # Stop record workflow
        LocalScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, WORKFLOW_RECORD_TYPE)
        time.sleep(1)

        # Start mock workflow
        LocalScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, WORKFLOW_MOCK_TYPE)
        time.sleep(1)
        settings.load()


        yield

        # Cleanup: stop mock workflow
        LocalScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, WORKFLOW_MOCK_TYPE)
        time.sleep(1)

    def test_successful_mock_logged_at_info_level(self, app_dir_path, record_then_mock_workflow, runner: CliRunner, proxy_url: str, request_url: str, hostname: str):
        """Test that successful mock requests are logged at INFO level (default)."""
        # Clear log first
        runner.invoke(scaffold, ['request', 'log', 'truncate', WORKFLOW_MOCK_TYPE, '--app-dir-path', app_dir_path])

        # Make the recorded request - should succeed with mocked response
        res = requests.get(
            request_url,
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        time.sleep(0.5)
        InterceptedRequestsLogger.shutdown()

        list_result = runner.invoke(scaffold, ['request', 'log', 'list', WORKFLOW_MOCK_TYPE, '--app-dir-path', app_dir_path])
        assert list_result.exit_code == 0

        if res.status_code != 200:
            assert False, f"Expected successful mock (200), got {res.status_code}. Response: {res.text}. Ensure the request was recorded properly before mocking."

        # If the request was successful (200), there should be a "Mock success" log entry
        # because default log level is INFO
        output = list_result.output
        entry = find_log_entry(output, 'Mock success')
        assert entry is not None, f"Expected Mock success log entry, got:\n{output}"

        # Check specific field values
        assert entry['level'] == 'INFO'
        assert entry['method'] == 'GET'
        assert hostname in entry.get('url', '')
        assert entry['status_code'] == 200
        assert 'scenario_key' in entry

        # Assert these fields exist and are not null
        assert entry.get('timestamp'), "timestamp should exist and not be empty"
        assert entry.get('user_agent'), "user_agent should exist and not be empty"
        assert entry.get('latency_ms') is not None, "latency_ms should exist"

    def test_unrecorded_request_logged_as_error(self, app_dir_path, record_then_mock_workflow, runner: CliRunner, proxy_url: str, unknown_request_url: str):
        """Test that unrecorded requests in mock mode are logged as errors."""
        # Clear log first
        runner.invoke(scaffold, ['request', 'log', 'truncate', WORKFLOW_MOCK_TYPE, '--app-dir-path', app_dir_path])

        # Make an unrecorded request - should trigger 499
        res = requests.get(
            unknown_request_url,
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )
        assert res.status_code == NOT_FOUND

        time.sleep(0.5)
        InterceptedRequestsLogger.shutdown()

        list_result = runner.invoke(scaffold, ['request', 'log', 'list', WORKFLOW_MOCK_TYPE, '--app-dir-path', app_dir_path])
        assert list_result.exit_code == 0

        # Should have a Mock failure entry
        entry = find_log_entry(list_result.output, 'Mock failure')
        assert entry is not None, f"Expected Mock failure log entry, got:\n{list_result.output}"
        assert entry['level'] == 'ERROR'
        assert entry['status_code'] == NOT_FOUND

    def test_options_request_not_logged_as_failure(self, app_dir_path, record_then_mock_workflow, runner: CliRunner, proxy_url: str, request_url: str):
        """Test that OPTIONS requests are not logged as mock failures."""
        # Clear log first
        runner.invoke(scaffold, ['request', 'log', 'truncate', WORKFLOW_MOCK_TYPE, '--app-dir-path', app_dir_path])

        # Make an OPTIONS request - should get CORS response, not logged as failure
        res = requests.options(
            request_url,
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        # OPTIONS requests should return 200 with CORS headers
        assert res.status_code == 200

        time.sleep(0.5)
        InterceptedRequestsLogger.shutdown()

        list_result = runner.invoke(scaffold, ['request', 'log', 'list', WORKFLOW_MOCK_TYPE, '--app-dir-path', app_dir_path])
        assert list_result.exit_code == 0

        # Should NOT have a Mock failure entry for OPTIONS request
        entry = find_log_entry(list_result.output, 'Mock failure', method='OPTIONS')
        assert entry is None, f"OPTIONS request should not be logged as Mock failure, got log output:\n{list_result.output}"


@pytest.mark.e2e
class TestRequestLogWithTestWorkflowE2e():
    """Test logging behavior for the test scaffold workflow."""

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
        yield "request-log-test-workflow-app"

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def app_dir_path(cls):
        data_dir: DataDir = DataDir.instance()
        path = os.path.abspath(os.path.join(data_dir.tmp_dir_path, '..', '..'))
        yield path

    @pytest.fixture(scope='class')
    @classmethod
    def hostname(cls):
        # Deterministic API so record-then-test body comparison can pass.
        yield DETERMINISTIC_GET_REQUEST_HOST

    @pytest.fixture(scope='class')
    @classmethod
    def service_name(cls):
        yield "dog-api-test"

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def proxy_url(cls):
        return "http://localhost:8081"

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def create_scaffold_setup(cls, settings, runner: CliRunner, app_dir_path: str, app_name: str, service_name: str, hostname: str):
        LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
        LocalScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, True)
        # Scaffold defaults test policy to none; override in this app so Test report rows are emitted.
        set_test_workflow_policy_found(app_dir_path)

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def record_then_test_workflow(cls, create_scaffold_setup, runner: CliRunner, app_dir_path: str, proxy_url: str, settings: Settings):
        """Record a request, then switch to test workflow for testing."""
        # Pre-generate CA certs so workflow up skips sudo cert install
        CertificateAuthority(certs_dir=DataDir.instance().ca_certs_dir_path).generate_certs()

        # Start record workflow
        LocalScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, WORKFLOW_RECORD_TYPE)
        time.sleep(1)
        settings.load()

        # Record a request

        requests.get(
            DETERMINISTIC_GET_REQUEST_URL,
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        # Stop record workflow
        LocalScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, WORKFLOW_RECORD_TYPE)
        time.sleep(1)

        # Start test workflow
        LocalScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, WORKFLOW_TEST_TYPE)
        time.sleep(1)
        settings.load()

        yield

        # Cleanup: stop test workflow
        LocalScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, WORKFLOW_TEST_TYPE)
        time.sleep(1)

    def test_successful_test_logged_at_info_level(self, app_dir_path, record_then_test_workflow, runner: CliRunner, proxy_url: str):
        """Test that successful test requests are logged at INFO level."""
        # Clear log first
        runner.invoke(scaffold, ['request', 'log', 'truncate', WORKFLOW_TEST_TYPE, '--namespace', WORKFLOW_TEST_TYPE, '--app-dir-path', app_dir_path])

        # Make the recorded request - should succeed with test comparison
        res = requests.get(
            DETERMINISTIC_GET_REQUEST_URL,
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        time.sleep(0.5)
        InterceptedRequestsLogger.shutdown()

        list_result = runner.invoke(scaffold, ['request', 'log', 'list', WORKFLOW_TEST_TYPE, '--namespace', WORKFLOW_TEST_TYPE, '--app-dir-path', app_dir_path])
        assert list_result.exit_code == 0

        if res.status_code != 200:
            assert False, f"Expected successful test (200), got {res.status_code}. Response: {res.text}."

        # Mock success is logged, then a separate Test success report row
        output = list_result.output
        entry = find_log_entry(output, 'Mock success')
        assert entry is not None, f"Expected Mock success log entry, got:\n{output}"

        # Check specific field values
        assert entry['level'] == 'INFO'
        assert entry['method'] == 'GET'
        assert DETERMINISTIC_GET_REQUEST_HOST in entry.get('url', '')
        assert entry['status_code'] == 200
        assert 'scenario_key' in entry

        # Assert these fields exist and are not null
        assert entry.get('timestamp'), "timestamp should exist and not be empty"
        assert entry.get('user_agent'), "user_agent should exist and not be empty"
        assert entry.get('latency_ms') is not None, "latency_ms should exist"

        # Test mode also appends a separate test-report row
        test_entry = find_log_entry(output, 'Test success')
        assert test_entry is not None, f"Expected Test success log entry, got:\n{output}"
        assert test_entry['level'] == 'INFO'
        assert test_entry.get('passed') is True
        assert test_entry.get('skipped') is False
        assert 'row_id' in test_entry
        assert 'expected_response' not in test_entry
        assert res.headers.get('X-Stoobly-Request-Log-Row-Id') == str(test_entry['row_id'])

    def test_unrecorded_request_logged_as_test_failure(self, app_dir_path, record_then_test_workflow, runner: CliRunner, proxy_url: str, deterministic_get_request_unknown_url: str):
        """Test that unrecorded requests in test mode are logged as test failures."""
        # Clear log first
        runner.invoke(scaffold, ['request', 'log', 'truncate', WORKFLOW_TEST_TYPE, '--namespace', WORKFLOW_TEST_TYPE, '--app-dir-path', app_dir_path])

        # Make an unrecorded request - should trigger test failure
        res = requests.get(
            deterministic_get_request_unknown_url,
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )
        assert res.status_code == NOT_FOUND

        time.sleep(0.5)
        InterceptedRequestsLogger.shutdown()

        list_result = runner.invoke(scaffold, ['request', 'log', 'list', WORKFLOW_TEST_TYPE, '--namespace', WORKFLOW_TEST_TYPE, '--app-dir-path', app_dir_path])
        assert list_result.exit_code == 0

        # Mock failure is logged, then a separate Test failure report row
        entry = find_log_entry(list_result.output, 'Mock failure')
        assert entry is not None, f"Expected Mock failure log entry, got:\n{list_result.output}"
        assert entry['level'] == 'ERROR'
        assert entry['status_code'] == NOT_FOUND

        test_entry = find_log_entry(list_result.output, 'Test failure')
        assert test_entry is not None, f"Expected Test failure log entry, got:\n{list_result.output}"
        assert test_entry['level'] == 'ERROR'
        assert test_entry.get('passed') is False
        assert res.headers.get('X-Stoobly-Request-Log-Row-Id') == str(test_entry['row_id'])

    def test_options_request_not_logged_as_test_failure(self, app_dir_path, record_then_test_workflow, runner: CliRunner, proxy_url: str):
        """Test that OPTIONS requests are not logged as test failures."""
        # Clear log first
        runner.invoke(scaffold, ['request', 'log', 'truncate', WORKFLOW_TEST_TYPE, '--namespace', WORKFLOW_TEST_TYPE, '--app-dir-path', app_dir_path])

        # Make an OPTIONS request - should get CORS response, not logged as failure
        res = requests.options(
            DETERMINISTIC_GET_REQUEST_URL,
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        # OPTIONS requests should return 200 with CORS headers
        assert res.status_code == 200

        time.sleep(0.5)
        InterceptedRequestsLogger.shutdown()

        list_result = runner.invoke(scaffold, ['request', 'log', 'list', WORKFLOW_TEST_TYPE, '--namespace', WORKFLOW_TEST_TYPE, '--app-dir-path', app_dir_path])
        assert list_result.exit_code == 0

        # Should NOT have a Mock failure entry for OPTIONS request
        entry = find_log_entry(list_result.output, 'Mock failure', method='OPTIONS')
        assert entry is None, f"OPTIONS request should not be logged as Test failure, got log output:\n{list_result.output}"


@pytest.mark.e2e
class TestRequestLogWithRecordWorkflowE2e():
    """Test that request logging works in the record scaffold workflow."""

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
        yield "request-log-record-workflow-app"

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def app_dir_path(cls):
        data_dir: DataDir = DataDir.instance()
        path = os.path.abspath(os.path.join(data_dir.tmp_dir_path, '..', '..'))
        yield path

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def api_server(cls):
        with JsonApiServer() as server:
            yield server

    @pytest.fixture(scope='class')
    @classmethod
    def hostname(cls, api_server: JsonApiServer):
        yield api_server.host

    @pytest.fixture(scope='class')
    @classmethod
    def request_url(cls, api_server: JsonApiServer):
        yield api_server.url

    @pytest.fixture(scope='class')
    @classmethod
    def service_name(cls):
        yield "local-json-api-record"

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def proxy_url(cls):
        return "http://localhost:8081"

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def create_scaffold_setup(cls, settings, runner: CliRunner, app_dir_path: str, app_name: str, service_name: str, api_server: JsonApiServer):
        LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
        LocalScaffoldCliInvoker.cli_service_create(
            runner, app_dir_path, api_server.host, service_name, False, port=api_server.port
        )

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def record_workflow(cls, create_scaffold_setup, runner: CliRunner, app_dir_path: str, proxy_url: str, settings: Settings):
        """Start record workflow for testing."""
        # Pre-generate CA certs so workflow up skips sudo cert install
        CertificateAuthority(certs_dir=DataDir.instance().ca_certs_dir_path).generate_certs()

        LocalScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, WORKFLOW_RECORD_TYPE)
        time.sleep(1)
        settings.load()


        yield

        LocalScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, WORKFLOW_RECORD_TYPE)
        time.sleep(1)

    def test_successful_record_logged_at_info_level(self, app_dir_path, record_workflow, runner: CliRunner, proxy_url: str, request_url: str, hostname: str):
        """Test that successfully recorded requests are logged at INFO level."""
        runner.invoke(scaffold, ['request', 'log', 'truncate', WORKFLOW_RECORD_TYPE, '--app-dir-path', app_dir_path])

        res = requests.get(
            request_url,
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        time.sleep(0.5)
        InterceptedRequestsLogger.shutdown()

        list_result = runner.invoke(scaffold, ['request', 'log', 'list', WORKFLOW_RECORD_TYPE, '--app-dir-path', app_dir_path])
        assert list_result.exit_code == 0

        if res.status_code != 200:
            assert False, f"Expected successful record (200), got {res.status_code}. Response: {res.text}."

        output = list_result.output
        entry = find_log_entry(output, 'Record success')
        assert entry is not None, f"Expected 'Record success' log entry, got:\n{output}"

        assert entry['level'] == 'INFO'
        assert entry['method'] == 'GET'
        assert hostname in entry.get('url', '')
        assert entry['status_code'] == 200

        assert entry.get('timestamp'), "timestamp should exist and not be empty"
        assert entry.get('user_agent'), "user_agent should exist and not be empty"
        assert entry.get('latency_ms') is not None, "latency_ms should exist"

    def test_options_request_not_logged_as_failure(self, app_dir_path, record_workflow, runner: CliRunner, proxy_url: str, request_url: str):
        """Test that OPTIONS requests are not logged as record failures."""
        runner.invoke(scaffold, ['request', 'log', 'truncate', WORKFLOW_RECORD_TYPE, '--app-dir-path', app_dir_path])

        # In record mode, OPTIONS is forwarded to the real server.
        # Unlike mock mode, there is no synthetic CORS 200 — status code is not relevant here.
        requests.options(
            request_url,
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        time.sleep(0.5)
        InterceptedRequestsLogger.shutdown()

        list_result = runner.invoke(scaffold, ['request', 'log', 'list', WORKFLOW_RECORD_TYPE, '--app-dir-path', app_dir_path])
        assert list_result.exit_code == 0

        entry = find_log_entry(list_result.output, 'Record failure', method='OPTIONS')
        assert entry is None, f"OPTIONS request should not be logged as Record failure, got log output:\n{list_result.output}"


@pytest.mark.e2e
class TestRequestLogWithDevelopWorkflowE2e():
    """Test that request logging works in the develop scaffold workflow."""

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
        yield "request-log-develop-workflow-app"

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def app_dir_path(cls):
        data_dir: DataDir = DataDir.instance()
        path = os.path.abspath(os.path.join(data_dir.tmp_dir_path, '..', '..'))
        yield path

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def api_server(cls):
        with JsonApiServer() as server:
            yield server

    @pytest.fixture(scope='class')
    @classmethod
    def hostname(cls, api_server: JsonApiServer):
        yield api_server.host

    @pytest.fixture(scope='class')
    @classmethod
    def request_url(cls, api_server: JsonApiServer):
        yield api_server.url

    @pytest.fixture(scope='class')
    @classmethod
    def service_name(cls):
        yield "local-json-api-develop"

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def proxy_url(cls):
        return "http://localhost:8081"

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def create_scaffold_setup(cls, settings, runner: CliRunner, app_dir_path: str, app_name: str, service_name: str, api_server: JsonApiServer):
        LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
        LocalScaffoldCliInvoker.cli_service_create(
            runner, app_dir_path, api_server.host, service_name, False, port=api_server.port
        )

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def develop_workflow(cls, create_scaffold_setup, runner: CliRunner, app_dir_path: str, proxy_url: str, settings: Settings):
        """Start develop workflow for testing."""
        # Pre-generate CA certs so workflow up skips sudo cert install
        CertificateAuthority(certs_dir=DataDir.instance().ca_certs_dir_path).generate_certs()

        LocalScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, WORKFLOW_DEVELOP_TYPE)
        time.sleep(1)
        settings.load()


        yield

        LocalScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, WORKFLOW_DEVELOP_TYPE)
        time.sleep(1)

    def test_successful_develop_logged_at_info_level(self, app_dir_path, develop_workflow, runner: CliRunner, proxy_url: str, request_url: str, hostname: str):
        """Test that successfully developed requests are logged at INFO level."""
        runner.invoke(scaffold, ['request', 'log', 'truncate', WORKFLOW_DEVELOP_TYPE, '--app-dir-path', app_dir_path])

        res = requests.get(
            request_url,
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        time.sleep(0.5)
        InterceptedRequestsLogger.shutdown()

        list_result = runner.invoke(scaffold, ['request', 'log', 'list', WORKFLOW_DEVELOP_TYPE, '--app-dir-path', app_dir_path])
        assert list_result.exit_code == 0

        if res.status_code != 200:
            assert False, f"Expected successful develop (200), got {res.status_code}. Response: {res.text}."

        output = list_result.output
        entry = find_log_entry(output, 'Develop success')
        assert entry is not None, f"Expected 'Develop success' log entry, got:\n{output}"

        assert entry['level'] == 'INFO'
        assert entry['method'] == 'GET'
        assert hostname in entry.get('url', '')
        assert entry['status_code'] == 200

        assert entry.get('timestamp'), "timestamp should exist and not be empty"
        assert entry.get('user_agent'), "user_agent should exist and not be empty"
        assert entry.get('latency_ms') is not None, "latency_ms should exist"

    def test_options_request_not_logged_as_failure(self, app_dir_path, develop_workflow, runner: CliRunner, proxy_url: str, request_url: str):
        """Test that OPTIONS requests are not logged as develop failures."""
        runner.invoke(scaffold, ['request', 'log', 'truncate', WORKFLOW_DEVELOP_TYPE, '--app-dir-path', app_dir_path])

        # In develop mode, OPTIONS is forwarded to the real server.
        # It should not appear as a "Develop failure" in the request log.
        requests.options(
            request_url,
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        time.sleep(0.5)
        InterceptedRequestsLogger.shutdown()

        list_result = runner.invoke(scaffold, ['request', 'log', 'list', WORKFLOW_DEVELOP_TYPE, '--app-dir-path', app_dir_path])
        assert list_result.exit_code == 0

        entry = find_log_entry(list_result.output, 'Develop failure', method='OPTIONS')
        assert entry is None, f"OPTIONS request should not be logged as Develop failure, got log output:\n{list_result.output}"


@pytest.mark.e2e
class TestRequestLogFromDifferentWorkingDirectory():
    """Test that --app-dir-path flag allows viewing logs from a different working directory."""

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
        yield "request-log-diff-cwd-app"

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def app_dir_path(cls):
        data_dir: DataDir = DataDir.instance()
        path = os.path.abspath(os.path.join(data_dir.tmp_dir_path, '..', '..'))
        yield path

    @pytest.fixture(scope='class')
    @classmethod
    def different_working_dir(cls):
        """Create a completely different directory to simulate user's actual working directory.

        Uses tempfile.mkdtemp directly in /tmp to ensure the directory is truly isolated
        and has no .stoobly folder in any parent directory (which DataDir.find_data_dir would find).
        """
        different_dir = tempfile.mkdtemp(prefix="different_cwd_", dir="/tmp")
        yield different_dir
        shutil.rmtree(different_dir, ignore_errors=True)

    @pytest.fixture(scope='class')
    @classmethod
    def hostname(cls):
        yield "docs.stoobly.com"

    @pytest.fixture(scope='class')
    @classmethod
    def service_name(cls):
        yield "test-api-diff-cwd"

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def target_workflow_name(cls):
        yield WORKFLOW_MOCK_TYPE

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def proxy_url(cls):
        return "http://localhost:8081"

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def create_scaffold_setup(cls, settings, runner: CliRunner, app_dir_path: str, app_name: str, service_name: str, hostname: str):
        LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
        LocalScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, True)

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def workflow_up(cls, create_scaffold_setup, runner: CliRunner, app_dir_path: str, target_workflow_name: str, settings: Settings, proxy_url: str, hostname: str):
        """Start mock workflow for testing."""
        LocalScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
        time.sleep(1)
        settings.load()

        wait_for_forward_proxy_intercept(proxy_url, hostname)

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def workflow_down(cls, workflow_up, runner: CliRunner, app_dir_path: str, proxy_url: str, target_workflow_name: str):
        yield

        LocalScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)
        time.sleep(1)

    def test_log_list_with_app_dir_path_from_different_directory(
        self, app_dir_path: str, different_working_dir: str, hostname: str, runner: CliRunner, proxy_url: str, target_workflow_name: str
    ):
        """
        Test that scaffold request log list works with --app-dir-path when running from a different directory.

        This simulates the bug where users cd to their app directory but logs are in the context directory.
        Without --app-dir-path, logs would not be found.
        With --app-dir-path pointing to the correct location, logs are retrieved.
        """
        # Clear any existing logs
        runner.invoke(scaffold, ['request', 'log', 'truncate', target_workflow_name, '--app-dir-path', app_dir_path])

        # Make a request to generate log entries
        res = requests.get(
            f'https://{hostname}/test-different-cwd',
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )
        assert res.status_code == NOT_FOUND

        time.sleep(0.5)
        InterceptedRequestsLogger.shutdown()

        # Save original directory
        original_cwd = os.getcwd()

        # Save the original DataDir instances to restore later
        original_data_dir_instances = DataDir._instances

        try:
            # Change to a completely different directory (simulating user being in their app dir)
            os.chdir(different_working_dir)

            # Reset DataDir singleton cache to force fresh lookup from new cwd
            # This is critical because DataDir.instance() is cached at module import time
            # in scaffold_cli.py, and we need a fresh lookup for the test to work correctly
            DataDir._instances = None

            # Without --app-dir-path, logs should not be found (empty output or error)
            result_without_flag = runner.invoke(scaffold, ['request', 'log', 'list', target_workflow_name])
            # The output should be empty because there's no .stoobly in different_working_dir
            assert not result_without_flag.output.strip() or 'Mock failure' not in result_without_flag.output, \
                "Logs should NOT be found without --app-dir-path from a different directory"

            # With --app-dir-path, logs SHOULD be found
            result_with_flag = runner.invoke(scaffold, ['request', 'log', 'list', target_workflow_name, '--app-dir-path', app_dir_path])
            assert result_with_flag.exit_code == 0
            assert result_with_flag.output.strip(), "Logs should be found with --app-dir-path"

            entry = find_log_entry(result_with_flag.output, 'Mock failure')
            assert entry is not None, f"Expected 'Mock failure' log entry with --app-dir-path, got:\n{result_with_flag.output}"
            assert entry['level'] == 'ERROR'
            assert hostname in entry.get('url', '')

        finally:
            # Restore original directory and DataDir instances
            os.chdir(original_cwd)
            DataDir._instances = original_data_dir_instances


class TestScaffoldRequestLogCliParams:
    """Unit tests for scaffold request log CLI parameter handling."""

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def settings(cls):
        return reset()

    @pytest.fixture
    def runner(self):
        return CliRunner()

    @pytest.fixture(autouse=True)
    def skip_scaffold_validation(self):
        # These tests cover CLI parsing with the logger mocked; scaffold validation is tested separately
        with patch.object(App, 'valid', new_callable=PropertyMock, return_value=True):
            yield

    def test_log_list_without_args_uses_defaults(self, runner):
        """scaffold request log list with workflow_name passes None for namespace."""
        with patch.object(ScaffoldInterceptedRequestsLogger, 'dump_logs') as mock_dump:
            result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock'])
            assert result.exit_code == 0
            mock_dump.assert_called_once()
            call_kwargs = mock_dump.call_args.kwargs
            assert call_kwargs['workflow'] == 'mock'
            assert call_kwargs['namespace'] is None
            assert isinstance(call_kwargs['workflow_namespace'], WorkflowNamespace)
            assert call_kwargs['workflow_namespace'].namespace == 'mock'

    def test_log_truncate_without_args_uses_defaults(self, runner):
        """scaffold request log truncate with workflow_name passes None for namespace."""
        with patch.object(ScaffoldInterceptedRequestsLogger, 'truncate') as mock_truncate:
            result = runner.invoke(scaffold, ['request', 'log', 'truncate', 'mock'])
            assert result.exit_code == 0
            mock_truncate.assert_called_once()
            call_kwargs = mock_truncate.call_args.kwargs
            assert call_kwargs['workflow'] == 'mock'
            assert call_kwargs['namespace'] is None
            assert isinstance(call_kwargs['workflow_namespace'], WorkflowNamespace)
            assert call_kwargs['workflow_namespace'].namespace == 'mock'

    def test_log_list_accepts_workflow_name_argument(self, runner):
        """scaffold request log list accepts workflow_name as positional argument."""
        with patch.object(ScaffoldInterceptedRequestsLogger, 'dump_logs') as mock_dump:
            result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock'])
            assert result.exit_code == 0
            mock_dump.assert_called_once()
            call_kwargs = mock_dump.call_args.kwargs
            assert call_kwargs['workflow'] == 'mock'
            assert call_kwargs['namespace'] is None
            assert isinstance(call_kwargs['workflow_namespace'], WorkflowNamespace)
            assert call_kwargs['workflow_namespace'].namespace == 'mock'

    def test_log_list_accepts_namespace_option(self, runner):
        """scaffold request log list accepts --namespace option."""
        with patch.object(ScaffoldInterceptedRequestsLogger, 'dump_logs') as mock_dump:
            result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock', '--namespace', 'test-ns'])
            assert result.exit_code == 0
            mock_dump.assert_called_once()
            call_kwargs = mock_dump.call_args.kwargs
            assert call_kwargs['workflow'] == 'mock'
            assert call_kwargs['namespace'] == 'test-ns'
            assert isinstance(call_kwargs['workflow_namespace'], WorkflowNamespace)
            assert call_kwargs['workflow_namespace'].namespace == 'test-ns'

    def test_log_list_accepts_both_workflow_and_namespace(self, runner):
        """scaffold request log list accepts both workflow_name and --namespace."""
        with patch.object(ScaffoldInterceptedRequestsLogger, 'dump_logs') as mock_dump:
            result = runner.invoke(scaffold, ['request', 'log', 'list', 'record', '--namespace', 'prod'])
            assert result.exit_code == 0
            mock_dump.assert_called_once()
            call_kwargs = mock_dump.call_args.kwargs
            assert call_kwargs['workflow'] == 'record'
            assert call_kwargs['namespace'] == 'prod'
            assert isinstance(call_kwargs['workflow_namespace'], WorkflowNamespace)
            assert call_kwargs['workflow_namespace'].namespace == 'prod'

    def test_log_truncate_accepts_workflow_name_argument(self, runner):
        """scaffold request log truncate accepts workflow_name as positional argument."""
        with patch.object(ScaffoldInterceptedRequestsLogger, 'truncate') as mock_truncate:
            result = runner.invoke(scaffold, ['request', 'log', 'truncate', 'mock'])
            assert result.exit_code == 0
            mock_truncate.assert_called_once()
            call_kwargs = mock_truncate.call_args.kwargs
            assert call_kwargs['workflow'] == 'mock'
            assert call_kwargs['namespace'] is None
            assert isinstance(call_kwargs['workflow_namespace'], WorkflowNamespace)
            assert call_kwargs['workflow_namespace'].namespace == 'mock'

    def test_log_truncate_accepts_namespace_option(self, runner):
        """scaffold request log truncate accepts --namespace option."""
        with patch.object(ScaffoldInterceptedRequestsLogger, 'truncate') as mock_truncate:
            result = runner.invoke(scaffold, ['request', 'log', 'truncate', 'mock', '--namespace', 'test-ns'])
            assert result.exit_code == 0
            mock_truncate.assert_called_once()
            call_kwargs = mock_truncate.call_args.kwargs
            assert call_kwargs['workflow'] == 'mock'
            assert call_kwargs['namespace'] == 'test-ns'
            assert isinstance(call_kwargs['workflow_namespace'], WorkflowNamespace)
            assert call_kwargs['workflow_namespace'].namespace == 'test-ns'

    def test_log_truncate_accepts_both_workflow_and_namespace(self, runner):
        """scaffold request log truncate accepts both workflow_name and --namespace."""
        with patch.object(ScaffoldInterceptedRequestsLogger, 'truncate') as mock_truncate:
            result = runner.invoke(scaffold, ['request', 'log', 'truncate', 'record', '--namespace', 'prod'])
            assert result.exit_code == 0
            mock_truncate.assert_called_once()
            call_kwargs = mock_truncate.call_args.kwargs
            assert call_kwargs['workflow'] == 'record'
            assert call_kwargs['namespace'] == 'prod'
            assert isinstance(call_kwargs['workflow_namespace'], WorkflowNamespace)
            assert call_kwargs['workflow_namespace'].namespace == 'prod'


class TestScaffoldRequestLogAppDirPathFromDifferentCwd:
    """Unit test: --app-dir-path must work outside a Stoobly context cwd."""

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def settings(cls):
        return reset()

    def test_log_list_with_app_dir_path_does_not_require_cwd_context(self, tmp_path):
        """
        After App split context from app dir, App.valid requires cwd's .stoobly.
        Request log list only needs the scaffold under --app-dir-path, so it must
        succeed when cwd has no Stoobly context.
        """
        app_dir = tmp_path / 'scaffold-app'
        services_config = app_dir / DATA_DIR_NAME / SERVICES_CONFIG_FILE_PATH
        services_config.parent.mkdir(parents=True)
        services_config.write_text('')

        other_cwd = tempfile.mkdtemp(prefix='request_log_cwd_', dir='/tmp')
        original_cwd = os.getcwd()
        original_data_dir_instances = DataDir._instances

        try:
            os.chdir(other_cwd)
            DataDir._instances = None

            with patch.object(ScaffoldInterceptedRequestsLogger, 'dump_logs') as mock_dump:
                runner = CliRunner()
                result = runner.invoke(
                    scaffold,
                    ['request', 'log', 'list', 'mock', '--app-dir-path', str(app_dir)],
                )

            assert result.exit_code == 0, result.output or result.exception
            mock_dump.assert_called_once()
            workflow_namespace = mock_dump.call_args.kwargs['workflow_namespace']
            assert isinstance(workflow_namespace, WorkflowNamespace)
            assert workflow_namespace.app.app_dir_path == os.path.abspath(str(app_dir))
        finally:
            os.chdir(original_cwd)
            DataDir._instances = original_data_dir_instances
            shutil.rmtree(other_cwd, ignore_errors=True)


class TestScaffoldRequestLogListFiltering:
    """Unit tests for scaffold request log list filtering via CLI options."""

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def settings(cls):
        return reset()

    @pytest.fixture(autouse=True)
    def skip_scaffold_validation(self):
        # Logs are read from a pre-built file below, not from a scaffold app
        with patch.object(App, 'valid', new_callable=PropertyMock, return_value=True):
            yield

    @pytest.fixture(autouse=True)
    def setup(self):
        """Write a pre-built log file and configure the scaffold logger to use it."""
        temp_dir = tempfile.mkdtemp()
        log_path = os.path.join(temp_dir, 'requests.json')

        entries = [
            {"timestamp": "2024-01-01T00:00:00", "level": "INFO", "message": "Mock success", "method": "GET", "url": "https://example.com/api/test", "status_code": 200, "scenario_key": "sk-1", "service_name": "svc-a"},
            {"timestamp": "2024-01-01T00:00:01", "level": "ERROR", "message": "Mock failure", "method": "POST", "url": "https://example.com/api/test", "status_code": 499, "scenario_key": "sk-1", "service_name": "svc-a"},
            {"timestamp": "2024-01-01T00:00:02", "level": "INFO", "message": "Mock success", "method": "POST", "url": "https://example.com/api/users", "status_code": 201, "scenario_key": "sk-2", "request_key": "rk-1", "test_title": "Create User", "service_name": "svc-b", "namespace": "ns-1"},
        ]

        with open(log_path, 'w') as f:
            for entry in entries:
                f.write(json.dumps(entry) + '\n')

        # ScaffoldInterceptedRequestsLogger._get_file_path() only uses the cached
        # _file_path when workflow is None, so mock _get_file_path directly to
        # inject our temp log file regardless of workflow/namespace arguments.
        with patch.object(ScaffoldInterceptedRequestsLogger, '_get_file_path', return_value=log_path):
            yield

        shutil.rmtree(temp_dir, ignore_errors=True)

    def test_filter_by_method_via_cli(self):
        """Filter by method via CLI."""
        runner = CliRunner()
        result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock', '--method', 'GET'])
        assert result.exit_code == 0
        assert 'Mock success' in result.output
        assert '"method": "GET"' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_filter_by_status_code_via_cli(self):
        """Filter by status code via CLI."""
        runner = CliRunner()
        result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock', '--status-code', '499'])
        assert result.exit_code == 0
        assert 'Mock failure' in result.output
        assert '"status_code": 499' in result.output
        assert 'Mock success' not in result.output

    def test_filter_by_level_via_cli(self):
        """Filter by level via CLI."""
        runner = CliRunner()
        result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock', '--level', 'error'])
        assert result.exit_code == 0
        assert 'Mock failure' in result.output
        assert '"level": "ERROR"' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_filter_by_message_via_cli(self):
        """Filter by message via CLI."""
        runner = CliRunner()
        result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock', '--message', 'Mock success'])
        assert result.exit_code == 0
        assert 'Mock success' in result.output
        assert 'Mock failure' not in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 2

    def test_filter_by_scenario_key_via_cli(self):
        """Filter by scenario key via CLI."""
        runner = CliRunner()
        result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock', '--scenario-key', 'sk-2'])
        assert result.exit_code == 0
        assert '"scenario_key": "sk-2"' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_filter_by_url_via_cli(self):
        """Filter by URL substring via CLI."""
        runner = CliRunner()
        result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock', '--url', '/api/users'])
        assert result.exit_code == 0
        assert 'https://example.com/api/users' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_filter_by_request_key_via_cli(self):
        """Filter by request key via CLI."""
        runner = CliRunner()
        result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock', '--request-key', 'rk-1'])
        assert result.exit_code == 0
        assert '"request_key": "rk-1"' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_filter_by_test_title_via_cli(self):
        """Filter by test title via CLI."""
        runner = CliRunner()
        result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock', '--test-title', 'Create User'])
        assert result.exit_code == 0
        assert '"test_title": "Create User"' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_multiple_filters_via_cli(self):
        """Multiple filters via CLI."""
        runner = CliRunner()
        result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock', '--method', 'POST', '--level', 'ERROR'])
        assert result.exit_code == 0
        assert 'Mock failure' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_no_filters_returns_all(self):
        """No filters returns all entries."""
        runner = CliRunner()
        result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock'])
        assert result.exit_code == 0
        assert 'Mock success' in result.output
        assert 'Mock failure' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 3

    def test_filter_by_service_name_via_cli(self):
        """Filter by service name via CLI (scaffold-specific filter)."""
        runner = CliRunner()
        result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock', '--service-name', 'svc-b'])
        assert result.exit_code == 0
        assert '"service_name": "svc-b"' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_namespace_is_routing_not_filter(self):
        """--namespace routes to the correct log file; it is not a content filter."""
        runner = CliRunner()
        result = runner.invoke(scaffold, ['request', 'log', 'list', 'mock', '--namespace', 'ns-1'])
        assert result.exit_code == 0
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 3
