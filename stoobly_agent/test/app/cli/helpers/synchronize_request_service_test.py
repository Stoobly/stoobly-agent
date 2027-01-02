import copy
import json
import pdb
import pytest

from unittest.mock import MagicMock, call, patch
from urllib.parse import parse_qs, urlparse

from stoobly_agent.app.cli.helpers.request_synchronize_handler import RequestSynchronizeHandler
from stoobly_agent.app.cli.helpers.synchronize_request_service import SynchronizeRequestService
from stoobly_agent.app.proxy.test.helpers.request_component_names_facade import RequestComponentNamesFacade
from stoobly_agent.app.settings.constants import request_component
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_builder import RequestBuilder
from stoobly_agent.app.settings import Settings
from stoobly_agent.config.constants.lifecycle_hooks import BEFORE_REQUEST_COMPONENT_CREATE, BEFORE_REQUEST_COMPONENT_DELETE
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.test.mock_data.endpoint_show_response import endpoint_show_response
from stoobly_agent.test.test_helper import reset


@pytest.mark.openapi
class TestSynchronizeRequestService():
  @pytest.fixture(scope='class')
  @classmethod
  def synchronize_request_service(cls) -> SynchronizeRequestService:
    return SynchronizeRequestService(local_db_request_adapter=None)

  @pytest.fixture(scope='class')
  @classmethod
  def query_synchronize_handler(cls) -> RequestSynchronizeHandler:
    return RequestSynchronizeHandler(request_component.QUERY_PARAM, {})

  @pytest.fixture(scope='class')
  @classmethod
  def body_synchronize_handler(cls) -> RequestSynchronizeHandler:
    return RequestSynchronizeHandler(request_component.BODY_PARAM, {})

  @pytest.fixture(scope='class')
  @classmethod
  def response_synchronize_handler(cls) -> RequestSynchronizeHandler:
    return RequestSynchronizeHandler(request_component.RESPONSE_PARAM, {})
  
  @pytest.fixture(scope='function')
  def query_param_names_facade(self) -> RequestComponentNamesFacade:
    query_param_names = copy.deepcopy(endpoint_show_response['query_param_names'])
    aliases = copy.deepcopy(endpoint_show_response['aliases'])

    facade = RequestComponentNamesFacade(query_param_names).with_aliases(aliases)
    return facade
  
  @pytest.fixture(scope='function')
  def body_param_names_facade(self):
    body_param_names = copy.deepcopy(endpoint_show_response['body_param_names'])
    aliases = copy.deepcopy(endpoint_show_response['aliases'])

    facade = RequestComponentNamesFacade(body_param_names).with_aliases(aliases)
    return facade
  
  @pytest.fixture(scope='function')
  def response_param_names_facade(self) -> RequestComponentNamesFacade:
    response_param_names = copy.deepcopy(endpoint_show_response['response_param_names'])
    aliases = copy.deepcopy(endpoint_show_response['aliases'])

    facade = RequestComponentNamesFacade(response_param_names).with_aliases(aliases)
    return facade


  class TestWhenAdding():
    def test_dict_of_object_one_property(self, synchronize_request_service: SynchronizeRequestService, body_param_names_facade: RequestComponentNamesFacade, body_synchronize_handler: RequestSynchronizeHandler):
      self.__decorate_with_values(body_param_names_facade, 'name', ['abc'])
      body_params = {}
      expected_body_params = {'name': 'abc'}

      result = synchronize_request_service.synchronize_component(body_params, body_param_names_facade, body_synchronize_handler)

      assert self.__equals(body_params, expected_body_params), print(body_params)

      success = result[0]
      assert success == True

    def test_dict_does_not_add_extra_optional_params(self, synchronize_request_service: SynchronizeRequestService, query_param_names_facade: RequestComponentNamesFacade, query_synchronize_handler: RequestSynchronizeHandler):
      query_params = {'limit': 3, 'sort': 'color'}
      expected_query_params = {'limit': 3, 'sort': 'color'}

      result = synchronize_request_service.synchronize_component(query_params, query_param_names_facade, query_synchronize_handler)

      assert self.__equals(query_params, expected_query_params), print(query_params)

      success = result[0]
      assert success == True

    def test_array_of_object_one_property(self, synchronize_request_service: SynchronizeRequestService, response_param_names_facade: RequestComponentNamesFacade, response_synchronize_handler: RequestSynchronizeHandler):
      self.__decorate_with_values(response_param_names_facade, '[*].id', [934])
      response = [{}]

      result = synchronize_request_service.synchronize_component(response, response_param_names_facade, response_synchronize_handler)

      expected_response = [{'id': 934}]
      assert self.__equals(response, expected_response), print(response)

      success = result[0]
      assert success == True

    def test_array_of_object_two_property(self, synchronize_request_service: SynchronizeRequestService, response_param_names_facade: RequestComponentNamesFacade, response_synchronize_handler: RequestSynchronizeHandler):
      self.__decorate_with_values(response_param_names_facade, '[*].id', [934])
      self.__decorate_with_values(response_param_names_facade, '[*].category', [1])

      response = [{}]
      result = synchronize_request_service.synchronize_component(response, response_param_names_facade, response_synchronize_handler)

      expected_response = [{'category': 1, 'id': 934}]
      assert self.__equals(response, expected_response), print(response)

      success = result[0]
      assert success == True

    def test_array_of_objects_one_property(self, synchronize_request_service: SynchronizeRequestService, response_param_names_facade: RequestComponentNamesFacade, response_synchronize_handler: RequestSynchronizeHandler):
      self.__decorate_with_values(response_param_names_facade, '[*].id', [934])

      response = [{}, {}]
      result = synchronize_request_service.synchronize_component(response, response_param_names_facade, response_synchronize_handler)

      expected_response = [{'id': 934}, {'id': 934}]
      assert self.__equals(response, expected_response), print(response)

      success = result[0]
      assert success == True

    def __decorate_with_values(self, facade: RequestComponentNamesFacade, query: str, value):
      facade.query_index[query]['values'] = value

    def __equals(self, a, b):
      return json.dumps(a) == json.dumps(b)


  class TestWhenRemoving():
    def test_dict_of_object(self, synchronize_request_service: SynchronizeRequestService, response_param_names_facade: RequestComponentNamesFacade, response_synchronize_handler):
      response = {'to-remove': 1}
      expected_response = {}

      result = synchronize_request_service.synchronize_component(response, response_param_names_facade, response_synchronize_handler)
      success = result[0]

      assert self.__equals(response, expected_response), print(response) 
      assert success == True

    def test_dict_of_objects(self, synchronize_request_service: SynchronizeRequestService, body_param_names_facade: RequestComponentNamesFacade, body_synchronize_handler: RequestSynchronizeHandler):
      self.__decorate_with_values(body_param_names_facade, 'name', ['abc'])
      response = {'name': 'abc', 'to-remove': 1}
      expected_response = {'name': 'abc'}

      result = synchronize_request_service.synchronize_component(response, body_param_names_facade, body_synchronize_handler)
      success = result[0]

      assert self.__equals(response, expected_response), print(response)
      assert success == True
    
    def test_array_of_object_one_property(self, synchronize_request_service: SynchronizeRequestService, response_param_names_facade: RequestComponentNamesFacade, response_synchronize_handler: RequestSynchronizeHandler):
      response = [{'to-remove': 1}]
      result = synchronize_request_service.synchronize_component(response, response_param_names_facade, response_synchronize_handler)

      expected_response = [{}]
      assert self.__equals(response, expected_response), print(response) 

      success = result[0]
      assert success == True

    def test_object_two_properties(self, synchronize_request_service: SynchronizeRequestService, response_param_names_facade: RequestComponentNamesFacade, response_synchronize_handler: RequestSynchronizeHandler):
      response = [{'id': 1, 'remove': 1, 'remove2': 1}]
      synchronize_request_service.synchronize_component(response, response_param_names_facade, response_synchronize_handler)

      assert self.__equals(response, [{'id': 1}]), print(response) 

    def __equals(self, a, b):
      return json.dumps(a) == json.dumps(b)

    def __decorate_with_values(self, facade: RequestComponentNamesFacade, query: str, value):
      facade.query_index[query]['values'] = value



