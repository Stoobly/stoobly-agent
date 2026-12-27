import json
import pytest
import requests
import time

from click.testing import CliRunner
from typing import Optional

from stoobly_agent.test.test_helper import reset  # must be first: calls reset() at module level to initialise settings before other CLI modules import
from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.app.cli.scaffold.constants import (
    PROXY_MODE_FORWARD,
    WORKFLOW_MOCK_TYPE,
    WORKFLOW_DEVELOP_TYPE,
    WORKFLOW_RECORD_TYPE,
)
from stoobly_agent.app.proxy.constants.custom_response_codes import NOT_FOUND
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.test.api_server import DEFAULT_PATH
from stoobly_agent.test.app.cli.scaffold.docker.cli_invoker import ScaffoldCliInvoker, _append_error_to_tmp_log, _dump_docker_state
from stoobly_agent.test.app.cli.scaffold.docker.json_api_container import REMOTE_JSON_API_HOSTNAME, container_json_api


def find_log_entry(output: str, message: str, method: str = None, path: str = None) -> Optional[dict]:
    for line in output.strip().split('\n'):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
            if entry.get('message') == message:
                if method is not None and entry.get('method') != method:
                    continue
                if path is not None and not entry.get('url', '').endswith(path):
                    continue
                return entry
        except json.JSONDecodeError:
            continue
    return None


def wait_for_forward_proxy_intercept(
    proxy_url: str,
    hostname: str,
    timeout: float = 30.0,
    interval: float = 0.5,
    path: str = '/__intercept_ready__',
) -> bool:
    """Poll until the forward proxy is intercepting (returns 499 for unrecorded requests)."""
    deadline = time.time() + timeout
    last_status = None
    last_exc = None
    probe_path = path if path.startswith('/') else f'/{path}'
    while time.time() < deadline:
        try:
            resp = requests.get(
                f'http://{hostname}{probe_path}',
                proxies={'http': proxy_url, 'https': proxy_url},
                verify=False,
                timeout=5.0,
            )
            last_status = resp.status_code
            if resp.status_code == NOT_FOUND:
                return True
        except Exception as e:
            last_exc = e
        time.sleep(interval)
    _append_error_to_tmp_log([
        f"wait_for_forward_proxy_intercept timed out after {timeout}s",
        f"Last HTTP status: {last_status}",
        f"Last exception: {last_exc}",
    ])
    return False


