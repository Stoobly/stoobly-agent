import datetime
from pathlib import Path
from typing import List, Optional
from unittest.mock import patch

import pytest
import yaml

from openapi_spec_validator.validation.exceptions import OpenAPIValidationError
from stoobly_agent.app.cli.helpers import openapi_endpoint_adapter as _adapter_module
from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import OpenApiEndpointAdapter

_STRING = {'type': 'string'}
_PET = {
  'type': 'object',
  'required': ['name'],
  'properties': {'name': _STRING, 'tags': {'type': 'array', 'items': _STRING}},
}


def _object(properties: dict, **kwargs) -> dict:
  return {'type': 'object', 'properties': properties, **kwargs}


def _body(schema: dict) -> dict:
  return {'requestBody': {'content': {'application/json': {'schema': schema}}}}


def _adapt(
  tmp_path, operation: Optional[dict] = None, servers: Optional[list] = None, security_schemes: Optional[dict] = None,
  path_parameters: Optional[list] = None, schemas: Optional[dict] = None, path: str = '/pets',
  components: Optional[dict] = None,
) -> List[dict]:
  path_item = {'post': {'responses': {'200': {'description': 'ok'}}, **(operation or {})}}
  if path_parameters:
    path_item['parameters'] = path_parameters

  spec = {
    'openapi': '3.0.0',
    'info': {'title': 'test', 'version': '1.0.0'},
    'paths': {path: path_item},
    'components': {'schemas': {'Pet': _PET, **(schemas or {})}},
  }

  if servers:
    spec['servers'] = servers

  if security_schemes:
    spec['components']['securitySchemes'] = security_schemes

  spec['components'].update(components or {})

  spec_path = tmp_path / 'spec.yaml'
  spec_path.write_text(yaml.safe_dump(spec, sort_keys=False))

  return OpenApiEndpointAdapter().adapt_from_file(spec_path)


def _adapt_plain_dict(
  operation: dict, components: Optional[dict] = None, *, strict_refs: bool = False,
) -> dict:
  spec = {
    'openapi': '3.0.0',
    'info': {'title': 'test', 'version': '1.0.0'},
    'paths': {'/pets': {'get': operation}},
  }

  if components:
    spec['components'] = components

  return OpenApiEndpointAdapter(strict_refs=strict_refs).adapt(spec)[0]


_COMPOSITE_HEADERS = {
  'X-Meta': {'schema': {'type': 'object'}, 'example': {'a': 1, 'b': False, 'c': None}},
  'X-Pairs': {'schema': {'type': 'object'}, 'explode': True, 'example': {'a': 1, 'b': 'x'}},
  'X-Tags': {'schema': {'type': 'array', 'items': {'type': 'string'}}, 'examples': {'two': {'value': ['x', 'y']}}},
  'X-Flag': {'schema': {'type': 'boolean'}, 'example': True},
  'X-Nested': {'schema': {'type': 'object'}, 'example': {'a': {'b': 1}, 'c': [1, 2]}},
}
_COMPOSITE_HEADER_VALUES = [['a,1,b,false,c,'], ['a=1,b=x'], ['x,y'], ['true'], ['a,{"b":1},c,[1,2]']]


def _summarize(params: List[dict], parent_key: str, include_required=True) -> List[tuple]:
  summary = []
  for param in params:
    item = (param['id'], param['name'], param['query'], param[parent_key])
    summary.append(item + (param['is_required'],) if include_required else item)

  return summary


def _body_params(tmp_path, schema: dict) -> List[tuple]:
  endpoints = _adapt(tmp_path, _body(schema))
  return _summarize(endpoints[0]['body_param_names'], 'body_param_name_id')


