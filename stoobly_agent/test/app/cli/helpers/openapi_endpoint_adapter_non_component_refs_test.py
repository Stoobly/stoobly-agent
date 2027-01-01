import json
from pathlib import Path
from typing import Dict, List

import pytest
import re

from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import (
  OpenApiEndpointAdapter,
  compute_openapi_endpoint_id,
  compute_openapi_service_id,
)

_PETSTORE_REF_SID = compute_openapi_service_id("petstore.swagger.io", "80")
_PETSTORE_REF_EID_POST_V1 = compute_openapi_endpoint_id(_PETSTORE_REF_SID, "/v1/pets", "POST")

_OK = {'200': {'description': 'Success'}}
_PET = {
  'type': 'object',
  'required': ['name'],
  'properties': {'name': {'type': 'string'}, 'tag': {'type': 'string'}},
}


def _spec(paths: Dict, components: Dict = None) -> Dict:
  spec = {'openapi': '3.0.0', 'info': {'title': 'Test', 'version': '1.0.0'}, 'paths': paths}
  if components:
    spec['components'] = components
  return spec


def _write_body_spec(tmp_path: Path, schema: Dict, **sections: Dict) -> Path:
  """Write a request with a schema pointer and a literal $ref in example data."""
  media = {'example': {'$ref': '#/data/1'}, 'schema': schema}
  spec = _spec({'/pets': {'post': {
    'requestBody': {'content': {'application/json': media}},
    'responses': _OK,
  }}})
  spec.update({
    'x-schemas': {}, 'x-l': [_PET], 'x-s': {'a': 5}, 'x-text': 'abc',
    'x-alias': {'$ref': '#/x-l/0'}, 'x-broken': {'$ref': '#/x-l/foo'},
  })
  spec.update(sections)
  path = tmp_path / 'spec.json'
  path.write_text(json.dumps(spec))
  return path


def _summarize(params: List[dict], parent_key: str) -> List[tuple]:
  return [(p['id'], p['name'], p['query'], p['inferred_type'], p['is_required'], p[parent_key]) for p in params]


