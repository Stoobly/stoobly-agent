import json
import os
import pytest
import requests
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

from click.testing import CliRunner
from typing import Optional
from unittest.mock import patch

# test_helper must be imported first — its module-level reset() call initializes
# Settings before intercept_cli and request_cli access settings at import time.
from stoobly_agent.test.test_helper import reset

from stoobly_agent.app.cli.intercept_cli import intercept
from stoobly_agent.app.cli.request_cli import request
from stoobly_agent.app.proxy.constants.custom_response_codes import NOT_FOUND
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.lib.intercepted_requests.logger import InterceptedRequestsLogger
from stoobly_agent.lib.intercepted_requests.simple_logger import SimpleInterceptedRequestsLogger


class TestRequestLogCliParams:
    """Unit tests for non-scaffold request log CLI parameter handling."""

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def settings(cls):
        return reset()

    @pytest.fixture(autouse=True)
    def reset_logger_state(self):
        InterceptedRequestsLogger._file_path = None
        InterceptedRequestsLogger._active_file_path = None
        yield
        InterceptedRequestsLogger.shutdown()
        InterceptedRequestsLogger._active_file_path = None

    @pytest.fixture
    def runner(self):
        return CliRunner()

    def test_log_list_calls_dump_logs(self, runner):
        """request log list calls dump_logs for non-scaffold use."""
        with patch.object(SimpleInterceptedRequestsLogger, 'dump_logs') as mock_dump:
            result = runner.invoke(request, ['log', 'list'])
            assert result.exit_code == 0
            mock_dump.assert_called_once_with(
                data_dir_path=DataDir.instance().context_dir_path,
                filters=None,
                output_format=None,
                select=(),
                without_headers=False,
                follow=False,
            )

    def test_log_truncate_calls_truncate(self, runner, tmp_path):
        """request log truncate calls truncate for non-scaffold use when a log exists."""
        log_file_path = SimpleInterceptedRequestsLogger._get_file_path(data_dir_path=str(tmp_path))
        os.makedirs(os.path.dirname(log_file_path), exist_ok=True)
        open(log_file_path, 'w').close()

        with patch.object(SimpleInterceptedRequestsLogger, 'truncate') as mock_truncate:
            result = runner.invoke(request, ['log', 'truncate', '--context-dir-path', str(tmp_path)])
            assert result.exit_code == 0
            mock_truncate.assert_called_once_with(data_dir_path=str(tmp_path))

    def test_log_describe_calls_get_log_file_path(self, runner):
        """request log describe calls get_log_file_path for non-scaffold use."""
        with patch.object(SimpleInterceptedRequestsLogger, 'get_log_file_path') as mock_get:
            result = runner.invoke(request, ['log', 'describe'])
            assert result.exit_code == 0
            mock_get.assert_called_once_with(data_dir_path=DataDir.instance().context_dir_path, output_format=None)

    def test_log_describe_default_output_is_plain_text(self, runner, tmp_path):
        """request log describe keeps its plain text output without --format."""
        result = runner.invoke(request, ['log', 'describe', '--context-dir-path', str(tmp_path)])
        path = SimpleInterceptedRequestsLogger._get_file_path(data_dir_path=str(tmp_path))
        assert result.exit_code == 0
        assert result.output == f"Requests log path: {path}\n"

    def test_log_describe_format_json(self, runner, tmp_path):
        """request log describe --format json prints only the log path."""
        result = runner.invoke(request, ['log', 'describe', '--context-dir-path', str(tmp_path), '--format', 'json'])
        path = SimpleInterceptedRequestsLogger._get_file_path(data_dir_path=str(tmp_path))
        assert result.exit_code == 0
        assert json.loads(result.output) == {'path': path}

    def test_log_describe_format_simple(self, runner, tmp_path):
        """request log describe --format simple prints a table with a path column."""
        result = runner.invoke(request, ['log', 'describe', '--context-dir-path', str(tmp_path), '--format', 'simple'])
        path = SimpleInterceptedRequestsLogger._get_file_path(data_dir_path=str(tmp_path))
        assert result.exit_code == 0
        lines = result.output.splitlines()
        assert lines[0].strip() == 'path'
        assert lines[-1] == path