@pytest.mark.openapi
class TestOpenApiEndpointAdapterSchemaWalking():
  def test_named_tmp_property_is_not_anonymous(self, tmp_path: Path) -> None:
    """A literal schema property named tmp must retain its name and descendants."""
    schema = _object({'tmp': _object({'child': _STRING}, required=['child'])}, required=['tmp'])

    assert _body_params(tmp_path, schema) == [
      (1, 'tmp', 'tmp', None, True),
      (2, 'child', 'tmp.child', 1, True),
    ]

  def test_named_tmp_property_in_all_of_is_required(self, tmp_path: Path) -> None:
    """A required literal property in an allOf must not be mistaken for the root."""
    schema = {'allOf': [_object({'tmp': _STRING}), _object({}, required=['tmp'])]}

    assert _body_params(tmp_path, schema) == [(1, 'tmp', 'tmp', None, True)]

  def test_named_tmp_query_parameter_is_not_anonymous(self, tmp_path: Path) -> None:
    """A query parameter named tmp must be preserved with its required flag."""
    operation = {'parameters': [
      {'name': 'tmp', 'in': 'query', 'required': True, 'schema': _STRING},
    ]}

    endpoints = _adapt(tmp_path, operation)
    assert _summarize(endpoints[0]['query_param_names'], 'query_param_name_id') == [
      (1, 'tmp', 'tmp', None, True),
    ]

  def test_nested_object_params_reference_their_parent(self, tmp_path):
    params = _body_params(tmp_path, _object({'a': _STRING, 'b': _object({'c': _STRING})}))

    assert params == [
      (1, 'a', 'a', None, False),
      (2, 'b', 'b', None, False),
      (3, 'c', 'b.c', 2, False),
    ]

  def test_required_names_apply_to_the_properties_of_their_schema(self, tmp_path):
    schema = _object({'a': _STRING, 'b': _object({'c': _STRING}, required=['c'])}, required=['a'])

    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'a', 'a', None, True),
      (2, 'b', 'b', None, False),
      (3, 'c', 'b.c', 2, True),
    ]

  def test_optional_child_id_does_not_consume_parent_requirement(
    self, tmp_path: Path,
  ) -> None:
    """A child visited first keeps its own id optional."""
    schema = _object(
      {'child': _object({'id': _STRING}), 'id': _STRING},
      required=['id'],
    )

    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'child', 'child', None, False),
      (2, 'id', 'child.id', 1, False),
      (3, 'id', 'id', None, True),
    ]

  def test_root_array_params_are_queried_through_each_element(self, tmp_path):
    params = _body_params(tmp_path, {'type': 'array', 'items': {'$ref': '#/components/schemas/Pet'}})

    assert params == [
      (1, 'Element', '[*]', None, False),
      (2, 'name', '[*].name', 1, True),
      (3, 'tags', '[*].tags', 1, False),
      (4, 'tagsElement', '[*].tags[*]', 3, False),
    ]

  def test_array_of_arrays(self, tmp_path):
    schema = {'type': 'array', 'items': {'type': 'array', 'items': _object({'z': _STRING})}}

    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'Element', '[*]', None, False),
      (2, 'ElementElement', '[*][*]', 1, False),
      (3, 'z', '[*][*].z', 2, False),
    ]

  def test_root_all_of_merges_the_parts_into_one_level(self, tmp_path):
    schema = {'allOf': [{'$ref': '#/components/schemas/Pet'}, _object({'id': _STRING}, required=['id'])]}

    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'name', 'name', None, True),
      (2, 'tags', 'tags', None, False),
      (3, 'tagsElement', 'tags[*]', 2, False),
      (4, 'id', 'id', None, True),
    ]

  def test_nested_all_of_parts_are_children_of_the_declaring_property(self, tmp_path):
    schema = _object({
      'p': {'allOf': [{'$ref': '#/components/schemas/Pet'}, _object({'q': _STRING})]},
      'r': _STRING,
    })

    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'p', 'p', None, False),
      (2, 'name', 'p.name', 1, True),
      (3, 'tags', 'p.tags', 1, False),
      (4, 'tagsElement', 'p.tags[*]', 3, False),
      (5, 'q', 'p.q', 1, False),
      (6, 'r', 'r', None, False),
    ]

  def test_all_of_requirements_apply_only_to_the_composed_object(
    self, tmp_path: Path,
  ) -> None:
    """A later allOf part can require a property from an earlier part."""
    schema = _object({
      'owner': {
        'allOf': [
          _object({'child': _object({'id': _STRING}), 'id': _STRING}),
          {'allOf': [{'$ref': '#/components/schemas/IdentityRequirements'}]},
        ],
      },
      'pet': _object({'id': _STRING, 'tag': _STRING}),
    })
    schemas = {'IdentityRequirements': {'type': 'object', 'required': ['id', 'tag']}}

    params = _adapt(tmp_path, _body(schema), schemas=schemas)[0]['body_param_names']

    assert [(param['query'], param['is_required']) for param in params] == [
      ('owner', False),
      ('owner.child', False),
      ('owner.child.id', False),
      ('owner.id', True),
      ('pet', False),
      ('pet.id', False),
      ('pet.tag', False),
    ]

  @pytest.mark.parametrize(
    ('reference', 'strict_refs'),
    [
      ('#/components/schemas/Missing', False),
      ('external.yaml#/components/schemas/Owner', True),
    ],
    ids=['missing-local', 'strict-external'],
  )
  def test_skipped_all_of_references_stay_unresolved(
    self, reference: str, strict_refs: bool,
  ) -> None:
    """An object with properties takes precedence over its allOf branch."""
    schema = {'allOf': [_object({'id': _STRING}, allOf=[{'$ref': reference}])]}

    endpoint = _adapt_plain_dict(_body(schema), strict_refs=strict_refs)

    assert [param['query'] for param in endpoint['body_param_names']] == ['id']

  def test_external_all_of_reference_warns_once(
    self, caplog: pytest.LogCaptureFixture,
  ) -> None:
    """A visited external reference emits one lenient-mode warning."""
    reference = 'external.yaml#/components/schemas/Owner'
    schema = {'allOf': [_object({'id': _STRING}), {'$ref': reference}]}

    endpoint = _adapt_plain_dict(_body(schema))

    assert [param['query'] for param in endpoint['body_param_names']] == ['id']
    warnings = [
      record.getMessage() for record in caplog.records
      if record.name == OpenApiEndpointAdapter.__module__
    ]
    assert warnings == [
      f'External reference "{reference}" cannot be resolved. Using placeholder object.'
    ]

  def test_schema_with_items_but_no_array_type_is_walked_as_an_array(self, tmp_path):
    schema = _object({'a': {'items': _STRING}, 'b': _STRING})

    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'a', 'a', None, False),
      (2, 'aElement', 'a[*]', 1, False),
      (3, 'b', 'b', None, False),
    ]

  def test_response_params_are_walked_like_body_params(self, tmp_path):
    operation = {'responses': {'200': {'description': 'ok', 'content': {'application/json': {
      'schema': _object({'a': _STRING, 'b': _object({'c': _STRING})}),
    }}}}}

    endpoints = _adapt(tmp_path, operation)

    params = _summarize(endpoints[0]['response_param_names'], 'response_param_name_id', include_required=False)
    assert params == [
      (1, 'a', 'a', None),
      (2, 'b', 'b', None),
      (3, 'c', 'b.c', 2),
    ]

  def test_normalize_additional_properties_schema_path_bool(self):
    from jsonschema_path import SchemaPath

    from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import (
      _normalize_additional_properties,
    )

    assert _normalize_additional_properties(
      SchemaPath.from_dict({'additionalProperties': False})
    ) is False
    assert _normalize_additional_properties(
      SchemaPath.from_dict({'additionalProperties': True})
    ) is True

  def test_recursive_ref_at_anonymous_root_stops_without_wildcard(self):
    schemas = {
      'Node': {
        'allOf': [
          {'$ref': '#/components/schemas/Node'},
          _object({'id': _STRING}),
        ]
      }
    }

    endpoint = _adapt_plain_dict(
      _body({'$ref': '#/components/schemas/Node'}),
      components={'schemas': schemas},
    )
    params = _summarize(endpoint['body_param_names'], 'body_param_name_id')

    assert params == [(1, 'id', 'id', None, False)]

  def test_schema_without_type_items_or_all_of_is_treated_as_leaf(self, tmp_path):
    endpoints = _adapt(tmp_path, _body(_object({'payload': {}})))
    params = _summarize(endpoints[0]['body_param_names'], 'body_param_name_id')

    assert params == [(1, 'payload', 'payload', None, False)]
    assert 'body_param_names' not in _adapt(tmp_path, _body({'description': 'Anything'}))[0]

  def test_request_body_media_type_without_schema_adds_no_body_params(self, tmp_path):
    operation = {'requestBody': {'content': {'application/octet-stream': {}}}}

    endpoints = _adapt(tmp_path, operation)

    assert 'body_param_names' not in endpoints[0]

  def test_additional_properties_schema_emits_wildcard_params(self, tmp_path):
    # Shape: { status: string, [k: string]: string[] }
    # Named field + open map of string arrays at the root.
    schema = _object(
      {'status': _STRING},
      additionalProperties={'type': 'array', 'items': _STRING},
    )
    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'status', 'status', None, False),
      (2, 'AdditionalProperty', '*', None, False),
      (3, 'AdditionalPropertyElement', '*[*]', 2, False),
    ]

  def test_additional_properties_only_object_emits_parent_and_wildcard(self, tmp_path):
    # Shape: { [k: string]: string }
    # Root object with no named properties — only a map of strings.
    schema = {
      'type': 'object',
      'additionalProperties': {'type': 'string'},
    }
    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'AdditionalProperty', '*', None, False),
    ]

  def test_nested_additional_properties_map_of_maps(self, tmp_path):
    # Shape: { [group: string]: { [name: string]: string[] } }
    # Two levels of dynamic keys; inner values are arrays.
    schema = {
      'type': 'object',
      'additionalProperties': {
        'type': 'object',
        'additionalProperties': {'type': 'array', 'items': _STRING},
      },
    }
    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'AdditionalProperty', '*', None, False),
      (2, 'AdditionalProperty', '*.*', 1, False),
      (3, 'AdditionalPropertyElement', '*.*[*]', 2, False),
    ]

  def test_additional_properties_object_with_named_fields(self, tmp_path):
    # Shape: { [id: string]: { name: string, tags?: string[] } }
    # Dynamic keys whose values are objects with fixed fields (name required).
    schema = {
      'type': 'object',
      'additionalProperties': _object({
        'name': _STRING,
        'tags': {'type': 'array', 'items': _STRING},
      }, required=['name']),
    }
    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'AdditionalProperty', '*', None, False),
      (2, 'name', '*.name', 1, True),
      (3, 'tags', '*.tags', 1, False),
      (4, 'tagsElement', '*.tags[*]', 3, False),
    ]

  def test_named_property_plus_nested_additional_properties(self, tmp_path):
    # Shape: { status?: string, message: { [breed: string]: string[] } }
    # Fixed sibling fields next to a nested open map (dogs.ceo-style).
    schema = _object({
      'status': _STRING,
      'message': {
        'type': 'object',
        'additionalProperties': {'type': 'array', 'items': _STRING},
      },
    }, required=['message'])
    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'status', 'status', None, False),
      (2, 'message', 'message', None, True),
      (3, 'AdditionalProperty', 'message.*', 2, False),
      (4, 'AdditionalPropertyElement', 'message.*[*]', 3, False),
    ]

  def test_array_of_objects_with_additional_properties(self, tmp_path):
    # Shape: Array<{ [k: string]: integer }>
    # List elements are open maps of integers.
    schema = {
      'type': 'array',
      'items': {
        'type': 'object',
        'additionalProperties': {'type': 'integer'},
      },
    }
    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'Element', '[*]', None, False),
      (2, 'AdditionalProperty', '[*].*', 1, False),
    ]

  def test_array_of_objects_with_named_and_additional_properties(self, tmp_path):
    # Shape: Array<{ id: integer, [k: string]: string }>
    # List elements mix a required named field with an open string map.
    schema = {
      'type': 'array',
      'items': _object(
        {'id': {'type': 'integer'}},
        additionalProperties=_STRING,
        required=['id'],
      ),
    }
    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'Element', '[*]', None, False),
      (2, 'id', '[*].id', 1, True),
      (3, 'AdditionalProperty', '[*].*', 1, False),
    ]

  def test_deeply_nested_additional_properties_under_named_path(self, tmp_path):
    # Shape: { data: { meta: { [k: string]: { [k: string]: boolean } } } }
    # Named path down to a map-of-maps of booleans.
    schema = _object({
      'data': _object({
        'meta': {
          'type': 'object',
          'additionalProperties': {
            'type': 'object',
            'additionalProperties': {'type': 'boolean'},
          },
        },
      }),
    })
    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'data', 'data', None, False),
      (2, 'meta', 'data.meta', 1, False),
      (3, 'AdditionalProperty', 'data.meta.*', 2, False),
      (4, 'AdditionalProperty', 'data.meta.*.*', 3, False),
    ]

  def test_response_additional_properties_are_walked(self, tmp_path):
    # Shape (response): { results: { [k: string]: { score: number } } }
    # Same map-of-objects pattern, adapted from a 200 response schema.
    operation = {'responses': {'200': {'description': 'ok', 'content': {'application/json': {
      'schema': _object({
        'results': {
          'type': 'object',
          'additionalProperties': _object({'score': {'type': 'number'}}, required=['score']),
        },
      }),
    }}}}}
    endpoints = _adapt(tmp_path, operation)
    params = _summarize(endpoints[0]['response_param_names'], 'response_param_name_id')

    assert params == [
      (1, 'results', 'results', None, False),
      (2, 'AdditionalProperty', 'results.*', 1, False),
      (3, 'score', 'results.*.score', 2, True),
    ]

  def test_explicit_scalar_type_wins_over_leftover_items(self, tmp_path):
    # Shape: { message: { [k: string]: string } }
    # Invalid-but-common edit: type is string while leftover `items` remains; scalar wins.
    schema = _object({
      'message': {
        'type': 'object',
        'additionalProperties': {'type': 'string', 'items': {'type': 'string'}},
      },
    })
    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'message', 'message', None, False),
      (2, 'AdditionalProperty', 'message.*', 1, False),
    ]
    assert next(p for p in _adapt(tmp_path, _body(schema))[0]['body_param_names'] if p['query'] == 'message.*')['inferred_type'] == 'String'

  def test_additional_properties_false_marks_object_closed(self, tmp_path):
    # Shape: { name?: string } with additionalProperties: false
    # Closed object — extras forbidden. Root anonymous schemas have no parent to mark;
    # a named nested object (pet) carries allows_additional_properties=False.
    schema = _object({'name': _STRING}, additionalProperties=False)
    endpoints = _adapt(tmp_path, _body(schema))
    params = endpoints[0]['body_param_names']

    assert [(p['name'], p['query'], p.get('allows_additional_properties')) for p in params] == [
      ('name', 'name', None),
    ]
    nested = _object({'pet': _object({'name': _STRING}, additionalProperties=False)})
    nested_params = _adapt(tmp_path, _body(nested))[0]['body_param_names']
    pet = next(p for p in nested_params if p['query'] == 'pet')
    assert pet.get('allows_additional_properties') is False

  def test_nested_closed_object_under_additional_properties(self, tmp_path):
    # Shape: { [k: string]: { name: string } } where each value object is closed
    # Dynamic keys whose values reject unknown fields.
    schema = {
      'type': 'object',
      'additionalProperties': _object({'name': _STRING}, additionalProperties=False, required=['name']),
    }
    params = _adapt(tmp_path, _body(schema))[0]['body_param_names']

    assert [(p['query'], p['inferred_type'], p.get('allows_additional_properties'), p['is_required']) for p in params] == [
      ('*', 'Hash', False, False),
      ('*.name', 'String', None, True),
    ]

  def test_query_params_share_ids_and_parents_across_params(self, tmp_path):
    operation = {'parameters': [
      {'name': 'q1', 'in': 'query', 'schema': _STRING},
      {'name': 'q2', 'in': 'query', 'schema': _object({'k': _STRING, 'l': _STRING})},
      {'name': 'q3', 'in': 'query', 'schema': {'type': 'array', 'items': _STRING}},
    ]}

    endpoints = _adapt(tmp_path, operation)

    params = _summarize(endpoints[0]['query_param_names'], 'query_param_name_id', include_required=False)
    assert params == [
      (1, 'q1', 'q1', None),
      (2, 'q2', 'q2', None),
      (3, 'k', 'q2.k', 2),
      (4, 'l', 'q2.l', 2),
      (5, 'q3', 'q3', None),
      (6, 'q3Element', 'q3[*]', 5),
    ]

  def test_required_query_params_are_marked_required(self, tmp_path):
    operation = {'parameters': [
      {'name': 'q1', 'in': 'query', 'required': True, 'schema': _STRING},
      {'name': 'q2', 'in': 'query', 'schema': _STRING},
      {'name': 'q3', 'in': 'query', 'required': True, 'schema': _object({'k': _STRING})},
    ]}

    endpoints = _adapt(tmp_path, operation)

    params = _summarize(endpoints[0]['query_param_names'], 'query_param_name_id')
    assert params == [
      (1, 'q1', 'q1', None, True),
      (2, 'q2', 'q2', None, False),
      (3, 'q3', 'q3', None, True),
      (4, 'k', 'q3.k', 3, False),
    ]

  def test_required_query_param_name_does_not_mark_a_nested_property_required(self, tmp_path):
    operation = {'parameters': [
      {'name': 'name', 'in': 'query', 'required': True, 'schema': _STRING},
      {'name': 'filter', 'in': 'query', 'schema': _object({'name': _STRING})},
    ]}

    endpoints = _adapt(tmp_path, operation)

    params = _summarize(endpoints[0]['query_param_names'], 'query_param_name_id')
    assert params == [
      (1, 'name', 'name', None, True),
      (2, 'filter', 'filter', None, False),
      (3, 'name', 'filter.name', 2, False),
    ]

  def test_additional_properties_true_adds_no_params(self, tmp_path):
    # Shape: { a?: string, [k: string]: any }
    # An open map with no value schema is the default, so it looks the same as omitting it.
    schema = _object({'a': _STRING}, additionalProperties=True)

    params = _adapt(tmp_path, _body(schema))[0]['body_param_names']

    assert [(p['query'], p.get('allows_additional_properties')) for p in params] == [('a', None)]

  def test_nested_additional_properties_true_does_not_mark_the_object(self, tmp_path):
    schema = _object({'p': _object({'a': _STRING}, additionalProperties=True)})

    params = _adapt(tmp_path, _body(schema))[0]['body_param_names']

    assert [(p['query'], p['inferred_type'], p.get('allows_additional_properties')) for p in params] == [
      ('p', 'Hash', None),
      ('p.a', 'String', None),
    ]

  def test_root_object_with_only_additional_properties_true_has_no_body_params(self, tmp_path):
    endpoints = _adapt(tmp_path, _body({'type': 'object', 'additionalProperties': True}))

    assert 'body_param_names' not in endpoints[0]

  def test_empty_additional_properties_schema_emits_a_wildcard_param(self, tmp_path):
    # Shape: { p: { [k: string]: any } } written as additionalProperties: {}
    # Unlike `true`, an empty schema is walked; with no type it defaults to an object, so the wildcard is a Hash.
    schema = _object({'p': {'type': 'object', 'additionalProperties': {}}})

    params = _adapt(tmp_path, _body(schema))[0]['body_param_names']

    assert _summarize(params, 'body_param_name_id') == [
      (1, 'p', 'p', None, False),
      (2, 'AdditionalProperty', 'p.*', 1, False),
    ]
    assert next(p for p in params if p['query'] == 'p.*')['inferred_type'] == 'Hash'

  def test_closed_object_without_properties_is_marked_closed(self, tmp_path):
    schema = _object({'p': {'type': 'object', 'additionalProperties': False}})

    params = _adapt(tmp_path, _body(schema))[0]['body_param_names']

    assert [(p['query'], p.get('allows_additional_properties')) for p in params] == [('p', False)]

  @pytest.mark.parametrize('schema', [
    {'type': 'array', 'items': _STRING},
    {'items': _STRING},
    {'type': 'array', 'items': _object({'name': _STRING}, required=['name'])},
    {'allOf': [{'$ref': '#/components/schemas/Pet'}, _object({'id': _STRING}, required=['id'])]},
    {'type': 'object', 'oneOf': [_object({'a': _STRING}), _object({'b': _STRING})]},
    {'type': 'object', 'anyOf': [_object({'a': _STRING}), _object({'b': _STRING})]},
  ], ids=['array', 'untyped-array', 'array-of-objects', 'all-of', 'one-of', 'any-of'])
  @pytest.mark.parametrize('nested', [False, True], ids=['root', 'nested'])
  def test_additional_properties_false_does_not_hide_other_contents(
    self, tmp_path: Path, schema: dict, nested: bool,
  ) -> None:
    """The flag must not change how arrays and composed schemas are walked."""
    def params(value: dict) -> Optional[List[dict]]:
      root = _object({'p': value}, required=['p']) if nested else value
      return _adapt(tmp_path, _body(root))[0].get('body_param_names')

    assert params({**schema, 'additionalProperties': False}) == params(schema)

  @pytest.mark.parametrize(('schema', 'inferred_type'), [
    ({'type': 'array'}, 'Array'),
    ({'type': 'object', 'patternProperties': {'^x-': _STRING}}, 'Hash'),
  ], ids=['array-without-items', 'pattern-properties'])
  def test_schema_with_unlisted_contents_is_not_marked_closed(
    self, schema: dict, inferred_type: str,
  ) -> None:
    """Uses a plain dict because these schemas are not valid in an OpenAPI 3.0 file."""
    body = _body(_object({'p': {**schema, 'additionalProperties': False}}))

    params = _adapt_plain_dict(body)['body_param_names']

    assert [
      (p['query'], p['inferred_type'], p.get('allows_additional_properties')) for p in params
    ] == [('p', inferred_type, None)]

  def test_required_name_without_a_matching_property_does_not_mark_a_sibling_required(self, tmp_path):
    schema = _object({
      'owner': _object({'name': _STRING}, required=['id']),
      'pet': _object({'id': {'type': 'integer'}}),
    })

    params = _body_params(tmp_path, schema)

    assert params == [
      (1, 'owner', 'owner', None, False),
      (2, 'name', 'owner.name', 1, False),
      (3, 'pet', 'pet', None, False),
      (4, 'id', 'pet.id', 3, False),
    ]

  @pytest.mark.parametrize('from_file', [False, True])
  @pytest.mark.parametrize('kind', ['pointer', 'component', 'mixed'])
  def test_circular_parameter_reference(
    self, tmp_path: Path, from_file: bool, kind: str,
  ) -> None:
    """Report the repeated reference instead of exhausting the stack."""
    method = 'post' if from_file else 'get'
    pointer = f'#/paths/~1pets/{method}/parameters/0'
    component = '#/components/parameters/A'
    ref = pointer if kind == 'pointer' else component
    operation = {'parameters': [{'$ref': ref}]}
    components = {}
    if kind != 'pointer':
      target = pointer if kind == 'mixed' else component
      components = {'parameters': {'A': {'$ref': target}}}

    with pytest.raises(ValueError, match=f'Circular reference.*{ref}'):
      if from_file:
        _adapt(tmp_path, operation, components=components)
      else:
        _adapt_plain_dict(operation, components)

  def test_circular_request_body_from_file(self, tmp_path: Path) -> None:
    """Report a request body cycle encountered after validation."""
    ref = '#/components/requestBodies/A'
    operation = {'requestBody': {'$ref': ref}}
    components = {'requestBodies': {'A': {'$ref': ref}}}

    with pytest.raises(ValueError, match=f'Circular reference: {ref} -> {ref}'):
      _adapt(tmp_path, operation, components=components)

  def test_circular_response_header_from_file(self, tmp_path: Path) -> None:
    """Report a response header cycle encountered after validation."""
    ref = '#/components/headers/A'
    response = {'description': 'ok', 'headers': {'X-Pet': {'$ref': ref}}}
    components = {'headers': {'A': {'$ref': ref}}}

    with pytest.raises(ValueError, match=f'Circular reference: {ref} -> {ref}'):
      _adapt(tmp_path, {'responses': {'200': response}}, components=components)

  def test_circular_component_subpath_reference(self, tmp_path: Path) -> None:
    """Report a cycle that returns to a nested component pointer."""
    ref = '#/components/schemas/S/properties/x'
    spec = {
      'openapi': '3.0.0',
      'info': {'title': 'test', 'version': '1.0.0'},
      'paths': {
        '/pets': {
          'get': {
            'parameters': [
              {'name': 'q', 'in': 'query', 'schema': {'$ref': '#/components/schemas/S'}},
            ],
            'responses': {'200': {'description': 'ok'}},
          },
        },
      },
      'components': {
        'schemas': {
          'S': {'type': 'object', 'properties': {'x': {'$ref': ref}}},
        },
      },
    }
    path = tmp_path / 'spec.yaml'
    path.write_text(yaml.safe_dump(spec))

    with pytest.raises(ValueError, match=f'Circular reference: {ref} -> {ref}'):
      OpenApiEndpointAdapter().adapt_from_file(path)

  def test_circular_percent_encoded_pointer_reference(self, tmp_path: Path) -> None:
    """Report a cycle whose pointer resolves only after percent-decoding."""
    ref = '#/paths/~1pets~1%7Bid%7D/get/parameters/0'
    spec = {
      'openapi': '3.0.0',
      'info': {'title': 'test', 'version': '1.0.0'},
      'paths': {
        '/pets/{id}': {
          'get': {
            'parameters': [{'$ref': ref}],
            'responses': {'200': {'description': 'ok'}},
          },
        },
      },
    }
    path = tmp_path / 'spec.yaml'
    path.write_text(yaml.safe_dump(spec))

    with pytest.raises(ValueError, match=f'Circular reference: {ref} -> {ref}'):
      OpenApiEndpointAdapter().adapt_from_file(path)

  def test_unrelated_validation_recursion_error(self, tmp_path: Path) -> None:
    """Preserve validation failures when no local reference forms a cycle."""
    from openapi_spec_validator.validation.validators import SpecValidator

    with patch.object(SpecValidator, 'validate', side_effect=RecursionError('deep')):
      with pytest.raises(RecursionError, match='deep'):
        _adapt(tmp_path, _body({'$ref': '#/components/schemas/Pet'}))

  def test_self_referencing_schema_is_walked(self, tmp_path):
    node = _object({'name': _STRING, 'children': {'type': 'array', 'items': {'$ref': '#/components/schemas/Node'}}})

    endpoints = _adapt(tmp_path, _body({'$ref': '#/components/schemas/Node'}), schemas={'Node': node})
    params = endpoints[0]['body_param_names']

    assert [(p['id'], p['name'], p['query'], p['body_param_name_id'], p['is_required']) for p in params] == [
      (1, 'name', 'name', None, False),
      (2, 'children', 'children', None, False),
      (3, 'childrenElement', 'children[*]', 2, False),
      (4, 'AdditionalProperty', 'children[*].*', 3, False),
    ]
    wildcard = next(p for p in params if p['query'] == 'children[*].*')
    assert wildcard['inferred_type'] is None


