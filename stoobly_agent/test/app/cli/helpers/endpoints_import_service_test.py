import json
from typing import List, Optional

import pytest
import requests
import yaml

from stoobly_agent.app.cli.helpers.endpoints_import_context import EndpointsImportContext
from stoobly_agent.app.cli.helpers.endpoints_import_service import (
  cleanup_endpoint,
  error_handler,
  import_body_param_name,
  import_component_names,
  import_endpoint,
  import_endpoints,
  import_header_name,
  import_query_param_name,
  import_response_header_name,
  import_response_param_name,
)

PROJECT_ID = 7
ENDPOINT_ID = 42


def _response(status_code: int, body: Optional[dict] = None) -> requests.Response:
  res = requests.Response()
  res.status_code = status_code
  res.reason = 'Reason'
  res._content = json.dumps(body if body is not None else {}).encode()
  return res


class FakeResource():
  """Records every create/destroy call and replies with the next queued status code.

  Successful creates get consecutive server ids starting at `first_id`.
  """

  def __init__(self, statuses: Optional[List[int]] = None, first_id=100, destroy_status=204):
    self.created: List[tuple] = []
    self.destroyed: List[tuple] = []
    self._statuses = list(statuses or [])
    self._next_id = first_id
    self._destroy_status = destroy_status

  def create(self, *args, **kwargs):
    self.created.append((args, kwargs))
    status = self._statuses.pop(0) if self._statuses else 201
    body = {}
    if status < 300:
      body = {'id': self._next_id}
      self._next_id += 1
    return _response(status, body)

  def destroy(self, endpoint_id, **kwargs):
    self.destroyed.append((endpoint_id, kwargs))
    return _response(self._destroy_status)


class ExplodingResource(FakeResource):
  def create(self, *args, **kwargs):
    raise ValueError('boom')


class ExplodingDestroyResource(FakeResource):
  def destroy(self, endpoint_id, **kwargs):
    raise ValueError('boom')


def _resources(**overrides) -> dict:
  resources = {
    'endpoint': FakeResource(first_id=ENDPOINT_ID),
    'header_name': FakeResource(first_id=200),
    'body_param_name': FakeResource(first_id=300),
    'query_param_name': FakeResource(first_id=400),
    'response_header_name': FakeResource(first_id=500),
    'response_param_name': FakeResource(first_id=600),
  }
  resources.update(overrides)
  return resources


def _context(endpoints: List[dict], resources: dict) -> EndpointsImportContext:
  context = EndpointsImportContext().with_project(PROJECT_ID)
  context.endpoints = endpoints
  context.resources = resources
  return context


def _args(resource, component: dict, parents: Optional[dict] = None) -> dict:
  return {
    'project_id': PROJECT_ID,
    'endpoint_id': ENDPOINT_ID,
    'resource': resource,
    'component': component,
    'parents': parents if parents is not None else {},
  }


def _endpoint(path: str, **components) -> dict:
  return {
    'host': 'petstore.swagger.io',
    'method': 'GET',
    'path': path,
    'path_segment_names': [{'name': 'v1', 'type': 'static'}, {'name': path.strip('/'), 'type': 'static'}],
    'port': '443',
    **components,
  }


def _created_payloads(resource: FakeResource) -> List[dict]:
  return [args[1] for args, _ in resource.created]