def _component_name(name: str, inferred_type: str = 'String', is_required: bool = False, values=None, query: str = None):
  component_name = {
    'name': name,
    'query': query or name,
    'inferred_type': inferred_type,
    'is_required': is_required,
    'is_deterministic': True,
  }
  if values is not None:
    component_name['values'] = values
  return component_name


def _endpoint(query_param_names=None, body_param_names=None, response_param_names=None):
  return {
    'aliases': [],
    'query_param_names': query_param_names or [],
    'body_param_names': body_param_names or [],
    'response_param_names': response_param_names or [],
  }


def _build_request(settings: Settings, url: str, method: str = 'GET', body=None, content_type: str = 'application/json') -> Request:
  properties = {
    'method': method,
    'url': url,
    'status_code': 200,
    'response_body': {},
    'response_headers': {'content-type': 'application/json'},
  }
  if body is not None:
    properties['request_body'] = body
    properties['request_headers'] = {'content-type': content_type}

  status = RequestBuilder(**properties).with_settings(settings).build()[1]
  assert status == 200
  return Request.last()


@pytest.mark.openapi
class TestSynchronizeRequest():
  """
  synchronize_request rewrites a stored request's query string and body to fit the endpoint
  contract, then saves each rewritten part through local_db_request_adapter.update.
  """

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def settings(cls) -> Settings:
    return reset()

  @pytest.fixture(scope='function')
  def local_db_request_adapter(self) -> MagicMock:
    return MagicMock()

  @pytest.fixture(scope='function')
  def synchronize_request_service(self, local_db_request_adapter: MagicMock) -> SynchronizeRequestService:
    return SynchronizeRequestService(local_db_request_adapter=local_db_request_adapter)

  class TestQueryParams():
    def test_removes_undocumented_and_adds_required_params(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(settings, 'https://api.example.com/v1/pets?limit=3&extra=1')
      endpoint = _endpoint(query_param_names=[
        _component_name('limit', 'Integer'),
        _component_name('sort', is_required=True, values=['name', 'age']),
      ])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets?limit=3&sort=name'),
      ]

    @pytest.mark.parametrize('values', [None, [None]])
    def test_required_param_without_values_is_kept(self, settings, synchronize_request_service, local_db_request_adapter, values):
      request = _build_request(settings, 'https://api.example.com/v1/pets?limit=3')
      endpoint = _endpoint(query_param_names=[
        _component_name('limit', 'Integer'),
        _component_name('sort', is_required=True, values=values),
      ])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_count == 1
      saved_url = local_db_request_adapter.update.call_args.kwargs['url']
      assert parse_qs(urlparse(saved_url).query, keep_blank_values=True)['sort'] == ['']

    def test_literal_none_value_is_kept(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(settings, 'https://api.example.com/v1/pets?limit=None&sort=name')
      endpoint = _endpoint(query_param_names=[_component_name('limit'), _component_name('sort')])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets?limit=None&sort=name'),
      ]

    def test_repeated_param_keeps_every_value(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(settings, 'https://api.example.com/v1/pets?tags=a&tags=b')
      endpoint = _endpoint(query_param_names=[
        _component_name('tags', 'Array'),
        _component_name('TagsElement', query='tags[*]'),
      ])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets?tags=a&tags=b'),
      ]

    def test_request_without_query_still_saves_url(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(settings, 'https://api.example.com/v1/pets')

      synchronize_request_service.synchronize_request(request, _endpoint())

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
      ]

    def test_before_create_and_delete_hooks_can_veto_changes(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(settings, 'https://api.example.com/v1/pets?extra=1')
      endpoint = _endpoint(query_param_names=[_component_name('sort', is_required=True, values=['name'])])
      events = []

      def veto(event):
        events.append((type(event).__name__, event.key, event.value, event.is_query_param))
        return True

      lifecycle_hooks = {
        BEFORE_REQUEST_COMPONENT_CREATE: veto,
        BEFORE_REQUEST_COMPONENT_DELETE: veto,
      }
      synchronize_request_service.synchronize_request(request, endpoint, lifecycle_hooks)

      assert events == [
        ('SynchronizeCreateEvent', 'sort', 'name', True),
        ('SynchronizeDeleteEvent', 'extra', None, True),
      ]
      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets?extra=1'),
      ]

  class TestBody():
    def test_json_body_removes_undocumented_and_adds_required_params(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST', body={'name': 'a', 'extra': 1}
      )
      endpoint = _endpoint(body_param_names=[
        _component_name('name', is_required=True),
        _component_name('tag', is_required=True, values=['best']),
      ])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body='{"name": "a", "tag": "best"}'),
      ]

    def test_empty_body_with_documented_params_saves_body_unchanged(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(settings, 'https://api.example.com/v1/pets', method='POST')
      endpoint = _endpoint(body_param_names=[_component_name('name', is_required=True, values=['a'])])

      synchronize_request_service.synchronize_request(request, endpoint)

      # Only dict and list bodies are synchronized (see the TODO in contract.matches), so no params are added.
      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body=b''),
      ]

    def test_empty_json_body_stays_empty(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(settings, 'https://api.example.com/v1/pets', method='POST', body='')
      endpoint = _endpoint(body_param_names=[_component_name('name', is_required=True, values=['a'])])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body=b''),
      ]

    def test_unparseable_json_body_saves_body_unchanged(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(settings, 'https://api.example.com/v1/pets', method='POST', body='not json')
      endpoint = _endpoint(body_param_names=[_component_name('name', is_required=True, values=['a'])])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body=b'not json'),
      ]

    def test_form_body_keeps_documented_params(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body='name=a&extra=1', content_type='application/x-www-form-urlencoded',
      )
      endpoint = _endpoint(body_param_names=[_component_name('name', is_required=True)])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body='name=a'),
      ]

    def test_form_body_adds_missing_required_param(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body='tag=best', content_type='application/x-www-form-urlencoded',
      )
      endpoint = _endpoint(body_param_names=[
        _component_name('name', is_required=True, values=['a']),
        _component_name('tag'),
      ])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body='tag=best&name=a'),
      ]

    def test_form_body_adds_required_param_without_values_as_empty(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body='tag=best', content_type='application/x-www-form-urlencoded',
      )
      endpoint = _endpoint(body_param_names=[
        _component_name('name', is_required=True),
        _component_name('tag'),
      ])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body='tag=best&name='),
      ]

    def test_form_body_keeps_repeated_and_escaped_values(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body='name=a+b%26c&tag=x&tag=y', content_type='application/x-www-form-urlencoded; charset=utf-8',
      )
      endpoint = _endpoint(body_param_names=[_component_name('name'), _component_name('tag')])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body='name=a+b%26c&tag=x&tag=y'),
      ]

    def test_form_body_keeps_non_utf8_percent_encoded_value(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body='name=%E9', content_type='application/x-www-form-urlencoded',
      )
      endpoint = _endpoint(body_param_names=[_component_name('name')])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body='name=%E9'),
      ]

    @pytest.mark.parametrize('body', [
      b'{"name":"p1"}',
      '{"name": "caf\u00e9"}\n'.encode('utf-8'),
      br'{"name":"\u00e9"}',
    ])
    def test_unchanged_json_with_form_content_type_keeps_recorded_bytes(
      self, settings: Settings, synchronize_request_service: SynchronizeRequestService,
      local_db_request_adapter: MagicMock, body: bytes,
    ) -> None:
      """Keep formatting and Unicode intact for exact body matching."""
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body=body, content_type='application/x-www-form-urlencoded',
      )
      endpoint = _endpoint(body_param_names=[_component_name('name')])

      synchronize_request_service.synchronize_request(request, endpoint)

      local_db_request_adapter.update.assert_called_with(request.id, body=body)

    def test_json_body_with_form_content_type_keeps_documented_params_as_json(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body='{"name": "pet1", "tag": "best", "extra": "drop"}',
        content_type='application/x-www-form-urlencoded',
      )
      endpoint = _endpoint(body_param_names=[
        _component_name('name', is_required=True),
        _component_name('tag'),
      ])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body='{"name": "pet1", "tag": "best"}'),
      ]

    def test_json_body_with_form_content_type_adds_missing_required_param_as_json(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body='{"tag": "best"}',
        content_type='application/x-www-form-urlencoded',
      )
      endpoint = _endpoint(body_param_names=[
        _component_name('name', is_required=True, values=['pet1']),
        _component_name('tag'),
      ])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body='{"tag": "best", "name": "pet1"}'),
      ]

    def test_form_body_keeps_raw_utf8_bytes(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body=b'name=\xc3\xa9', content_type='application/x-www-form-urlencoded',
      )
      endpoint = _endpoint(body_param_names=[_component_name('name')])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body='name=%C3%A9'),
      ]

    def test_form_body_keeps_raw_latin1_bytes(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body=b'name=\xe9', content_type='application/x-www-form-urlencoded',
      )
      endpoint = _endpoint(body_param_names=[_component_name('name')])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body='name=%E9'),
      ]

    def test_empty_form_body_adds_missing_required_param(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body=b'', content_type='application/x-www-form-urlencoded',
      )
      endpoint = _endpoint(body_param_names=[_component_name('name', is_required=True, values=['a'])])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body='name=a'),
      ]

    @pytest.mark.parametrize('body, expected', [
      ('extra', 'name='),
      (b'extra', 'name='),
      ('tag&extra', 'tag=&name='),
    ])
    def test_form_body_without_equals_sign_is_synchronized(self, settings, synchronize_request_service, local_db_request_adapter, body, expected):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body=body, content_type='application/x-www-form-urlencoded',
      )
      endpoint = _endpoint(body_param_names=[
        _component_name('name', is_required=True),
        _component_name('tag'),
      ])

      synchronize_request_service.synchronize_request(request, endpoint)

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body=expected),
      ]

    def test_form_body_without_equals_sign_is_kept_when_no_params_are_documented(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets', method='POST',
        body='extra', content_type='application/x-www-form-urlencoded',
      )

      synchronize_request_service.synchronize_request(request, _endpoint())

      assert local_db_request_adapter.update.call_args_list == [
        call(request.id, url='https://api.example.com/v1/pets'),
        call(request.id, body=b'extra'),
      ]

  class TestWhenSynchronizeFails():
    def test_nothing_is_saved(self, settings, synchronize_request_service, local_db_request_adapter):
      request = _build_request(
        settings, 'https://api.example.com/v1/pets?extra=1', method='POST', body={'extra': 1}
      )
      endpoint = _endpoint(
        query_param_names=[_component_name('limit')],
        body_param_names=[_component_name('name')],
      )

      with patch.object(SynchronizeRequestService, 'synchronize_component', return_value=(False, 'error')) as synchronize_component:
        synchronize_request_service.synchronize_request(request, endpoint)

      assert synchronize_component.call_count == 2
      assert local_db_request_adapter.update.call_count == 0