@pytest.mark.openapi
class TestOpenApiEndpointAdapterEmptySpecFile():
  @pytest.mark.parametrize('content', ['', '\n', '# only a comment\n', '{}', 'null'])
  def test_empty_spec_file_has_no_endpoints(self, tmp_path, content):
    spec_path = tmp_path / 'spec.yaml'
    spec_path.write_text(content)

    assert OpenApiEndpointAdapter().adapt_from_file(spec_path) == []


@pytest.mark.openapi
class TestOpenApiEndpointAdapterPathAliases():
  _ID = {'name': 'id', 'in': 'path', 'required': True, 'schema': _STRING}

  # The path item's copy is dropped when merging parameters, so this does not reach the alias dedup check (see bug below)
  def test_alias_declared_on_the_path_item_and_the_operation_is_listed_once(self, tmp_path):
    endpoints = _adapt(tmp_path, {'parameters': [self._ID]}, path_parameters=[self._ID], path='/pets/{id}')

    assert endpoints[0]['aliases'] == [{'id': 1, 'name': '{id}'}]

  def test_alias_used_twice_in_the_path_is_listed_once(self, tmp_path):
    endpoints = _adapt(tmp_path, {'parameters': [self._ID]}, path='/pets/{id}/owners/{id}')

    assert endpoints[0]['aliases'] == [{'id': 1, 'name': '{id}'}]
    assert endpoints[0]['path_segment_names'] == [
      {'name': 'pets', 'type': 'static'},
      {'name': ':id', 'type': 'alias'},
      {'name': 'owners', 'type': 'static'},
      {'name': ':id', 'type': 'alias'},
    ]

  def test_query_param_with_the_same_name_as_an_alias_is_kept_separate(self, tmp_path):
    operation = {'parameters': [self._ID, {'name': 'id', 'in': 'query', 'schema': _STRING}]}

    endpoints = _adapt(tmp_path, operation, path='/pets/{id}')

    assert endpoints[0]['aliases'] == [{'id': 1, 'name': '{id}'}]
    assert [param['query'] for param in endpoints[0]['query_param_names']] == ['id']

  # A spec file is validated first, which rejects the same parameter twice in one list
  def test_duplicate_alias_in_one_parameter_list_is_rejected_from_a_file(self, tmp_path):
    with pytest.raises(OpenAPIValidationError):
      _adapt(tmp_path, {'parameters': [self._ID, self._ID]}, path='/pets/{id}')

  def test_duplicate_alias_in_a_plain_dict_spec_is_listed_once(self):
    spec = {
      'openapi': '3.0.0',
      'info': {'title': 'test', 'version': '1.0.0'},
      'paths': {'/pets/{id}': {'get': {'parameters': [self._ID, dict(self._ID)], 'responses': {'200': {'description': 'ok'}}}}},
    }

    endpoint = OpenApiEndpointAdapter().adapt(spec)[0]

    assert endpoint['aliases'] == [{'id': 1, 'name': '{id}'}]

  # Merging dedupes by (name, in) before aliases are built, so a duplicate path
  # parameter never reaches the alias guard through a spec; exercise the guard
  # directly and check it keeps one entry
  def test_path_alias_guard_ignores_a_second_entry_for_the_same_name(self):
    endpoint = {'aliases': [{'id': 1, 'name': '{id}'}]}

    adapter = OpenApiEndpointAdapter()
    adapter._OpenApiEndpointAdapter__add_path_alias(endpoint, {'name': 'id'})

    assert endpoint['aliases'] == [{'id': 1, 'name': '{id}'}]


