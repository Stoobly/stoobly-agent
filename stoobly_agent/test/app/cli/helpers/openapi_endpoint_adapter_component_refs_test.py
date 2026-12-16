from typing import Dict, List

import pytest

from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import OpenApiEndpointAdapter

_OK = {'200': {'description': 'Success'}}
_PET = {
  'type': 'object',
  'required': ['name'],
  'properties': {'name': {'type': 'string'}, 'tag': {'type': 'string'}},
}


def _spec(operation: Dict, components: Dict) -> Dict:
  return {
    'openapi': '3.0.0',
    'info': {'title': 'Test', 'version': '1.0.0'},
    'paths': {'/pets': {'post': {'responses': _OK, **operation}}},
    'components': components,
  }


def _body(ref: str) -> Dict:
  return {'requestBody': {'content': {'application/json': {'schema': {'$ref': ref}}}}}


def _summarize(params: List[dict], parent_key: str) -> List[tuple]:
  return [(p['id'], p['name'], p['query'], p['inferred_type'], p['is_required'], p[parent_key]) for p in params]


# Plain dict specs are passed to adapt() as is, so the adapter resolves every #/components/... $ref itself
@pytest.mark.openapi
class TestOpenApiEndpointAdapterComponentReferences():
  @pytest.fixture(scope='class')
  @classmethod
  def open_api_endpoint_adapter(cls):
    return OpenApiEndpointAdapter()

  def test_schema_component_reference(self, open_api_endpoint_adapter):
    spec = _spec(_body('#/components/schemas/Pet'), {'schemas': {'Pet': _PET}})

    endpoints = open_api_endpoint_adapter.adapt(spec)

    params = _summarize(endpoints[0]['body_param_names'], 'body_param_name_id')
    assert params == [
      (1, 'name', 'name', 'String', True, None),
      (2, 'tag', 'tag', 'String', False, None),
    ]

  def test_component_reference_to_another_component(self, open_api_endpoint_adapter):
    spec = _spec(
      _body('#/components/schemas/PetAlias'),
      {'schemas': {'Pet': _PET, 'PetAlias': {'$ref': '#/components/schemas/Pet'}}},
    )

    endpoints = open_api_endpoint_adapter.adapt(spec)

    params = _summarize(endpoints[0]['body_param_names'], 'body_param_name_id')
    assert params == [
      (1, 'name', 'name', 'String', True, None),
      (2, 'tag', 'tag', 'String', False, None),
    ]

  def test_nested_property_component_reference(self, open_api_endpoint_adapter):
    owner = {'type': 'object', 'properties': {'pet': {'$ref': '#/components/schemas/Pet'}}}
    spec = _spec(_body('#/components/schemas/Owner'), {'schemas': {'Pet': _PET, 'Owner': owner}})

    endpoints = open_api_endpoint_adapter.adapt(spec)

    params = _summarize(endpoints[0]['body_param_names'], 'body_param_name_id')
    assert params == [
      (1, 'pet', 'pet', 'Hash', False, None),
      (2, 'name', 'pet.name', 'String', True, 1),
      (3, 'tag', 'pet.tag', 'String', False, 1),
    ]

  def test_parameter_component_references(self, open_api_endpoint_adapter):
    spec = _spec(
      {'parameters': [{'$ref': '#/components/parameters/Limit'}, {'$ref': '#/components/parameters/Trace'}]},
      {'parameters': {
        'Limit': {'name': 'limit', 'in': 'query', 'required': True, 'schema': {'type': 'integer'}},
        'Trace': {'name': 'X-Trace', 'in': 'header', 'example': 'abc'},
      }},
    )

    endpoint = open_api_endpoint_adapter.adapt(spec)[0]

    assert _summarize(endpoint['query_param_names'], 'query_param_name_id') == [
      (1, 'limit', 'limit', 'Integer', True, None),
    ]
    assert endpoint['query_param_names'][0]['values'] == [0]
    assert endpoint['header_names'] == [
      {'id': 1, 'is_deterministic': True, 'is_required': False, 'name': 'X-Trace', 'values': ['abc']},
    ]

  def test_response_header_component_reference(self, open_api_endpoint_adapter):
    responses = {'200': {'description': 'Success', 'headers': {'X-Rate': {'$ref': '#/components/headers/Rate'}}}}
    spec = _spec(
      {'responses': responses},
      {'headers': {'Rate': {'required': True, 'schema': {'type': 'integer'}, 'example': 10}}},
    )

    endpoint = open_api_endpoint_adapter.adapt(spec)[0]

    assert endpoint['response_header_names'] == [
      {'is_deterministic': True, 'is_required': True, 'name': 'X-Rate', 'values': ['10']},
    ]

  def test_missing_component_raises_error(self, open_api_endpoint_adapter):
    spec = _spec(_body('#/components/schemas/Missing'), {'schemas': {'Pet': _PET}})

    with pytest.raises(ValueError, match='Component "Missing" not found in "schemas"'):
      open_api_endpoint_adapter.adapt(spec)
