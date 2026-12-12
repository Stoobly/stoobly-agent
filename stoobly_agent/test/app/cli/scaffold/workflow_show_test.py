import json
import os
import shutil
import tempfile

import pytest
from click.testing import CliRunner

from stoobly_agent.app.cli.scaffold.app import App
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
            assert result.stdout.strip() == ''

        def test_default_matches_simple(self, runner: CliRunner, app_dir_path: str):
            default = TestScaffoldWorkflowShow.show(self, runner, app_dir_path)
            simple = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--format', 'simple')

            assert default.exit_code == 0, default.output
            assert default.stdout == simple.stdout

        def test_verbose_prints_message(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--verbose')

            assert result.exit_code == 0, result.output
            assert result.stdout == 'No workflows are currently running.\n'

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
            rows = sorted(json.loads(result.stdout), key=lambda r: r['name'])
            assert rows == [
                {'name': 'mock', 'namespace': 'mock', 'runtime': 'local', 'pid': str(os.getpid())},
                {'name': 'record', 'namespace': 'custom', 'runtime': 'local', 'pid': str(os.getpid())},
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
            assert sorted(line.split()[:3] for line in lines[1:]) == [
                ['mock', 'mock', 'local'],
                ['record', 'custom', 'local'],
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