@pytest.mark.openapi
class TestOpenApiEndpointAdapterCookieParameters():
  # There is no cookie component on an endpoint, so a cookie parameter is
  # ignored while its query and header siblings are still applied
  def test_cookie_parameter_is_ignored_and_siblings_are_kept(self, tmp_path):
    operation = {'parameters': [
      {'name': 'session', 'in': 'cookie', 'required': True, 'schema': _STRING},
      {'name': 'q', 'in': 'query', 'schema': _STRING},
      {'name': 'X-Trace', 'in': 'header', 'schema': _STRING},
    ]}

    endpoint = _adapt(tmp_path, operation)[0]

    assert _summarize(endpoint['query_param_names'], 'query_param_name_id') == [
      (1, 'q', 'q', None, False),
    ]
    assert [header['name'] for header in endpoint['header_names']] == ['X-Trace']
    assert 'cookies' not in endpoint
    assert 'aliases' not in endpoint

  def test_cookie_parameter_is_ignored_in_a_plain_dict_spec(self):
    endpoint = _adapt_plain_dict({'parameters': [
      {'name': 'session', 'in': 'cookie', 'schema': _STRING},
      {'name': 'q', 'in': 'query', 'schema': _STRING},
    ]})

    assert _summarize(endpoint['query_param_names'], 'query_param_name_id') == [
      (1, 'q', 'q', None, False),
    ]
    assert 'header_names' not in endpoint
    assert 'aliases' not in endpoint


