import json
import os
import shutil
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from unittest.mock import MagicMock, PropertyMock, patch

import pytest

from stoobly_agent.app.cli.scaffold.constants import APP_DIR_ENV, CONTEXT_DIR_ENV
from stoobly_agent.config.constants import custom_headers
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.lib.api.keys.project_key import LOCAL_PROJECT_ID, ProjectKey
from stoobly_agent.lib.intercepted_requests.logger import InterceptedRequestsLogger
from stoobly_agent.lib.intercepted_requests.scaffold_logger import ScaffoldInterceptedRequestsLogger
from stoobly_agent.lib.intercepted_requests.simple_logger import SimpleInterceptedRequestsLogger
from stoobly_agent.lib.logger import DEBUG, ERROR, INFO
from stoobly_agent.test.test_helper import reset


@pytest.fixture(autouse=True, scope='module')
def settings():
    return reset()


@pytest.fixture(autouse=True)
def reset_logger_state():
    """Reset class-level state before each test."""
    InterceptedRequestsLogger._file_path = None
    InterceptedRequestsLogger._active_file_path = None
    InterceptedRequestsLogger._previous_scenario_key = None
    InterceptedRequestsLogger._queue_listener = None
    InterceptedRequestsLogger._log_queue = None
    InterceptedRequestsLogger._file_handler = None
    InterceptedRequestsLogger._logger.handlers.clear()
    InterceptedRequestsLogger._logger.disabled = True
    yield
    InterceptedRequestsLogger.shutdown()


@pytest.fixture
def temp_log_dir():
    """Create a temporary directory for log files."""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def mock_mitmproxy_request():
    """Create a mock mitmproxy request."""
    request = MagicMock()
    request.method = 'GET'
    request.pretty_url = 'https://example.com/api/test'
    request.headers = MagicMock()
    request.headers.get = MagicMock(return_value=None)
    request.timestamp_start = datetime.now().timestamp()
    return request


@pytest.fixture
def mock_mitmproxy_response():
    """Create a mock mitmproxy response."""
    response = MagicMock()
    response.status_code = 200
    response.headers = MagicMock()
    response.headers.get = MagicMock(return_value=None)
    return response


class TestLoggerSetup:
    """Tests for logger setup methods."""

    def test_set_file_path(self, temp_log_dir):
        """Verify custom file path is set."""
        custom_path = os.path.join(temp_log_dir, 'custom.log')
        InterceptedRequestsLogger.set_file_path(custom_path)

        assert InterceptedRequestsLogger._file_path == custom_path

    def test_enable_logger_file_creates_file(self, temp_log_dir):
        """Verify log file is created."""
        log_path = os.path.join(temp_log_dir, 'test.log')
        InterceptedRequestsLogger.set_file_path(log_path)
        ScaffoldInterceptedRequestsLogger.enable_logger_file()

        with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
            mock_intercept.return_value.scenario_key = None
            InterceptedRequestsLogger.info("Test message")

        assert os.path.exists(log_path)
        assert InterceptedRequestsLogger._active_file_path == log_path
        assert InterceptedRequestsLogger._file_path == log_path

    def test_enable_logger_file_retargets_active_path(self, temp_log_dir):
        """Later enable/get_entry with a different data_dir_path must not reuse the first path."""
        first_dir = os.path.join(temp_log_dir, 'first')
        second_dir = os.path.join(temp_log_dir, 'second')
        os.makedirs(first_dir, exist_ok=True)
        os.makedirs(second_dir, exist_ok=True)

        SimpleInterceptedRequestsLogger.enable_logger_file(data_dir_path=first_dir)
        first_path = InterceptedRequestsLogger._active_file_path
        assert first_path.endswith('tmp/logs/requests.json')
        assert first_dir in first_path
        assert InterceptedRequestsLogger._file_path is None

        SimpleInterceptedRequestsLogger.enable_logger_file(data_dir_path=second_dir)
        second_path = InterceptedRequestsLogger._active_file_path
        assert second_path != first_path
        assert second_dir in second_path
        assert InterceptedRequestsLogger._file_path is None

        assert SimpleInterceptedRequestsLogger._get_file_path(data_dir_path=first_dir) == first_path
        assert SimpleInterceptedRequestsLogger._get_file_path(data_dir_path=second_dir) == second_path
        assert SimpleInterceptedRequestsLogger._get_file_path() == second_path

    def test_scaffold_enable_retargets_with_explicit_workflow(self, temp_log_dir):
        """Scaffold path resolution must recompute when workflow/namespace change."""
        with patch.object(DataDir, 'instance') as mock_data_dir:
            mock_data_dir.return_value.tmp_dir_path = temp_log_dir
            ScaffoldInterceptedRequestsLogger.enable_logger_file(workflow='mock', namespace='ns-a')
            first_path = InterceptedRequestsLogger._active_file_path
            ScaffoldInterceptedRequestsLogger.enable_logger_file(workflow='record', namespace='ns-b')
            second_path = InterceptedRequestsLogger._active_file_path

        assert first_path == os.path.join(temp_log_dir, 'ns-a', 'logs', 'mock.requests.json')
        assert second_path == os.path.join(temp_log_dir, 'ns-b', 'logs', 'record.requests.json')
        assert first_path != second_path
        assert InterceptedRequestsLogger._file_path is None

    def test_set_log_level(self):
        """Verify log level can be set and retrieved."""
        InterceptedRequestsLogger.set_log_level(DEBUG)
        assert InterceptedRequestsLogger.get_log_level() == DEBUG

        InterceptedRequestsLogger.set_log_level(INFO)
        assert InterceptedRequestsLogger.get_log_level() == INFO

        InterceptedRequestsLogger.set_log_level(ERROR)
        assert InterceptedRequestsLogger.get_log_level() == ERROR


