import os
import pathlib
import shutil
import tempfile

import pytest
import yaml
from click.testing import CliRunner

from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli.scaffold.constants import CONFIG_FILE
from stoobly_agent.app.cli.scaffold.service import Service
from stoobly_agent.app.cli.scaffold.service_config import ServiceConfig
from stoobly_agent.config.app_data_dir import AppDataDir
from stoobly_agent.config.constants import env_vars
from stoobly_agent.config.data_dir import DATA_DIR_NAME, DataDir
from stoobly_agent.test.app.cli.scaffold.local.cli_invoker import LocalScaffoldCliInvoker
from stoobly_agent.test.test_helper import reset


def _reset_data_dirs():
    AppDataDir._instance = None
    DataDir._instances = None


def _read_context_config(context_dir_path: str) -> dict:
    path = pathlib.Path(context_dir_path) / DATA_DIR_NAME / CONFIG_FILE
    with open(path, 'r') as fp:
        return yaml.safe_load(fp)


def _read_scaffold_yml(app_dir_path: str) -> dict:
    path = pathlib.Path(app_dir_path) / DATA_DIR_NAME / 'scaffold.yml'
    with open(path, 'r') as fp:
        return yaml.safe_load(fp)


class TestScaffoldServiceUpdate:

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
    def temp_dir(cls):
        temp_dir = tempfile.mkdtemp()
        yield temp_dir
        shutil.rmtree(temp_dir)

    @pytest.fixture(scope='class')
    @classmethod
    def app_name(cls):
        return "test-app"

    @pytest.fixture(scope='class')
    @classmethod
    def app_dir_path(cls, temp_dir, app_name):
        return os.path.join(temp_dir, app_name)

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def create_scaffold_app(cls, runner: CliRunner, app_dir_path: str, app_name: str):
        LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
        yield

    def test_help_includes_context_dir_path(self, runner: CliRunner):
        result = runner.invoke(scaffold, ['service', 'update', '--help'])
        assert result.exit_code == 0
        assert '--context-dir-path' in result.output
        assert 'Path to a Stoobly context directory.' in result.output
        assert 'May be' in result.output and 'specified multiple times.' in result.output

    class TestUpdateHostname:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'hostname-update-service'

        @pytest.fixture(scope='class')
        @classmethod
        def initial_hostname(cls):
            return 'initial.example.com'

        @pytest.fixture(scope='class')
        @classmethod
        def updated_hostname(cls):
            return 'updated.example.com'

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(cls, runner: CliRunner, app_dir_path: str, service_name: str, initial_hostname: str):
            LocalScaffoldCliInvoker.cli_service_create(runner, app_dir_path, initial_hostname, service_name, True)

        def test_update_hostname(self, runner: CliRunner, app_dir_path: str, service_name: str, initial_hostname: str, updated_hostname: str):
            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--hostname', updated_hostname,
                service_name
            ])
            assert result.exit_code == 0

            app = App(app_dir_path)
            service = Service(service_name, app)
            service_config = ServiceConfig(service.dir_path)
            assert service_config.hostname != initial_hostname
            assert service_config.hostname == updated_hostname

    class TestUpdatePort:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'port-update-service'

        @pytest.fixture(scope='class')
        @classmethod
        def hostname(cls):
            return 'port-test.example.com'

        @pytest.fixture(scope='class')
        @classmethod
        def updated_port(cls):
            return 9090

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(cls, runner: CliRunner, app_dir_path: str, service_name: str, hostname: str):
            LocalScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, False)

        def test_update_port(self, runner: CliRunner, app_dir_path: str, service_name: str, updated_port: int):
            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--port', str(updated_port),
                service_name
            ])
            assert result.exit_code == 0

            app = App(app_dir_path)
            service = Service(service_name, app)
            service_config = ServiceConfig(service.dir_path)
            assert service_config.port != 80
            assert service_config.port == updated_port

    class TestUpdateName:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'name-update-service'

        @pytest.fixture(scope='class')
        @classmethod
        def hostname(cls):
            return 'name-test.example.com'

        @pytest.fixture(scope='class')
        @classmethod
        def new_service_name(cls):
            return 'renamed-service'

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(cls, runner: CliRunner, app_dir_path: str, service_name: str, hostname: str):
            LocalScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, True)

        def test_update_name(self, runner: CliRunner, app_dir_path: str, service_name: str, new_service_name: str):
            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--name', new_service_name,
                service_name
            ])
            assert result.exit_code == 0

            app = App(app_dir_path)
            old_service = Service(service_name, app)
            new_service = Service(new_service_name, app)

            assert not os.path.exists(old_service.dir_path)
            assert os.path.exists(new_service.dir_path)

            service_config = ServiceConfig(new_service.dir_path)
            assert service_config.name != service_name
            assert service_config.name == new_service_name

    class TestUpdateOpenapiSpecification:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'openapi-update-service'

        @pytest.fixture(scope='class')
        @classmethod
        def hostname(cls):
            return 'openapi-update.example.com'

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(cls, runner: CliRunner, app_dir_path: str, service_name: str, hostname: str):
            LocalScaffoldCliInvoker.cli_service_create(runner, app_dir_path, hostname, service_name, False)

        def test_update_openapi_specification(self, runner: CliRunner, app_dir_path: str, service_name: str):
            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--openapi-specification',
                'true',
                service_name
            ])
            assert result.exit_code == 0

            app = App(app_dir_path)
            service = Service(service_name, app)
            service_config = ServiceConfig(service.dir_path)
            assert service_config.openapi_specification is True

    class TestUpdateUsesContextDirPath:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'context-dir-update-service'

        @pytest.fixture(scope='class')
        @classmethod
        def hostname(cls):
            return 'context-dir.example.com'

        @pytest.fixture(scope='class')
        @classmethod
        def updated_hostname(cls):
            return 'context-dir-updated.example.com'

        @pytest.fixture(scope='class')
        @classmethod
        def context_layout(cls, temp_dir, app_name, runner: CliRunner, service_name: str, hostname: str):
            app_dir = pathlib.Path(temp_dir) / 'context-app'
            context_dir = pathlib.Path(temp_dir) / 'e2e'
            outside = pathlib.Path(temp_dir) / 'outside'
            app_dir.mkdir()
            context_dir.mkdir()
            outside.mkdir()

            result = runner.invoke(scaffold, [
                'app', 'create',
                '--apply',
                '--app-dir-path', str(app_dir),
                '--context-dir-path', str(context_dir),
                '--quiet',
                app_name,
            ])
            assert result.exit_code == 0, result.output

            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', str(app_dir),
                '--context-dir-path', str(context_dir),
                '--hostname', hostname,
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            return str(app_dir), str(context_dir), str(outside)

        def test_update_fails_without_context_dir_path(
            self, runner: CliRunner, context_layout, service_name: str, updated_hostname: str, monkeypatch
        ):
            app_dir, _context_dir, outside = context_layout
            monkeypatch.chdir(outside)
            monkeypatch.delenv(env_vars.APP_DIR, raising=False)
            monkeypatch.setenv(env_vars.CONTEXT_DIR, outside)
            DataDir._instances = None

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir,
                '--hostname', updated_hostname,
                service_name,
            ])
            assert result.exit_code != 0
            assert '.stoobly' in result.output

        def test_update_uses_context_dir_path(
            self,
            runner: CliRunner,
            context_layout,
            service_name: str,
            hostname: str,
            updated_hostname: str,
            monkeypatch,
        ):
            app_dir, context_dir, outside = context_layout
            monkeypatch.chdir(outside)
            monkeypatch.delenv(env_vars.APP_DIR, raising=False)
            monkeypatch.setenv(env_vars.CONTEXT_DIR, outside)
            DataDir._instances = None

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir,
                '--context-dir-path', context_dir,
                '--hostname', updated_hostname,
                service_name,
            ])
            assert result.exit_code == 0, result.output

            app = App(app_dir, context_dir_path=context_dir)
            assert app.context_dir_path == os.path.abspath(context_dir)
            service = Service(service_name, app)
            service_config = ServiceConfig(service.dir_path)
            assert service_config.hostname != hostname
            assert service_config.hostname == updated_hostname

    class TestUpdateRegistersContextDirPath:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'context-register-service'

        @pytest.fixture(scope='class')
        @classmethod
        def hostname(cls):
            return 'context-register.example.com'

        @pytest.fixture(scope='class')
        @classmethod
        def register_layout(cls, temp_dir, runner: CliRunner, service_name: str, hostname: str):
            app_dir = pathlib.Path(temp_dir) / 'register-app'
            context_a = pathlib.Path(temp_dir) / 'context-a'
            context_b = pathlib.Path(temp_dir) / 'context-b'
            app_dir.mkdir()
            context_a.mkdir()
            context_b.mkdir()

            result = runner.invoke(scaffold, [
                'app', 'create',
                '--apply',
                '--app-dir-path', str(app_dir),
                '--quiet',
                'register-app',
            ])
            assert result.exit_code == 0, result.output

            # Create without context dirs so update can register them (create parity).
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', str(app_dir),
                '--hostname', hostname,
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            return str(app_dir), str(context_a), str(context_b)

        def test_update_registers_service_on_context_dirs(
            self, runner: CliRunner, register_layout, service_name: str
        ):
            app_dir, context_a, context_b = register_layout

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir,
                '--context-dir-path', context_a,
                '--context-dir-path', context_b,
                '--port', '9090',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            for context_dir in (context_a, context_b):
                config = _read_context_config(context_dir)
                assert config['scaffold']['services'] == [service_name]
                assert config['scaffold']['app_dir_path'] == os.path.relpath(app_dir, context_dir)

            scaffold_data = _read_scaffold_yml(app_dir)
            create_step = next(
                step for step in scaffold_data['commands']
                if step.get('resource') == 'service'
                and step.get('action') == 'create'
                and (step.get('options') or {}).get('service_name') == service_name
            )
            assert create_step['options']['context_dir_path'] == [context_a, context_b]
            assert create_step['options']['port'] == 9090

    class TestUpdatePinsAppDirPath:
        """--app-dir-path must pin writes; do not walk up or fall back to cwd."""

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'pin-app-dir-service'

        @pytest.fixture(scope='class')
        @classmethod
        def hostname(cls):
            return 'pin-app-dir.example.com'

        @pytest.fixture(scope='class')
        @classmethod
        def walk_up_layout(cls, temp_dir, runner: CliRunner, service_name: str, hostname: str):
            parent = pathlib.Path(temp_dir) / 'walk-up-parent'
            nested = parent / 'nested'
            outside = pathlib.Path(temp_dir) / 'walk-up-outside'
            parent.mkdir()
            nested.mkdir()
            outside.mkdir()

            result = runner.invoke(scaffold, [
                'app', 'create',
                '--apply',
                '--app-dir-path', str(parent),
                '--quiet',
                'walk-up-parent',
            ])
            assert result.exit_code == 0, result.output

            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', str(parent),
                '--hostname', hostname,
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            return str(parent), str(nested), str(outside)

        def test_update_does_not_walk_up_to_parent_scaffold(
            self,
            runner: CliRunner,
            walk_up_layout,
            service_name: str,
            hostname: str,
            monkeypatch,
        ):
            parent, nested, outside = walk_up_layout
            monkeypatch.chdir(outside)
            monkeypatch.delenv(env_vars.APP_DIR, raising=False)
            monkeypatch.delenv(env_vars.CONTEXT_DIR, raising=False)
            _reset_data_dirs()

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', nested,
                '--hostname', 'should-not-apply.example.com',
                service_name,
            ])
            assert result.exit_code != 0
            # Pinning to nested (non-scaffold) must fail on the given path, not a parent/cwd context.
            assert 'No scaffold found' in result.output
            assert nested in result.output

            _reset_data_dirs()
            app = App(parent, skip_find_app_dir=True, context_dir_path=parent)
            service = Service(service_name, app)
            service_config = ServiceConfig(service.dir_path)
            assert service_config.hostname == hostname

            # Must not create a scaffold under the nested --app-dir-path.
            assert not (pathlib.Path(nested) / DATA_DIR_NAME / 'services').exists()
            nested_scaffold = pathlib.Path(nested) / DATA_DIR_NAME / 'scaffold.yml'
            assert not nested_scaffold.exists()
            # Clear DataDir cache built while cwd was outside (would otherwise resolve to ~/).
            _reset_data_dirs()

        def test_update_does_not_fall_back_to_cwd_scaffold(
            self,
            runner: CliRunner,
            temp_dir,
            service_name: str,
            hostname: str,
            monkeypatch,
        ):
            # Build layout inside the test so prior chdir/DataDir cache cannot poison setup.
            app_a = pathlib.Path(temp_dir) / 'cwd-app-a'
            app_b = pathlib.Path(temp_dir) / 'cwd-app-b'
            app_a.mkdir(exist_ok=True)
            app_b.mkdir(exist_ok=True)
            _reset_data_dirs()

            result = runner.invoke(scaffold, [
                'app', 'create',
                '--apply',
                '--app-dir-path', str(app_a),
                '--quiet',
                'cwd-app-a',
            ])
            assert result.exit_code == 0, result.output

            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', str(app_a),
                '--hostname', hostname,
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            # Incomplete .stoobly at B (no services/.config.yml) used to trigger cwd fallback to A.
            (app_b / DATA_DIR_NAME).mkdir(exist_ok=True)
            (app_b / DATA_DIR_NAME / 'scaffold.yml').write_text('version: "1.0"\ncommands: []\n')

            monkeypatch.chdir(app_a)
            monkeypatch.delenv(env_vars.APP_DIR, raising=False)
            monkeypatch.delenv(env_vars.CONTEXT_DIR, raising=False)
            _reset_data_dirs()

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', str(app_b),
                '--hostname', 'should-not-apply.example.com',
                service_name,
            ])
            assert result.exit_code != 0
            assert 'No scaffold found' in result.output or 'does not exist' in result.output

            _reset_data_dirs()
            app = App(str(app_a), skip_find_app_dir=True, context_dir_path=str(app_a))
            service = Service(service_name, app)
            service_config = ServiceConfig(service.dir_path)
            assert service_config.hostname == hostname

            # Must not steal writes into cwd's scaffold.yml or mutate B's stub file.
            assert not (app_a / DATA_DIR_NAME / 'scaffold.yml').exists()
            assert (app_b / DATA_DIR_NAME / 'scaffold.yml').read_text() == (
                'version: "1.0"\ncommands: []\n'
            )
            _reset_data_dirs()

        def test_update_writes_to_explicit_app_dir(
            self, runner: CliRunner, app_dir_path: str, temp_dir, monkeypatch
        ):
            service_name = 'explicit-app-dir-service'
            hostname = 'explicit.example.com'
            updated = 'explicit-updated.example.com'
            outside = pathlib.Path(temp_dir) / 'explicit-outside'
            outside.mkdir(exist_ok=True)
            _reset_data_dirs()

            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', hostname,
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            monkeypatch.chdir(outside)
            monkeypatch.delenv(env_vars.APP_DIR, raising=False)
            monkeypatch.delenv(env_vars.CONTEXT_DIR, raising=False)
            _reset_data_dirs()

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--context-dir-path', app_dir_path,
                '--hostname', updated,
                service_name,
            ])
            assert result.exit_code == 0, result.output
            assert f'Updated {os.path.join(app_dir_path, DATA_DIR_NAME, "scaffold.yml")}' in result.output

            _reset_data_dirs()
            app = App(app_dir_path, skip_find_app_dir=True, context_dir_path=app_dir_path)
            service = Service(service_name, app)
            service_config = ServiceConfig(service.dir_path)
            assert service_config.hostname == updated
            _reset_data_dirs()