class TestRequestLogTruncateContextDir:
    """request log truncate must not create files in a context dir that has no log."""

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def settings(cls):
        return reset()

    @pytest.fixture(autouse=True)
    def reset_logger_state(self):
        InterceptedRequestsLogger._file_path = None
        InterceptedRequestsLogger._active_file_path = None
        yield
        InterceptedRequestsLogger.shutdown()
        InterceptedRequestsLogger._active_file_path = None

    @pytest.fixture
    def runner(self):
        return CliRunner()

    def test_truncate_creates_nothing_when_log_is_missing(self, runner, tmp_path):
        context_dir_path = str(tmp_path)

        result = runner.invoke(request, ['log', 'truncate', '--context-dir-path', context_dir_path])

        assert result.exit_code == 0
        assert os.listdir(context_dir_path) == []

    def test_truncate_clears_existing_log(self, runner, tmp_path):
        log_dir_path = tmp_path / '.stoobly' / 'tmp' / 'logs'
        log_dir_path.mkdir(parents=True)
        log_file_path = log_dir_path / 'requests.json'
        log_file_path.write_text('{"message": "entry"}\n')

        result = runner.invoke(request, ['log', 'truncate', '--context-dir-path', str(tmp_path)])

        assert result.exit_code == 0
        assert log_file_path.read_text() == ''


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