class TestLogMethods:
    """Tests for logging methods."""

    @pytest.fixture(autouse=True)
    def setup_logger(self, temp_log_dir):
        """Setup logger before each test."""
        log_path = os.path.join(temp_log_dir, 'test.log')
        InterceptedRequestsLogger.set_file_path(log_path)
        ScaffoldInterceptedRequestsLogger.enable_logger_file()
        InterceptedRequestsLogger.set_log_level(DEBUG)
        self.log_path = log_path
        yield
        InterceptedRequestsLogger.shutdown()

    def test_info_logs_message(self):
        """Basic info logging works."""
        with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
            mock_intercept.return_value.scenario_key = None
            InterceptedRequestsLogger.info("Test info message")

        InterceptedRequestsLogger.flush()

        with open(self.log_path, 'r') as f:
            content = f.read()
            assert "Test info message" in content

    def test_logs_with_request(self, mock_mitmproxy_request):
        """Request data extracted (method, URL)."""
        with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
            mock_intercept.return_value.scenario_key = None
            InterceptedRequestsLogger.info("Request log", request=mock_mitmproxy_request)

        InterceptedRequestsLogger.flush()

        with open(self.log_path, 'r') as f:
            lines = f.readlines()
            # Find the line with the actual request log (not delimiter)
            for line in lines:
                entry = json.loads(line.strip())
                if entry.get('message') == 'Request log':
                    assert entry['method'] == 'GET'
                    assert 'example.com' in entry['url']
                    return
            pytest.fail("Request log entry not found")

    def test_logs_with_response(self, mock_mitmproxy_request, mock_mitmproxy_response):
        """Response data extracted (status_code)."""
        with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
            mock_intercept.return_value.scenario_key = None
            InterceptedRequestsLogger.info(
                "Response log",
                request=mock_mitmproxy_request,
                response=mock_mitmproxy_response
            )

        InterceptedRequestsLogger.flush()

        with open(self.log_path, 'r') as f:
            lines = f.readlines()
            for line in lines:
                entry = json.loads(line.strip())
                if entry.get('message') == 'Response log':
                    assert entry['status_code'] == 200
                    return
            pytest.fail("Response log entry not found")

    @pytest.mark.parametrize('level', ['debug', 'info', 'warning', 'error'])
    def test_logs_at_the_level_of_the_method(self, level):
        InterceptedRequestsLogger.set_log_level(DEBUG)

        getattr(InterceptedRequestsLogger, level)('Level test')

        InterceptedRequestsLogger.flush()
        with open(self.log_path, 'r') as f:
            entries = [json.loads(line) for line in f]
        assert [e['level'] for e in entries if e.get('message') == 'Level test'] == [level.upper()]

    @pytest.mark.parametrize('error, expected_level', [(True, 'ERROR'), (False, 'INFO')])
    def test_test_report_level_and_fields(self, error, expected_level):
        row_id = InterceptedRequestsLogger.append_test_report(
            'Report test', error=error, passed=not error, expected_status_code=None
        )

        InterceptedRequestsLogger.flush()
        with open(self.log_path, 'r') as f:
            entry = next(e for e in map(json.loads, f) if e.get('row_id') == row_id)
        assert entry['level'] == expected_level
        assert entry['passed'] is not error
        assert 'expected_status_code' not in entry

    def test_respects_log_level(self):
        """Log level filtering works."""
        InterceptedRequestsLogger.set_log_level(ERROR)

        with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
            mock_intercept.return_value.scenario_key = None
            InterceptedRequestsLogger.debug("Should not appear")
            InterceptedRequestsLogger.info("Should not appear")
            InterceptedRequestsLogger.error("Should appear")

        InterceptedRequestsLogger.flush()

        with open(self.log_path, 'r') as f:
            content = f.read()
            assert "Should not appear" not in content
            assert "Should appear" in content


class TestJSONFormatter:
    """Tests for JSON formatting."""

    @pytest.fixture(autouse=True)
    def setup_logger(self, temp_log_dir):
        """Setup logger before each test."""
        log_path = os.path.join(temp_log_dir, 'json_test.log')
        InterceptedRequestsLogger.set_file_path(log_path)
        ScaffoldInterceptedRequestsLogger.enable_logger_file()
        InterceptedRequestsLogger.set_log_level(DEBUG)
        self.log_path = log_path
        yield
        InterceptedRequestsLogger.shutdown()

    def test_formats_as_valid_json(self):
        """Output is valid JSON with required fields."""
        with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
            mock_intercept.return_value.scenario_key = None
            InterceptedRequestsLogger.info("JSON test message")

        InterceptedRequestsLogger.flush()

        with open(self.log_path, 'r') as f:
            lines = f.readlines()
            for line in lines:
                entry = json.loads(line.strip())
                if entry.get('message') == 'JSON test message':
                    assert 'timestamp' in entry
                    assert entry['level'] == 'INFO'
                    assert entry['message'] == 'JSON test message'
                    return
            pytest.fail("JSON test message entry not found")

    def test_preserves_long_urls(self, mock_mitmproxy_request):
        """URLs are not truncated, regardless of length."""
        long_url = 'https://example.com/' + 'a' * 200
        mock_mitmproxy_request.pretty_url = long_url

        with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
            mock_intercept.return_value.scenario_key = None
            InterceptedRequestsLogger.info("Long URL test", request=mock_mitmproxy_request)

        InterceptedRequestsLogger.flush()

        with open(self.log_path, 'r') as f:
            lines = f.readlines()
            for line in lines:
                entry = json.loads(line.strip())
                if entry.get('message') == 'Long URL test':
                    assert entry['url'] == long_url
                    return
            pytest.fail("Long URL test entry not found")

    def test_extracts_scenario_key_from_request_headers(self, mock_mitmproxy_request):
        """scenario_key is extracted from request headers."""
        expected_scenario_key = 'test-scenario-key-123'

        def mock_header_get(header_name, default=None):
            if header_name == custom_headers.SCENARIO_KEY:
                return expected_scenario_key
            return default

        mock_mitmproxy_request.headers.get = mock_header_get
        mock_mitmproxy_request.headers.__contains__ = lambda self, key: key == custom_headers.SCENARIO_KEY
        mock_mitmproxy_request.headers.__getitem__ = lambda self, key: expected_scenario_key if key == custom_headers.SCENARIO_KEY else None

        InterceptedRequestsLogger.info("Scenario key test", request=mock_mitmproxy_request)

        InterceptedRequestsLogger.flush()

        with open(self.log_path, 'r') as f:
            lines = f.readlines()
            for line in lines:
                entry = json.loads(line.strip())
                if entry.get('message') == 'Scenario key test':
                    assert entry['scenario_key'] == expected_scenario_key
                    return
            pytest.fail("Scenario key test entry not found")

    def test_scenario_name_from_header_when_scenario_key_null_and_test_title_set(self, mock_mitmproxy_request):
        """When scenario_key is None but test_title is set, scenario_name is taken from the SCENARIO_NAME header."""
        def mock_header_get(header_name, default=None):
            if header_name == custom_headers.TEST_TITLE:
                return "My Test"
            if header_name == custom_headers.SCENARIO_NAME:
                return "My Scenario"
            return default

        mock_mitmproxy_request.headers.get = mock_header_get

        with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
            mock_intercept.return_value.scenario_key = None
            InterceptedRequestsLogger.info("Scenario name test", request=mock_mitmproxy_request)

        InterceptedRequestsLogger.flush()

        with open(self.log_path, 'r') as f:
            for line in f:
                entry = json.loads(line.strip())
                if entry.get('message') == 'Scenario name test':
                    assert entry.get('scenario_name') == 'My Scenario'
                    assert entry.get('test_title') == 'My Test'
                    assert entry.get('scenario_key') is None
                    return
            pytest.fail("Scenario name test entry not found")

    def test_context_dir_path_when_app_dir_differs(self, temp_log_dir):
        """context_dir_path is logged when APP_DIR and CONTEXT_DIR differ."""
        app_dir = os.path.join(temp_log_dir, 'app')
        context_dir = os.path.join(temp_log_dir, 'context')
        os.makedirs(app_dir)
        os.makedirs(context_dir)

        log_path = os.path.join(temp_log_dir, 'context_dir_test.log')
        InterceptedRequestsLogger.set_file_path(log_path)
        with patch.dict(os.environ, {APP_DIR_ENV: app_dir, CONTEXT_DIR_ENV: context_dir}):
            ScaffoldInterceptedRequestsLogger.enable_logger_file()
            InterceptedRequestsLogger.set_log_level(DEBUG)
            with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
                mock_intercept.return_value.scenario_key = None
                InterceptedRequestsLogger.info("Context dir test")
            InterceptedRequestsLogger.flush()

        with open(log_path, 'r') as f:
            for line in f:
                entry = json.loads(line.strip())
                if entry.get('message') == 'Context dir test':
                    assert entry['context_dir_path'] == os.path.abspath(context_dir)
                    return
            pytest.fail("Context dir test entry not found")

    def test_context_dir_path_omitted_when_app_dir_matches(self, temp_log_dir):
        """context_dir_path is omitted when APP_DIR and CONTEXT_DIR are the same."""
        shared_dir = os.path.join(temp_log_dir, 'shared')
        os.makedirs(shared_dir)

        log_path = os.path.join(temp_log_dir, 'context_dir_match_test.log')
        InterceptedRequestsLogger.set_file_path(log_path)
        with patch.dict(os.environ, {APP_DIR_ENV: shared_dir, CONTEXT_DIR_ENV: shared_dir}):
            ScaffoldInterceptedRequestsLogger.enable_logger_file()
            InterceptedRequestsLogger.set_log_level(DEBUG)
            with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
                mock_intercept.return_value.scenario_key = None
                InterceptedRequestsLogger.info("No context dir test")
            InterceptedRequestsLogger.flush()

        with open(log_path, 'r') as f:
            for line in f:
                entry = json.loads(line.strip())
                if entry.get('message') == 'No context dir test':
                    assert 'context_dir_path' not in entry
                    return
            pytest.fail("No context dir test entry not found")

    def test_context_dir_path_omitted_when_app_dir_unset(self):
        """context_dir_path is omitted when APP_DIR is not set."""
        with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
            mock_intercept.return_value.scenario_key = None
            InterceptedRequestsLogger.info("Simple mode test")

        InterceptedRequestsLogger.flush()

        with open(self.log_path, 'r') as f:
            for line in f:
                entry = json.loads(line.strip())
                if entry.get('message') == 'Simple mode test':
                    assert 'context_dir_path' not in entry
                    return
            pytest.fail("Simple mode test entry not found")


