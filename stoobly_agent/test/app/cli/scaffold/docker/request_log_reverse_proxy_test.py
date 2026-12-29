import json
import os
import pytest
import requests
import socket
import subprocess
import time
import urllib3
from concurrent.futures import ThreadPoolExecutor, as_completed

from click.testing import CliRunner
from typing import Callable, Optional

from stoobly_agent.test.test_helper import reset  # must be first: calls reset() at module level to initialise settings before other CLI modules import
from stoobly_agent import VERSION
from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.app.cli.scaffold.constants import (
    WORKFLOW_MOCK_TYPE,
    WORKFLOW_DEVELOP_TYPE,
    WORKFLOW_RECORD_TYPE,
)
from stoobly_agent.app.proxy.constants.custom_response_codes import NOT_FOUND
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.test import dns_server
from stoobly_agent.test.api_server import DEFAULT_PATH, JsonApiServer
from stoobly_agent.test.app.cli.scaffold.docker.cli_invoker import ScaffoldCliInvoker, _append_error_to_tmp_log, _dump_docker_state
from stoobly_agent.test.app.cli.scaffold.docker.json_api_container import REMOTE_JSON_API_HOSTNAME, container_json_api
from stoobly_agent.test.app.cli.scaffold.log_test_helpers import count_log_entries, find_all_log_entries

# Host-local JSON API for docker reverse-proxy record E2E under scaffold --policy api.
LOCAL_JSON_API_HOSTNAME = 'json-api.test'
LOCAL_JSON_API_PORT = 18767

# The host DNS tests need /etc/hosts to map this to 127.0.0.1, and systemd-resolved
# to use the address in STOOBLY_E2E_DNS_ADDRESS as a DNS server (see tests.yaml).
HOST_DNS_HOSTNAME = 'dns-api.test'
HOST_DNS_API_PORT = 18768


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


def wait_for_port(host: str, port: int, timeout: float = 60.0, interval: float = 1.0) -> bool:
    """Block until TCP port accepts connections or timeout expires."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=2.0):
                return True
        except (socket.error, OSError):
            time.sleep(interval)
    return False


def wait_for_reverse_proxy_ready(hostname: str, timeout: float = 60.0, interval: float = 0.5) -> bool:
    """Poll until the stoobly proxy behind Traefik is handling requests (non-502/503 response)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            resp = requests.get(
                f'http://localhost:80/',
                headers={'Host': hostname},
                timeout=5.0,
            )
            if resp.status_code not in (502, 503):
                return True
        except Exception:
            pass
        time.sleep(interval)
    return False


def wait_for_reverse_proxy_intercept(hostname: str, timeout: float = 30.0, interval: float = 0.5) -> bool:
    """Poll until the reverse proxy is intercepting in mock mode (returns 499 for unrecorded requests)."""
    deadline = time.time() + timeout
    last_status = None
    last_exc = None
    while time.time() < deadline:
        try:
            resp = requests.get(
                'http://localhost:80/',
                headers={'Host': hostname},
                timeout=5.0,
            )
            last_status = resp.status_code
            if resp.status_code == NOT_FOUND:
                return True
        except Exception as e:
            last_exc = e
        time.sleep(interval)
    _append_error_to_tmp_log([
        f"wait_for_reverse_proxy_intercept timed out after {timeout}s",
        f"Last HTTP status: {last_status}",
        f"Last exception: {last_exc}",
    ])
    return False


def _enable_intercept_in_container(container_name: str) -> bool:
    """Run 'stoobly-agent intercept enable' inside the named Docker container."""
    result = subprocess.run(
        ['docker', 'exec', '--user', 'stoobly', container_name, 'stoobly-agent', 'intercept', 'enable'],
        capture_output=True,
        timeout=30,
    )
    return result.returncode == 0


def https_get(hostname: str, path: str, timeout: float = 10.0):
    """GET ``path`` from the reverse proxy on localhost:443, sending ``hostname`` as SNI.

    Traefik routes TLS by SNI, and this needs no /etc/hosts entry, so the request
    cannot reach the real host directly.
    """
    # CERT_NONE covers the proxy's certificate
    with urllib3.HTTPSConnectionPool(
        'localhost', 443, server_hostname=hostname, cert_reqs='CERT_NONE', assert_hostname=False,
    ) as pool:
        return pool.request('GET', path, headers={'Host': hostname}, timeout=timeout, retries=False)