class TestImportEndpoint():

  def test_it_sends_endpoint_payload(self):
    resource = FakeResource()
    endpoint = _endpoint('/pets')

    res = import_endpoint(PROJECT_ID, resource, endpoint)

    assert res.status_code == 201
    assert resource.created == [((), {
      'host': 'petstore.swagger.io',
      'method': 'GET',
      'path_segments': '[{"name": "v1", "type": "static"}, {"name": "pets", "type": "static"}]',
      'path': '/pets',
      'port': '443',
      'project_id': PROJECT_ID,
    })]

  def test_it_defaults_missing_fields(self):
    resource = FakeResource()

    import_endpoint(PROJECT_ID, resource, {})

    assert resource.created == [((), {
      'host': None,
      'method': None,
      'path_segments': '[]',
      'path': None,
      'port': None,
      'project_id': PROJECT_ID,
    })]

  def test_it_returns_conflict_response(self):
    res = import_endpoint(PROJECT_ID, FakeResource([409]), _endpoint('/pets'))

    assert res.status_code == 409

  def test_it_raises_on_other_errors(self):
    with pytest.raises(requests.HTTPError):
      import_endpoint(PROJECT_ID, FakeResource([500]), _endpoint('/pets'))


class TestImportHeaderLikeNames():

  @pytest.mark.parametrize('import_fn', [import_header_name, import_query_param_name, import_response_header_name])
  def test_it_sends_name_payload(self, import_fn):
    resource = FakeResource()
    component = {'name': 'X-Id', 'is_deterministic': False, 'is_required': True, 'id': 1, 'query': 'X-Id'}

    import_fn(_args(resource, component))

    # id and query are not sent
    assert resource.created == [((ENDPOINT_ID, {
      'name': 'X-Id',
      'is_deterministic': False,
      'is_required': True,
      'endpoint_id': ENDPOINT_ID,
      'project_id': PROJECT_ID,
    }), {})]

  @pytest.mark.parametrize('import_fn', [import_header_name, import_query_param_name, import_response_header_name])
  def test_it_defaults_flags(self, import_fn):
    resource = FakeResource()

    import_fn(_args(resource, {'name': 'limit'}))

    assert _created_payloads(resource) == [{
      'name': 'limit',
      'is_deterministic': True,
      'is_required': False,
      'endpoint_id': ENDPOINT_ID,
      'project_id': PROJECT_ID,
    }]

  @pytest.mark.parametrize('import_fn', [import_header_name, import_query_param_name, import_response_header_name])
  def test_it_raises_on_error(self, import_fn):
    with pytest.raises(requests.HTTPError):
      import_fn(_args(FakeResource([422]), {'name': 'limit'}))


@pytest.mark.parametrize('import_fn, parent_key', [
  (import_body_param_name, 'body_param_name_id'),
  (import_response_param_name, 'response_param_name_id'),
])
class TestImportParamNames():

  def test_it_maps_parent_ids_to_created_ids(self, import_fn, parent_key):
    resource = FakeResource(first_id=900)
    parents = {}
    pet = {'name': 'pet', 'query': 'pet', 'inferred_type': 'Hash', 'id': 1, parent_key: None, 'is_required': True}
    tags = {'name': 'tags', 'query': 'pet.tags', 'inferred_type': 'Array', 'id': 2, parent_key: 1}
    tag = {'name': 'tagsElement', 'query': 'pet.tags[*]', 'inferred_type': 'String', 'id': 3, parent_key: 2, 'is_deterministic': False}

    for component in [pet, tags, tag]:
      import_fn(_args(resource, component, parents))

    assert _created_payloads(resource) == [
      {
        'name': 'pet', 'is_deterministic': True, 'is_required': True, 'inferred_type': 'Hash', 'query': 'pet',
        'endpoint_id': ENDPOINT_ID, 'project_id': PROJECT_ID, parent_key: None,
      },
      {
        'name': 'tags', 'is_deterministic': True, 'is_required': False, 'inferred_type': 'Array', 'query': 'pet.tags',
        'endpoint_id': ENDPOINT_ID, 'project_id': PROJECT_ID, parent_key: 900,
      },
      {
        'name': 'tagsElement', 'is_deterministic': False, 'is_required': False, 'inferred_type': 'String', 'query': 'pet.tags[*]',
        'endpoint_id': ENDPOINT_ID, 'project_id': PROJECT_ID, parent_key: 901,
      },
    ]
    assert parents == {1: 900, 2: 901, 3: 902}

  def test_it_requires_parent_to_be_imported_first(self, import_fn, parent_key):
    child = {'name': 'tags', 'query': 'pet.tags', 'id': 2, parent_key: 1}

    with pytest.raises(KeyError):
      import_fn(_args(FakeResource(), child, {}))

  def test_it_raises_on_error_without_recording_parent(self, import_fn, parent_key):
    parents = {}

    with pytest.raises(requests.HTTPError):
      import_fn(_args(FakeResource([422]), {'name': 'pet', 'id': 1}, parents))

    assert parents == {}