class TestScenarioChange:
    """Entries keep the scenario they were logged under when the scenario changes."""

    @pytest.fixture(autouse=True)
    def data_rules(self):
        data_rules = InterceptedRequestsLogger._settings.proxy.data.data_rules(str(LOCAL_PROJECT_ID))
        original_scenario_key = data_rules.scenario_key
        yield data_rules
        data_rules.scenario_key = original_scenario_key

    @pytest.fixture(autouse=True)
    def log_path(self, temp_log_dir):
        log_path = os.path.join(temp_log_dir, 'scenario_change.log')
        InterceptedRequestsLogger.set_file_path(log_path)
        SimpleInterceptedRequestsLogger.enable_logger_file()
        yield log_path

    def read_entries(self, log_path: str) -> list:
        InterceptedRequestsLogger.flush()
        with open(log_path, 'r') as f:
            return [json.loads(line) for line in f]

    def test_entry_keeps_scenario_when_written_after_change(self, data_rules, log_path):
        file_handler = InterceptedRequestsLogger._file_handler
        data_rules.scenario_key = 'scenario-a'

        # Hold the handler so the listener thread can't write until the scenario has changed
        file_handler.acquire()
        try:
            InterceptedRequestsLogger.info('Before change')
            data_rules.scenario_key = 'scenario-b'
        finally:
            file_handler.release()
        InterceptedRequestsLogger.info('After change')

        rows = [
            entry.get('message') or (entry['previous_scenario_key'], entry['current_scenario_key'])
            for entry in self.read_entries(log_path)
        ]
        assert rows == [('', 'scenario-a'), 'Before change', ('scenario-a', 'scenario-b'), 'After change']

        scenario_keys = [e['scenario_key'] for e in self.read_entries(log_path) if 'message' in e]
        assert scenario_keys == ['scenario-a', 'scenario-b']

    def test_entry_uses_scenario_of_project_key_header(self, data_rules, log_path, mock_mitmproxy_request):
        project_key = ProjectKey.encode(123, 1)
        project_data_rules = InterceptedRequestsLogger._settings.proxy.data.data_rules('123')
        project_data_rules.scenario_key = 'project-scenario'
        data_rules.scenario_key = 'scenario-a'
        mock_mitmproxy_request.headers = {custom_headers.PROJECT_KEY: project_key}

        InterceptedRequestsLogger.info('With project key', request=mock_mitmproxy_request)

        assert self.read_entries(log_path)[-1]['scenario_key'] == 'project-scenario'

    def test_entry_reuses_scenario_checked_for_delimiter(self, log_path, mock_mitmproxy_request):
        # Each lookup returns another scenario, as if settings were reloaded in between
        with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
            type(mock_intercept.return_value).scenario_key = PropertyMock(
                side_effect=[f'scenario-{i}' for i in range(10)]
            )
            InterceptedRequestsLogger.info('Request', request=mock_mitmproxy_request)

        delimiter, entry = self.read_entries(log_path)
        assert entry['scenario_key'] == delimiter['current_scenario_key'] == 'scenario-0'

    def test_scenario_change_waits_for_entry_being_logged(self, data_rules, log_path):
        data_rules.scenario_key = 'scenario-a'
        logger = InterceptedRequestsLogger._logger
        original_log = logger.log
        entered, resume = threading.Event(), threading.Event()

        def log(level, message, *args, **kwargs):
            if message == 'Before change':
                entered.set()
                resume.wait(5)
            original_log(level, message, *args, **kwargs)

        with patch.object(logger, 'log', side_effect=log), ThreadPoolExecutor(max_workers=2) as pool:
            before = pool.submit(InterceptedRequestsLogger.info, 'Before change')
            assert entered.wait(5)
            data_rules.scenario_key = 'scenario-b'
            after = pool.submit(InterceptedRequestsLogger.info, 'After change')
            # Give the second entry time to overtake the first if the lock doesn't cover the write
            time.sleep(0.2)
            resume.set()
            before.result(5)
            after.result(5)

        rows = [e.get('message') or e['current_scenario_key'] for e in self.read_entries(log_path)]
        assert rows == ['scenario-a', 'Before change', 'scenario-b', 'After change']

    def test_concurrent_entries_match_the_preceding_delimiter(self, data_rules, log_path):
        def log(i: int) -> None:
            if i % 10 == 0:
                data_rules.scenario_key = f'scenario-{i}'
            InterceptedRequestsLogger.info(f'Request {i}')

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(log, range(400)))

        current_scenario_key = None
        delimiter_count = 0
        messages = []
        for entry in self.read_entries(log_path):
            if 'message' not in entry:
                current_scenario_key = entry['current_scenario_key']
                delimiter_count += 1
                continue
            messages.append(entry['message'])
            assert entry['scenario_key'] == current_scenario_key

        assert delimiter_count > 1
        assert sorted(messages) == sorted(f'Request {i}' for i in range(400))

    def test_own_message_uses_active_scenario(self, data_rules, log_path):
        """A message the logger writes itself is labelled with the active scenario."""
        data_rules.scenario_key = 'scenario-a'

        # Log directly, as the logger does for its own messages, so no
        # scenario_key is attached to the record beforehand
        InterceptedRequestsLogger._logger.error('Failed to read log file')

        entries = [
            entry for entry in self.read_entries(log_path)
            if entry.get('message') == 'Failed to read log file'
        ]
        assert len(entries) == 1
        assert entries[0]['scenario_key'] == 'scenario-a'


