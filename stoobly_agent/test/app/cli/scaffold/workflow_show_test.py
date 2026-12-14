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
from stoobly_agent.app.cli.scaffold.workflow_namespace_options import prepare_workflow_namespace_options_for_save, save_workflow_namespace_options
from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.test.app.cli.scaffold.local.cli_invoker import LocalScaffoldCliInvoker
from stoobly_agent.config.data_dir import DATA_DIR_NAME
from stoobly_agent.test.test_helper import reset


def save_context_as_up(app_dir_path: str, namespace: str, context_dir_path: str):
    """Save options.yml the way workflow up does, for a workflow started with --context-dir-path."""
    os.makedirs(os.path.join(context_dir_path, DATA_DIR_NAME), exist_ok=True)
    app = App(app_dir_path, context_dir_path=context_dir_path)
    save_workflow_namespace_options(
        WorkflowNamespace(app, namespace),
        prepare_workflow_namespace_options_for_save(app, {}),
    )


def other_context_dir_path(app_dir_path: str) -> str:
    """A second context dir outside the app, so workflows in one app report different contexts."""
    return os.path.join(os.path.dirname(app_dir_path), 'other-context')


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
            # Each workflow was started with its own context dir
            save_context_as_up(app_dir_path, 'mock', app_dir_path)
            save_context_as_up(app_dir_path, 'custom', other_context_dir_path(app_dir_path))
            yield
            for namespace in ['mock', 'custom']:
                shutil.rmtree(os.path.join(tmp_dir_path, namespace))

        def test_json_lists_running_workflows(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--format', 'json')

            assert result.exit_code == 0, result.output
            # Sorted by namespace, then name
            assert json.loads(result.stdout) == [
                {'name': 'record', 'namespace': 'custom', 'runtime': 'local', 'pid': os.getpid(), 'context': other_context_dir_path(app_dir_path)},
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
            assert [line.split() for line in lines[1:]] == [
                ['record', 'custom', 'local', pid, other_context_dir_path(app_dir_path)],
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

    class TestSameWorkflowInTwoNamespaces:

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def pid_files(cls, app_dir_path: str):
            # record runs in two namespaces at once, next to mock in its own namespace
            tmp_dir_path = App(app_dir_path).app_data_dir.tmp_dir_path
            for namespace, workflow_name in [('custom', 'record'), ('mock', 'mock'), ('record', 'record')]:
                namespace_path = os.path.join(tmp_dir_path, namespace)
                os.makedirs(namespace_path, exist_ok=True)
                with open(os.path.join(namespace_path, f"{workflow_name}.pid"), 'w') as f:
                    f.write(str(os.getpid()))
            yield
            for namespace in ['custom', 'mock', 'record']:
                shutil.rmtree(os.path.join(tmp_dir_path, namespace))

        def test_json_name_lists_every_namespace(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--format', 'json', 'record')

            assert result.exit_code == 0, result.output
            rows = json.loads(result.stdout)
            assert [(r['name'], r['namespace']) for r in rows] == [('record', 'custom'), ('record', 'record')]

        def test_json_namespace_narrows_to_one(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(
                self, runner, app_dir_path, '--format', 'json', '--namespace', 'record', 'record'
            )

            assert result.exit_code == 0, result.output
            rows = json.loads(result.stdout)
            assert [(r['name'], r['namespace']) for r in rows] == [('record', 'record')]

        def test_default_name_lists_every_namespace(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, 'record')

            assert result.exit_code == 0, result.output
            assert result.stdout.count('Workflow: record') == 2
            assert result.stdout.index('Namespace   custom') < result.stdout.index('Namespace   record')
            assert 'Workflow: mock' not in result.stdout

        def test_default_namespace_narrows_to_one(self, runner: CliRunner, app_dir_path: str):
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--namespace', 'custom', 'record')

            assert result.exit_code == 0, result.output
            assert result.stdout.count('Workflow: record') == 1
            assert 'Namespace   custom' in result.stdout
            assert 'Namespace   record' not in result.stdout

        @pytest.mark.parametrize('namespace', ['mock', 'missing'])
        def test_default_unmatched_namespace_prints_message(self, runner: CliRunner, app_dir_path: str, namespace: str):
            # mock: the namespace runs another workflow; missing: no such namespace
            result = TestScaffoldWorkflowShow.show(self, runner, app_dir_path, '--namespace', namespace, 'record')

            assert result.exit_code == 0, result.output
            assert result.stdout == f"No running workflow found for 'record' with namespace '{namespace}'.\n"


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
        # Each workflow was started with its own context dir
        save_context_as_up(app_dir_path, 'mock', app_dir_path)
        save_context_as_up(app_dir_path, 'bad', other_context_dir_path(app_dir_path))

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
            {'name': 'record', 'namespace': 'bad', 'runtime': 'docker', 'started': None, 'context': other_context_dir_path(app_dir_path)},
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

    def _save_context(self, workflow_namespace: WorkflowNamespace, app_dir_path: pathlib.Path, context_dir_path: str):
        # Same file and format that workflow up writes
        save_workflow_namespace_options(workflow_namespace, {
            'app_dir_path': str(app_dir_path),
            'context_dir_path': context_dir_path,
        })

    def _write_running_pid(self, workflow_namespace: WorkflowNamespace):
        # The current process stands in for a running local workflow
        with open(workflow_namespace.pid_file_path('record'), 'w') as f:
            f.write(str(os.getpid()))

    def test_local_shows_absolute_context(self, runner: CliRunner, tmp_path):
        workflow_namespace = self._create_app(runner, tmp_path, 'local')
        self._write_running_pid(workflow_namespace)
        self._save_context(workflow_namespace, tmp_path, '/path/to/context')

        output = self._show(runner, tmp_path)

        assert "Context     /path/to/context" in output

    def test_local_resolves_relative_context_against_app_dir(self, runner: CliRunner, tmp_path):
        workflow_namespace = self._create_app(runner, tmp_path, 'local')
        self._write_running_pid(workflow_namespace)
        # workflow up saves a context under the app dir relative to it
        self._save_context(workflow_namespace, tmp_path, 'contexts/dev')

        output = self._show(runner, tmp_path)

        assert f"Context     {tmp_path / 'contexts' / 'dev'}" in output

    def test_local_shows_unknown_context_when_not_saved(self, runner: CliRunner, tmp_path):
        # Every workflow has a context dir, but options.yml is missing for one started before
        # workflow up saved it (#986) or run from a --dry-run script, so show can't know which.
        workflow_namespace = self._create_app(runner, tmp_path, 'local')
        self._write_running_pid(workflow_namespace)

        output = self._show(runner, tmp_path)

        assert "Context     unknown" in output

    def test_docker_shows_context(self, runner: CliRunner, tmp_path, monkeypatch):
        monkeypatch.setattr(scaffold_cli, '__is_docker_workflow_running', lambda namespace: True)

        workflow_namespace = self._create_app(runner, tmp_path, 'docker')
        with open(workflow_namespace.timestamp_file_path('record'), 'w') as f:
            f.write('0')
        self._save_context(workflow_namespace, tmp_path, '/path/to/context')

        output = self._show(runner, tmp_path)

        assert "Context     /path/to/context" in output
        assert "Runtime     docker" in output

    def test_down_script_quotes_pid_path(self, runner: CliRunner, tmp_path):
        app_dir_path = tmp_path / 'my app'
        workflow_namespace = self._create_app(runner, app_dir_path, 'local')
        self._write_running_pid(workflow_namespace)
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

        assert f"rm -f '{workflow_namespace.pid_file_path('record')}'" in script_path.read_text()

    def _save_as_up(self, workflow_namespace: WorkflowNamespace, app: App):
        # Same helper workflow up uses to build options.yml
        save_workflow_namespace_options(workflow_namespace, prepare_workflow_namespace_options_for_save(app, {}))

    def test_containerized_up_shows_host_context(self, runner: CliRunner, tmp_path, monkeypatch):
        # Makefile runs: workflow up --containerized --app-dir-path <host> --context-dir-path <host>
        # Stand in for the container's home dir, which can't be created outside a container
        import stoobly_agent.app.cli.scaffold.app as app_module
        container_home_dir_path = tmp_path / 'container-home'
        monkeypatch.setattr(app_module, 'STOOBLY_HOME_DIR', str(container_home_dir_path))

        workflow_namespace = self._create_app(runner, tmp_path, 'local')
        self._write_running_pid(workflow_namespace)
        host_context_dir_path = tmp_path / 'contexts' / 'dev'
        containerized_app = App(
            str(tmp_path),
            app_dir_path=str(tmp_path),
            context_dir_path=str(host_context_dir_path),
            containerized=True,
        )
        assert containerized_app.context_dir_path == str(container_home_dir_path)
        self._save_as_up(workflow_namespace, containerized_app)

        output = self._show(runner, tmp_path)

        assert f"Context     {host_context_dir_path}" in output

    def test_nested_app_dir_path_shows_context(self, runner: CliRunner, tmp_path):
        # --app-dir-path <app>/sub walks up to <app>; the context must not resolve against <app>/sub
        workflow_namespace = self._create_app(runner, tmp_path, 'local')
        self._write_running_pid(workflow_namespace)
        nested_dir_path = tmp_path / 'sub'
        nested_dir_path.mkdir()
        context_dir_path = tmp_path / 'ctx'
        (context_dir_path / DATA_DIR_NAME).mkdir(parents=True)
        self._save_as_up(workflow_namespace, App(str(nested_dir_path), context_dir_path=str(context_dir_path)))

        output = self._show(runner, tmp_path)

        assert f"Context     {context_dir_path}" in output

    def test_malformed_options_shows_unknown_context(self, runner: CliRunner, tmp_path):
        workflow_namespace = self._create_app(runner, tmp_path, 'local')
        self._write_running_pid(workflow_namespace)
        with open(os.path.join(workflow_namespace.path, 'options.yml'), 'w') as f:
            f.write("app_dir_path: [unclosed\n")

        # Named (applies saved defaults) and unnamed (lists every workflow) both keep working
        assert "Context     unknown" in self._show(runner, tmp_path)
        result = runner.invoke(scaffold, ['workflow', 'show', '--app-dir-path', str(tmp_path)])
        assert result.exit_code == 0, result.output
        assert "Context     unknown" in result.output