class TestImportComponentNames():

  def test_it_imports_each_component_type(self):
    resources = _resources()
    endpoint = _endpoint(
      '/pets',
      header_names=[{'name': 'X-Id'}],
      body_param_names=[{'name': 'name', 'query': 'name', 'id': 1, 'body_param_name_id': None}],
      query_param_names=[{'name': 'limit'}],
      response_header_names=[{'name': 'X-Rate'}],
      response_param_names=[{'name': 'id', 'query': 'id', 'id': 1, 'response_param_name_id': None}],
    )

    import_component_names(PROJECT_ID, ENDPOINT_ID, endpoint, resources)

    assert resources['endpoint'].created == []
    for name, created_name in [
      ('header_name', 'X-Id'), ('body_param_name', 'name'), ('query_param_name', 'limit'),
      ('response_header_name', 'X-Rate'), ('response_param_name', 'id'),
    ]:
      payloads = _created_payloads(resources[name])
      assert [p['name'] for p in payloads] == [created_name]
      assert resources[name].created[0][0][0] == ENDPOINT_ID

  def test_it_keeps_parents_separate_per_component_type(self):
    resources = _resources()
    endpoint = _endpoint(
      '/pets',
      body_param_names=[
        {'name': 'pet', 'query': 'pet', 'id': 1, 'body_param_name_id': None},
        {'name': 'name', 'query': 'pet.name', 'id': 2, 'body_param_name_id': 1},
      ],
      # Same local ids as the body params, mapped to response param server ids
      response_param_names=[
        {'name': 'pet', 'query': 'pet', 'id': 1, 'response_param_name_id': None},
        {'name': 'name', 'query': 'pet.name', 'id': 2, 'response_param_name_id': 1},
      ],
    )

    import_component_names(PROJECT_ID, ENDPOINT_ID, endpoint, resources)

    assert [p['body_param_name_id'] for p in _created_payloads(resources['body_param_name'])] == [None, 300]
    assert [p['response_param_name_id'] for p in _created_payloads(resources['response_param_name'])] == [None, 600]

  def test_it_skips_missing_component_types(self):
    resources = _resources()

    import_component_names(PROJECT_ID, ENDPOINT_ID, _endpoint('/pets'), resources)

    assert all(resource.created == [] for resource in resources.values())

  def test_it_stops_at_first_error(self):
    resources = _resources(header_name=FakeResource([422]))
    endpoint = _endpoint('/pets', header_names=[{'name': 'A'}, {'name': 'B'}], query_param_names=[{'name': 'limit'}])

    with pytest.raises(requests.HTTPError):
      import_component_names(PROJECT_ID, ENDPOINT_ID, endpoint, resources)

    assert [p['name'] for p in _created_payloads(resources['header_name'])] == ['A']
    assert resources['query_param_name'].created == []


class TestCleanupEndpoint():

  def test_it_destroys_endpoint(self):
    resource = FakeResource()

    cleanup_endpoint(PROJECT_ID, ENDPOINT_ID, resource)

    assert resource.destroyed == [(ENDPOINT_ID, {'project_id': PROJECT_ID})]

  def test_it_raises_on_error(self):
    with pytest.raises(requests.HTTPError):
      cleanup_endpoint(PROJECT_ID, ENDPOINT_ID, FakeResource(destroy_status=500))