class TestFileOperations:
    """Tests for file operations."""

    def test_dump_logs_prints_contents(self, temp_log_dir, capsys):
        """dump_logs() outputs file content."""
        log_path = os.path.join(temp_log_dir, 'dump_test.log')
        InterceptedRequestsLogger.set_file_path(log_path)
        ScaffoldInterceptedRequestsLogger.enable_logger_file()

        with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
            mock_intercept.return_value.scenario_key = None
            InterceptedRequestsLogger.info("Dump test message")

        InterceptedRequestsLogger.flush()
        InterceptedRequestsLogger.shutdown()
        ScaffoldInterceptedRequestsLogger.dump_logs()

        captured = capsys.readouterr()
        assert "Dump test message" in captured.out

    def test_truncate_clears_file(self, temp_log_dir):
        """truncate() clears log file."""
        log_path = os.path.join(temp_log_dir, 'truncate_test.log')
        InterceptedRequestsLogger.set_file_path(log_path)
        ScaffoldInterceptedRequestsLogger.enable_logger_file()

        with patch('stoobly_agent.lib.intercepted_requests.logger.InterceptSettings') as mock_intercept:
            mock_intercept.return_value.scenario_key = None
            InterceptedRequestsLogger.info("Before truncate")

        InterceptedRequestsLogger.flush()
        ScaffoldInterceptedRequestsLogger.truncate()

        with open(log_path, 'r') as f:
            content = f.read()
            assert "Before truncate" not in content

    def test_shutdown_clears_handlers(self, temp_log_dir):
        """shutdown() cleans up handlers."""
        log_path = os.path.join(temp_log_dir, 'shutdown_test.log')
        InterceptedRequestsLogger.set_file_path(log_path)
        ScaffoldInterceptedRequestsLogger.enable_logger_file()

        InterceptedRequestsLogger.shutdown()

        assert len(InterceptedRequestsLogger._logger.handlers) == 0
        assert InterceptedRequestsLogger._file_handler is None