def wait_for_forward_proxy_ready(proxy_url: str, hostname: str, timeout: float = 30.0, interval: float = 0.5, scheme: str = 'http') -> bool:
    """Poll until the forward proxy is accepting and processing requests."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            requests.get(
                f'{scheme}://{hostname}/',
                proxies={'http': proxy_url, 'https': proxy_url},
                verify=False,
                timeout=5.0,
            )
            return True
        except Exception:
            pass  # proxy not ready or transient error — keep polling
        time.sleep(interval)
    return False


def wait_for_record_active(proxy_url: str, hostname: str, runner, workflow_name: str, app_dir_path: str, timeout: float = 120.0, interval: float = 0.5, scheme: str = 'http', path: str = '/') -> bool:
    """Poll until the forward proxy is actively recording."""
    runner.invoke(scaffold, [
        'request', 'log', 'truncate', workflow_name,
        '--app-dir-path', app_dir_path
    ])

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            requests.get(
                f'{scheme}://{hostname}{path}',
                proxies={'http': proxy_url, 'https': proxy_url},
                verify=False,
                timeout=5.0,
            )
        except Exception:
            pass
        time.sleep(interval)
        result = runner.invoke(scaffold, [
            'request', 'log', 'list', workflow_name,
            '--app-dir-path', app_dir_path
        ])
        if result.exit_code == 0 and result.output.strip():
            if find_log_entry(result.output, 'Record success') or find_log_entry(result.output, 'Record failure'):
                return True
    return False


def wait_for_develop_active_forward(proxy_url: str, hostname: str, runner, workflow_name: str, app_dir_path: str, timeout: float = 60.0, interval: float = 0.5) -> bool:
    """Poll until the forward proxy is actively developing (writing request log entries)."""
    runner.invoke(scaffold, ['request', 'log', 'truncate', workflow_name, '--app-dir-path', app_dir_path])
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            requests.get(f'http://{hostname}/', proxies={'http': proxy_url, 'https': proxy_url}, verify=False, timeout=5.0)
        except Exception:
            pass
        time.sleep(interval)
        result = runner.invoke(scaffold, ['request', 'log', 'list', workflow_name, '--app-dir-path', app_dir_path])
        if result.exit_code == 0 and result.output.strip():
            if find_log_entry(result.output, 'Develop success') or find_log_entry(result.output, 'Develop failure'):
                return True
    return False


def poll_for_log_entry(runner, workflow_name, app_dir_path, message, path, max_retries=120, interval=0.25):
    """Poll scaffold request log list until an entry for ``path`` appears.

    Matching on path skips late entries from readiness probes and earlier tests.
    Default wait is ~30s so async record uploads (executor + log queue) can finish in CI.
    """
    for _ in range(max_retries):
        time.sleep(interval)
        result = runner.invoke(scaffold, [
            'request', 'log', 'list', workflow_name,
            '--app-dir-path', app_dir_path
        ])
        if result.exit_code == 0 and result.output.strip():
            entry = find_log_entry(result.output, message, path=path)
            if entry is not None:
                return entry
    return None


@pytest.mark.e2e
class TestDockerRequestLogE2e():

    @pytest.fixture(scope='module', autouse=True)
    @classmethod
    def settings(cls):
        return reset()

    @pytest.fixture(scope='module')
    @classmethod
    def runner(cls):
        yield CliRunner()

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def temp_dir(cls):
        data_dir_path = DataDir.instance().path
        tmp_path = data_dir_path[:data_dir_path.rfind('/')]
        yield tmp_path

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def app_dir_path(cls, temp_dir):
        yield temp_dir

    @pytest.fixture(scope='class')
    @classmethod
    def hostname(cls):
        yield "http.badssl.com"

    class TestForwardProxyMockRequestLog():

        @pytest.fixture(scope='class')
        @classmethod
        def app_name(cls):
            yield "docker-request-log-forward"

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            yield "external-service"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def target_workflow_name(cls):
            yield WORKFLOW_MOCK_TYPE

        @pytest.fixture(scope='class')
        @classmethod
        def proxy_url(cls):
            yield "http://localhost:8080"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_scaffold_setup(cls, runner, app_dir_path, app_name, hostname, service_name):
            ScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name, proxy_mode=PROXY_MODE_FORWARD)
            ScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, False)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def setup_workflow_up(cls, create_scaffold_setup, runner, app_dir_path, target_workflow_name, proxy_url, hostname):
            ScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
            success = wait_for_forward_proxy_intercept(proxy_url, hostname)
            if not success:
                _dump_docker_state()
            assert success, "Forward proxy did not enter mock-intercept mode"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def cleanup_after_all(cls, setup_workflow_up, runner, app_dir_path, target_workflow_name):
            yield
            ScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)

        def test_mock_failure_logged(self, runner, app_dir_path, hostname, target_workflow_name, proxy_url):
            """Make an unrecorded request through the forward proxy and verify a Mock failure log entry appears."""
            requests.get(
                f'http://{hostname}/',
                proxies={'http': proxy_url, 'https': proxy_url},
                verify=False
            )

            entry = poll_for_log_entry(runner, target_workflow_name, app_dir_path, 'Mock failure', '/')
            assert entry is not None, "Expected 'Mock failure' log entry but none appeared"
            assert entry['level'] == 'ERROR'
            assert entry['method'] == 'GET'
            assert hostname in entry.get('url', '')
            assert entry['status_code'] == NOT_FOUND
            assert entry.get('timestamp'), "timestamp should exist and not be empty"
            assert entry.get('latency_ms') is not None, "latency_ms should exist"

        def test_log_truncate_clears_entries(self, runner, app_dir_path, hostname, target_workflow_name, proxy_url):
            """Verify that deleting logs clears all entries."""
            requests.get(
                f'http://{hostname}/another-unrecorded',
                proxies={'http': proxy_url, 'https': proxy_url},
                verify=False
            )

            entry = poll_for_log_entry(runner, target_workflow_name, app_dir_path, 'Mock failure', '/another-unrecorded')
            assert entry is not None, "Expected log entries before truncate"

            truncate_result = runner.invoke(scaffold, [
                'request', 'log', 'truncate', target_workflow_name,
                '--app-dir-path', app_dir_path
            ])
            assert truncate_result.exit_code == 0

            list_result = runner.invoke(scaffold, [
                'request', 'log', 'list', target_workflow_name,
                '--app-dir-path', app_dir_path
            ])
            assert list_result.exit_code == 0
            assert not list_result.output.strip(), f"Log should be empty after truncate, got: {list_result.output}"


@pytest.mark.e2e
class TestDockerRecordRequestLogE2e():

    @pytest.fixture(scope='module', autouse=True)
    @classmethod
    def settings(cls):
        return reset('stoobly-agent-test-record')

    @pytest.fixture(scope='module')
    @classmethod
    def runner(cls):
        yield CliRunner()

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def temp_dir(cls):
        data_dir_path = DataDir.instance().path
        tmp_path = data_dir_path[:data_dir_path.rfind('/')]
        yield tmp_path

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def app_dir_path(cls, temp_dir):
        yield temp_dir

    @pytest.fixture(scope='class')
    @classmethod
    def hostname(cls):
        yield REMOTE_JSON_API_HOSTNAME

    class TestForwardProxyRecordRequestLog():

        @pytest.fixture(scope='class')
        @classmethod
        def app_name(cls):
            yield "docker-request-log-forward-record"

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            yield "external-service-record"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def target_workflow_name(cls):
            yield WORKFLOW_RECORD_TYPE

        @pytest.fixture(scope='class')
        @classmethod
        def proxy_url(cls):
            yield "http://localhost:8080"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_scaffold_setup(cls, runner, app_dir_path, app_name, hostname, service_name):
            ScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name, proxy_mode=PROXY_MODE_FORWARD)
            # Not --local: the proxy resolves hostname itself, as it would for a remote site
            ScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, False)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def remote_upstream(cls, create_scaffold_setup, runner, app_dir_path, target_workflow_name, hostname):
            ScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
            try:
                with container_json_api(hostname, f'{target_workflow_name}-gateway.service-1'):
                    yield
            finally:
                # The container is gone by now, so down can remove the network
                ScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def setup_workflow_up(cls, remote_upstream, runner, app_dir_path, target_workflow_name, proxy_url, hostname):
            assert wait_for_forward_proxy_ready(proxy_url, hostname), "Forward proxy did not become ready"
            success = wait_for_record_active(proxy_url, hostname, runner, target_workflow_name, app_dir_path)
            if not success:
                _dump_docker_state()
            assert success, "Forward proxy did not enter record mode"

        def test_record_success_logged(self, runner, app_dir_path, hostname, target_workflow_name, proxy_url):
            """Make a request through the forward proxy record workflow and verify a Record success log entry appears."""
            runner.invoke(scaffold, ['request', 'log', 'truncate', target_workflow_name, '--app-dir-path', app_dir_path])

            res = requests.get(
                f'http://{hostname}{DEFAULT_PATH}',
                proxies={'http': proxy_url, 'https': proxy_url},
                verify=False
            )
            assert res.status_code == 200, f"Request did not reach the upstream: {res.status_code} {res.text}"

            entry = poll_for_log_entry(runner, target_workflow_name, app_dir_path, 'Record success', DEFAULT_PATH)

            assert entry is not None, "Expected 'Record success' log entry but none appeared"
            assert entry['level'] == 'INFO'
            assert entry['method'] == 'GET'
            assert hostname in entry.get('url', '')
            assert entry.get('timestamp'), "timestamp should exist and not be empty"
            assert entry.get('latency_ms') is not None, "latency_ms should exist"

        def test_log_truncate_clears_entries(self, runner, app_dir_path, hostname, target_workflow_name, proxy_url):
            """Verify that deleting logs clears all entries."""
            requests.get(
                f'http://{hostname}/another-path',
                proxies={'http': proxy_url, 'https': proxy_url},
                verify=False
            )

            entry = poll_for_log_entry(runner, target_workflow_name, app_dir_path, 'Record success', '/another-path')
            assert entry is not None, "Expected log entries before truncate"

            truncate_result = runner.invoke(scaffold, [
                'request', 'log', 'truncate', target_workflow_name,
                '--app-dir-path', app_dir_path
            ])
            assert truncate_result.exit_code == 0

            list_result = runner.invoke(scaffold, [
                'request', 'log', 'list', target_workflow_name,
                '--app-dir-path', app_dir_path
            ])
            assert list_result.exit_code == 0
            assert not list_result.output.strip(), f"Log should be empty after truncate, got: {list_result.output}"


@pytest.mark.e2e
class TestDockerHttpsRequestLogE2e():

    @pytest.fixture(scope='module', autouse=True)
    @classmethod
    def settings(cls):
        return reset('stoobly-agent-test-https')

    @pytest.fixture(scope='module')
    @classmethod
    def runner(cls):
        yield CliRunner()

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def temp_dir(cls):
        data_dir_path = DataDir.instance().path
        tmp_path = data_dir_path[:data_dir_path.rfind('/')]
        yield tmp_path

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def app_dir_path(cls, temp_dir):
        yield temp_dir

    @pytest.fixture(scope='class')
    @classmethod
    def hostname(cls):
        yield REMOTE_JSON_API_HOSTNAME

    class TestForwardProxyHttpsRecordRequestLog():
        """Record from an HTTPS upstream whose certificate is self-signed."""

        @pytest.fixture(scope='class')
        @classmethod
        def app_name(cls):
            yield "docker-request-log-forward-https"

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            yield "external-service-https"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def target_workflow_name(cls):
            yield WORKFLOW_RECORD_TYPE

        @pytest.fixture(scope='class')
        @classmethod
        def proxy_url(cls):
            yield "http://localhost:8080"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_scaffold_setup(cls, runner, app_dir_path, app_name, hostname, service_name):
            ScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name, proxy_mode=PROXY_MODE_FORWARD)
            ScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, True)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def remote_upstream(cls, create_scaffold_setup, runner, app_dir_path, target_workflow_name, hostname):
            ScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
            try:
                with container_json_api(hostname, f'{target_workflow_name}-gateway.service-1', https=True):
                    yield
            finally:
                # The container is gone by now, so down can remove the network
                ScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def setup_workflow_up(cls, remote_upstream, runner, app_dir_path, target_workflow_name, proxy_url, hostname):
            assert wait_for_forward_proxy_ready(proxy_url, hostname, scheme='https'), "Forward proxy did not become ready"
            success = wait_for_record_active(proxy_url, hostname, runner, target_workflow_name, app_dir_path, scheme='https')
            if not success:
                _dump_docker_state()
            assert success, "Forward proxy did not enter record mode"

        def test_record_success_logged(self, runner, app_dir_path, hostname, target_workflow_name, proxy_url):
            """An https:// request reaches the self-signed upstream and is recorded."""
            runner.invoke(scaffold, ['request', 'log', 'truncate', target_workflow_name, '--app-dir-path', app_dir_path])

            # verify=False covers the proxy's certificate; the upstream's is checked by the proxy
            res = requests.get(
                f'https://{hostname}{DEFAULT_PATH}',
                proxies={'https': proxy_url},
                verify=False,
                timeout=10.0,
            )
            assert res.status_code == 200, f"Request did not reach the upstream: {res.status_code} {res.text}"
            assert res.json()['path'] == DEFAULT_PATH

            entry = poll_for_log_entry(runner, target_workflow_name, app_dir_path, 'Record success', DEFAULT_PATH)

            assert entry is not None, "Expected 'Record success' log entry but none appeared"
            assert entry['level'] == 'INFO'
            assert entry['method'] == 'GET'
            assert entry['url'].startswith(f'https://{hostname}')


