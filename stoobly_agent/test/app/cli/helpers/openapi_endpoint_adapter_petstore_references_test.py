from pathlib import Path
from typing import Dict

import pytest

from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import (
  OpenApiEndpointAdapter,
  compute_openapi_endpoint_id,
  compute_openapi_service_id,
)

_PETSTORE_REF_SID = compute_openapi_service_id("petstore.swagger.io", "80")
_PETSTORE_REF_EID_POST_V1 = compute_openapi_endpoint_id(_PETSTORE_REF_SID, "/v1/pets", "POST")
_PETSTORE_REF_EID_POST_V2 = compute_openapi_endpoint_id(_PETSTORE_REF_SID, "/v2/pets", "POST")


@pytest.mark.openapi
class TestOpenApiEndpointAdapterPetstoreReferences():
  @pytest.fixture(scope='class')
  @classmethod
  def mock_data_directory_path(cls):
    return Path(__file__).parent.parent.parent.parent / 'mock_data'

  @pytest.fixture(scope='class')
  @classmethod
  def petstore_references_file_path(cls, mock_data_directory_path):
    return mock_data_directory_path / "petstore-references.yaml"

  @pytest.fixture(scope='class')
  @classmethod
  def open_api_endpoint_adapter(cls):
    return OpenApiEndpointAdapter()

  @pytest.fixture(scope='class')
  @classmethod
  def expected_get_v1_pets_ref(cls) -> Dict:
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
        {
          'body_param_name_id': None,
          'endpoint_id': _PETSTORE_REF_EID_POST_V1,
          'id': 3,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': True,
          'name': 'color',
          'query': 'color',
          'values': ['']
        },
        {
          'body_param_name_id': None,
          'endpoint_id': _PETSTORE_REF_EID_POST_V1,
          'id': 4,
          'inferred_type': 'Integer',
          'is_deterministic': True,
          'is_required': True,
          'name': 'age',
          'query': 'age',
          'values': [0]
        },
        {
          'body_param_name_id': None,
          'endpoint_id': _PETSTORE_REF_EID_POST_V1,
          'id': 5,
          'inferred_type': 'Hash',
          'is_deterministic': True,
          'is_required': False,
          'name': 'adoption',
          'query': 'adoption',
        },
        {
          'body_param_name_id': 5,
          'endpoint_id': _PETSTORE_REF_EID_POST_V1,
          'id': 6,
          'inferred_type': 'Boolean',
          'is_deterministic': True,
          'is_required': True,
          'name': 'adopted',
          'query': 'adoption.adopted',
          'values': [False],
        },
        {
          'body_param_name_id': 5,
          'endpoint_id': _PETSTORE_REF_EID_POST_V1,
          'id': 7,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': False,
          'name': 'shelter',
          'query': 'adoption.shelter',
        },
        {
          'body_param_name_id': None,
          'endpoint_id': _PETSTORE_REF_EID_POST_V1,
          'id': 8,
          'inferred_type': 'Integer',
          'is_deterministic': True,
          'is_required': True,
          'name': 'id',
          'query': 'id',
          'values': [0],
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

  @pytest.fixture(scope='class')
  @classmethod
  def expected_get_v2_pets_ref(cls) -> Dict:
    return {
      'host': 'petstore.swagger.io',
      'id': _PETSTORE_REF_EID_POST_V2,
      'service_id': _PETSTORE_REF_SID,
      'match_pattern': '/v2/pets',
      'method': 'POST',
      'path': '/v2/pets',
      'port': '80',
      'body_param_names': [
        {
          'body_param_name_id': None,
          'endpoint_id': _PETSTORE_REF_EID_POST_V2,
          'id': 1,
          'inferred_type': 'Hash',
          'is_deterministic': True,
          'is_required': False,
          'name': 'base',
          'query': 'base'
        },
        {
          'body_param_name_id': 1,
          'endpoint_id': _PETSTORE_REF_EID_POST_V2,
          'id': 2,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': True,
          'name': 'name',
          'query': 'base.name',
          'values': ['']
        },
        {
          'body_param_name_id': 1,
          'endpoint_id': _PETSTORE_REF_EID_POST_V2,
          'id': 3,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': False,
          'name': 'tag',
          'query': 'base.tag'
        },
        {
          'body_param_name_id': None,
          'endpoint_id': _PETSTORE_REF_EID_POST_V2,
          'id': 4,
          'inferred_type': 'Hash',
          'is_deterministic': True,
          'is_required': False,
          'name': 'extra',
          'query': 'extra'
        },
        {
          'body_param_name_id': 4,
          'endpoint_id': _PETSTORE_REF_EID_POST_V2,
          'id': 5,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': True,
          'name': 'color',
          'query': 'extra.color',
          'values': ['']
        },
        {
          'body_param_name_id': 4,
          'endpoint_id': _PETSTORE_REF_EID_POST_V2,
          'id': 6,
          'inferred_type': 'Integer',
          'is_deterministic': True,
          'is_required': True,
          'name': 'age',
          'query': 'extra.age',
          'values': [0]
        },
        {
          'body_param_name_id': 4,
          'endpoint_id': _PETSTORE_REF_EID_POST_V2,
          'id': 7,
          'inferred_type': 'Hash',
          'is_deterministic': True,
          'is_required': False,
          'name': 'adoption',
          'query': 'extra.adoption'
        },
        {
          'body_param_name_id': 7,
          'endpoint_id': _PETSTORE_REF_EID_POST_V2,
          'id': 8,
          'inferred_type': 'Boolean',
          'is_deterministic': True,
          'is_required': True,
          'name': 'adopted',
          'query': 'extra.adoption.adopted',
          'values': [False]
        },
        {
          'body_param_name_id': 7,
          'endpoint_id': _PETSTORE_REF_EID_POST_V2,
          'id': 9,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': False,
          'name': 'shelter',
          'query': 'extra.adoption.shelter'
        },
        {
          'body_param_name_id': None,
          'endpoint_id': _PETSTORE_REF_EID_POST_V2,
          'id': 10,
          'inferred_type': 'Integer',
          'is_deterministic': True,
          'is_required': True,
          'name': 'id',
          'query': 'id',
          'values': [0]}
        ],
        'path_segment_names': [
          {
            'name': 'v2',
            'type': 'static',
          },
          {
            'name': 'pets',
            'type': 'static',
          },
        ],
      }

  def test_adapt_from_file(self, open_api_endpoint_adapter, petstore_references_file_path, expected_get_v1_pets_ref, expected_get_v2_pets_ref):
    adapter = open_api_endpoint_adapter
    file_path = petstore_references_file_path

    endpoints = adapter.adapt_from_file(file_path)

    assert len(endpoints) == 2

    get_v1_pets_ref = endpoints[0]
    get_v2_pets_ref = endpoints[1]

    assert get_v1_pets_ref == expected_get_v1_pets_ref
    assert get_v2_pets_ref == expected_get_v2_pets_ref