class TestWorkflowNamespaceParameters:
    """Tests for workflow and namespace parameter handling."""

    @pytest.fixture(autouse=True)
    def setup_logger(self, temp_log_dir):
        """Setup logger before each test."""
        self.temp_dir = temp_log_dir
        yield
        InterceptedRequestsLogger.shutdown()

    def test_get_workflow_returns_env_var_when_set(self):
        """_get_workflow() returns WORKFLOW_NAME_ENV when set."""
        with patch.dict(os.environ, {'WORKFLOW_NAME': 'test-workflow'}):
            result = InterceptedRequestsLogger._get_workflow()
            assert result == 'test-workflow'

    def test_get_workflow_returns_default_when_env_not_set(self):
        """_get_workflow() falls back to intercept mode when env not set."""
        # Clear the env var if set, but don't clear all env vars
        env_copy = os.environ.copy()
        env_copy.pop('WORKFLOW_NAME', None)
        with patch.dict(os.environ, env_copy, clear=True):
            result = InterceptedRequestsLogger._get_workflow()
            # Assert it returns a value (the default intercept mode)
            assert result is not None

    def test_dump_logs_with_workflow_and_namespace(self, capsys):
        """dump_logs() reads from correct path when workflow/namespace specified."""
        # Create a log file at the expected path
        workflow = 'mock'
        namespace = 'test-ns'
        log_dir = os.path.join(self.temp_dir, namespace, 'logs')
        os.makedirs(log_dir, exist_ok=True)
        log_file = os.path.join(log_dir, f'{workflow}.requests.json')

        with open(log_file, 'w') as f:
            f.write('{"message": "test log entry"}\n')

        with patch.object(DataDir, 'instance') as mock_data_dir:
            mock_data_dir.return_value.tmp_dir_path = self.temp_dir
            ScaffoldInterceptedRequestsLogger.dump_logs(workflow=workflow, namespace=namespace)

        captured = capsys.readouterr()
        assert 'test log entry' in captured.out

    def test_truncate_with_workflow_and_namespace(self):
        """truncate() operates on correct file when workflow/namespace specified."""
        workflow = 'record'
        namespace = 'prod-ns'
        log_dir = os.path.join(self.temp_dir, namespace, 'logs')
        os.makedirs(log_dir, exist_ok=True)
        log_file = os.path.join(log_dir, f'{workflow}.requests.json')

        # Create file with content
        with open(log_file, 'w') as f:
            f.write('{"message": "should be cleared"}\n')

        with patch.object(DataDir, 'instance') as mock_data_dir:
            mock_data_dir.return_value.tmp_dir_path = self.temp_dir
            ScaffoldInterceptedRequestsLogger.truncate(workflow=workflow, namespace=namespace)

        # File should be empty or cleared
        with open(log_file, 'r') as f:
            content = f.read()
            assert 'should be cleared' not in content

    def test_get_workflow_empty_env_falls_back_to_settings(self):
        """_get_workflow() with WORKFLOW_NAME='' falls back to settings.proxy.intercept.mode."""
        with patch.dict(os.environ, {'WORKFLOW_NAME': ''}):
            with patch.object(InterceptedRequestsLogger, '_settings') as mock_settings:
                mock_settings.proxy.intercept.mode = 'mock'
                result = InterceptedRequestsLogger._get_workflow()
        assert result == 'mock'

    def test_get_context_dir_path_returns_env_var_when_set(self, temp_log_dir):
        """_get_context_dir_path() returns CONTEXT_DIR when set."""
        context_dir = os.path.join(temp_log_dir, 'context')
        with patch.dict(os.environ, {CONTEXT_DIR_ENV: context_dir}):
            result = InterceptedRequestsLogger._get_context_dir_path()
        assert result == os.path.abspath(context_dir)

    def test_get_context_dir_path_falls_back_to_data_dir(self):
        """_get_context_dir_path() falls back to DataDir when CONTEXT_DIR unset."""
        env_copy = os.environ.copy()
        env_copy.pop(CONTEXT_DIR_ENV, None)
        with patch.dict(os.environ, env_copy, clear=True):
            with patch.object(DataDir, 'instance') as mock_data_dir:
                mock_data_dir.return_value.context_dir_path = '/default/context'
                result = InterceptedRequestsLogger._get_context_dir_path()
        assert result == '/default/context'

    def test_should_log_context_dir_path_when_dirs_differ(self, temp_log_dir):
        """_should_log_context_dir_path() is True when APP_DIR and CONTEXT_DIR differ."""
        app_dir = os.path.join(temp_log_dir, 'app')
        context_dir = os.path.join(temp_log_dir, 'context')
        with patch.dict(os.environ, {APP_DIR_ENV: app_dir, CONTEXT_DIR_ENV: context_dir}):
            assert InterceptedRequestsLogger._should_log_context_dir_path() is True

    def test_should_log_context_dir_path_false_when_dirs_match(self, temp_log_dir):
        """_should_log_context_dir_path() is False when APP_DIR and CONTEXT_DIR match."""
        shared_dir = os.path.join(temp_log_dir, 'shared')
        with patch.dict(os.environ, {APP_DIR_ENV: shared_dir, CONTEXT_DIR_ENV: shared_dir}):
            assert InterceptedRequestsLogger._should_log_context_dir_path() is False

    def test_should_log_context_dir_path_false_when_app_dir_unset(self):
        """_should_log_context_dir_path() is False when APP_DIR is unset."""
        with patch.dict(os.environ, {}, clear=True):
            assert InterceptedRequestsLogger._should_log_context_dir_path() is False

    def test_should_log_context_dir_path_false_when_context_dir_unset(self, temp_log_dir):
        """_should_log_context_dir_path() is False when CONTEXT_DIR is unset."""
        app_dir = os.path.join(temp_log_dir, 'app')
        with patch.dict(os.environ, {APP_DIR_ENV: app_dir}, clear=True):
            assert InterceptedRequestsLogger._should_log_context_dir_path() is False

    def test_enable_logger_file_uses_workflow_name_env(self):
        """enable_logger_file() without params uses WORKFLOW_NAME env var for filename."""
        workflow = 'mock'
        with patch.dict(os.environ, {'WORKFLOW_NAME': workflow, 'WORKFLOW_NAMESPACE': workflow}):
            with patch.object(DataDir, 'instance') as mock_data_dir:
                mock_data_dir.return_value.tmp_dir_path = self.temp_dir
                ScaffoldInterceptedRequestsLogger.enable_logger_file()

        expected_path = os.path.join(self.temp_dir, workflow, 'logs', f'{workflow}.requests.json')
        assert os.path.exists(expected_path), f"Expected log at {expected_path}"


class TestPathSanitization:
    """Tests for path traversal prevention."""

    def test_sanitize_removes_forward_slashes(self):
        """Path components with forward slashes are sanitized."""
        result = InterceptedRequestsLogger._sanitize_path_component('foo/bar')
        assert result == 'foobar'

    def test_sanitize_removes_backslashes(self):
        """Path components with backslashes are sanitized."""
        result = InterceptedRequestsLogger._sanitize_path_component('foo\\bar')
        assert result == 'foobar'

    def test_sanitize_removes_dot_dot_sequences(self):
        """Path components with .. sequences are sanitized."""
        result = InterceptedRequestsLogger._sanitize_path_component('../etc')
        assert result == 'etc'

    def test_sanitize_removes_complex_traversal(self):
        """Complex path traversal attempts are sanitized."""
        result = InterceptedRequestsLogger._sanitize_path_component('../../etc/passwd')
        assert result == 'etcpasswd'

    def test_sanitize_returns_none_for_none(self):
        """None input returns None."""
        result = InterceptedRequestsLogger._sanitize_path_component(None)
        assert result is None

    def test_sanitize_returns_none_for_only_traversal(self):
        """Input containing only traversal characters returns None."""
        result = InterceptedRequestsLogger._sanitize_path_component('../..')
        assert result is None

    def test_sanitize_preserves_valid_names(self):
        """Valid workflow/namespace names are preserved."""
        result = InterceptedRequestsLogger._sanitize_path_component('my-workflow_123')
        assert result == 'my-workflow_123'