@pytest.mark.e2e
class TestDockerRemoteHttpsRequestLogE2e():

    @pytest.fixture(scope='module', autouse=True)
    @classmethod
    def settings(cls):
        return reset('stoobly-agent-test-https-remote')

    @pytest.fixture(scope='module')
    @classmethod
    def runner(cls):
        yield CliRunner()

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def temp_dir(cls):
        data_dir_path = DataDir.instance().path
        tmp_path = data_dir_path[:data_dir_path.rfind('/')]
        yield tmp_path

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def app_dir_path(cls, temp_dir):
        yield temp_dir

    @pytest.fixture(scope='class')
    @classmethod
    def hostname(cls):
        yield "docs.stoobly.com"

    class TestForwardProxyRemoteHttpsRecordRequestLog():
        """Record from a remote HTTPS host with a valid certificate."""

        @pytest.fixture(scope='class')
        @classmethod
        def app_name(cls):
            yield "docker-request-log-forward-remote-https"

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            yield "external-service-remote-https"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def target_workflow_name(cls):
            yield WORKFLOW_RECORD_TYPE

        @pytest.fixture(scope='class')
        @classmethod
        def proxy_url(cls):
            yield "http://localhost:8080"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_scaffold_setup(cls, runner, app_dir_path, app_name, hostname, service_name):
            ScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name, proxy_mode=PROXY_MODE_FORWARD)
            ScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, True)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def setup_workflow_up(cls, create_scaffold_setup, runner, app_dir_path, target_workflow_name, proxy_url, hostname):
            ScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
            try:
                assert wait_for_forward_proxy_ready(proxy_url, hostname, scheme='https'), "Forward proxy did not become ready"
                # --policy api skips HTML, so probe a plain text file
                success = wait_for_record_active(proxy_url, hostname, runner, target_workflow_name, app_dir_path, scheme='https', path='/robots.txt')
                if not success:
                    _dump_docker_state()
                assert success, "Forward proxy did not enter record mode"
                yield
            finally:
                ScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)

        def test_record_success_logged(self, runner, app_dir_path, hostname, target_workflow_name, proxy_url):
            """An https:// request reaches the remote host and is recorded."""
            runner.invoke(scaffold, ['request', 'log', 'truncate', target_workflow_name, '--app-dir-path', app_dir_path])

            # verify=False covers the proxy's certificate
            res = requests.get(
                f'https://{hostname}/sitemap.xml',
                proxies={'https': proxy_url},
                verify=False,
                timeout=10.0,
            )
            assert res.status_code == 200, f"Request did not reach the host: {res.status_code} {res.text}"
            assert 'xml' in res.headers['Content-Type']

            entry = poll_for_log_entry(runner, target_workflow_name, app_dir_path, 'Record success', '/sitemap.xml')

            assert entry is not None, "Expected 'Record success' log entry but none appeared"
            assert entry['level'] == 'INFO'
            assert entry['method'] == 'GET'
            assert entry['url'].startswith(f'https://{hostname}')


