import json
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
    OPENAPI_SPECIFICATION_FILE_NAME,
    SERVICE_EXTRA_HOSTS_ENV,
    WORKFLOW_DEVELOP_TYPE,
    WORKFLOW_MOCK_TYPE,
    WORKFLOW_RECORD_TYPE,
    WORKFLOW_TEST_TYPE,
)
from stoobly_agent.app.cli.scaffold.service import Service
from stoobly_agent.app.cli.scaffold.service_config import ServiceConfig
from stoobly_agent.config.data_dir import DATA_DIR_NAME
from stoobly_agent.test.app.cli.scaffold.local.cli_invoker import LocalScaffoldCliInvoker
from stoobly_agent.test.test_helper import reset


def _read_scaffold_yml(app_dir_path: str) -> dict:
    path = pathlib.Path(app_dir_path) / DATA_DIR_NAME / 'scaffold.yml'
    with open(path, 'r') as fp:
        return yaml.safe_load(fp)


def _service_create_options(scaffold_data: dict, service_name: str) -> dict:
    for step in scaffold_data.get('commands') or []:
        if (
            step.get('resource') == 'service'
            and step.get('action') == 'create'
            and (step.get('options') or {}).get('service_name') == service_name
        ):
            return step.get('options') or {}
    raise AssertionError(f'No service create step for {service_name}')