class TestDumpLogsFiltering:
    """Tests for dump_logs filtering."""

    @pytest.fixture(autouse=True)
    def setup_log_file(self, temp_log_dir):
        """Create a log file with multiple entries for filtering tests."""
        log_path = os.path.join(temp_log_dir, 'filter_test.log')
        InterceptedRequestsLogger.set_file_path(log_path)

        entries = [
            {"timestamp": "2024-01-01T00:00:00", "level": "INFO", "message": "Mock success", "method": "GET", "url": "https://example.com/api/users", "status_code": 200, "scenario_key": "sk-1", "scenario_name": "User Scenario", "service_name": "user-api", "user_agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/120.0"},
            {"timestamp": "2024-01-01T00:00:01", "level": "ERROR", "message": "Mock failure", "method": "GET", "url": "https://example.com/api/orders", "status_code": 499, "scenario_key": "sk-1", "scenario_name": "User Scenario", "service_name": "order-api"},
            {"timestamp": "2024-01-01T00:00:02", "level": "INFO", "message": "Mock success", "method": "POST", "url": "https://example.com/api/users", "status_code": 201, "scenario_key": "sk-2", "scenario_name": "Admin Scenario", "service_name": "user-api", "request_key": "rk-1", "test_title": "Create User"},
            {"timestamp": "2024-01-01T00:00:03", "type": "----- Scenario change delimiter -----", "previous_scenario_key": "sk-1", "current_scenario_key": "sk-2"},
            {"timestamp": "2024-01-01T00:00:04", "level": "ERROR", "message": "Mock failure", "method": "POST", "url": "https://other.com/api/data", "status_code": 500, "scenario_key": "sk-2", "scenario_name": "Admin Scenario", "service_name": "data-api", "namespace": "prod-ns"},
        ]

        with open(log_path, 'w') as f:
            for entry in entries:
                f.write(json.dumps(entry) + '\n')

        self.log_path = log_path
        yield

    def test_no_filters_returns_all_entries(self, capsys):
        """dump_logs with no filters returns all entries."""
        SimpleInterceptedRequestsLogger.dump_logs(filters=None)
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 5

    def test_filter_by_method(self, capsys):
        """Filter by HTTP method."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'method': 'GET'})
        captured = capsys.readouterr()
        assert 'Mock success' in captured.out
        assert 'Mock failure' in captured.out
        assert captured.out.count('"method": "GET"') == 2
        assert '"method": "POST"' not in captured.out

    def test_filter_by_status_code(self, capsys):
        """Filter by status code."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'status_code': 200})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 1
        assert '"status_code": 200' in captured.out

    def test_filter_by_level(self, capsys):
        """Filter by log level."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'level': 'ERROR'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 2
        assert '"level": "ERROR"' in captured.out
        assert '"level": "INFO"' not in captured.out

    def test_filter_by_message(self, capsys):
        """Filter by message."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'message': 'Mock failure'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 2
        assert 'Mock failure' in captured.out
        assert 'Mock success' not in captured.out

    def test_filter_by_scenario_key(self, capsys):
        """Filter by scenario key."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'scenario_key': 'sk-2'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 2
        assert '"scenario_key": "sk-2"' in captured.out
        assert '"scenario_key": "sk-1"' not in captured.out

    def test_filter_by_scenario_name(self, capsys):
        """Filter by scenario name."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'scenario_name': 'User Scenario'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 2
        assert '"scenario_name": "User Scenario"' in captured.out
        assert '"scenario_name": "Admin Scenario"' not in captured.out

    def test_filter_by_service_name(self, capsys):
        """Filter by service name."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'service_name': 'user-api'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 2
        assert '"service_name": "user-api"' in captured.out

    def test_filter_by_url_substring(self, capsys):
        """Filter by URL substring."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'url': '/api/users'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 2
        assert 'https://example.com/api/users' in captured.out

    def test_filter_by_message_substring(self, capsys):
        """Filter by message substring."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'message': 'success'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 2
        assert 'Mock success' in captured.out
        assert 'Mock failure' not in captured.out

    def test_filter_by_scenario_name_substring(self, capsys):
        """Filter by scenario name substring."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'scenario_name': 'User'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 2
        assert '"scenario_name": "User Scenario"' in captured.out
        assert '"scenario_name": "Admin Scenario"' not in captured.out

    def test_filter_by_service_name_substring(self, capsys):
        """Filter by service name substring."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'service_name': 'user'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 2
        assert '"service_name": "user-api"' in captured.out

    def test_filter_by_test_title_substring(self, capsys):
        """Filter by test title substring."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'test_title': 'Create'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 1
        assert '"test_title": "Create User"' in captured.out

    def test_filter_by_user_agent_substring(self, capsys):
        """Filter by user agent substring."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'user_agent': 'Chrome'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 1
        assert 'Chrome/120.0' in captured.out

    def test_filter_by_request_key(self, capsys):
        """Filter by request key."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'request_key': 'rk-1'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 1
        assert '"request_key": "rk-1"' in captured.out

    def test_filter_by_test_title(self, capsys):
        """Filter by test title."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'test_title': 'Create User'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 1
        assert '"test_title": "Create User"' in captured.out

    def test_filter_by_namespace(self, capsys):
        """Filter by namespace."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'namespace': 'prod-ns'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 1
        assert '"namespace": "prod-ns"' in captured.out

    def test_multiple_filters_and_combined(self, capsys):
        """Multiple filters are AND-combined."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'method': 'GET', 'level': 'ERROR'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 1
        assert '"method": "GET"' in captured.out
        assert '"level": "ERROR"' in captured.out
        assert '"status_code": 499' in captured.out

    def test_filter_excludes_delimiters(self, capsys):
        """Delimiter entries are excluded when filtering."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'level': 'INFO'})
        captured = capsys.readouterr()
        assert 'delimiter' not in captured.out
        assert 'Mock success' in captured.out

    def test_filter_no_matches_prints_nothing(self, capsys):
        """No matches prints empty output."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'method': 'DELETE'})
        captured = capsys.readouterr()
        assert captured.out == ''

    def test_filter_level_case_insensitive(self, capsys):
        """Level filter is case-insensitive."""
        SimpleInterceptedRequestsLogger.dump_logs(filters={'level': 'info'})
        captured = capsys.readouterr()
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 2
        assert '"level": "INFO"' in captured.out

    def test_filter_missing_file_returns_gracefully(self, temp_log_dir):
        """Missing file with filters doesn't crash."""
        InterceptedRequestsLogger.set_file_path(os.path.join(temp_log_dir, 'nonexistent.log'))
        SimpleInterceptedRequestsLogger.dump_logs(filters={'method': 'GET'})
        # Should not raise an exception