@pytest.mark.e2e
class TestDockerDevelopRequestLogE2e():

    @pytest.fixture(scope='module', autouse=True)
    @classmethod
    def settings(cls):
        return reset('stoobly-agent-test-develop')

    @pytest.fixture(scope='module')
    @classmethod
    def runner(cls):
        yield CliRunner()

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def temp_dir(cls):
        data_dir_path = DataDir.instance().path
        tmp_path = data_dir_path[:data_dir_path.rfind('/')]
        yield tmp_path

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def app_dir_path(cls, temp_dir):
        yield temp_dir

    @pytest.fixture(scope='class')
    @classmethod
    def hostname(cls):
        yield REMOTE_JSON_API_HOSTNAME

    class TestForwardProxyDevelopRequestLog():

        @pytest.fixture(scope='class')
        @classmethod
        def app_name(cls):
            yield "docker-request-log-forward-develop"

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            yield "external-service-develop"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def target_workflow_name(cls):
            yield WORKFLOW_DEVELOP_TYPE

        @pytest.fixture(scope='class')
        @classmethod
        def proxy_url(cls):
            yield "http://localhost:8080"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_scaffold_setup(cls, runner, app_dir_path, app_name, hostname, service_name):
            ScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name, proxy_mode=PROXY_MODE_FORWARD)
            # Not --local: the proxy resolves hostname itself, as it would for a remote site
            ScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, False)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def remote_upstream(cls, create_scaffold_setup, runner, app_dir_path, target_workflow_name, hostname):
            ScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
            try:
                with container_json_api(hostname, f'{target_workflow_name}-gateway.service-1'):
                    yield
            finally:
                # The container is gone by now, so down can remove the network
                ScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def setup_workflow_up(cls, remote_upstream, runner, app_dir_path, target_workflow_name, proxy_url, hostname):
            assert wait_for_forward_proxy_ready(proxy_url, hostname), "Forward proxy did not become ready"
            success = wait_for_develop_active_forward(proxy_url, hostname, runner, target_workflow_name, app_dir_path)
            if not success:
                _dump_docker_state()
            assert success, "Forward proxy did not enter develop mode"

        def test_develop_success_logged(self, runner, app_dir_path, hostname, target_workflow_name, proxy_url):
            """Make a request through the forward proxy develop workflow and verify a Develop success log entry appears."""
            runner.invoke(scaffold, ['request', 'log', 'truncate', target_workflow_name, '--app-dir-path', app_dir_path])

            res = requests.get(
                f'http://{hostname}{DEFAULT_PATH}',
                proxies={'http': proxy_url, 'https': proxy_url},
                verify=False
            )
            assert res.status_code == 200, f"Request did not reach the upstream: {res.status_code} {res.text}"

            entry = poll_for_log_entry(runner, target_workflow_name, app_dir_path, 'Develop success', DEFAULT_PATH)
            assert entry is not None, "Expected 'Develop success' log entry but none appeared"

            assert entry['level'] == 'INFO'
            assert entry['method'] == 'GET'
            assert hostname in entry.get('url', '')
            assert entry.get('timestamp'), "timestamp should exist and not be empty"
            assert entry.get('latency_ms') is not None, "latency_ms should exist"

        def test_log_truncate_clears_entries(self, runner, app_dir_path, hostname, target_workflow_name, proxy_url):
            """Verify that deleting logs clears all entries."""
            requests.get(
                f'http://{hostname}/another-path',
                proxies={'http': proxy_url, 'https': proxy_url},
                verify=False
            )

            entry = poll_for_log_entry(runner, target_workflow_name, app_dir_path, 'Develop success', '/another-path')
            assert entry is not None, "Expected log entries before truncate"

            truncate_result = runner.invoke(scaffold, [
                'request', 'log', 'truncate', target_workflow_name,
                '--app-dir-path', app_dir_path
            ])
            assert truncate_result.exit_code == 0

            list_result = runner.invoke(scaffold, [
                'request', 'log', 'list', target_workflow_name,
                '--app-dir-path', app_dir_path
            ])
            assert list_result.exit_code == 0
            assert not list_result.output.strip(), f"Log should be empty after truncate, got: {list_result.output}"