@pytest.mark.openapi
class TestOpenApiEndpointAdapterPathLevelParameters():
  def test_query_params_and_headers_declared_on_the_path_item_apply_to_its_operations(self, tmp_path):
    path_parameters = [
      {'name': 'shared', 'in': 'query', 'required': True, 'schema': _STRING},
      {'name': 'X-Shared', 'in': 'header', 'schema': _STRING},
    ]

    endpoints = _adapt(tmp_path, path_parameters=path_parameters)

    assert [param['name'] for param in endpoints[0]['query_param_names']] == ['shared']
    assert [header['name'] for header in endpoints[0]['header_names']] == ['X-Shared']

  def test_operation_parameter_overrides_path_item_parameter_with_the_same_name_and_location(self, tmp_path):
    path_parameters = [
      {'name': 'q', 'in': 'query', 'schema': _STRING},
      {'name': 'other', 'in': 'query', 'schema': _STRING},
    ]
    operation = {'parameters': [{'name': 'q', 'in': 'query', 'required': True, 'schema': _STRING}]}

    endpoints = _adapt(tmp_path, operation, path_parameters=path_parameters)

    params = _summarize(endpoints[0]['query_param_names'], 'query_param_name_id')
    assert params == [
      (1, 'other', 'other', None, False),
      (2, 'q', 'q', None, True),
    ]

  def test_operation_overrides_path_header_ignoring_case(self, tmp_path: Path) -> None:
    """Keep the operation's spelling and required flag when loading a spec file."""
    path_parameters = [
      {'name': 'x-trace', 'in': 'header', 'required': True, 'schema': _STRING},
    ]
    operation = {'parameters': [
      {'name': 'X-Trace', 'in': 'header', 'required': False, 'schema': _STRING},
    ]}

    endpoint = _adapt(tmp_path, operation, path_parameters=path_parameters)[0]

    assert [(h['name'], h['is_required']) for h in endpoint['header_names']] == [
      ('X-Trace', False),
    ]