@pytest.mark.e2e
class TestRequestLogE2e():
    """E2e tests for non-scaffold request log commands using stoobly-agent run."""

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
    def hostname(cls):
        yield "docs.stoobly.com"

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def proxy_port(cls):
        yield 8082

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def proxy_url(cls, proxy_port):
        return f"http://localhost:{proxy_port}"

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def configure_mock_policy(cls, settings):
        """Set mock policy to ALL so unmatched requests return 499 instead of proxying upstream."""
        runner = CliRunner()
        result = runner.invoke(intercept, ['set', '--mode', 'mock', '--policy', 'all'])
        assert result.exit_code == 0

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def proxy_pid(cls, settings, proxy_port, configure_mock_policy):
        """Start stoobly-agent run in detached mode with request logging enabled."""
        log_output_path = os.path.join(os.getcwd(), 'proxy-run.log')

        result = subprocess.run(
            [
                sys.executable, '-m', 'stoobly_agent',
                'run',
                '--detached', log_output_path,
                '--request-log-enable',
                '--intercept',
                '--intercept-mode', 'mock',
                '--headless',
                '--proxy-port', str(proxy_port),
                '--ssl-insecure',
            ],
            capture_output=True,
            text=True,
        )

        assert result.returncode == 0, f"Failed to start proxy: {result.stderr}"
        pid = int(result.stdout.strip())

        # Wait for proxy to be ready by polling the port
        max_attempts = 20
        for attempt in range(max_attempts):
            try:
                with socket.create_connection(('localhost', proxy_port), timeout=1):
                    break
            except (socket.timeout, socket.error):
                if attempt == max_attempts - 1:
                    raise RuntimeError(f"Proxy did not start listening on port {proxy_port} within {max_attempts * 0.5}s")
                time.sleep(0.5)

        yield pid

        # Teardown: stop the proxy process
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

    def test_log_list_shows_mock_failures(self, hostname, proxy_url, runner: CliRunner, proxy_pid):
        """Test that 499 mock failures are logged and visible via request log list."""
        res = requests.get(
            f'https://{hostname}/test-unrecorded',
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        assert res.status_code == NOT_FOUND

        time.sleep(0.5)

        result = runner.invoke(request, ['log', 'list'])
        assert result.exit_code == 0

        output = result.output
        assert output, "Log output should not be empty"

        entry = find_log_entry(output, 'Mock failure')
        assert entry is not None, f"Expected to find 'Mock failure' log entry in output:\n{output}"

        assert entry['level'] == 'ERROR'
        assert entry['method'] == 'GET'
        assert hostname in entry.get('url', '')
        assert entry['status_code'] == NOT_FOUND

        assert entry.get('timestamp'), "timestamp should exist and not be empty"
        assert entry.get('user_agent'), "user_agent should exist and not be empty"
        assert entry.get('latency_ms') is not None, "latency_ms should exist"

    def test_log_truncate_clears_log_entries(self, hostname, proxy_url, runner: CliRunner, proxy_pid):
        """Test that request log truncate clears all log entries."""
        requests.get(
            f'https://{hostname}/another-unrecorded',
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )
        time.sleep(0.5)

        result = runner.invoke(request, ['log', 'list'])
        assert result.exit_code == 0
        assert result.output.strip(), "Log should have entries before truncate"

        truncate_result = runner.invoke(request, ['log', 'truncate'])
        assert truncate_result.exit_code == 0

        list_result = runner.invoke(request, ['log', 'list'])
        assert list_result.exit_code == 0
        assert not list_result.output.strip(), f"Log should be empty after truncate, got: {list_result.output}"

    def test_log_describe_shows_correct_path(self, runner: CliRunner, proxy_pid):
        """Test that request log describe outputs the correct simple log path."""
        result = runner.invoke(request, ['log', 'describe'])
        assert result.exit_code == 0
        assert 'tmp/logs/requests.json' in result.output


@pytest.mark.e2e
class TestRequestLogRecordE2e():
    """E2e tests for non-scaffold request log in record mode using stoobly-agent run."""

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
    def hostname(cls):
        yield "dog.ceo"

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def proxy_port(cls):
        yield 8082

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def proxy_url(cls, proxy_port):
        return f"http://localhost:{proxy_port}"

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def configure_record_policy(cls, settings):
        """Set record policy to ALL so requests are intercepted for recording."""
        runner = CliRunner()
        result = runner.invoke(intercept, ['set', '--mode', 'record', '--policy', 'all'])
        assert result.exit_code == 0

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def proxy_pid(cls, settings, proxy_port, configure_record_policy):
        """Start stoobly-agent run in detached mode with request logging enabled in record mode."""
        log_output_path = os.path.join(os.getcwd(), 'proxy-run.log')

        result = subprocess.run(
            [
                sys.executable, '-m', 'stoobly_agent',
                'run',
                '--detached', log_output_path,
                '--request-log-enable',
                '--intercept',
                '--intercept-mode', 'record',
                '--headless',
                '--proxy-port', str(proxy_port),
                '--ssl-insecure',
            ],
            capture_output=True,
            text=True,
        )

        assert result.returncode == 0, f"Failed to start proxy: {result.stderr}"
        pid = int(result.stdout.strip())

        max_attempts = 20
        for attempt in range(max_attempts):
            try:
                with socket.create_connection(('localhost', proxy_port), timeout=1):
                    break
            except (socket.timeout, socket.error):
                if attempt == max_attempts - 1:
                    raise RuntimeError(f"Proxy did not start listening on port {proxy_port} within {max_attempts * 0.5}s")
                time.sleep(0.5)

        yield pid

        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

    def test_log_list_shows_record_entry(self, hostname, proxy_url, runner: CliRunner, proxy_pid):
        """Test that record attempts are logged when proxy is in record mode."""
        res = requests.get(
            f'https://{hostname}/api/breeds/list/all',
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )

        time.sleep(0.5)

        result = runner.invoke(request, ['log', 'list'])
        assert result.exit_code == 0

        output = result.output
        assert output, "Log output should not be empty"

        # Record mode logs either 'Record success' (upload ok) or 'Record failure' (upload error)
        entry = find_log_entry(output, 'Record success') or find_log_entry(output, 'Record failure')
        assert entry is not None, f"Expected a record log entry but none found:\n{output}"

        assert entry['method'] == 'GET'
        assert hostname in entry.get('url', '')
        assert entry.get('timestamp'), "timestamp should exist and not be empty"
        assert entry.get('user_agent'), "user_agent should exist and not be empty"
        assert entry.get('latency_ms') is not None, "latency_ms should exist"

    def test_log_truncate_clears_log_entries(self, hostname, proxy_url, runner: CliRunner, proxy_pid):
        """Test that request log truncate clears all log entries."""
        requests.get(
            f'https://{hostname}/api/breeds/list/all',
            proxies={'http': proxy_url, 'https': proxy_url},
            verify=False
        )
        time.sleep(0.5)

        result = runner.invoke(request, ['log', 'list'])
        assert result.exit_code == 0
        assert result.output.strip(), "Log should have entries before truncate"

        truncate_result = runner.invoke(request, ['log', 'truncate'])
        assert truncate_result.exit_code == 0

        list_result = runner.invoke(request, ['log', 'list'])
        assert list_result.exit_code == 0
        assert not list_result.output.strip(), f"Log should be empty after truncate, got: {list_result.output}"


class TestRequestLogListFiltering:
    """Unit tests for request log list filtering via CLI options."""

    @pytest.fixture(autouse=True)
    def setup(self):
        """Write a pre-built log file and configure the logger to use it."""
        # Create a temporary directory for the test
        self.temp_dir = tempfile.mkdtemp()
        log_path = os.path.join(self.temp_dir, 'requests.json')

        entries = [
            {"timestamp": "2024-01-01T00:00:00", "level": "INFO", "message": "Mock success", "method": "GET", "url": "https://example.com/api/test", "status_code": 200, "scenario_key": "sk-1"},
            {"timestamp": "2024-01-01T00:00:01", "level": "ERROR", "message": "Mock failure", "method": "POST", "url": "https://example.com/api/test", "status_code": 499, "scenario_key": "sk-1"},
            {"timestamp": "2024-01-01T00:00:02", "level": "INFO", "message": "Mock success", "method": "POST", "url": "https://example.com/api/users", "status_code": 201, "scenario_key": "sk-2", "request_key": "rk-1", "test_title": "Create User"},
        ]

        with open(log_path, 'w') as f:
            for entry in entries:
                f.write(json.dumps(entry) + '\n')

        InterceptedRequestsLogger.set_file_path(log_path)
        self.log_path = log_path
        yield

        # Cleanup
        InterceptedRequestsLogger._file_path = None
        InterceptedRequestsLogger._active_file_path = None
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_filter_by_method_via_cli(self):
        """Filter by method via CLI."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list', '--method', 'GET'])
        assert result.exit_code == 0
        assert 'Mock success' in result.output
        assert '"method": "GET"' in result.output
        # Verify POST is excluded
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_filter_by_status_code_via_cli(self):
        """Filter by status code via CLI."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list', '--status-code', '499'])
        assert result.exit_code == 0
        assert 'Mock failure' in result.output
        assert '"status_code": 499' in result.output
        assert 'Mock success' not in result.output

    def test_filter_by_level_via_cli(self):
        """Filter by level via CLI."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list', '--level', 'error'])
        assert result.exit_code == 0
        assert 'Mock failure' in result.output
        assert '"level": "ERROR"' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_filter_by_message_via_cli(self):
        """Filter by message via CLI."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list', '--message', 'Mock success'])
        assert result.exit_code == 0
        assert 'Mock success' in result.output
        assert 'Mock failure' not in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 2

    def test_filter_by_scenario_key_via_cli(self):
        """Filter by scenario key via CLI."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list', '--scenario-key', 'sk-2'])
        assert result.exit_code == 0
        assert '"scenario_key": "sk-2"' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_filter_by_url_via_cli(self):
        """Filter by URL substring via CLI."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list', '--url', '/api/users'])
        assert result.exit_code == 0
        assert 'https://example.com/api/users' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_filter_by_request_key_via_cli(self):
        """Filter by request key via CLI."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list', '--request-key', 'rk-1'])
        assert result.exit_code == 0
        assert '"request_key": "rk-1"' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_filter_by_test_title_via_cli(self):
        """Filter by test title via CLI."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list', '--test-title', 'Create User'])
        assert result.exit_code == 0
        assert '"test_title": "Create User"' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_multiple_filters_via_cli(self):
        """Multiple filters via CLI."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list', '--method', 'POST', '--level', 'ERROR'])
        assert result.exit_code == 0
        assert 'Mock failure' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 1

    def test_no_filters_returns_all(self):
        """No filters returns all entries."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list'])
        assert result.exit_code == 0
        assert 'Mock success' in result.output
        assert 'Mock failure' in result.output
        lines = [line for line in result.output.strip().split('\n') if line]
        assert len(lines) == 3


class TestRequestLogListSelectBugFixes:
    """Tests for --select flag behavior: exact key matching and unknown-column warnings.

    - --select values are matched exactly; hyphens do not normalize (status-code warns, status_code works).
    - Unknown column names warn to stderr instead of silently producing empty output.
    """

    @pytest.fixture(autouse=True)
    def setup(self):
        self.temp_dir = tempfile.mkdtemp()
        log_path = os.path.join(self.temp_dir, 'requests.json')

        entries = [
            {"timestamp": "2024-01-01T00:00:00", "level": "INFO", "message": "Mock success", "method": "GET", "url": "https://example.com/api/users", "status_code": 200},
            {"timestamp": "2024-01-01T00:00:01", "level": "ERROR", "message": "Mock failure", "method": "POST", "url": "https://example.com/api/orders", "status_code": 499},
        ]

        with open(log_path, 'w') as f:
            for entry in entries:
                f.write(json.dumps(entry) + '\n')

        InterceptedRequestsLogger.set_file_path(log_path)
        yield

        InterceptedRequestsLogger._file_path = None
        InterceptedRequestsLogger._active_file_path = None
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_select_hyphen_is_not_normalized(self):
        """--select status-code (hyphen) does not match status_code — warns and the status values are absent."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list', '--select', 'url', '--select', 'status-code'])
        assert result.exit_code == 0
        assert 'status-code' in result.stderr
        # Status values (200, 499) must not appear — only url column rendered
        assert '200' not in result.output
        assert '499' not in result.output

    def test_select_all_unknown_columns_warns(self):
        """When every --select column is unknown, a warning identifying the bad names goes to stderr."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list', '--select', 'no_such_col'])
        assert result.exit_code == 0
        assert 'no_such_col' in result.stderr

    def test_select_some_unknown_columns_warns_and_shows_known(self):
        """When some --select columns are unknown, known ones render and the unknown ones are warned about."""
        runner = CliRunner()
        result = runner.invoke(request, ['log', 'list', '--select', 'url', '--select', 'not_a_real_column'])
        assert result.exit_code == 0
        # Known column renders — check a path segment that's unambiguously from the url column
        assert '/api/users' in result.output
        # Unknown column warning goes to stderr
        assert 'not_a_real_column' in result.stderr
