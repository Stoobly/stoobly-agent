import json
import pdb
import pytest

from click.testing import CliRunner
from pathlib import Path

from stoobly_agent.test.test_helper import reset

from stoobly_agent.app.cli.endpoint_cli import endpoint
from stoobly_agent.app.models.adapters.raw_http_request_adapter import RawHttpRequestAdapter
from stoobly_agent.app.models.types import OPENAPI_FORMAT
from stoobly_agent.app.settings import Settings
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.lib.orm.scenario import Scenario

from stoobly_agent.app.models.factories.resource.local_db.helpers.request_builder import RequestBuilder

@pytest.fixture(scope='module')
def runner():
    return CliRunner()

@pytest.fixture(scope='module')
def mock_data_directory_path() -> str:
  return Path(__file__).parent.parent.parent.parent / 'mock_data'

@pytest.fixture(scope='module')
def petstore_expanded_file_path(mock_data_directory_path) -> str:
  path = mock_data_directory_path / "petstore-expanded.yaml"
  return str(path)

@pytest.mark.openapi
class TestApply():
    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def settings(cls):
        return reset()

    @pytest.fixture(scope='class')
    @classmethod
    def request_body_one(cls):
        return {
            'name': 'pet1',
            'tag': 'best',
        }

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def created_request_extra_body_param(cls, settings: Settings, request_body_one):
        body = {
            **request_body_one,
            'delete': 1,
        }

        status = RequestBuilder(
            method='POST',
            request_body=body,
            request_headers={
                'content-type': 'application/json'
            },
            response_body=body,
            response_headers={
                'content-type': 'application/json'
            },
            status_code=200,
            url='https://petstore.swagger.io/v2/pets',
        ).with_settings(settings).build()[1]
        assert status == 200

        return Request.last()

    @pytest.fixture(scope='class')
    @classmethod
    def request_body_two(cls):
        return {
            'name': 'pet1',
        }

    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def created_request_missing_body_param(cls, settings: Settings):
        body = {
          'tag': 'best',
        }

        status = RequestBuilder(
            method='POST',
            request_body=body,
            request_headers={
                'content-type': 'application/json'
            },
            response_body=body,
            response_headers={
                'content-type': 'application/json'
            },
            status_code=200,
            url='https://petstore.swagger.io/v2/pets',
        ).with_settings(settings).build()[1]
        assert status == 200

        return Request.last()

    class TestWhenApplyingPestoreExpanded():

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def import_result(cls, runner: CliRunner, petstore_expanded_file_path: str):
            record_result = runner.invoke(endpoint, ['apply', '--source-format', OPENAPI_FORMAT, '--source-path', petstore_expanded_file_path])
            assert record_result.exit_code == 0
            return record_result

        def test_it_deletes(self, created_request_extra_body_param: Request, request_body_one):
            _created_request = Request.find(created_request_extra_body_param.id)
            python_request = RawHttpRequestAdapter(_created_request.raw).to_request()
            assert python_request.data == json.dumps(request_body_one).encode()

        def test_it_adds(self, created_request_missing_body_param: Request):
            _created_request = Request.find(created_request_missing_body_param.id)
            python_request = RawHttpRequestAdapter(_created_request.raw).to_request()

            assert python_request.data == json.dumps({
                'tag': 'best',
                'name': '',
            }).encode()


@pytest.mark.openapi
class TestApplyWithScenarioKey():
    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def settings(cls):
        return reset()

    @pytest.fixture(scope='class')
    @classmethod
    def scenario(cls):
        return Scenario.create(name='apply scenario')

    @pytest.fixture(scope='class')
    @classmethod
    def other_scenario(cls):
        return Scenario.create(name='other apply scenario')

    @pytest.fixture(scope='class')
    @classmethod
    def scenario_request(cls, settings: Settings, scenario: Scenario):
        status = RequestBuilder(
            method='POST',
            request_body={'tag': 'best'},
            request_headers={'content-type': 'application/json'},
            response_body={'tag': 'best'},
            response_headers={'content-type': 'application/json'},
            status_code=200,
            url='https://petstore.swagger.io/v2/pets',
            scenario_id=scenario.id,
        ).with_settings(settings).build()[1]
        assert status == 200
        return Request.last()

    @pytest.fixture(scope='class')
    @classmethod
    def other_request(cls, settings: Settings, other_scenario: Scenario):
        status = RequestBuilder(
            method='POST',
            request_body={'tag': 'best'},
            request_headers={'content-type': 'application/json'},
            response_body={'tag': 'best'},
            response_headers={'content-type': 'application/json'},
            status_code=200,
            url='https://petstore.swagger.io/v2/pets',
            scenario_id=other_scenario.id,
        ).with_settings(settings).build()[1]
        assert status == 200
        return Request.last()

    class TestWhenApplyingToAScenario():

        @pytest.fixture(scope='class', autouse=True)
        @classmethod
        def apply_result(cls, runner: CliRunner, petstore_expanded_file_path: str, scenario: Scenario, scenario_request: Request, other_request: Request):
            return runner.invoke(
                endpoint,
                ['apply', '--source-format', OPENAPI_FORMAT, '--source-path', petstore_expanded_file_path, '--scenario-key', scenario.key()],
            )

        def test_it_updates_the_scenario_requests(self, apply_result, scenario_request: Request):
            assert apply_result.exit_code == 0
            _request = Request.find(scenario_request.id)
            python_request = RawHttpRequestAdapter(_request.raw).to_request()

            assert python_request.data == json.dumps({
                'tag': 'best',
                'name': '',
            }).encode()

        def test_it_leaves_other_scenario_requests_unchanged(self, apply_result, other_request: Request):
            assert apply_result.exit_code == 0
            _request = Request.find(other_request.id)
            python_request = RawHttpRequestAdapter(_request.raw).to_request()

            assert python_request.data == json.dumps({'tag': 'best'}).encode()