@pytest.mark.openapi
class TestOpenApiEndpointAdapterDuplicateParameters():
  def test_duplicate_query_parameter_is_listed_once_keeping_the_first(self):
    endpoint = _adapt_plain_dict({'parameters': [
      {'name': 'q', 'in': 'query', 'required': True, 'schema': _STRING},
      {'name': 'q', 'in': 'query', 'schema': _STRING},
      {'name': 'Q', 'in': 'query', 'schema': _STRING},
    ]})

    assert _summarize(endpoint['query_param_names'], 'query_param_name_id') == [
      (1, 'q', 'q', None, True),
      (2, 'Q', 'Q', None, False),
    ]

  def test_duplicate_header_parameter_is_listed_once_keeping_the_first(self):
    endpoint = _adapt_plain_dict({'parameters': [
      {'name': 'X-Trace', 'in': 'header', 'schema': _STRING, 'example': 'first'},
      {'name': 'X-Trace', 'in': 'header', 'schema': _STRING, 'example': 'second'},
      {'name': 'x-trace', 'in': 'header', 'schema': _STRING, 'example': 'third'},
    ]})

    assert endpoint['header_names'] == [{
      'id': 1,
      'is_deterministic': True,
      'is_required': False,
      'name': 'X-Trace',
      'values': ['first'],
    }]

  def test_query_and_header_parameters_with_the_same_name_are_both_kept(self):
    endpoint = _adapt_plain_dict({'parameters': [
      {'name': 'X-Trace', 'in': 'query', 'schema': _STRING},
      {'name': 'X-Trace', 'in': 'header', 'schema': _STRING},
    ]})

    assert [param['query'] for param in endpoint['query_param_names']] == ['X-Trace']
    assert [header['name'] for header in endpoint['header_names']] == ['X-Trace']

  def test_duplicate_path_level_parameters_keep_first_unless_overridden(self):
    spec = {
      'openapi': '3.0.0',
      'info': {'title': 'test', 'version': '1.0.0'},
      'paths': {'/pets': {
        'parameters': [
          {'name': 'q', 'in': 'query', 'required': True, 'schema': _STRING},
          {'name': 'q', 'in': 'query', 'schema': _STRING},
          {'name': 'X-Trace', 'in': 'header', 'schema': _STRING, 'example': 'path-first'},
        ],
        'get': {
          'parameters': [
            {'name': 'X-Trace', 'in': 'header', 'schema': _STRING, 'example': 'op-first'},
            {'name': 'X-Trace', 'in': 'header', 'schema': _STRING, 'example': 'op-second'},
          ],
          'responses': {'200': {'description': 'ok'}},
        },
      }},
    }

    endpoint = OpenApiEndpointAdapter().adapt(spec)[0]

    assert _summarize(endpoint['query_param_names'], 'query_param_name_id') == [
      (1, 'q', 'q', None, True),
    ]
    assert endpoint['header_names'] == [{
      'id': 1,
      'is_deterministic': True,
      'is_required': False,
      'name': 'X-Trace',
      'values': ['op-first'],
    }]


@pytest.mark.openapi
class TestOpenApiEndpointAdapterResponseHeaders():
  def test_response_header_is_required_only_when_declared_required(self, tmp_path):
    operation = {'responses': {'200': {'description': 'ok', 'headers': {
      'X-Required': {'required': True, 'schema': _STRING},
      'X-Optional': {'schema': _STRING},
    }}}}

    endpoints = _adapt(tmp_path, operation)

    headers = {header['name']: header['is_required'] for header in endpoints[0]['response_header_names']}
    assert headers == {'X-Required': True, 'X-Optional': False}


