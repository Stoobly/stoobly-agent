import json
import os
import pathlib
import shutil
import tempfile

import pytest
from datetime import datetime, timezone
from click.testing import CliRunner

from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli import scaffold_cli
from stoobly_agent.app.cli.scaffold.app_config import AppConfig
from stoobly_agent.app.cli.scaffold.workflow_namespace import WorkflowNamespace
from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.test.app.cli.scaffold.local.cli_invoker import LocalScaffoldCliInvoker
from stoobly_agent.config.data_dir import DATA_DIR_NAME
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

        def test_default_prints_message(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path)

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
            # Only mock saved its context dir; record stands in for a workflow started before it was saved
            with open(os.path.join(tmp_dir_path, 'mock', 'mock.context'), 'w') as f:
                f.write(app_dir_path)
            yield
            for namespace in ['mock', 'custom']:
                shutil.rmtree(os.path.join(tmp_dir_path, namespace))

        def test_json_lists_running_workflows(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--format', 'json')

            assert result.exit_code == 0, result.output
            # Sorted by namespace, then name
            assert json.loads(result.stdout) == [
                {'name': 'record', 'namespace': 'custom', 'runtime': 'local', 'pid': os.getpid(), 'context': None},
                {'name': 'mock', 'namespace': 'mock', 'runtime': 'local', 'pid': os.getpid(), 'context': app_dir_path},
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
            assert lines[0].split() == ['name', 'namespace', 'runtime', 'pid', 'context']
            pid = str(os.getpid())
            # An unknown context renders as a blank cell
            assert [line.split() for line in lines[1:]] == [
                ['record', 'custom', 'local', pid],
                ['mock', 'mock', 'local', pid, app_dir_path],
            ]

        def test_without_headers_and_select(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(
                self, runner, app_dir_path, '--format', 'simple', '--without-headers', '--select', 'name', '--namespace', 'custom', 'record'
            )

            assert result.exit_code == 0, result.output
            assert result.stdout == 'record\n'

        def test_default_prints_detailed_status(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path)

            assert result.exit_code == 0, result.output
            # Sorted by namespace, then name, like --format output
            assert result.stdout.index('Workflow: record') < result.stdout.index('Workflow: mock')
            assert f"PID         {os.getpid()}" in result.stdout
            assert not any(line.split()[:1] == ['name'] for line in result.stdout.splitlines())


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
        # Only mock saved its context dir; record stands in for a workflow started before it was saved
        WorkflowNamespace(app, 'mock').write_context_file('mock', app_dir_path)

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
            {'name': 'record', 'namespace': 'bad', 'runtime': 'docker', 'started': None, 'context': None},
            {'name': 'mock', 'namespace': 'mock', 'runtime': 'docker', 'started': started, 'context': app_dir_path},
        ]

    def test_default_shows_same_started_time(self, runner: CliRunner, app_dir_path: str):
        result = runner.invoke(scaffold, ['workflow', 'show', '--app-dir-path', app_dir_path, 'mock'])

        assert result.exit_code == 0, result.output
        started = datetime.fromtimestamp(self.TIMESTAMP, tz=timezone.utc).isoformat()
        assert f"Started     {started}" in result.stdout

    def test_default_unreadable_timestamp_shows_unknown(self, runner: CliRunner, app_dir_path: str):
        result = runner.invoke(scaffold, ['workflow', 'show', '--app-dir-path', app_dir_path, 'record'])

        assert result.exit_code == 0, result.output
        assert "Started     unknown" in result.stdout


class TestScaffoldWorkflowShowContext:
    """workflow show prints the context dir saved by workflow up"""

    @pytest.fixture(scope='module', autouse=True)
    @classmethod
    def settings(cls):
        return reset()

    @pytest.fixture(scope='module')
    @classmethod
    def runner(cls):
        return CliRunner()

    def _create_app(self, runner: CliRunner, app_dir_path: pathlib.Path, runtime: str):
        (app_dir_path / DATA_DIR_NAME).mkdir(parents=True, exist_ok=True)
        (app_dir_path / 'docker.sock').touch()
        result = runner.invoke(scaffold, [
            'app', 'create',
            '--apply',
            '--docker-socket-path', str(app_dir_path / 'docker.sock'),
            '--app-dir-path', str(app_dir_path),
            '--runtime', runtime,
            '--quiet',
            'test-app',
        ])
        assert result.exit_code == 0, result.output
        return WorkflowNamespace(App(str(app_dir_path)), 'record')

    def _show(self, runner: CliRunner, app_dir_path: pathlib.Path):
        result = runner.invoke(scaffold, ['workflow', 'show', '--app-dir-path', str(app_dir_path), 'record'])
        assert result.exit_code == 0, result.output
        return result.output

    def test_local_shows_context(self, runner: CliRunner, tmp_path):
        workflow_namespace = self._create_app(runner, tmp_path, 'local')
        with open(workflow_namespace.pid_file_path('record'), 'w') as f:
            f.write(str(os.getpid()))
        workflow_namespace.write_context_file('record', '/path/to/context')

        output = self._show(runner, tmp_path)

        assert "Context     /path/to/context" in output

    def test_local_shows_unknown_context_when_not_saved(self, runner: CliRunner, tmp_path):
        workflow_namespace = self._create_app(runner, tmp_path, 'local')
        with open(workflow_namespace.pid_file_path('record'), 'w') as f:
            f.write(str(os.getpid()))

        output = self._show(runner, tmp_path)

        assert "Context     unknown" in output

    def test_docker_shows_context(self, runner: CliRunner, tmp_path, monkeypatch):
        import stoobly_agent.app.cli.scaffold_cli as scaffold_cli
        monkeypatch.setattr(scaffold_cli, '__is_docker_workflow_running', lambda namespace: True)

        workflow_namespace = self._create_app(runner, tmp_path, 'docker')
        with open(workflow_namespace.timestamp_file_path('record'), 'w') as f:
            f.write('0')
        workflow_namespace.write_context_file('record', '/path/to/context')

        output = self._show(runner, tmp_path)

        assert "Context     /path/to/context" in output
        assert "Runtime     docker" in output

    def test_context_file_round_trip(self, runner: CliRunner, tmp_path):
        workflow_namespace = self._create_app(runner, tmp_path, 'local')

        assert workflow_namespace.read_context_file('record') is None

        workflow_namespace.write_context_file('record', '/path/to/context')
        assert workflow_namespace.read_context_file('record') == '/path/to/context'

        workflow_namespace.remove_context_file('record')
        assert workflow_namespace.read_context_file('record') is None

    def test_up_script_quotes_context_paths(self, runner: CliRunner, tmp_path):
        app_dir_path = tmp_path / 'my app'
        app_dir_path.mkdir()
        workflow_namespace = self._create_app(runner, app_dir_path, 'local')
        script_path = tmp_path / 'run.sh'

        result = runner.invoke(scaffold, [
            'workflow', 'up',
            '--app-dir-path', str(app_dir_path),
            '--context-dir-path', str(app_dir_path),
            '--dry-run',
            '--script-path', str(script_path),
            'record',
        ])
        assert result.exit_code == 0, result.output

        context_file_path = workflow_namespace.context_file_path('record')
        assert f"echo '{app_dir_path}' > '{context_file_path}'" in script_path.read_text()

    def test_down_script_quotes_context_paths(self, runner: CliRunner, tmp_path):
        app_dir_path = tmp_path / 'my app'
        app_dir_path.mkdir()
        workflow_namespace = self._create_app(runner, app_dir_path, 'local')
        with open(workflow_namespace.pid_file_path('record'), 'w') as f:
            f.write(str(os.getpid()))
        script_path = tmp_path / 'run.sh'

        result = runner.invoke(scaffold, [
            'workflow', 'down',
            '--app-dir-path', str(app_dir_path),
            '--context-dir-path', str(app_dir_path),
            '--dry-run',
            '--script-path', str(script_path),
            'record',
        ])
        assert result.exit_code == 0, result.output

        script = script_path.read_text()
        assert f"rm -f '{workflow_namespace.pid_file_path('record')}'" in script
        assert f"rm -f '{workflow_namespace.context_file_path('record')}'" in script

    def test_local_up_removes_stale_context_file(self, runner: CliRunner, tmp_path):
        import subprocess
        from stoobly_agent.app.cli.scaffold.local.workflow.run_command import LocalWorkflowRunCommand

        workflow_namespace = self._create_app(runner, tmp_path, 'local')
        process = subprocess.Popen(['true'])
        process.wait()
        with open(workflow_namespace.pid_file_path('record'), 'w') as f:
            f.write(str(process.pid))
        workflow_namespace.write_context_file('record', '/path/to/context')

        command = LocalWorkflowRunCommand(workflow_namespace.app, workflow_name='record', workflow_namespace=workflow_namespace)
        command._LocalWorkflowRunCommand__iterate_active_workflows(handle_stale=command._LocalWorkflowRunCommand__handle_up_stale)

        assert not os.path.exists(workflow_namespace.pid_file_path('record'))
        assert not os.path.exists(workflow_namespace.context_file_path('record'))

    def test_docker_up_writes_and_down_removes_context_file(self, runner: CliRunner, tmp_path):
        from stoobly_agent.app.cli.scaffold.docker.workflow.run_command import DockerWorkflowRunCommand

        workflow_namespace = self._create_app(runner, tmp_path, 'docker')
        app = App(str(tmp_path), context_dir_path=str(tmp_path))
        command = DockerWorkflowRunCommand(app, workflow_name='record', workflow_namespace=workflow_namespace)

        command._DockerWorkflowRunCommand__create_timestamp_file()
        assert workflow_namespace.read_context_file('record') == str(tmp_path)

        command._DockerWorkflowRunCommand__release()
        assert not os.path.exists(workflow_namespace.timestamp_file_path('record'))
        assert not os.path.exists(workflow_namespace.context_file_path('record'))

    def test_context_file_write_failure_does_not_abort_up(self, runner: CliRunner, tmp_path):
        from stoobly_agent.app.cli.scaffold.docker.workflow.run_command import DockerWorkflowRunCommand
        from stoobly_agent.app.cli.scaffold.local.workflow.run_command import LocalWorkflowRunCommand

        workflow_namespace = self._create_app(runner, tmp_path, 'docker')
        # A directory at the context file path makes the write fail
        os.makedirs(workflow_namespace.context_file_path('record'))
        app = App(str(tmp_path), context_dir_path=str(tmp_path))

        docker_command = DockerWorkflowRunCommand(app, workflow_name='record', workflow_namespace=workflow_namespace)
        docker_command._DockerWorkflowRunCommand__create_timestamp_file()
        assert os.path.exists(workflow_namespace.timestamp_file_path('record'))

        local_command = LocalWorkflowRunCommand(app, workflow_name='record', workflow_namespace=workflow_namespace)
        local_command._LocalWorkflowRunCommand__create_pid_file(os.getpid())
        assert os.path.exists(workflow_namespace.pid_file_path('record'))

        assert workflow_namespace.read_context_file('record') is None