class TestImportEndpoints():

  def test_it_imports_endpoints_and_components(self):
    resources = _resources(endpoint=FakeResource(first_id=10))
    handled = []
    context = _context([
      _endpoint('/pets', header_names=[{'name': 'X-Id'}]),
      _endpoint('/users', header_names=[{'name': 'X-User'}]),
    ], resources)
    context.with_endpoint_handler(lambda endpoint: handled.append(endpoint['path']))

    import_endpoints(context)

    assert handled == ['/pets', '/users']
    assert [kwargs['path'] for _, kwargs in resources['endpoint'].created] == ['/pets', '/users']
    assert [(args[0], args[1]['name']) for args, _ in resources['header_name'].created] == [(10, 'X-Id'), (11, 'X-User')]
    assert resources['endpoint'].destroyed == []

  def test_it_skips_components_of_existing_endpoint(self):
    resources = _resources(endpoint=FakeResource([409, 201], first_id=10))
    context = _context([
      _endpoint('/pets', header_names=[{'name': 'X-Id'}]),
      _endpoint('/users', header_names=[{'name': 'X-User'}]),
    ], resources)

    import_endpoints(context)

    # The existing endpoint's components are not synced; the next endpoint still imports
    assert [(args[0], args[1]['name']) for args, _ in resources['header_name'].created] == [(10, 'X-User')]

  def test_it_stops_when_endpoint_create_fails(self, capsys):
    resources = _resources(endpoint=FakeResource([500, 201]))
    context = _context([_endpoint('/pets'), _endpoint('/users')], resources)

    import_endpoints(context)

    # Remaining endpoints are not imported
    assert [kwargs['path'] for _, kwargs in resources['endpoint'].created] == ['/pets']
    err = capsys.readouterr().err
    assert 'Failed to import endpoint: GET /pets' in err
    assert 'Error 500 Reason' in err

  def test_it_cleans_up_when_component_create_fails(self, capsys):
    resources = _resources(header_name=FakeResource([422]))
    context = _context([
      _endpoint('/pets', header_names=[{'name': 'X-Id'}]),
      _endpoint('/users'),
    ], resources)

    import_endpoints(context)

    assert resources['endpoint'].destroyed == [(ENDPOINT_ID, {'project_id': PROJECT_ID})]
    # Remaining endpoints are not imported
    assert [kwargs['path'] for _, kwargs in resources['endpoint'].created] == ['/pets']
    captured = capsys.readouterr()
    assert 'Cleaning up partial import...' in captured.out
    assert 'Failed to import endpoint: GET /pets' in captured.err
    assert 'Error 422 Reason' in captured.err

  def test_it_reports_failed_cleanup(self, capsys):
    resources = _resources(
      endpoint=FakeResource(first_id=ENDPOINT_ID, destroy_status=500),
      header_name=FakeResource([422]),
    )
    context = _context([_endpoint('/pets', header_names=[{'name': 'X-Id'}])], resources)

    import_endpoints(context)

    err = capsys.readouterr().err
    assert f"Failed to delete endpoint: GET /pets, id {ENDPOINT_ID}" in err
    assert 'Error 500 Reason' in err

  def test_it_raises_non_http_errors(self):
    resources = _resources(endpoint=ExplodingResource())

    with pytest.raises(ValueError):
      import_endpoints(_context([_endpoint('/pets')], resources))

  def test_it_raises_non_http_component_errors_without_cleanup(self):
    resources = _resources(header_name=ExplodingResource())
    context = _context([_endpoint('/pets', header_names=[{'name': 'X-Id'}])], resources)

    with pytest.raises(ValueError):
      import_endpoints(context)

    assert resources['endpoint'].destroyed == []

  def test_it_raises_non_http_cleanup_errors(self, capsys):
    resources = _resources(endpoint=ExplodingDestroyResource(first_id=ENDPOINT_ID), header_name=FakeResource([422]))
    context = _context([_endpoint('/pets', header_names=[{'name': 'X-Id'}])], resources)

    with pytest.raises(ValueError):
      import_endpoints(context)

    # The component error is reported before cleanup is attempted
    assert 'Failed to import endpoint: GET /pets' in capsys.readouterr().err