@pytest.mark.openapi
class TestOpenApiEndpointAdapterExamples():
  def test_header_param_example_becomes_its_value(self, tmp_path):
    operation = {'parameters': [{'name': 'X-Trace', 'in': 'header', 'schema': _STRING, 'example': 'abc'}]}

    endpoints = _adapt(tmp_path, operation)

    assert endpoints[0]['header_names'] == [
      {'id': 1, 'is_deterministic': True, 'is_required': False, 'name': 'X-Trace', 'values': ['abc']},
    ]

  def test_header_param_examples_with_a_value_become_its_values(self, tmp_path):
    operation = {'parameters': [{'name': 'X-Trace', 'in': 'header', 'required': True, 'schema': _STRING, 'examples': {
      'first': {'value': 'abc'},
      'external': {'externalValue': 'https://example.com/trace.txt'},
      'second': {'value': 'def'},
    }}]}

    endpoints = _adapt(tmp_path, operation)

    assert endpoints[0]['header_names'] == [
      {'id': 1, 'is_deterministic': True, 'is_required': True, 'name': 'X-Trace', 'values': ['abc', 'def']},
    ]

  def test_header_param_without_examples_has_no_values(self, tmp_path):
    operation = {'parameters': [{'name': 'X-Trace', 'in': 'header', 'schema': _STRING}]}

    endpoints = _adapt(tmp_path, operation)

    assert endpoints[0]['header_names'][0]['values'] == []

  def test_response_header_examples_become_its_values(self, tmp_path):
    operation = {'responses': {'200': {'description': 'ok', 'headers': {
      'X-Rate': {'schema': {'type': 'integer'}, 'example': 10},
      'X-Expires': {'schema': _STRING, 'examples': {'soon': {'value': '1m'}, 'later': {'value': '1h'}}},
    }}}}

    endpoints = _adapt(tmp_path, operation)

    assert endpoints[0]['response_header_names'] == [
      {'is_deterministic': True, 'is_required': False, 'name': 'X-Rate', 'values': ['10']},
      {'is_deterministic': True, 'is_required': False, 'name': 'X-Expires', 'values': ['1m', '1h']},
    ]

  # Headers are strings on the wire: examples use the simple style, with nested values as JSON
  def test_object_and_array_examples_from_a_file_become_header_strings(self, tmp_path):
    operation = {'responses': {'200': {'description': 'ok', 'headers': _COMPOSITE_HEADERS}}}

    endpoints = _adapt(tmp_path, operation)

    assert [header['values'] for header in endpoints[0]['response_header_names']] == _COMPOSITE_HEADER_VALUES

  # YAML loads unquoted dates as date objects
  def test_date_examples_from_a_file_become_header_strings(self, tmp_path):
    operation = {'responses': {'200': {'description': 'ok', 'headers': {
      'X-Day': {'schema': _STRING, 'example': datetime.date(2020, 1, 1)},
      'X-Window': {'schema': {'type': 'object'}, 'example': {'a': {'d': datetime.date(2020, 1, 1)}}},
    }}}}

    endpoints = _adapt(tmp_path, operation)

    assert [header['values'] for header in endpoints[0]['response_header_names']] == [
      ['2020-01-01'], ['a,{"d":"2020-01-01"}'],
    ]

  def test_null_example_becomes_an_empty_header_string(self, tmp_path):
    operation = {'parameters': [{'name': 'X-Trace', 'in': 'header', 'schema': _STRING, 'example': None}]}

    endpoints = _adapt(tmp_path, operation)

    assert endpoints[0]['header_names'][0]['values'] == ['']

  def test_ref_examples_from_a_file_become_values(self, tmp_path):
    operation = {'parameters': [{'name': 'X-Trace', 'in': 'header', 'schema': _STRING, 'examples': {
      'shared': {'$ref': '#/components/examples/Trace'},
    }}]}

    endpoints = _adapt(tmp_path, operation, components={'examples': {'Trace': {'value': 'abc'}}})

    assert endpoints[0]['header_names'][0]['values'] == ['abc']

  # A plain dict spec passed to adapt() reads examples too
  def test_examples_in_a_plain_dict_spec_become_values(self):
    endpoint = _adapt_plain_dict({
      'parameters': [{'name': 'X-Trace', 'in': 'header', 'schema': _STRING, 'examples': {
        'first': {'value': 'abc'},
        'external': {'externalValue': 'https://example.com/trace.txt'},
        'second': {'value': 'def'},
      }}],
      'responses': {'200': {'description': 'ok', 'headers': {
        'X-Expires': {'schema': _STRING, 'examples': {'soon': {'value': '1m'}, 'later': {'value': '1h'}}},
      }}},
    })

    assert endpoint['header_names'][0]['values'] == ['abc', 'def']
    assert endpoint['response_header_names'][0]['values'] == ['1m', '1h']

  def test_object_and_array_examples_in_a_plain_dict_spec_become_header_strings(self):
    endpoint = _adapt_plain_dict({'responses': {'200': {'description': 'ok', 'headers': _COMPOSITE_HEADERS}}})

    assert [header['values'] for header in endpoint['response_header_names']] == _COMPOSITE_HEADER_VALUES

  def test_ref_examples_in_a_plain_dict_spec_become_values(self):
    endpoint = _adapt_plain_dict({
      'parameters': [{'name': 'X-Trace', 'in': 'header', 'schema': _STRING, 'examples': {
        'shared': {'$ref': '#/components/examples/Trace'},
      }}],
      'responses': {'200': {'description': 'ok'}},
    }, components={'examples': {'Trace': {'value': 'abc'}}})

    assert endpoint['header_names'][0]['values'] == ['abc']


@pytest.mark.openapi
class TestOpenApiEndpointAdapterServerVariables():
  def _hosts_and_paths(self, tmp_path, servers: list) -> List[tuple]:
    return [(endpoint['host'], endpoint['path']) for endpoint in _adapt(tmp_path, servers=servers)]

  def test_one_endpoint_per_combination_of_enum_values(self, tmp_path):
    servers = [{
      'url': 'https://{env}.example.com:{port}',
      'variables': {
        'env': {'default': 'dev', 'enum': ['dev', 'prod']},
        'port': {'default': '443', 'enum': ['443', '8443']},
      },
    }]

    endpoints = _adapt(tmp_path, servers=servers)

    assert [(endpoint['host'], endpoint['port']) for endpoint in endpoints] == [
      ('dev.example.com:443', '443'),
      ('dev.example.com:8443', '8443'),
      ('prod.example.com:443', '443'),
      ('prod.example.com:8443', '8443'),
    ]

  def test_default_is_used_when_there_is_no_enum(self, tmp_path):
    servers = [{'url': 'https://{env}.example.com', 'variables': {'env': {'default': 'dev'}}}]

    assert self._hosts_and_paths(tmp_path, servers) == [('dev.example.com', '/pets')]

  def test_default_is_used_when_the_enum_is_empty(self, tmp_path):
    servers = [{'url': 'https://{env}.example.com', 'variables': {'env': {'default': 'dev', 'enum': []}}}]

    assert self._hosts_and_paths(tmp_path, servers) == [('dev.example.com', '/pets')]

  def test_default_only_variable_combines_with_enum_values(self, tmp_path):
    servers = [{
      'url': 'https://{env}.example.com/{version}',
      'variables': {'env': {'default': 'dev'}, 'version': {'default': 'v1', 'enum': ['v1', 'v2']}},
    }]

    assert self._hosts_and_paths(tmp_path, servers) == [('dev.example.com', '/v1/pets'), ('dev.example.com', '/v2/pets')]

  def test_default_without_enum_in_a_plain_dict_spec(self):
    spec = {
      'openapi': '3.0.0',
      'info': {'title': 'test', 'version': '1.0.0'},
      'servers': [{'url': 'https://{env}.example.com', 'variables': {'env': {'default': 'dev'}}}],
      'paths': {'/pets': {'get': {'responses': {'200': {'description': 'ok'}}}}},
    }

    assert [endpoint['host'] for endpoint in OpenApiEndpointAdapter().adapt(spec)] == ['dev.example.com']

  def test_variable_in_the_path(self, tmp_path):
    servers = [{'url': 'https://example.com/{version}', 'variables': {'version': {'default': 'v1', 'enum': ['v1', 'v2']}}}]

    assert self._hosts_and_paths(tmp_path, servers) == [('example.com', '/v1/pets'), ('example.com', '/v2/pets')]

  def test_repeated_variable_gets_the_same_value_everywhere(self, tmp_path):
    servers = [{'url': 'https://{a}.example.com/{a}', 'variables': {'a': {'default': 'x', 'enum': ['x', 'y']}}}]

    assert self._hosts_and_paths(tmp_path, servers) == [('x.example.com', '/x/pets'), ('y.example.com', '/y/pets')]

  def test_servers_with_and_without_variables(self, tmp_path):
    servers = [
      {'url': 'https://a.example.com'},
      {'url': 'http://{host}', 'variables': {'host': {'default': 'b.example.com'}}},
    ]

    endpoints = _adapt(tmp_path, servers=servers)

    assert [(endpoint['host'], endpoint['port']) for endpoint in endpoints] == [
      ('a.example.com', '443'),
      ('b.example.com', '80'),
    ]


