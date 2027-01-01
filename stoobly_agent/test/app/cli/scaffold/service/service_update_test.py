import os
import pathlib
import shutil
import tempfile

import pytest
import yaml
from click.testing import CliRunner

from stoobly_agent.app.cli.scaffold_cli import scaffold
from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli.scaffold.constants import (
    CONFIG_FILE,
    SERVICE_EXTRA_HOSTS_ENV,
    SERVICE_PORT_ENV,
    SERVICE_SCHEME_ENV,
    SERVICE_UPSTREAM_PORT_ENV,
    SERVICE_UPSTREAM_SCHEME_ENV,
    WORKFLOW_RECORD_TYPE,
)
from stoobly_agent.app.cli.scaffold.service import Service
from stoobly_agent.app.cli.scaffold.service_config import ServiceConfig
from stoobly_agent.app.cli.scaffold.workflow_run_command import WorkflowRunCommand
from stoobly_agent.config.constants import env_vars
from stoobly_agent.config.data_dir import DATA_DIR_NAME, DataDir
from stoobly_agent.test.app.cli.scaffold.local.cli_invoker import LocalScaffoldCliInvoker
from stoobly_agent.test.test_helper import reset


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

    class TestDetachedOptionSoftDeprecated:
        """--detached remains accepted for backwards compat but is hidden from help."""

        def test_detached_absent_from_help(self, runner: CliRunner):
            result = runner.invoke(scaffold, ['service', 'update', '--help'])
            assert result.exit_code == 0
            assert '--detached' not in result.output

        def test_detached_still_persists(self, runner: CliRunner, app_dir_path: str):
            service_name = 'detached-update-service'
            LocalScaffoldCliInvoker.cli_service_create(
                runner, app_dir_path, 'detached-update.example.com', service_name, True
            )

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--detached', 'true',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
            assert service_config.detached is True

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

        def test_update_port_without_explicit_upstream_port_updates_default(
            self, runner: CliRunner, app_dir_path: str
        ):
            service_name = 'port-default-upstream-service'
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', 'default-upstream.example.com',
                '--port', '8080',
                '--local',
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            app = App(app_dir_path)
            service = Service(service_name, app)
            raw_before = yaml.safe_load(
                (pathlib.Path(service.dir_path) / CONFIG_FILE).read_text()
            )
            assert raw_before[SERVICE_PORT_ENV] == 8080
            assert SERVICE_UPSTREAM_PORT_ENV not in raw_before
            assert ServiceConfig(service.dir_path).upstream_port == 8080

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--port', '9090',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            raw_after = yaml.safe_load(
                (pathlib.Path(service.dir_path) / CONFIG_FILE).read_text()
            )
            assert raw_after[SERVICE_PORT_ENV] == 9090
            assert SERVICE_UPSTREAM_PORT_ENV not in raw_after

            service_config = ServiceConfig(service.dir_path)
            assert service_config.port == 9090
            assert service_config.upstream_port == 9090

            command = WorkflowRunCommand(
                app, service_name=service_name, workflow_name=WORKFLOW_RECORD_TYPE
            )
            written_env = command.write_env()
            assert written_env[SERVICE_PORT_ENV] == 9090
            assert written_env[SERVICE_UPSTREAM_PORT_ENV] == 9090

        def test_update_port_preserves_explicit_upstream_port(
            self, runner: CliRunner, app_dir_path: str
        ):
            service_name = 'port-explicit-upstream-service'
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', 'explicit-upstream.example.com',
                '--port', '8080',
                '--upstream-port', '8080',
                '--local',
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            app = App(app_dir_path)
            service = Service(service_name, app)
            raw_before = yaml.safe_load(
                (pathlib.Path(service.dir_path) / CONFIG_FILE).read_text()
            )
            assert raw_before[SERVICE_UPSTREAM_PORT_ENV] == 8080

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--port', '9090',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            raw_after = yaml.safe_load(
                (pathlib.Path(service.dir_path) / CONFIG_FILE).read_text()
            )
            assert raw_after[SERVICE_PORT_ENV] == 9090
            assert raw_after[SERVICE_UPSTREAM_PORT_ENV] == 8080

            service_config = ServiceConfig(service.dir_path)
            assert service_config.port == 9090
            assert service_config.upstream_port == 8080

            command = WorkflowRunCommand(
                app, service_name=service_name, workflow_name=WORKFLOW_RECORD_TYPE
            )
            written_env = command.write_env()
            assert written_env[SERVICE_PORT_ENV] == 9090
            assert written_env[SERVICE_UPSTREAM_PORT_ENV] == 8080

        def test_update_port_and_upstream_port_together(
            self, runner: CliRunner, app_dir_path: str
        ):
            service_name = 'port-both-upstream-service'
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', 'both-upstream.example.com',
                '--port', '8080',
                '--upstream-port', '3000',
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--port', '9090',
                '--upstream-port', '4000',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            app = App(app_dir_path)
            service = Service(service_name, app)
            raw_after = yaml.safe_load(
                (pathlib.Path(service.dir_path) / CONFIG_FILE).read_text()
            )
            assert raw_after[SERVICE_PORT_ENV] == 9090
            assert raw_after[SERVICE_UPSTREAM_PORT_ENV] == 4000

            service_config = ServiceConfig(service.dir_path)
            assert service_config.port == 9090
            assert service_config.upstream_port == 4000

        def test_update_scheme_without_explicit_upstream_scheme_updates_default(
            self, runner: CliRunner, app_dir_path: str
        ):
            service_name = 'scheme-default-upstream-service'
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', 'default-scheme.example.com',
                '--scheme', 'https',
                '--local',
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            app = App(app_dir_path)
            service = Service(service_name, app)
            raw_before = yaml.safe_load(
                (pathlib.Path(service.dir_path) / CONFIG_FILE).read_text()
            )
            assert raw_before[SERVICE_SCHEME_ENV] == 'https'
            assert SERVICE_UPSTREAM_SCHEME_ENV not in raw_before
            assert ServiceConfig(service.dir_path).upstream_scheme == 'https'

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--scheme', 'http',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            raw_after = yaml.safe_load(
                (pathlib.Path(service.dir_path) / CONFIG_FILE).read_text()
            )
            assert raw_after[SERVICE_SCHEME_ENV] == 'http'
            assert SERVICE_UPSTREAM_SCHEME_ENV not in raw_after

            service_config = ServiceConfig(service.dir_path)
            assert service_config.scheme == 'http'
            assert service_config.upstream_scheme == 'http'

            command = WorkflowRunCommand(
                app, service_name=service_name, workflow_name=WORKFLOW_RECORD_TYPE
            )
            written_env = command.write_env()
            assert written_env[SERVICE_SCHEME_ENV] == 'http'
            assert written_env[SERVICE_UPSTREAM_SCHEME_ENV] == 'http'

        def test_update_scheme_preserves_explicit_upstream_scheme(
            self, runner: CliRunner, app_dir_path: str
        ):
            service_name = 'scheme-explicit-upstream-service'
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', 'explicit-scheme.example.com',
                '--scheme', 'https',
                '--upstream-scheme', 'https',
                '--local',
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            app = App(app_dir_path)
            service = Service(service_name, app)
            raw_before = yaml.safe_load(
                (pathlib.Path(service.dir_path) / CONFIG_FILE).read_text()
            )
            assert raw_before[SERVICE_UPSTREAM_SCHEME_ENV] == 'https'

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--scheme', 'http',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            raw_after = yaml.safe_load(
                (pathlib.Path(service.dir_path) / CONFIG_FILE).read_text()
            )
            assert raw_after[SERVICE_SCHEME_ENV] == 'http'
            assert raw_after[SERVICE_UPSTREAM_SCHEME_ENV] == 'https'

            service_config = ServiceConfig(service.dir_path)
            assert service_config.scheme == 'http'
            assert service_config.upstream_scheme == 'https'

            command = WorkflowRunCommand(
                app, service_name=service_name, workflow_name=WORKFLOW_RECORD_TYPE
            )
            written_env = command.write_env()
            assert written_env[SERVICE_SCHEME_ENV] == 'http'
            assert written_env[SERVICE_UPSTREAM_SCHEME_ENV] == 'https'

        def test_update_scheme_and_port_without_explicit_upstreams_updates_defaults(
            self, runner: CliRunner, app_dir_path: str
        ):
            service_name = 'scheme-port-default-upstream-service'
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', 'default-both.example.com',
                '--scheme', 'http',
                '--port', '80',
                '--local',
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            app = App(app_dir_path)
            service = Service(service_name, app)
            raw_before = yaml.safe_load(
                (pathlib.Path(service.dir_path) / CONFIG_FILE).read_text()
            )
            assert raw_before[SERVICE_SCHEME_ENV] == 'http'
            assert raw_before[SERVICE_PORT_ENV] == 80
            assert SERVICE_UPSTREAM_SCHEME_ENV not in raw_before
            assert SERVICE_UPSTREAM_PORT_ENV not in raw_before

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--scheme', 'https',
                '--port', '443',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            raw_after = yaml.safe_load(
                (pathlib.Path(service.dir_path) / CONFIG_FILE).read_text()
            )
            assert raw_after[SERVICE_SCHEME_ENV] == 'https'
            assert raw_after[SERVICE_PORT_ENV] == 443
            assert SERVICE_UPSTREAM_SCHEME_ENV not in raw_after
            assert SERVICE_UPSTREAM_PORT_ENV not in raw_after

            service_config = ServiceConfig(service.dir_path)
            assert service_config.scheme == 'https'
            assert service_config.port == 443
            assert service_config.upstream_scheme == 'https'
            assert service_config.upstream_port == 443

            command = WorkflowRunCommand(
                app, service_name=service_name, workflow_name=WORKFLOW_RECORD_TYPE
            )
            written_env = command.write_env()
            assert written_env[SERVICE_SCHEME_ENV] == 'https'
            assert written_env[SERVICE_PORT_ENV] == 443
            assert written_env[SERVICE_UPSTREAM_SCHEME_ENV] == 'https'
            assert written_env[SERVICE_UPSTREAM_PORT_ENV] == 443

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
            expected_context_paths = [
              pathlib.Path(os.path.relpath(context_a, os.path.join(app_dir, DATA_DIR_NAME))).as_posix(),
              pathlib.Path(os.path.relpath(context_b, os.path.join(app_dir, DATA_DIR_NAME))).as_posix(),
            ]
            assert create_step['options']['context_dir_path'] == expected_context_paths
            assert create_step['options']['port'] == 9090

    class TestUpdateAlias:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'alias-update-service'

        @pytest.fixture(scope='class')
        @classmethod
        def hostname(cls):
            return 'alias-update.example.com'

        @pytest.fixture(scope='class')
        @classmethod
        def initial_aliases(cls):
            return [
                'alias-a.example.com',
                'alias-b.local:8080',
            ]

        @pytest.fixture(scope='class')
        @classmethod
        def replaced_aliases(cls):
            return ['alias-c.example.com']

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(
            cls, runner: CliRunner, app_dir_path: str, service_name: str, hostname: str, initial_aliases
        ):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', hostname,
                '--scheme', 'https',
                '--extra-host', initial_aliases[0],
                '--extra-host', initial_aliases[1],
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            # Seed scaffold.yml create step so update merge can be asserted.
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--app-dir-path', app_dir_path,
                '--hostname', hostname,
                '--scheme', 'https',
                '--extra-host', initial_aliases[0],
                '--extra-host', initial_aliases[1],
                service_name,
            ])
            assert result.exit_code == 0, result.output

        def test_help_describes_alias(self, runner: CliRunner):
            result = runner.invoke(scaffold, ['service', 'update', '--help'])
            assert result.exit_code == 0
            help_text = ' '.join(result.output.split())
            assert '--extra-host' in help_text
            assert 'replaces the full extra-host list' in help_text
            assert 'May be specified multiple times.' in help_text

        def test_omit_leaves_aliases_unchanged(
            self, runner: CliRunner, app_dir_path: str, service_name: str, initial_aliases
        ):
            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--port', '8443',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
            assert service_config.aliases == list(initial_aliases)
            assert service_config.port == 8443

        def test_replace_alias_list(
            self, runner: CliRunner, app_dir_path: str, service_name: str, replaced_aliases
        ):
            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--extra-host', replaced_aliases[0],
                service_name,
            ])
            assert result.exit_code == 0, result.output

            service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
            assert service_config.aliases == list(replaced_aliases)

            scaffold_data = _read_scaffold_yml(app_dir_path)
            create_step = next(
                step for step in scaffold_data['commands']
                if step.get('resource') == 'service'
                and step.get('action') == 'create'
                and (step.get('options') or {}).get('service_name') == service_name
            )
            assert create_step['options']['extra_host'] == list(replaced_aliases)

        def test_invalid_alias_fails(
            self, runner: CliRunner, app_dir_path: str, service_name: str
        ):
            before = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path).aliases
            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--extra-host', 'https://bad.example.com',
                service_name,
            ])
            assert result.exit_code == 1
            assert 'not a URL origin' in result.output

            service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
            assert service_config.aliases == before

        def test_alias_equal_to_primary_fails(
            self, runner: CliRunner, app_dir_path: str, service_name: str
        ):
            from stoobly_agent.app.cli.validators.scaffold import format_primary_host_port

            service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
            before = service_config.aliases
            primary_host = format_primary_host_port(
              service_config.hostname, service_config.port, service_config.scheme
            )
            assert primary_host

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--extra-host', primary_host,
                service_name,
            ])
            assert result.exit_code == 1
            assert 'matches the primary service host' in result.output

            service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
            assert service_config.aliases == before

        def test_port_update_rejects_https_ip_alias_collision(
            self, runner: CliRunner, app_dir_path: str
        ):
            """Inherited IP aliases collide when primary port changes without --extra-host."""
            service_name = 'alias-https-ip-port-collide'
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', 'api.example.com',
                '--scheme', 'https',
                '--port', '443',
                '--extra-host', '127.0.0.1',
                '--extra-host', '127.0.0.1:8443',
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--port', '8443',
                service_name,
            ])
            assert result.exit_code == 1
            assert 'cannot share listen port' in result.output

            service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
            assert service_config.port == 443

    class TestClearExtraHosts:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'clear-alias-service'

        @pytest.fixture(scope='class')
        @classmethod
        def initial_aliases(cls):
            return ['clear-a.example.com', 'clear-b.local:8080']

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(cls, runner: CliRunner, app_dir_path: str, service_name: str, initial_aliases):
            options = [
                '--app-dir-path', app_dir_path,
                '--hostname', 'clear-alias.example.com',
                '--scheme', 'https',
                '--extra-host', initial_aliases[0],
                '--extra-host', initial_aliases[1],
            ]
            # Once with --apply for the service files, once to seed the scaffold.yml create step.
            result = runner.invoke(scaffold, ['service', 'create', '--apply', '--quiet', *options, service_name])
            assert result.exit_code == 0, result.output
            result = runner.invoke(scaffold, ['service', 'create', *options, service_name])
            assert result.exit_code == 0, result.output

        def _create_step(self, app_dir_path: str, service_name: str) -> dict:
            scaffold_data = _read_scaffold_yml(app_dir_path)
            return next(
                step for step in scaffold_data['commands']
                if step.get('resource') == 'service'
                and step.get('action') == 'create'
                and (step.get('options') or {}).get('service_name') == service_name
            )

        def test_help_describes_clear_extra_hosts(self, runner: CliRunner):
            result = runner.invoke(scaffold, ['service', 'update', '--help'])
            assert result.exit_code == 0
            help_text = ' '.join(result.output.split())
            assert '--clear-extra-hosts' in help_text
            assert 'Remove all extra hosts from this service.' in help_text

        def test_combined_with_extra_host_fails(
            self, runner: CliRunner, app_dir_path: str, service_name: str, initial_aliases
        ):
            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--clear-extra-hosts',
                '--extra-host', 'other.example.com',
                service_name,
            ])
            assert result.exit_code == 1
            assert '--clear-extra-hosts cannot be combined with --extra-host' in result.output

            service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
            assert service_config.aliases == list(initial_aliases)
            assert self._create_step(app_dir_path, service_name)['options']['extra_host'] == list(initial_aliases)

        def test_empty_extra_host_still_fails(
            self, runner: CliRunner, app_dir_path: str, service_name: str, initial_aliases
        ):
            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--extra-host', '',
                service_name,
            ])
            assert result.exit_code != 0

            service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
            assert service_config.aliases == list(initial_aliases)

        def test_clear_removes_extra_hosts(
            self, runner: CliRunner, app_dir_path: str, service_name: str
        ):
            result = runner.invoke(scaffold, [
                'service', 'update',
                '--app-dir-path', app_dir_path,
                '--clear-extra-hosts',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            service = Service(service_name, App(app_dir_path))
            service_config = ServiceConfig(service.dir_path)
            assert service_config.aliases == []
            assert service_config.alias_proxy_targets() == []
            with open(os.path.join(service.dir_path, CONFIG_FILE), 'r') as fp:
                assert SERVICE_EXTRA_HOSTS_ENV not in (yaml.safe_load(fp) or {})

            create_options = self._create_step(app_dir_path, service_name)['options']
            assert 'extra_host' not in create_options
            assert 'clear_extra_hosts' not in create_options
            assert create_options['hostname'] == 'clear-alias.example.com'

        def test_regenerated_workflow_has_no_extra_host_proxies(
            self, app_dir_path: str, service_name: str
        ):
            from unittest.mock import MagicMock

            from stoobly_agent.app.cli.scaffold.docker.service.builder import DockerServiceBuilder
            from stoobly_agent.app.cli.scaffold.docker.workflow.builder import DockerWorkflowBuilder

            service = Service(service_name, App(app_dir_path))
            config = ServiceConfig(service.dir_path)
            config.app_config.proxy_mode = 'reverse'

            app_builder = MagicMock()
            app_builder.compose_file_path = os.path.join(app_dir_path, '.docker-compose.base.yml')
            app_builder.context_base = 'context_base'
            app_builder.stoobly_base = 'stoobly_base'
            app_builder.context_docker_file_path = os.path.join(app_dir_path, 'Dockerfile.context')
            service_builder = DockerServiceBuilder(config, app_builder=app_builder)
            service_builder.build_proxy_base()
            service_builder.build_init_base()

            workflow_dir = tempfile.mkdtemp()
            try:
                builder = DockerWorkflowBuilder(workflow_dir, service_builder)
                builder.build_all()
                assert builder.proxy_aliases == []
                assert builder.proxy_services == [builder.proxy]
                assert not any('.proxy' in name and name != builder.proxy for name in builder.services)
            finally:
                shutil.rmtree(workflow_dir)

        def test_scaffold_apply_does_not_restore_extra_hosts(
            self, runner: CliRunner, app_dir_path: str, service_name: str
        ):
            # Replay the scaffold.yml in a fresh copy of the app, like a new clone.
            clone_dir = tempfile.mkdtemp()
            try:
                clone_app_dir = os.path.join(clone_dir, 'clone-app')
                os.makedirs(os.path.join(clone_app_dir, DATA_DIR_NAME))
                clone_scaffold_path = os.path.join(clone_app_dir, DATA_DIR_NAME, 'scaffold.yml')
                # The app itself was created with --apply only, so add its create step.
                create_step = self._create_step(app_dir_path, service_name)
                with open(clone_scaffold_path, 'w') as fp:
                    yaml.dump({
                        'version': 1,
                        'commands': [
                            {
                                'resource': 'app',
                                'action': 'create',
                                'options': {'app_name': 'clone-app', 'quiet': True},
                            },
                            create_step,
                        ],
                    }, fp)

                result = runner.invoke(scaffold, ['apply', clone_scaffold_path])
                assert result.exit_code == 0, result.output

                clone_service = Service(service_name, App(clone_app_dir))
                assert os.path.exists(clone_service.dir_path)
                assert ServiceConfig(clone_service.dir_path).aliases == []
                with open(os.path.join(clone_service.dir_path, CONFIG_FILE), 'r') as fp:
                    assert SERVICE_EXTRA_HOSTS_ENV not in (yaml.safe_load(fp) or {})
            finally:
                shutil.rmtree(clone_dir)