class TestErrorHandler():

  def test_it_prints_only_response_without_message(self, capsys):
    error = requests.HTTPError(response=_response(500, {'error': 'oops'}))

    error_handler(error)

    assert capsys.readouterr().err == '{"error": "oops"}\nError 500 Reason\n'


@pytest.mark.openapi
class TestImportFromSpec():
  SPEC = {
    'openapi': '3.0.0',
    'info': {'title': 'test', 'version': '1.0.0'},
    'servers': [{'url': 'https://petstore.swagger.io/v1'}],
    'paths': {
      '/pets': {
        'post': {
          'parameters': [
            {'name': 'X-Id', 'in': 'header', 'required': True, 'schema': {'type': 'string'}},
            {'name': 'limit', 'in': 'query', 'schema': {'type': 'integer'}},
          ],
          'requestBody': {'content': {'application/json': {'schema': {
            'type': 'object',
            'required': ['name'],
            'properties': {'name': {'type': 'string'}, 'tags': {'type': 'array', 'items': {'type': 'string'}}},
          }}}},
          'responses': {'200': {
            'description': 'ok',
            'headers': {'X-Rate': {'schema': {'type': 'integer'}}},
            'content': {'application/json': {'schema': {
              'type': 'object',
              'properties': {'owner': {'type': 'object', 'properties': {'id': {'type': 'integer'}}}},
            }}},
          }},
        },
      },
    },
  }

  def test_it_imports_adapted_endpoint(self, tmp_path):
    spec_path = tmp_path / 'spec.yaml'
    spec_path.write_text(yaml.safe_dump(self.SPEC))
    resources = _resources()
    context = EndpointsImportContext().with_project(PROJECT_ID).with_source(str(spec_path), 'openapi')
    context.resources = resources

    import_endpoints(context)

    assert resources['endpoint'].created == [((), {
      'host': 'petstore.swagger.io',
      'method': 'POST',
      'path_segments': '[{"name": "v1", "type": "static"}, {"name": "pets", "type": "static"}]',
      'path': '/v1/pets',
      'port': '443',
      'project_id': PROJECT_ID,
    })]
    common = {'endpoint_id': ENDPOINT_ID, 'project_id': PROJECT_ID}
    assert _created_payloads(resources['header_name']) == [
      {'name': 'X-Id', 'is_deterministic': True, 'is_required': True, **common},
    ]
    assert _created_payloads(resources['query_param_name']) == [
      {'name': 'limit', 'is_deterministic': True, 'is_required': False, **common},
    ]
    assert _created_payloads(resources['body_param_name']) == [
      {
        'name': 'name', 'is_deterministic': True, 'is_required': True, 'inferred_type': 'String', 'query': 'name',
        'body_param_name_id': None, **common,
      },
      {
        'name': 'tags', 'is_deterministic': True, 'is_required': False, 'inferred_type': 'Array', 'query': 'tags',
        'body_param_name_id': None, **common,
      },
      {
        'name': 'tagsElement', 'is_deterministic': True, 'is_required': False, 'inferred_type': 'String', 'query': 'tags[*]',
        'body_param_name_id': 301, **common,
      },
    ]
    assert _created_payloads(resources['response_header_name']) == [
      {'name': 'X-Rate', 'is_deterministic': True, 'is_required': False, **common},
    ]
    assert _created_payloads(resources['response_param_name']) == [
      {
        'name': 'owner', 'is_deterministic': True, 'is_required': False, 'inferred_type': 'Hash', 'query': 'owner',
        'response_param_name_id': None, **common,
      },
      {
        'name': 'id', 'is_deterministic': True, 'is_required': False, 'inferred_type': 'Integer', 'query': 'owner.id',
        'response_param_name_id': 600, **common,
      },
    ]