@pytest.mark.openapi
class TestOpenApiEndpointAdapterOauth2Scopes():
  def _client_credentials(self, **kwargs) -> dict:
    return {'type': 'oauth2', 'flows': {'clientCredentials': {'tokenUrl': 'https://example.com/token', **kwargs}}}

  # Without default scopes the spec is invalid, so adapting would raise
  def test_scopes_are_added_to_the_first_oauth2_scheme_not_the_first_scheme(self, tmp_path):
    schemes = {
      'key': {'type': 'apiKey', 'in': 'header', 'name': 'X-Api-Key'},
      'oauth': self._client_credentials(),
    }

    assert len(_adapt(tmp_path, security_schemes=schemes)) == 1

  def test_existing_scopes_are_kept(self, tmp_path):
    schemes = {'oauth': self._client_credentials(scopes={'read': 'Read access'})}

    assert len(_adapt(tmp_path, security_schemes=schemes)) == 1

  def test_oauth2_without_a_client_credentials_flow(self, tmp_path):
    schemes = {'oauth': {'type': 'oauth2', 'flows': {'implicit': {'authorizationUrl': 'https://example.com/auth', 'scopes': {}}}}}

    assert len(_adapt(tmp_path, security_schemes=schemes)) == 1

  # No oauth2 scheme among the security schemes leaves the spec untouched
  def test_no_oauth2_scheme_among_the_security_schemes(self, tmp_path):
    schemes = {'key': {'type': 'apiKey', 'in': 'header', 'name': 'X-Api-Key'}}

    endpoints = _adapt(tmp_path, security_schemes=schemes)

    assert len(endpoints) == 1
    assert endpoints[0]['method'] == 'POST'
    assert endpoints[0]['path'] == '/pets'

  def test_no_oauth2_scheme_with_multiple_non_oauth2_schemes(self, tmp_path):
    schemes = {
      'key': {'type': 'apiKey', 'in': 'header', 'name': 'X-Api-Key'},
      'basic': {'type': 'http', 'scheme': 'basic'},
    }

    assert len(_adapt(tmp_path, security_schemes=schemes)) == 1

  def test_empty_security_schemes_has_no_oauth2_scheme(self, tmp_path):
    spec_path = tmp_path / 'spec.yaml'
    spec_path.write_text(yaml.safe_dump({
      'openapi': '3.0.0',
      'info': {'title': 'test', 'version': '1.0.0'},
      'paths': {'/pets': {'post': {'responses': {'200': {'description': 'ok'}}}}},
      'components': {'securitySchemes': {}},
    }, sort_keys=False))

    assert len(OpenApiEndpointAdapter().adapt_from_file(spec_path)) == 1


@pytest.mark.openapi
class TestOpenApiEndpointAdapterRequiredParamValues():
  # A required leaf, object, or array param gets one default value of its type
  def test_required_query_param_gets_a_single_default_value(self):
    endpoint = _adapt_plain_dict({'parameters': [
      {'name': 'q', 'in': 'query', 'required': True, 'schema': _STRING},
    ]})

    assert endpoint['query_param_names'][0]['is_required'] is True
    assert endpoint['query_param_names'][0]['values'] == ['']

  def test_required_object_body_param_gets_an_empty_object_value(self, tmp_path):
    schema = _object(
      {'meta': {'type': 'object', 'properties': {'x': _STRING}}},
      required=['meta'],
    )

    endpoints = _adapt(tmp_path, _body(schema))

    meta, child = endpoints[0]['body_param_names']
    assert meta['is_required'] is True
    assert meta['values'] == [{}]
    assert child['name'] == 'x'
    assert child['query'] == 'meta.x'
    assert child['body_param_name_id'] == 1
    assert 'values' not in child

  def test_required_array_body_param_gets_an_empty_array_value(self, tmp_path):
    schema = _object(
      {'tags': {'type': 'array', 'items': _STRING}},
      required=['tags'],
    )

    endpoints = _adapt(tmp_path, _body(schema))

    tags, element = endpoints[0]['body_param_names']
    assert tags['is_required'] is True
    assert tags['values'] == [[]]
    assert element['name'] == 'tagsElement'
    assert element['query'] == 'tags[*]'
    assert element['body_param_name_id'] == 1
    assert 'values' not in element

  # SchemaBuilder drops a literal param's own values when it builds the
  # endpoint param, so conversion always starts from no values and appends
  # the type default exactly once; forcing a build that keeps values covers
  # the already-has-values path, which must append rather than replace
  def test_required_param_that_already_has_values_keeps_them_and_appends(self):
    class _ValuesKeepingBuilder:
      def build(self, literal_params):
        return [{
          'name': 'q',
          'query': 'q',
          'is_required': True,
          'inferred_type': 'String',
          'is_deterministic': True,
          'id': 1,
          'query_param_name_id': None,
          'values': ['hello'],
        }]

    endpoint = {'id': 42}
    adapter = OpenApiEndpointAdapter()

    with patch.object(_adapter_module, 'SchemaBuilder', lambda *args: _ValuesKeepingBuilder()):
      adapter._OpenApiEndpointAdapter__convert_literal_component_param(
        endpoint, [{'name': 'q'}], 'query_param_name',
      )

    assert endpoint['query_param_names'][0]['values'] == ['hello', '']
    assert endpoint['query_param_names'][0]['is_required'] is True

  # The public conversion paths (query, body, response) each run once per
  # endpoint, so the extend branch is exercised directly: new params are
  # appended after the ones already on the endpoint
  def test_converting_params_twice_appends_to_the_existing_component(self):
    endpoint = {'id': 42, 'query_param_names': [{'name': 'preexisting'}]}

    adapter = OpenApiEndpointAdapter()
    adapter._OpenApiEndpointAdapter__convert_literal_component_param(
      endpoint,
      [{'name': 'q', 'query': 'q', 'required': False, 'id': 1, 'parent_id': None}],
      'query_param_name',
    )

    assert [param['name'] for param in endpoint['query_param_names']] == ['preexisting', 'q']
    assert endpoint['query_param_names'][0] == {'name': 'preexisting'}
    converted = endpoint['query_param_names'][1]
    assert converted['is_required'] is False
    assert 'values' not in converted