def wait_for_reverse_proxy_record_active(hostname: str, runner, workflow_name: str, app_dir_path: str, service_name: str, timeout: float = 120.0, interval: float = 0.5, reenable_interval: float = 10.0, send: Callable = None) -> bool:
    """Poll until the reverse proxy is actively recording."""
    container_name = f'{workflow_name}-{service_name}.proxy-1'
    # The build init configures intercept while the proxy is already up, so a
    # probe could be recorded just before it turns intercept off for a moment
    subprocess.run(['docker', 'wait', f'{workflow_name}-build.init-1'], capture_output=True, timeout=timeout)
    runner.invoke(scaffold, [
        'request', 'log', 'truncate', workflow_name,
        '--app-dir-path', app_dir_path
    ])
    _enable_intercept_in_container(container_name)
    last_enable = time.time()

    deadline = time.time() + timeout
    while time.time() < deadline:
        if time.time() - last_enable >= reenable_interval:
            _enable_intercept_in_container(container_name)
            last_enable = time.time()
        try:
            if send:
                send()
            else:
                requests.get(
                    'http://localhost:80/',
                    headers={'Host': hostname},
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


def wait_for_develop_active_reverse(hostname: str, runner, workflow_name: str, app_dir_path: str, service_name: str, timeout: float = 60.0, interval: float = 0.5, reenable_interval: float = 10.0) -> bool:
    """Poll until the reverse proxy is actively developing (writing request log entries)."""
    container_name = f'{workflow_name}-{service_name}.proxy-1'
    # See wait_for_reverse_proxy_record_active
    subprocess.run(['docker', 'wait', f'{workflow_name}-build.init-1'], capture_output=True, timeout=timeout)
    runner.invoke(scaffold, ['request', 'log', 'truncate', workflow_name, '--app-dir-path', app_dir_path])
    _enable_intercept_in_container(container_name)
    last_enable = time.time()
    deadline = time.time() + timeout
    while time.time() < deadline:
        if time.time() - last_enable >= reenable_interval:
            _enable_intercept_in_container(container_name)
            last_enable = time.time()
        try:
            requests.get('http://localhost:80/', headers={'Host': hostname}, timeout=5.0)
        except Exception:
            pass
        time.sleep(interval)
        result = runner.invoke(scaffold, ['request', 'log', 'list', workflow_name, '--app-dir-path', app_dir_path])
        if result.exit_code == 0 and result.output.strip():
            if find_log_entry(result.output, 'Develop success') or find_log_entry(result.output, 'Develop failure'):
                return True
    return False


def poll_until_log_count_stable(
    runner,
    workflow_name: str,
    app_dir_path: str,
    target_count: int,
    max_retries: int = 30,
    interval: float = 0.25,
) -> str:
    """Poll until log count reaches target_count. Exits early on success."""
    consecutive_errors = 0
    for _ in range(max_retries):
        time.sleep(interval)
        result = runner.invoke(scaffold, [
            'request', 'log', 'list', workflow_name,
            '--app-dir-path', app_dir_path,
        ])
        if result.exit_code != 0:
            consecutive_errors += 1
            if consecutive_errors >= 5:
                raise RuntimeError(
                    f"'scaffold request log list' failed {consecutive_errors} times in a row; "
                    f"last output: {result.output!r}"
                )
            continue
        consecutive_errors = 0
        if count_log_entries(result.output) >= target_count:
            return result.output
    return ''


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

    class TestReverseProxyMockRequestLog():
        """Reverse proxy mock mode — basic request/delete behaviour and high-traffic load share one scaffold."""

        _REQUEST_COUNT = 200

        @pytest.fixture(scope='class')
        @classmethod
        def app_name(cls):
            yield "docker-request-log-reverse"

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            yield "external-service"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def target_workflow_name(cls):
            yield WORKFLOW_MOCK_TYPE

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_scaffold_setup(cls, runner, app_dir_path, app_name, hostname, service_name):
            ScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
            ScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, False)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def setup_workflow_up(cls, create_scaffold_setup, runner, app_dir_path, target_workflow_name, hostname):
            ScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
            success = wait_for_reverse_proxy_intercept(hostname)
            if not success:
                _dump_docker_state()
            assert success, "Reverse proxy did not enter mock-intercept mode"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def cleanup_after_all(cls, setup_workflow_up, runner, app_dir_path, target_workflow_name):
            yield
            ScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)

        def test_mock_failure_logged(self, runner, app_dir_path, hostname, target_workflow_name):
            """Make an unrecorded request via Host header and verify a Mock failure log entry appears."""
            requests.get(
                'http://localhost:80/',
                headers={'Host': hostname},
            )

            entry = poll_for_log_entry(runner, target_workflow_name, app_dir_path, 'Mock failure', '/')
            assert entry is not None, "Expected 'Mock failure' log entry but none appeared"

            assert entry['level'] == 'ERROR'
            assert entry['method'] == 'GET'
            assert hostname in entry.get('url', '')
            assert entry['status_code'] == NOT_FOUND
            assert entry.get('timestamp'), "timestamp should exist and not be empty"
            assert entry.get('latency_ms') is not None, "latency_ms should exist"

        def test_log_truncate_clears_entries(self, runner, app_dir_path, hostname, target_workflow_name):
            """Verify that deleting logs clears all entries."""
            requests.get(
                'http://localhost:80/another-unrecorded',
                headers={'Host': hostname},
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

        def test_high_traffic_no_dropped_entries(self, runner, app_dir_path, hostname, target_workflow_name):
            """Verify the async logger captures all entries under concurrent load — no dropped writes."""
            truncate_result = runner.invoke(scaffold, [
                'request', 'log', 'truncate', target_workflow_name,
                '--app-dir-path', app_dir_path,
            ])
            assert truncate_result.exit_code == 0, f"Failed to truncate logs before test: {truncate_result.output}"

            paths = [f'/high-traffic-{i}' for i in range(self._REQUEST_COUNT)]

            def _get(path):
                try:
                    return requests.get(
                        f'http://localhost:80{path}',
                        headers={'Host': hostname},
                        timeout=10.0,
                    ).status_code
                except Exception:
                    return -1

            with ThreadPoolExecutor(max_workers=self._REQUEST_COUNT) as pool:
                futures = [pool.submit(_get, p) for p in paths]
                status_codes = [f.result() for f in as_completed(futures)]

            transport_failures = sum(1 for s in status_codes if s == -1)
            assert transport_failures == 0, (
                f"{transport_failures}/{self._REQUEST_COUNT} requests failed to reach the proxy "
                f"(transport/connection error) — any log shortfall is not a logger bug"
            )

            output = poll_until_log_count_stable(
                runner, target_workflow_name, app_dir_path,
                target_count=self._REQUEST_COUNT,
            )
            assert output, f"Log count did not reach {self._REQUEST_COUNT} within timeout — entries may have been dropped"

            total = count_log_entries(output)
            assert total == self._REQUEST_COUNT, \
                f"Expected {self._REQUEST_COUNT} log entries, got {total} — logger dropped writes under load"

            entries = find_all_log_entries(output)
            assert all(e['level'] == 'ERROR' for e in entries), "All entries should be ERROR (unrecorded → 499)"
            assert all(e['status_code'] == NOT_FOUND for e in entries), "All entries should have status_code 499"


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

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def api_server(cls):
        """JSON upstream on the host; docker proxy reaches it via host.docker.internal."""
        with JsonApiServer(host='0.0.0.0', port=LOCAL_JSON_API_PORT) as server:
            yield server

    @pytest.fixture(scope='class')
    @classmethod
    def hostname(cls):
        yield LOCAL_JSON_API_HOSTNAME

    class TestReverseProxyRecordRequestLog():

        @pytest.fixture(scope='class')
        @classmethod
        def app_name(cls):
            yield "docker-request-log-record"

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            yield "external-service"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def target_workflow_name(cls):
            yield WORKFLOW_RECORD_TYPE

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_scaffold_setup(cls, runner, app_dir_path, app_name, hostname, service_name, api_server):
            ScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
            # Traefik keeps host port 80; --local upstream is host.docker.internal:LOCAL_JSON_API_PORT
            ScaffoldCliInvoker.cli_service_create(
                runner,
                app_dir_path,
                hostname,
                service_name,
                False,
                port=80,
                local=True,
                upstream_port=LOCAL_JSON_API_PORT,
            )

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def setup_workflow_up(cls, create_scaffold_setup, runner, app_dir_path, target_workflow_name, hostname, service_name, api_server):
            ScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
            assert wait_for_port('localhost', 80), "Reverse proxy did not become ready on port 80"
            assert wait_for_reverse_proxy_ready(hostname), "stoobly proxy behind Traefik did not become ready"
            success = wait_for_reverse_proxy_record_active(hostname, runner, target_workflow_name, app_dir_path, service_name)
            if not success:
                _dump_docker_state()
            assert success, "Reverse proxy did not enter record mode"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def cleanup_after_all(cls, setup_workflow_up, runner, app_dir_path, target_workflow_name):
            yield
            ScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)

        def test_record_success_logged(self, runner, app_dir_path, hostname, target_workflow_name):
            """Make a request through the reverse proxy record workflow and verify a Record success log entry appears."""
            runner.invoke(scaffold, ['request', 'log', 'truncate', target_workflow_name, '--app-dir-path', app_dir_path])

            res = requests.get(
                f'http://localhost:80{DEFAULT_PATH}',
                headers={'Host': hostname},
            )
            assert res.status_code == 200, "Expected the local app's response"

            entry = poll_for_log_entry(runner, target_workflow_name, app_dir_path, 'Record success', DEFAULT_PATH)
            assert entry is not None, "Expected 'Record success' log entry but none appeared"

            assert entry['level'] == 'INFO'
            assert entry['method'] == 'GET'
            assert hostname in entry.get('url', '')
            assert entry.get('timestamp'), "timestamp should exist and not be empty"
            assert entry.get('latency_ms') is not None, "latency_ms should exist"

        def test_log_truncate_clears_entries(self, runner, app_dir_path, hostname, target_workflow_name):
            """Verify that deleting logs clears all entries."""
            requests.get(
                'http://localhost:80/another-path',
                headers={'Host': hostname},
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
        return reset('stoobly-agent-test-reverse-https')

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

    class TestReverseProxyHttpsRecordRequestLog():
        """Record from an HTTPS upstream whose certificate is self-signed."""

        @pytest.fixture(scope='class')
        @classmethod
        def app_name(cls):
            yield "docker-request-log-reverse-https"

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            yield "external-service-https"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def target_workflow_name(cls):
            yield WORKFLOW_RECORD_TYPE

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_scaffold_setup(cls, runner, app_dir_path, app_name, hostname, service_name):
            ScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
            ScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, True)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def remote_upstream(cls, create_scaffold_setup, runner, app_dir_path, target_workflow_name, hostname, service_name):
            ScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
            proxy_container = f'{target_workflow_name}-{service_name}.proxy-1'
            try:
                with container_json_api(hostname, proxy_container, https=True):
                    yield
            finally:
                # The container is gone by now, so down can remove the network
                ScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def setup_workflow_up(cls, remote_upstream, runner, app_dir_path, target_workflow_name, hostname, service_name):
            assert wait_for_port('localhost', 443), "Reverse proxy did not become ready on port 443"
            success = wait_for_reverse_proxy_record_active(
                hostname, runner, target_workflow_name, app_dir_path, service_name,
                send=lambda: https_get(hostname, '/'),
            )
            if not success:
                _dump_docker_state()
            assert success, "Reverse proxy did not enter record mode"

        def test_record_success_logged(self, runner, app_dir_path, hostname, target_workflow_name):
            """An https:// request reaches the self-signed upstream and is recorded."""
            runner.invoke(scaffold, ['request', 'log', 'truncate', target_workflow_name, '--app-dir-path', app_dir_path])

            res = https_get(hostname, DEFAULT_PATH)
            assert res.status == 200, f"Request did not reach the upstream: {res.status} {res.data}"
            assert json.loads(res.data)['path'] == DEFAULT_PATH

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
        return reset('stoobly-agent-test-reverse-https-remote')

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

    class TestReverseProxyRemoteHttpsRecordRequestLog():
        """Record from a remote HTTPS host with a valid certificate."""

        @pytest.fixture(scope='class')
        @classmethod
        def app_name(cls):
            yield "docker-request-log-reverse-remote-https"

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            yield "external-service-remote-https"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def target_workflow_name(cls):
            yield WORKFLOW_RECORD_TYPE

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_scaffold_setup(cls, runner, app_dir_path, app_name, hostname, service_name):
            ScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
            ScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, True)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def setup_workflow_up(cls, create_scaffold_setup, runner, app_dir_path, target_workflow_name, hostname, service_name):
            ScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
            try:
                assert wait_for_port('localhost', 443), "Reverse proxy did not become ready on port 443"
                success = wait_for_reverse_proxy_record_active(
                    hostname, runner, target_workflow_name, app_dir_path, service_name,
                    # --policy api skips HTML, so probe a plain text file
                    send=lambda: https_get(hostname, '/robots.txt'),
                )
                if not success:
                    _dump_docker_state()
                assert success, "Reverse proxy did not enter record mode"
                yield
            finally:
                ScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)

        def test_record_success_logged(self, runner, app_dir_path, hostname, target_workflow_name):
            """An https:// request reaches the remote host and is recorded."""
            runner.invoke(scaffold, ['request', 'log', 'truncate', target_workflow_name, '--app-dir-path', app_dir_path])

            res = https_get(hostname, '/sitemap.xml')
            assert res.status == 200, f"Request did not reach the host: {res.status} {res.data}"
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

    class TestReverseProxyDevelopRequestLog():

        @pytest.fixture(scope='class')
        @classmethod
        def app_name(cls):
            yield "docker-request-log-develop"

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            yield "external-service"

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def target_workflow_name(cls):
            yield WORKFLOW_DEVELOP_TYPE

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_scaffold_setup(cls, runner, app_dir_path, app_name, hostname, service_name):
            ScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
            # Not --local: the proxy resolves hostname itself, as it would for a remote site
            ScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, False)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def remote_upstream(cls, create_scaffold_setup, runner, app_dir_path, target_workflow_name, hostname, service_name):
            ScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
            proxy_container = f'{target_workflow_name}-{service_name}.proxy-1'
            try:
                with container_json_api(hostname, proxy_container):
                    yield
            finally:
                # The container is gone by now, so down can remove the network
                ScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def setup_workflow_up(cls, remote_upstream, runner, app_dir_path, target_workflow_name, hostname, service_name):
            assert wait_for_port('localhost', 80), "Reverse proxy did not become ready on port 80"
            assert wait_for_reverse_proxy_ready(hostname), "stoobly proxy behind Traefik did not become ready"
            success = wait_for_develop_active_reverse(hostname, runner, target_workflow_name, app_dir_path, service_name)
            if not success:
                _dump_docker_state()
            assert success, "Reverse proxy did not enter develop mode"

        def test_develop_success_logged(self, runner, app_dir_path, hostname, target_workflow_name):
            """Make a request through the reverse proxy develop workflow and verify a Develop success log entry appears."""
            runner.invoke(scaffold, ['request', 'log', 'truncate', target_workflow_name, '--app-dir-path', app_dir_path])

            res = requests.get(
                f'http://localhost:80{DEFAULT_PATH}',
                headers={'Host': hostname},
            )
            assert res.status_code == 200, f"Request did not reach the upstream: {res.status_code} {res.text}"

            entry = poll_for_log_entry(runner, target_workflow_name, app_dir_path, 'Develop success', DEFAULT_PATH)
            assert entry is not None, "Expected 'Develop success' log entry but none appeared"

            assert entry['level'] == 'INFO'
            assert entry['method'] == 'GET'
            assert hostname in entry.get('url', '')
            assert entry.get('timestamp'), "timestamp should exist and not be empty"
            assert entry.get('latency_ms') is not None, "latency_ms should exist"

        def test_log_truncate_clears_entries(self, runner, app_dir_path, hostname, target_workflow_name):
            """Verify that deleting logs clears all entries."""
            requests.get(
                'http://localhost:80/another-path',
                headers={'Host': hostname},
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


@pytest.mark.e2e
@pytest.mark.skipif(
    not os.environ.get('STOOBLY_E2E_DNS_ADDRESS'), reason="needs the host's DNS server to be configured",
)
class TestDockerHostDnsRequestLogE2e():

    @pytest.fixture(scope='module', autouse=True)
    @classmethod
    def settings(cls):
        return reset('stoobly-agent-test-host-dns')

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

    class TestReverseProxyHostsFileOverride():
        """/etc/hosts maps the hostname to 127.0.0.1, so only the host's DNS server has the upstream."""

        @pytest.fixture(scope='class')
        @classmethod
        def app_name(cls):
            yield "docker-request-log-reverse-host-dns"

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            yield "external-service-host-dns"

        @pytest.fixture(scope='class')
        @classmethod
        def target_workflow_name(cls):
            yield WORKFLOW_RECORD_TYPE

        @pytest.fixture(scope='class')
        @classmethod
        def dns_address(cls):
            yield os.environ['STOOBLY_E2E_DNS_ADDRESS']

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def upstream(cls):
            with JsonApiServer(host='0.0.0.0', port=HOST_DNS_API_PORT) as server:
                yield server

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def local_dns_server(cls, dns_address):
            """Resolve the hostname to the upstream on the host."""
            assert socket.gethostbyname(HOST_DNS_HOSTNAME) == '127.0.0.1', \
                f"/etc/hosts must map {HOST_DNS_HOSTNAME} to 127.0.0.1"
            image = f"stoobly/agent:{'.'.join(VERSION.split('.')[:2])}"
            run = subprocess.run(
                [
                    'docker', 'run', '--detach', '--rm',
                    '--publish', f'{dns_address}:53:53/udp',
                    '--volume', f'{dns_server.__file__}:/tmp/dns_server.py:ro',
                    '--entrypoint', 'python', image,
                    '/tmp/dns_server.py', f'{HOST_DNS_HOSTNAME}={dns_address}',
                ],
                capture_output=True, text=True, timeout=120,
            )
            assert run.returncode == 0, f"DNS server did not start: {run.stderr}"
            try:
                yield
            finally:
                subprocess.run(['docker', 'rm', '--force', run.stdout.strip()], capture_output=True, timeout=60)

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def setup_workflow_up(cls, local_dns_server, runner, app_dir_path, app_name, target_workflow_name, service_name):
            ScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
            # Traefik keeps host port 80, so the upstream on the host listens elsewhere
            ScaffoldCliInvoker.cli_service_create(
                runner, app_dir_path, HOST_DNS_HOSTNAME, service_name, False, upstream_port=HOST_DNS_API_PORT,
            )
            try:
                ScaffoldCliInvoker.cli_workflow_up(runner, app_dir_path, target_workflow_name)
                assert wait_for_port('localhost', 80), "Reverse proxy did not become ready on port 80"
                yield
            finally:
                ScaffoldCliInvoker.cli_workflow_down(runner, app_dir_path, target_workflow_name)

        def test_proxy_uses_host_dns_server(self, target_workflow_name, service_name, dns_address):
            result = subprocess.run(
                [
                    'docker', 'inspect', '--format', '{{json .HostConfig.Dns}}',
                    f'{target_workflow_name}-{service_name}.proxy-1',
                ],
                capture_output=True, check=True, text=True, timeout=30,
            )
            assert json.loads(result.stdout) == [dns_address]

        def test_request_reaches_upstream(self, dns_address):
            # Traefik answers 404 or 502 until the proxy behind it has started
            deadline = time.time() + 60
            res = error = None
            while time.time() < deadline:
                try:
                    res = requests.get(
                        f'http://localhost:80{DEFAULT_PATH}',
                        headers={'Host': HOST_DNS_HOSTNAME},
                        timeout=10.0,
                    )
                    if res.status_code == 200:
                        break
                except requests.RequestException as e:
                    error = e
                time.sleep(0.5)

            assert res is not None, f"Request did not get through the reverse proxy: {error}"
            assert res.status_code == 200, f"Request did not reach the upstream: {res.status_code} {res.text[:500]}"
            assert res.json()['path'] == DEFAULT_PATH