class TestScaffoldServiceCreate:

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
        return 'test-app'

    @pytest.fixture(scope='class')
    @classmethod
    def app_dir_path(cls, temp_dir, app_name):
        return os.path.join(temp_dir, app_name)

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def create_scaffold_app(cls, runner: CliRunner, app_dir_path: str, app_name: str):
        LocalScaffoldCliInvoker.cli_app_create(runner, app_dir_path, app_name)
        yield

    class TestCreateBasicService:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'basic-service'

        def test_create_basic_service(self, runner: CliRunner, app_dir_path: str, service_name: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--quiet',
                service_name,
            ])

            assert result.exit_code == 0

            app = App(app_dir_path)
            service = Service(service_name, app)
            assert os.path.exists(service.dir_path)

    class TestCreateWithHostname:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'hostname-service'

        @pytest.fixture(scope='class')
        @classmethod
        def hostname(cls):
            return 'example.com'

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(cls, runner: CliRunner, app_dir_path: str, service_name: str, hostname: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', hostname,
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0

        def test_hostname_is_set(self, app_dir_path: str, service_name: str, hostname: str):
            app = App(app_dir_path)
            service = Service(service_name, app)
            service_config = ServiceConfig(service.dir_path)
            assert service_config.hostname == hostname

    class TestCreateWithPort:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'port-service'

        @pytest.fixture(scope='class')
        @classmethod
        def port(cls):
            return 8080

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(cls, runner: CliRunner, app_dir_path: str, service_name: str, port: int):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--port', str(port),
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0

        def test_port_is_set(self, app_dir_path: str, service_name: str, port: int):
            app = App(app_dir_path)
            service = Service(service_name, app)
            service_config = ServiceConfig(service.dir_path)
            assert service_config.port == port

    class TestCreateWithScheme:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'scheme-service'

        @pytest.fixture(scope='class')
        @classmethod
        def scheme(cls):
            return 'https'

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(cls, runner: CliRunner, app_dir_path: str, service_name: str, scheme: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--scheme', scheme,
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0

        def test_scheme_is_set(self, app_dir_path: str, service_name: str, scheme: str):
            app = App(app_dir_path)
            service = Service(service_name, app)
            service_config = ServiceConfig(service.dir_path)
            assert service_config.scheme == scheme

    class TestCreateWithOpenapiSpecification:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'openapi-spec-service'

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(cls, runner: CliRunner, app_dir_path: str, service_name: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--openapi-specification',
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0

        def test_openapi_specification_is_set(self, app_dir_path: str, service_name: str):
            app = App(app_dir_path)
            service = Service(service_name, app)
            service_config = ServiceConfig(service.dir_path)
            assert service_config.openapi_specification is True

        def test_openapi_specification_file_is_created(self, app_dir_path: str, service_name: str):
            app = App(app_dir_path)
            service = Service(service_name, app)
            openapi_specification_path = os.path.join(service.dir_path, OPENAPI_SPECIFICATION_FILE_NAME)
            assert os.path.exists(openapi_specification_path)

    class TestCreateWithSingleWorkflow:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'workflow-service'

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(cls, runner: CliRunner, app_dir_path: str, service_name: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--workflow', WORKFLOW_MOCK_TYPE,
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0

        def test_workflow_dir_exists(self, app_dir_path: str, service_name: str):
            app = App(app_dir_path)
            service = Service(service_name, app)
            assert os.path.exists(service.workflow_dir_path(WORKFLOW_MOCK_TYPE))

    class TestCreateWithMultipleWorkflows:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'multi-workflow-service'

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(cls, runner: CliRunner, app_dir_path: str, service_name: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--workflow', WORKFLOW_DEVELOP_TYPE,
                '--workflow', WORKFLOW_MOCK_TYPE,
                '--workflow', WORKFLOW_RECORD_TYPE,
                '--workflow', WORKFLOW_TEST_TYPE,
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0

        def test_all_workflow_dirs_exist(self, app_dir_path: str, service_name: str):
            app = App(app_dir_path)
            service = Service(service_name, app)
            for workflow in [WORKFLOW_DEVELOP_TYPE, WORKFLOW_MOCK_TYPE, WORKFLOW_RECORD_TYPE, WORKFLOW_TEST_TYPE]:
                assert os.path.exists(service.workflow_dir_path(workflow))

    class TestCreateWithDefaultWorkflows:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'default-workflow-service'

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(cls, runner: CliRunner, app_dir_path: str, service_name: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0

        def test_all_default_workflow_dirs_exist(self, app_dir_path: str, service_name: str):
            app = App(app_dir_path)
            service = Service(service_name, app)
            for workflow in [WORKFLOW_DEVELOP_TYPE, WORKFLOW_MOCK_TYPE, WORKFLOW_RECORD_TYPE, WORKFLOW_TEST_TYPE]:
                assert os.path.exists(service.workflow_dir_path(workflow))

    class TestCreateWithAlias:

        @pytest.fixture(scope='class')
        @classmethod
        def service_name(cls):
            return 'alias-service'

        @pytest.fixture(scope='class')
        @classmethod
        def hostname(cls):
            return 'api.example.com'

        @pytest.fixture(scope='class')
        @classmethod
        def aliases(cls):
            return [
                'api.staging.example.com',
                'api.local:8080',
            ]

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def create_service(
            cls, runner: CliRunner, app_dir_path: str, service_name: str, hostname: str, aliases
        ):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', hostname,
                '--scheme', 'https',
                '--extra-host', aliases[0],
                '--extra-host', aliases[1],
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

        def test_help_describes_alias(self, runner: CliRunner):
            result = runner.invoke(scaffold, ['service', 'create', '--help'])
            assert result.exit_code == 0
            help_text = ' '.join(result.output.split())
            assert '--extra-host' in help_text
            assert 'host[:port]' in help_text
            assert 'May be specified multiple times.' in help_text
            assert 'primary' in help_text.lower()

        def test_declare_only_persists_aliases_in_scaffold_yml(
            self, runner: CliRunner, app_dir_path: str, hostname: str, aliases
        ):
            declare_name = 'alias-service-declare'
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--app-dir-path', app_dir_path,
                '--hostname', hostname,
                '--scheme', 'https',
                '--extra-host', aliases[0],
                '--extra-host', aliases[1],
                declare_name,
            ])
            assert result.exit_code == 0, result.output

            options = _service_create_options(_read_scaffold_yml(app_dir_path), declare_name)
            assert options.get('extra_host') == list(aliases)

        def test_apply_persists_aliases_in_config(
            self, app_dir_path: str, service_name: str, aliases
        ):
            app = App(app_dir_path)
            service = Service(service_name, app)
            service_config = ServiceConfig(service.dir_path)
            assert service_config.aliases == list(aliases)
            assert service_config.origins == [
                'https://api.example.com',
                'https://api.staging.example.com',
                'https://api.local:8080',
            ]
            assert service_config.https_hostnames() == [
                'api.example.com',
                'api.staging.example.com',
                'api.local',
            ]

            with open(os.path.join(service.dir_path, '.config.yml'), 'r') as fp:
                raw = yaml.safe_load(fp)
            assert raw[SERVICE_EXTRA_HOSTS_ENV] == list(aliases)

        def test_list_and_show_json_include_aliases(
            self, runner: CliRunner, app_dir_path: str, service_name: str, aliases
        ):
            list_result = runner.invoke(scaffold, [
                'service', 'list',
                '--app-dir-path', app_dir_path,
                '--service', service_name,
                '--format', 'json',
            ])
            assert list_result.exit_code == 0, list_result.output
            listed = json.loads(list_result.output)
            assert len(listed) == 1
            # json_print stringifies non-null values (including lists).
            assert listed[0]['aliases'] == str(list(aliases))

            show_result = runner.invoke(scaffold, [
                'service', 'show',
                '--app-dir-path', app_dir_path,
                '--format', 'json',
                service_name,
            ])
            assert show_result.exit_code == 0, show_result.output
            shown = json.loads(show_result.output)
            assert shown[0]['aliases'] == str(list(aliases))

        def test_single_alias_is_persisted(self, runner: CliRunner, app_dir_path: str, hostname: str):
            service_name = 'single-alias-service'
            alias = 'api.staging.example.com'
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', hostname,
                '--scheme', 'https',
                '--extra-host', alias,
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output
            service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
            assert service_config.aliases == [alias]

        def test_alias_without_hostname_fails(self, runner: CliRunner, app_dir_path: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--app-dir-path', app_dir_path,
                '--extra-host', 'api.staging.example.com',
                'alias-no-hostname',
            ])
            assert result.exit_code == 1
            assert '--extra-host requires a primary --hostname' in result.output

        def test_alias_equal_to_primary_fails(self, runner: CliRunner, app_dir_path: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--app-dir-path', app_dir_path,
                '--hostname', 'api.example.com',
                '--scheme', 'https',
                '--extra-host', 'api.example.com',
                'alias-equals-primary',
            ])
            assert result.exit_code == 1
            assert 'matches the primary service host' in result.output

        def test_https_ip_aliases_same_port_fails(
            self, runner: CliRunner, app_dir_path: str
        ):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--app-dir-path', app_dir_path,
                '--hostname', 'api.example.com',
                '--scheme', 'https',
                '--extra-host', '[::1]',
                '--extra-host', '127.0.0.1',
                'alias-https-ip-conflict',
            ])
            assert result.exit_code == 1
            assert 'cannot share listen port' in result.output

        def test_invalid_alias_url_fails(self, runner: CliRunner, app_dir_path: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--app-dir-path', app_dir_path,
                '--hostname', 'api.example.com',
                '--extra-host', 'https://api.example.com',
                'alias-with-scheme',
            ])
            assert result.exit_code == 1
            assert 'not a URL origin' in result.output

        def test_apply_without_alias_preserves_existing_aliases(
            self, runner: CliRunner, app_dir_path: str, service_name: str, hostname: str, aliases
        ):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--hostname', hostname,
                '--scheme', 'https',
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
            assert service_config.aliases == list(aliases)

    class TestDetachedOptionSoftDeprecated:
        """--detached remains accepted for backwards compat but is hidden from help."""

        def test_detached_absent_from_help(self, runner: CliRunner):
            result = runner.invoke(scaffold, ['service', 'create', '--help'])
            assert result.exit_code == 0
            assert '--detached' not in result.output

        def test_detached_still_persists(self, runner: CliRunner, app_dir_path: str):
            service_name = 'detached-create-service'
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--detached',
                '--quiet',
                service_name,
            ])
            assert result.exit_code == 0, result.output

            service_config = ServiceConfig(Service(service_name, App(app_dir_path)).dir_path)
            assert service_config.detached is True

    class TestCreateInvalidCases:

        def test_invalid_port_fails(self, runner: CliRunner, app_dir_path: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--port', '70000',
                'invalid-port-service',
            ])
            assert result.exit_code != 0

        def test_invalid_scheme_fails(self, runner: CliRunner, app_dir_path: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--scheme', 'ftp',
                'invalid-scheme-service',
            ])
            assert result.exit_code != 0

        def test_invalid_workflow_fails(self, runner: CliRunner, app_dir_path: str):
            result = runner.invoke(scaffold, [
                'service', 'create',
                '--apply',
                '--app-dir-path', app_dir_path,
                '--workflow', 'invalid-workflow',
                'invalid-workflow-service',
            ])
            assert result.exit_code != 0