class TestDumpLogsSelect:
    """Tests for dump_logs with --select flag."""

    @pytest.fixture(autouse=True)
    def setup_log_file(self, temp_log_dir):
        """Create a log file with multiple entries for select tests."""
        log_path = os.path.join(temp_log_dir, 'select_test.log')
        InterceptedRequestsLogger.set_file_path(log_path)

        entries = [
            {"timestamp": "2024-01-01T00:00:00", "level": "INFO", "message": "Mock success", "method": "GET", "url": "https://example.com/api/users", "status_code": 200, "scenario_key": "sk-1"},
            {"timestamp": "2024-01-01T00:00:01", "level": "ERROR", "message": "Mock failure", "method": "POST", "url": "https://example.com/api/orders", "status_code": 500, "scenario_key": "sk-2"},
            {"timestamp": "2024-01-01T00:00:02", "level": "INFO", "message": "Mock success", "method": "GET", "url": "https://example.com/api/products", "status_code": 200, "scenario_key": "sk-1"},
        ]

        with open(log_path, 'w') as f:
            for entry in entries:
                f.write(json.dumps(entry) + '\n')

        self.log_path = log_path
        yield

    def test_select_filters_fields(self, capsys):
        """Select parameter filters fields correctly."""
        SimpleInterceptedRequestsLogger.dump_logs(select=['timestamp', 'method', 'url'])
        captured = capsys.readouterr()

        # Should be table format (default when select is used)
        assert 'timestamp' in captured.out
        assert 'method' in captured.out
        assert 'url' in captured.out

        # Should NOT include other fields
        assert 'level' not in captured.out
        assert 'message' not in captured.out
        assert 'status_code' not in captured.out
        assert 'scenario_key' not in captured.out

    def test_select_with_format_json(self, capsys):
        """Select with format=json returns JSON array with selected fields."""
        SimpleInterceptedRequestsLogger.dump_logs(select=['method', 'url', 'status_code'], output_format='json')
        captured = capsys.readouterr()

        # Should be valid JSON array
        data = json.loads(captured.out)
        assert isinstance(data, list)
        assert len(data) == 3

        # Each entry should only have selected fields
        for entry in data:
            assert set(entry.keys()) == {'method', 'url', 'status_code'}

    def test_select_without_format_defaults_to_table(self, capsys):
        """Select without format defaults to table output."""
        SimpleInterceptedRequestsLogger.dump_logs(select=['method', 'status_code'])
        captured = capsys.readouterr()

        # Should be table format with headers
        lines = captured.out.strip().split('\n')
        assert len(lines) > 1  # Headers + data rows
        assert 'method' in lines[0]  # Header row
        assert 'status_code' in lines[0]  # Header row

    def test_select_with_format_simple(self, capsys):
        """Select with format=simple returns table."""
        SimpleInterceptedRequestsLogger.dump_logs(select=['timestamp', 'message'], output_format='simple')
        captured = capsys.readouterr()

        # Should be table format
        assert 'timestamp' in captured.out
        assert 'message' in captured.out
        assert 'Mock success' in captured.out
        assert 'Mock failure' in captured.out

    def test_select_with_without_headers(self, capsys):
        """Select with without_headers removes table headers."""
        SimpleInterceptedRequestsLogger.dump_logs(select=['method', 'url'], without_headers=True)
        captured = capsys.readouterr()

        lines = captured.out.strip().split('\n')
        # Should have data but first line should not be headers
        assert len(lines) == 3  # 3 data rows, no header
        assert 'method' not in lines[0]  # First line should be data, not headers
        assert 'GET' in lines[0] or 'POST' in lines[0]  # First line should be data

    def test_select_with_filters(self, capsys):
        """Select works with filters."""
        SimpleInterceptedRequestsLogger.dump_logs(
            select=['method', 'url', 'status_code'],
            filters={'method': 'GET'}
        )
        captured = capsys.readouterr()

        # Should be table with only GET requests
        assert 'GET' in captured.out
        assert 'POST' not in captured.out
        lines = captured.out.strip().split('\n')
        assert len(lines) == 3  # 1 header + 2 GET requests

    def test_select_nonexistent_field_ignored(self, capsys):
        """Non-existent fields in select are silently ignored."""
        SimpleInterceptedRequestsLogger.dump_logs(select=['timestamp', 'nonexistent_field', 'method'])
        captured = capsys.readouterr()

        # Should only show timestamp and method
        assert 'timestamp' in captured.out
        assert 'method' in captured.out
        assert 'nonexistent_field' not in captured.out

    def test_format_json_without_select_shows_all_fields(self, capsys):
        """Format=json without select shows all fields."""
        SimpleInterceptedRequestsLogger.dump_logs(output_format='json')
        captured = capsys.readouterr()

        data = json.loads(captured.out)
        assert isinstance(data, list)
        assert len(data) == 3

        # Should have all fields
        first_entry = data[0]
        assert 'timestamp' in first_entry
        assert 'level' in first_entry
        assert 'message' in first_entry
        assert 'method' in first_entry
        assert 'url' in first_entry
        assert 'status_code' in first_entry
        assert 'scenario_key' in first_entry

    def test_format_simple_without_select_shows_all_fields(self, capsys):
        """Format=simple without select shows all fields."""
        SimpleInterceptedRequestsLogger.dump_logs(output_format='simple')
        captured = capsys.readouterr()

        # Should be table with all fields
        assert 'timestamp' in captured.out
        assert 'level' in captured.out
        assert 'message' in captured.out
        assert 'method' in captured.out
        assert 'url' in captured.out
        assert 'status_code' in captured.out
        assert 'scenario_key' in captured.out

    def test_empty_select_shows_all_fields(self, capsys):
        """Empty select list shows all fields."""
        SimpleInterceptedRequestsLogger.dump_logs(select=[])
        captured = capsys.readouterr()

        # Should show all entries as JSON lines (backward compatible)
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 3
        for line in lines:
            entry = json.loads(line)
            assert 'timestamp' in entry
            assert 'method' in entry

    def test_backward_compatibility_no_select_no_format(self, capsys):
        """No select and no format maintains original JSON lines behavior."""
        SimpleInterceptedRequestsLogger.dump_logs()
        captured = capsys.readouterr()

        # Should be JSON lines format
        lines = [line for line in captured.out.strip().split('\n') if line]
        assert len(lines) == 3
        for line in lines:
            entry = json.loads(line)
            assert 'timestamp' in entry
            assert 'method' in entry


