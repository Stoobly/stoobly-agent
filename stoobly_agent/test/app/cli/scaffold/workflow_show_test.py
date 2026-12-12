import json
import os
import shutil
import tempfile

import pytest
from datetime import datetime, timezone
from click.testing import CliRunner

from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli import scaffold_cli
from stoobly_agent.app.cli.scaffold.app_config import AppConfig
from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.test.app.cli.scaffold.local.cli_invoker import LocalScaffoldCliInvoker
from stoobly_agent.test.test_helper import reset


class TestScaffoldWorkflowShow:

    @pytest.fixture(scope='module', autouse=True)
    @classmethod
    def settings(cls):
        return reset()

    @pytest.fixture(scope='module')
    @classmethod
    def runner(cls):
        return CliRunner()

    @pytest.fixture(scope='class')
    @classmethod
    def app_dir_path(cls):
        temp_dir = tempfile.mkdtemp()
        yield os.path.join(temp_dir, 'test-app')
        shutil.rmtree(temp_dir)

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def create_scaffold_app(cls, runner: CliRunner, app_dir_path: str):
        LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, 'test-app')

    def show(self, runner: CliRunner, app_dir_path: str, *args):
        return runner.invoke(scaffold, ['workflow', 'show', '--app-dir-path', app_dir_path, *args])

    class TestNoneRunning:

        def test_json_prints_empty_list(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--format', 'json')

            assert result.exit_code == 0, result.output
            assert json.loads(result.stdout) == []

        def test_simple_prints_no_rows(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--format', 'simple')

            assert result.exit_code == 0, result.output
            assert result.stdout == ''

        def test_default_matches_simple(self, runner: CliRunner, app_dir_path: str):
            default = TestScaffoldWorkflowShow.show(self, runner, app_dir_path)
            simple = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--format', 'simple')

            assert default.exit_code == 0, default.output
            assert default.stdout == simple.stdout

        def test_verbose_prints_message(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--verbose')

            assert result.exit_code == 0, result.output
            assert result.stdout == 'No workflows are currently running.\n'

        def test_namespace_without_name_errors_on_stderr(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--format', 'json', '--namespace', 'mock')

            assert result.exit_code == 1
            assert result.stdout == ''
            assert '--namespace requires a workflow_name' in result.stderr

    class TestRunning:

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def pid_files(cls, app_dir_path: str):
            # The current process stands in for a running local workflow.
            tmp_dir_path = App(app_dir_path).app_data_dir.tmp_dir_path
            for namespace, workflow_name in [('mock', 'mock'), ('custom', 'record')]:
                namespace_path = os.path.join(tmp_dir_path, namespace)
                os.makedirs(namespace_path, exist_ok=True)
                with open(os.path.join(namespace_path, f"{workflow_name}.pid"), 'w') as f:
                    f.write(str(os.getpid()))
            yield
            for namespace in ['mock', 'custom']:
                shutil.rmtree(os.path.join(tmp_dir_path, namespace))

        def test_json_lists_running_workflows(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--format', 'json')

            assert result.exit_code == 0, result.output
            # Sorted by namespace, then name
            assert json.loads(result.stdout) == [
                {'name': 'record', 'namespace': 'custom', 'runtime': 'local', 'pid': os.getpid()},
                {'name': 'mock', 'namespace': 'mock', 'runtime': 'local', 'pid': os.getpid()},
            ]

        def test_json_filters_by_name_and_namespace(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(
                self, runner, app_dir_path, '--format', 'json', '--namespace', 'custom', 'record'
            )

            assert result.exit_code == 0, result.output
            rows = json.loads(result.stdout)
            assert [(r['name'], r['namespace']) for r in rows] == [('record', 'custom')]

        def test_json_unmatched_filter_prints_empty_list(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--format', 'json', 'test')

            assert result.exit_code == 0, result.output
            assert json.loads(result.stdout) == []

        def test_simple_prints_table(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--format', 'simple')

            assert result.exit_code == 0, result.output
            lines = result.stdout.splitlines()
            assert lines[0].split() == ['name', 'namespace', 'runtime', 'pid']
            assert [line.split()[:3] for line in lines[1:]] == [
                ['record', 'custom', 'local'],
                ['mock', 'mock', 'local'],
            ]

        def test_default_matches_simple(self, runner: CliRunner, app_dir_path: str):
            default = TestScaffoldWorkflowShow.show(self, runner, app_dir_path)
            simple = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--format', 'simple')

            assert default.exit_code == 0, default.output
            assert default.stdout == simple.stdout

        def test_without_headers_and_select(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(
                self, runner, app_dir_path, '--without-headers', '--select', 'name', '--namespace', 'custom', 'record'
            )

            assert result.exit_code == 0, result.output
            assert result.stdout == 'record\n'

        def test_verbose_prints_detailed_status(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--verbose')

            assert result.exit_code == 0, result.output
            assert 'Workflow: mock' in result.stdout
            assert 'Workflow: record' in result.stdout
            assert f"PID         {os.getpid()}" in result.stdout


class TestScaffoldWorkflowShowDocker:

    TIMESTAMP = 1765509660.0  # 2025-12-12T03:21:00Z

    @pytest.fixture(scope='module', autouse=True)
    @classmethod
    def settings(cls):
        return reset()

    @pytest.fixture(scope='module')
    @classmethod
    def runner(cls):
        return CliRunner()

    @pytest.fixture(scope='class')
    @classmethod
    def app_dir_path(cls, runner: CliRunner):
        temp_dir = tempfile.mkdtemp()
        app_dir_path = os.path.join(temp_dir, 'test-app')
        LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, 'test-app')

        # Switch the app to the docker runtime without needing a docker socket
        app = App(app_dir_path)
        app_config = AppConfig(app.scaffold_namespace_path)
        app_config.runtime = 'docker'
        app_config.write()

        tmp_dir_path = app.app_data_dir.tmp_dir_path
        for namespace, workflow_name, contents in [('mock', 'mock', str(cls.TIMESTAMP)), ('bad', 'record', 'not-a-timestamp')]:
            namespace_path = os.path.join(tmp_dir_path, namespace)
            os.makedirs(namespace_path, exist_ok=True)
            with open(os.path.join(namespace_path, f"{workflow_name}.timestamp"), 'w') as f:
                f.write(contents)

        yield app_dir_path
        shutil.rmtree(temp_dir)

    @pytest.fixture(autouse=True)
    def docker_running(self, monkeypatch):
        monkeypatch.setattr(scaffold_cli, '__is_docker_workflow_running', lambda namespace: True)

    def test_json_lists_started_time(self, runner: CliRunner, app_dir_path: str):
        result = runner.invoke(scaffold, ['workflow', 'show', '--app-dir-path', app_dir_path, '--format', 'json'])

        assert result.exit_code == 0, result.output
        started = datetime.fromtimestamp(self.TIMESTAMP, tz=timezone.utc).isoformat()
        assert json.loads(result.stdout) == [
            {'name': 'record', 'namespace': 'bad', 'runtime': 'docker', 'started': None},
            {'name': 'mock', 'namespace': 'mock', 'runtime': 'docker', 'started': started},
        ]

    def test_verbose_shows_same_started_time(self, runner: CliRunner, app_dir_path: str):
        result = runner.invoke(scaffold, ['workflow', 'show', '--app-dir-path', app_dir_path, '--verbose', 'mock'])

        assert result.exit_code == 0, result.output
        started = datetime.fromtimestamp(self.TIMESTAMP, tz=timezone.utc).isoformat()
        assert f"Started     {started}" in result.stdout

    def test_verbose_unreadable_timestamp_shows_unknown(self, runner: CliRunner, app_dir_path: str):
        result = runner.invoke(scaffold, ['workflow', 'show', '--app-dir-path', app_dir_path, '--verbose', 'record'])

        assert result.exit_code == 0, result.output
        assert "Started     unknown" in result.stdout