@pytest.mark.openapi
class TestOpenApiEndpointAdapterNonComponentReferences():
  """Test cases for non-component references (e.g., #/paths/... instead of #/components/...)"""

  @pytest.fixture(scope='class')
  @classmethod
  def mock_data_directory_path(cls):
    return Path(__file__).parent.parent.parent.parent / 'mock_data'

  @pytest.fixture(scope='class')
  @classmethod
  def open_api_endpoint_adapter(cls):
    return OpenApiEndpointAdapter()

  @pytest.fixture(scope='class')
  @classmethod
  def non_component_ref_spec_path(cls, mock_data_directory_path):
    path = mock_data_directory_path / "petstore-non-component-refs.yaml"
    return path

  @pytest.fixture(scope='class')
  @classmethod
  def expected_post_pets_with_path_ref(cls) -> Dict:
    return {
      'id': _PETSTORE_REF_EID_POST_V1,
      'service_id': _PETSTORE_REF_SID,
      'method': 'POST',
      'host': 'petstore.swagger.io',
      'port': '80',
      'match_pattern': '/v1/pets',
      'path': '/v1/pets',
      'body_param_names': [
        {
          'body_param_name_id': None,
          'endpoint_id': _PETSTORE_REF_EID_POST_V1,
          'id': 1,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': True,
          'name': 'name',
          'query': 'name',
          'values': ['']
        },
        {
          'body_param_name_id': None,
          'endpoint_id': _PETSTORE_REF_EID_POST_V1,
          'id': 2,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': False,
          'name': 'tag',
          'query': 'tag'
        },
      ],
      'query_param_names': [
        {
          'endpoint_id': _PETSTORE_REF_EID_POST_V1,
          'id': 1,
          'inferred_type': 'Integer',
          'is_deterministic': True,
          'is_required': False,
          'name': 'limit',
          'query': 'limit',
          'query_param_name_id': None,
        },
      ],
      'path_segment_names': [
        {
          'name': 'v1',
          'type': 'static',
        },
        {
          'name': 'pets',
          'type': 'static',
        },
      ],
    }

  def test_adapt_from_file_with_non_component_refs(self, open_api_endpoint_adapter, non_component_ref_spec_path, expected_post_pets_with_path_ref):
    """Test that non-component references like #/paths/.../parameters/0 are resolved correctly"""
    endpoints = open_api_endpoint_adapter.adapt_from_file(non_component_ref_spec_path)

    assert len(endpoints) == 2
    assert endpoints[0] == expected_post_pets_with_path_ref

  # Plain dict specs are passed to adapt() as is, so the adapter resolves every $ref itself

  def test_dereference_json_pointer_with_escaped_slash(self, open_api_endpoint_adapter):
    """Test that JSON pointer escaping (~1 for /) works correctly"""
    spec = _spec({
      '/users/{id}': {
        'get': {
          'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'string'}}],
          'responses': _OK,
        },
      },
      '/accounts/{id}': {
        'get': {
          'parameters': [{'$ref': '#/paths/~1users~1{id}/get/parameters/0'}],
          'responses': _OK,
        },
      },
    })

    endpoints = open_api_endpoint_adapter.adapt(spec)

    assert endpoints[1]['path'] == '/accounts/{id}'
    assert endpoints[1]['aliases'] == [{'id': 1, 'name': '{id}'}]

  def test_dereference_json_pointer_with_array_index(self, open_api_endpoint_adapter):
    """Test that a numeric JSON pointer token indexes into a list"""
    spec = _spec({
      '/items': {
        'get': {
          'parameters': [
            {'name': 'first', 'in': 'query', 'schema': {'type': 'string'}},
            {'name': 'second', 'in': 'query', 'schema': {'type': 'integer'}},
          ],
          'responses': _OK,
        },
      },
      '/products': {
        'get': {
          'parameters': [{'$ref': '#/paths/~1items/get/parameters/1'}],
          'responses': _OK,
        },
      },
    })

    endpoints = open_api_endpoint_adapter.adapt(spec)

    params = _summarize(endpoints[1]['query_param_names'], 'query_param_name_id')
    assert params == [(1, 'second', 'second', 'Integer', False, None)]

  def test_dereference_external_reference_raises_error_in_strict_mode(self):
    """Test that external references raise a ValueError in strict mode"""
    spec = _spec({
      '/pets': {
        'post': {
          'requestBody': {'content': {'application/json': {'schema': {
            'type': 'object',
            'properties': {'owner': {'$ref': 'external-file.yaml#/components/schemas/Owner'}},
          }}}},
          'responses': _OK,
        },
      },
    })

    adapter = OpenApiEndpointAdapter(strict_refs=True)

    with pytest.raises(ValueError, match='External references are not supported'):
      adapter.adapt(spec)

  def test_dereference_external_reference_returns_placeholder_in_lenient_mode(self):
    """Test that external references become an object placeholder in lenient mode (default)"""
    spec = _spec({
      '/pets': {
        'post': {
          'requestBody': {'content': {'application/json': {'schema': {
            'type': 'object',
            'properties': {'owner': {'$ref': 'external-file.yaml#/components/schemas/Owner'}},
          }}}},
          'responses': _OK,
        },
      },
    })

    endpoints = OpenApiEndpointAdapter(strict_refs=False).adapt(spec)

    params = _summarize(endpoints[0]['body_param_names'], 'body_param_name_id')
    assert params == [(1, 'owner', 'owner', 'Hash', False, None)]

  def test_dereference_nonexistent_path_raises_error(self, open_api_endpoint_adapter):
    """Test that referencing a non-existent path raises a ValueError"""
    spec = _spec({
      '/users': {
        'get': {
          'parameters': [{'$ref': '#/paths/~1products/get/parameters/0'}],
          'responses': _OK,
        },
      },
    })

    with pytest.raises(ValueError, match=re.escape('Could not resolve reference path "#/paths/~1products/get/parameters/0"')):
      open_api_endpoint_adapter.adapt(spec)

  def test_dereference_recursive_refs(self, open_api_endpoint_adapter):
    """Test that recursive references (ref within ref) are resolved correctly"""
    spec = _spec({
      '/pets': {
        'get': {
          'responses': {'200': {'description': 'Success', 'content': {'application/json': {
            'schema': {'$ref': '#/components/schemas/Pet'},
          }}}},
        },
      },
      '/animals': {
        'get': {
          'responses': {'200': {'description': 'Success', 'content': {'application/json': {
            'schema': {'$ref': '#/paths/~1pets/get/responses/200/content/application~1json/schema'},
          }}}},
        },
      },
    }, {'schemas': {'Pet': _PET}})

    endpoints = open_api_endpoint_adapter.adapt(spec)

    params = _summarize(endpoints[1]['response_param_names'], 'response_param_name_id')
    assert params == [
      (1, 'name', 'name', 'String', True, None),
      (2, 'tag', 'tag', 'String', False, None),
    ]

  def test_dereference_non_component_ref_without_spec_raises_error(self, open_api_endpoint_adapter):
    """Test that a non-component ref cannot be resolved without a spec"""
    # adapt() always stores the spec first, so call the resolver directly
    # to cover its guard against a missing spec.
    dereference = getattr(open_api_endpoint_adapter, '_OpenApiEndpointAdapter__dereference')

    with pytest.raises(ValueError, match=re.escape(
      'Non-component reference requires spec parameter: #/paths/~1pets/get/parameters/0'
    )):
      dereference({}, '#/paths/~1pets/get/parameters/0')

  def test_dereference_ref_with_out_of_range_index_raises_error(self, open_api_endpoint_adapter):
    """Test that a ref index past the end of a list raises an error"""
    spec = _spec({
      '/pets': {
        'get': {
          'parameters': [{'$ref': '#/paths/~1pets/get/parameters/99'}],
          'responses': _OK,
        }
      }
    })

    with pytest.raises(ValueError, match=re.escape(
      'Could not resolve reference path "#/paths/~1pets/get/parameters/99" at "99"'
    )):
      open_api_endpoint_adapter.adapt(spec)

  def test_dereference_ref_with_non_index_segment_into_list_raises_error(self, open_api_endpoint_adapter):
    """Test that a named segment into a list raises an error"""
    spec = _spec({
      '/pets': {
        'get': {
          'parameters': [{'$ref': '#/paths/~1pets/get/parameters/foo'}],
          'responses': _OK,
        }
      }
    })

    with pytest.raises(ValueError, match=re.escape(
      'Could not resolve reference path "#/paths/~1pets/get/parameters/foo" at "foo"'
    )):
      open_api_endpoint_adapter.adapt(spec)

  def test_dereference_ref_through_non_container_raises_error(self, open_api_endpoint_adapter):
    """Test that a ref traversing through a scalar value raises an error"""
    spec = _spec({
      '/pets': {
        'get': {
          'parameters': [{'$ref': '#/x-count/value'}],
          'responses': _OK,
        }
      }
    })
    spec['x-count'] = 3

    with pytest.raises(ValueError, match=re.escape(
      'Could not navigate reference "#/x-count/value" at "value"'
    )):
      open_api_endpoint_adapter.adapt(spec)

  @pytest.mark.parametrize('from_file', [False, True], ids=['dict', 'file'])
  @pytest.mark.parametrize('reference,failed_part', [
    ('#/paths/~1pets/get/parameters/99', '99'),
    ('#/paths/~1pets/get/parameters/foo', 'foo'),
    ('#/x-count/value', 'value'),
    ('#/x-note/1', '1'),
    ('#/x-note/text', 'text'),
    ('#/x-list/²', '²'),
  ])
  def test_invalid_reference_reports_reference_and_failed_part(
      self, open_api_endpoint_adapter, tmp_path, from_file, reference, failed_part):
    """Invalid references name the reference and the segment that failed."""
    spec = _spec({
      '/pets': {
        'get': {
          'parameters': [{'$ref': reference}],
          'responses': _OK,
        },
      },
    })
    spec.update({'x-count': 3, 'x-note': 'abc', 'x-list': []})

    with pytest.raises(ValueError) as exc_info:
      if from_file:
        path = tmp_path / 'spec.json'
        path.write_text(json.dumps(spec))
        open_api_endpoint_adapter.adapt_from_file(path)
      else:
        open_api_endpoint_adapter.adapt(spec)

    message = str(exc_info.value)
    assert f'"{reference}"' in message
    assert f'at "{failed_part}"' in message
    assert 'openapi' not in message

  @pytest.mark.parametrize('from_file', [False, True], ids=['dict', 'file'])
  def test_numeric_and_encoded_keys_resolve_to_parameters(
      self, open_api_endpoint_adapter, tmp_path, from_file):
    """Numeric object keys and percent-encoded keys still resolve from files."""
    parameter = {'name': 'limit', 'in': 'query', 'schema': {'type': 'integer'}}
    reference = '#/x-map/0' if not from_file else '#/x-map/a%20b'
    spec = _spec({
      '/pets': {
        'get': {
          'parameters': [{'$ref': reference}],
          'responses': _OK,
        },
      },
    })
    spec['x-map'] = {'0': parameter, 'a b': parameter}

    if from_file:
      path = tmp_path / 'spec.json'
      path.write_text(json.dumps(spec))
      endpoints = open_api_endpoint_adapter.adapt_from_file(path)
    else:
      endpoints = open_api_endpoint_adapter.adapt(spec)

    assert [p['name'] for p in endpoints[0]['query_param_names']] == ['limit']

  @pytest.mark.parametrize('reference', ['#/x-l/0', '#/x-alias'])
  def test_request_body_schema_at_list_index(
      self, open_api_endpoint_adapter: OpenApiEndpointAdapter, tmp_path: Path,
      reference: str) -> None:
    """Direct and chained references resolve without interpreting example data."""
    path = _write_body_spec(tmp_path, {'$ref': reference})

    endpoints = open_api_endpoint_adapter.adapt_from_file(path)

    assert [p['name'] for p in endpoints[0]['body_param_names']] == ['name', 'tag']

  @pytest.mark.parametrize('schema,reference,failed_part', [
    ({'$ref': '#/x-schemas/Nope'}, '#/x-schemas/Nope', 'Nope'),
    ({'$ref': '#/x-l/foo'}, '#/x-l/foo', 'foo'),
    ({'$ref': '#/x-s/a/b'}, '#/x-s/a/b', 'b'),
    ({'$ref': '#/x-text/0'}, '#/x-text/0', '0'),
    ({'$ref': '#/x-broken'}, '#/x-l/foo', 'foo'),
    ({'type': 'object', 'properties': {'child': {'$ref': '#/x-s/a/b'}}},
     '#/x-s/a/b', 'b'),
    ({'type': 'array', 'items': {'$ref': '#/x-l/foo'}}, '#/x-l/foo', 'foo'),
    ({'allOf': [{'$ref': '#/x-s/a/b'}]}, '#/x-s/a/b', 'b'),
    ({'type': 'object', 'additionalProperties': {'$ref': '#/x-broken'}},
     '#/x-l/foo', 'foo'),
  ])
  def test_invalid_request_body_schema_reference(
      self, open_api_endpoint_adapter: OpenApiEndpointAdapter, tmp_path: Path,
      schema: Dict, reference: str, failed_part: str) -> None:
    """Report the failing pointer even with unrelated example and extension data."""
    path = _write_body_spec(tmp_path, schema)

    with pytest.raises(ValueError) as exc_info:
      open_api_endpoint_adapter.adapt_from_file(path)

    assert str(exc_info.value) == (
      f'Could not resolve reference path "{reference}" at "{failed_part}"'
    )

  def test_component_schema_error_ignores_example(
      self, open_api_endpoint_adapter: OpenApiEndpointAdapter, tmp_path: Path) -> None:
    """Component validation can fail while loading, before adaptation starts."""
    parent = {'type': 'object', 'properties': {'child': {'$ref': '#/x-s/a/b'}}}
    path = _write_body_spec(
      tmp_path, {'$ref': '#/components/schemas/Parent'},
      components={'schemas': {'Parent': parent}},
    )

    with pytest.raises(ValueError) as exc_info:
      open_api_endpoint_adapter.adapt_from_file(path)

    assert str(exc_info.value) == 'Could not resolve reference path "#/x-s/a/b" at "b"'

  def test_unrelated_adaptation_error_ignores_example(
      self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Preserve unrelated errors even with broken-looking example data."""
    def fail_adaptation(spec: object) -> None:
      raise ValueError('unrelated error')

    adapter = OpenApiEndpointAdapter()
    monkeypatch.setattr(adapter, 'adapt', fail_adaptation)
    path = _write_body_spec(tmp_path, {'type': 'object'})
    with pytest.raises(ValueError, match='^unrelated error$'):
      adapter.adapt_from_file(path)

  def test_unrelated_adaptation_error_preserves_loading_error(
      self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A failed diagnostic walk must not mask the original validation error."""
    from unittest.mock import Mock

    adapter = OpenApiEndpointAdapter()
    monkeypatch.setattr(
      'openapi_core.OpenAPI.from_dict', Mock(side_effect=ValueError('loading failed'))
    )
    monkeypatch.setattr(adapter, 'adapt', Mock(side_effect=ValueError('unrelated')))
    path = tmp_path / 'spec.json'
    path.write_text(json.dumps(_spec({})))

    with pytest.raises(ValueError, match='^loading failed$'):
      adapter.adapt_from_file(path)

  def test_missing_parameter_does_not_blame_response_example(
      self, open_api_endpoint_adapter, tmp_path: Path) -> None:
    """A literal $ref in example data is unrelated to a missing parameter."""
    example = {'$ref': '#/data/1'}
    spec = _spec({'/pets': {'get': {
      'parameters': [{'$ref': '#/components/parameters/Nope'}],
      'responses': {'200': {
        'description': 'Success',
        'content': {'application/json': {'example': example}},
      }},
    }}}, components={'parameters': {}})
    path = tmp_path / 'spec.json'
    path.write_text(json.dumps(spec))

    with pytest.raises(ValueError) as exc_info:
      open_api_endpoint_adapter.adapt_from_file(path)

    assert str(exc_info.value) == (
      'Could not resolve reference path "#/components/parameters/Nope" at "Nope"'
    )

  def test_missing_openapi_version_preserves_spec_error(
      self, open_api_endpoint_adapter: OpenApiEndpointAdapter, tmp_path: Path) -> None:
    """Keep OpenAPI's error when no validator can be selected."""
    from openapi_core.exceptions import SpecError

    spec = _spec({})
    del spec['openapi']
    path = tmp_path / 'spec.json'
    path.write_text(json.dumps(spec))

    with pytest.raises(SpecError, match='spec not detected'):
      open_api_endpoint_adapter.adapt_from_file(path)

  def test_adapt_from_file_preserves_unrelated_loading_errors(
      self, open_api_endpoint_adapter, tmp_path):
    """Loading errors unrelated to local references keep their original type."""
    from openapi_spec_validator.validation.exceptions import OpenAPIValidationError

    spec = _spec({})
    del spec['info']['version']
    path = tmp_path / 'spec.json'
    path.write_text(json.dumps(spec))

    with pytest.raises(OpenAPIValidationError, match="'version' is a required property"):
      open_api_endpoint_adapter.adapt_from_file(path)