class TestFollowLog:
    """Tests for _follow_log streaming behavior."""

    @pytest.fixture
    def log_file(self, temp_log_dir):
        """Create an empty log file for follow tests."""
        path = os.path.join(temp_log_dir, 'follow.log')
        open(path, 'w').close()
        return path

    def _run_follow(self, log_file, filters, entries_to_append, capsys):
        """Run _follow_log with mocked subprocess output."""
        output_lines = [json.dumps(entry) + '\n' for entry in entries_to_append]

        mock_proc = MagicMock()
        mock_proc.stdout = iter(output_lines)

        with patch('subprocess.Popen', return_value=mock_proc):
            SimpleInterceptedRequestsLogger._follow_log(log_file, filters)

        return capsys.readouterr()

    def test_streams_new_entries(self, log_file, capsys):
        """Entries appended after EOF are printed as NDJSON lines."""
        entry = {"message": "streamed", "method": "GET", "status_code": 200}

        captured = self._run_follow(log_file, None, [entry], capsys)

        lines = [l for l in captured.out.strip().split('\n') if l]
        assert len(lines) == 1
        assert json.loads(lines[0]) == entry

    def test_applies_filters(self, log_file, capsys):
        """Only entries matching the filter are printed."""
        entries = [
            {"message": "keep", "method": "GET"},
            {"message": "drop", "method": "POST"},
        ]

        captured = self._run_follow(log_file, {'method': 'GET'}, entries, capsys)

        assert 'keep' in captured.out
        assert 'drop' not in captured.out

    def test_skips_delimiter_entries(self, log_file, capsys):
        """Scenario change delimiter entries are never streamed."""
        delimiter = {
            "type": "----- Scenario change delimiter -----",
            "previous_scenario_key": "sk-1",
            "current_scenario_key": "sk-2",
        }
        real_entry = {"message": "after delimiter", "method": "GET"}

        captured = self._run_follow(log_file, None, [delimiter, real_entry], capsys)

        lines = [l for l in captured.out.strip().split('\n') if l]
        assert len(lines) == 1
        assert json.loads(lines[0]) == real_entry

    def test_tail_not_found_exits_gracefully(self, log_file, capsys):
        """Missing tail binary prints an error to stderr and does not raise."""
        with patch('subprocess.Popen', side_effect=FileNotFoundError):
            SimpleInterceptedRequestsLogger._follow_log(log_file, None)

        captured = capsys.readouterr()
        assert 'tail' in captured.err

    def test_keyboard_interrupt_terminates_process(self, log_file):
        """KeyboardInterrupt causes proc.terminate() to be called."""
        def raising_iter():
            raise KeyboardInterrupt
            yield  # make it a generator

        mock_proc = MagicMock()
        mock_proc.stdout = raising_iter()

        with patch('subprocess.Popen', return_value=mock_proc):
            SimpleInterceptedRequestsLogger._follow_log(log_file, None)

        mock_proc.terminate.assert_called_once()


class TestAppendTestReport:
    """Tests for append_test_report / get_entry / row_id."""

    @pytest.fixture(autouse=True)
    def setup_logger(self, temp_log_dir):
        log_path = os.path.join(temp_log_dir, 'test_report.log')
        InterceptedRequestsLogger.set_file_path(log_path)
        SimpleInterceptedRequestsLogger.enable_logger_file()
        yield
        InterceptedRequestsLogger.shutdown()

    def test_append_test_report_returns_unique_row_ids(self, mock_mitmproxy_request, mock_mitmproxy_response):
        first = InterceptedRequestsLogger.append_test_report(
            'Test success',
            request=mock_mitmproxy_request,
            response=mock_mitmproxy_response,
            passed=True,
            skipped=False,
            strategy='diff',
            log='',
        )
        second = InterceptedRequestsLogger.append_test_report(
            'Test failure',
            request=mock_mitmproxy_request,
            response=mock_mitmproxy_response,
            error=True,
            passed=False,
            skipped=False,
            strategy='diff',
            log='mismatch',
            expected_response={'format': 'json', 'data': {'a': 1}},
            expected_latency=10,
            expected_status_code=200,
        )

        assert isinstance(first, str) and first
        assert isinstance(second, str) and second
        assert first != second

        first_entry = SimpleInterceptedRequestsLogger.get_entry(first)
        second_entry = SimpleInterceptedRequestsLogger.get_entry(second)

        assert first_entry is not None
        assert first_entry['message'] == 'Test success'
        assert first_entry['passed'] is True
        assert first_entry['row_id'] == first
        assert 'expected_response' not in first_entry

        assert second_entry is not None
        assert second_entry['message'] == 'Test failure'
        assert second_entry['passed'] is False
        assert second_entry['row_id'] == second
        assert second_entry['expected_response'] == {'format': 'json', 'data': {'a': 1}}
        assert second_entry['expected_latency'] == 10
        assert second_entry['expected_status_code'] == 200

    def test_truncate_allows_new_unique_row_ids(self, temp_log_dir, mock_mitmproxy_request, mock_mitmproxy_response):
        first = InterceptedRequestsLogger.append_test_report(
            'Test success',
            request=mock_mitmproxy_request,
            response=mock_mitmproxy_response,
            passed=True,
            skipped=False,
            strategy='diff',
            log='',
        )
        SimpleInterceptedRequestsLogger.truncate()
        row_id = InterceptedRequestsLogger.append_test_report(
            'Test success',
            request=mock_mitmproxy_request,
            response=mock_mitmproxy_response,
            passed=True,
            skipped=False,
            strategy='diff',
            log='',
        )
        assert isinstance(row_id, str) and row_id
        assert row_id != first
        assert SimpleInterceptedRequestsLogger.get_entry(first) is None
        assert SimpleInterceptedRequestsLogger.get_entry(row_id) is not None

    def test_append_recovers_when_log_path_was_deleted(self, temp_log_dir, mock_mitmproxy_request, mock_mitmproxy_response):
        first = InterceptedRequestsLogger.append_test_report(
            'Test success',
            request=mock_mitmproxy_request,
            response=mock_mitmproxy_response,
            passed=True,
            skipped=False,
            strategy='diff',
            log='',
        )
        assert SimpleInterceptedRequestsLogger.get_entry(first) is not None

        # Simulate DataDir recreation while a FileHandler is still open.
        log_path = InterceptedRequestsLogger._active_file_path
        shutil.rmtree(os.path.dirname(log_path), ignore_errors=True)

        row_id = InterceptedRequestsLogger.append_test_report(
            'Test failure',
            request=mock_mitmproxy_request,
            response=mock_mitmproxy_response,
            error=True,
            passed=False,
            skipped=False,
            strategy='contract',
            log='status mismatch',
        )
        entry = SimpleInterceptedRequestsLogger.get_entry(row_id)
        assert entry is not None
        assert entry['message'] == 'Test failure'
        assert entry['passed'] is False
