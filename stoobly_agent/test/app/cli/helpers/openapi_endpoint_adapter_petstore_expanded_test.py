from pathlib import Path
from typing import Dict

import pytest

from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import (
  OpenApiEndpointAdapter,
  compute_openapi_endpoint_id,
  compute_openapi_service_id,
)

_PETSTORE_EXPANDED_SID = compute_openapi_service_id("petstore.swagger.io", "443")
_PETSTORE_EXPANDED_EID_GET_PETS = compute_openapi_endpoint_id(_PETSTORE_EXPANDED_SID, "/v2/pets", "GET")
_PETSTORE_EXPANDED_EID_POST_PETS = compute_openapi_endpoint_id(_PETSTORE_EXPANDED_SID, "/v2/pets", "POST")
_PETSTORE_EXPANDED_EID_GET_PETS_ID = compute_openapi_endpoint_id(_PETSTORE_EXPANDED_SID, "/v2/pets/%", "GET")
_PETSTORE_EXPANDED_EID_DELETE_PETS_ID = compute_openapi_endpoint_id(_PETSTORE_EXPANDED_SID, "/v2/pets/%", "DELETE")


@pytest.mark.openapi
class TestOpenApiEndpointAdapterPetstoreExpanded():
  @pytest.fixture(scope='class')
  @classmethod
  def mock_data_directory_path(cls):
    return Path(__file__).parent.parent.parent.parent / 'mock_data'

  @pytest.fixture(scope='class')
  @classmethod
  def petstore_expanded_file_path(cls, mock_data_directory_path):
    return mock_data_directory_path / "petstore-expanded.yaml"

  @pytest.fixture(scope='class')
  @classmethod
  def open_api_endpoint_adapter(cls):
    return OpenApiEndpointAdapter()

  @pytest.fixture(scope='class')
  @classmethod
  def expected_v2_get_pets_endpoint(cls) -> Dict:
    return {
      'id': _PETSTORE_EXPANDED_EID_GET_PETS,
      'service_id': _PETSTORE_EXPANDED_SID,
      'method': 'GET',
      'host': 'petstore.swagger.io',
      'port': '443',
      'match_pattern': '/v2/pets',
      'path': '/v2/pets',
      'query_param_names': [
        {
          'endpoint_id': _PETSTORE_EXPANDED_EID_GET_PETS,
          'id': 1,
          'inferred_type': 'Array',
          'is_deterministic': True,
          'is_required': False,
          'name': 'tags',
          'query': 'tags',
          'query_param_name_id': None,
        },
        {
          'endpoint_id': _PETSTORE_EXPANDED_EID_GET_PETS,
          'id': 2,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': False,
          'name': 'tagsElement',
          'query': 'tags[*]',
          'query_param_name_id': 1,
        },
        {
          'endpoint_id': _PETSTORE_EXPANDED_EID_GET_PETS,
          'id': 3,
          'inferred_type': 'Integer',
          'is_deterministic': True,
          'is_required': False,
          'name': 'limit',
          'query': 'limit',
          'query_param_name_id': None,
        }
      ],
      'path_segment_names': [
        {
          'name': 'v2',
          'type': 'static'
        },
        {
          'name': 'pets',
          'type': 'static'
        }
      ],
      'response_param_names': [
        {
          'endpoint_id': _PETSTORE_EXPANDED_EID_GET_PETS,
          'id': 1,
          'inferred_type': 'Hash',
          'is_deterministic': True,
          'is_required': False,
          'name': 'Element',
          'query': '[*]',
          'response_param_name_id': None
        },
        {
          'endpoint_id': _PETSTORE_EXPANDED_EID_GET_PETS,
          'id': 2,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': True,
          'name': 'name',
          'query': '[*].name',
          'response_param_name_id': 1,
          'values': ['']
        },
        {
          'endpoint_id': _PETSTORE_EXPANDED_EID_GET_PETS,
          'id': 3,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': False,
          'name': 'tag',
          'query': '[*].tag',
          'response_param_name_id': 1
        },
        {
          'endpoint_id': _PETSTORE_EXPANDED_EID_GET_PETS,
          'id': 4,
          'inferred_type': 'Integer',
          'is_deterministic': True,
          'is_required': True,
          'name': 'id',
          'query': '[*].id',
          'response_param_name_id': 1,
          'values': [0]
        },
      ]
    }

  @pytest.fixture(scope='class')
  @classmethod
  def expected_v2_post_pets_endpoint(cls) -> Dict:
    return {
      'id': _PETSTORE_EXPANDED_EID_POST_PETS,
      'service_id': _PETSTORE_EXPANDED_SID,
      'method': 'POST',
      'host': 'petstore.swagger.io',
      'port': '443',
      'match_pattern': '/v2/pets',
      'path': '/v2/pets',
      'body_param_names': [
        {
          'body_param_name_id': None,
          'endpoint_id': _PETSTORE_EXPANDED_EID_POST_PETS,
          'id': 1,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': True,
          'name': 'name',
          'query': 'name',
          'values': [''],
        },
        {
          'body_param_name_id': None,
          'endpoint_id': _PETSTORE_EXPANDED_EID_POST_PETS,
          'id': 2,
          'inferred_type': 'String',
          'is_deterministic': True,
          'is_required': False,
          'name': 'tag',
          'query': 'tag',
        },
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
      'response_param_names': [
        {
            'endpoint_id': _PETSTORE_EXPANDED_EID_POST_PETS,
            'id': 1,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': True,
            'name': 'name',
            'query': 'name',
            'response_param_name_id': None,
            'values': [''],
        },
        {
            'endpoint_id': _PETSTORE_EXPANDED_EID_POST_PETS,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tag',
            'query': 'tag',
            'response_param_name_id': None,
        },
        {
            'endpoint_id': _PETSTORE_EXPANDED_EID_POST_PETS,
            'id': 3,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': True,
            'name': 'id',
            'query': 'id',
            'response_param_name_id': None,
            'values': [0],
        },
      ],
    }

  @pytest.fixture(scope='class')
  @classmethod
  def expected_v2_get_pets_id_endpoint(cls) -> Dict:
    return {
      'id': _PETSTORE_EXPANDED_EID_GET_PETS_ID,
      'service_id': _PETSTORE_EXPANDED_SID,
      'method': 'GET',
      'host': 'petstore.swagger.io',
      'port': '443',
      'path': '/v2/pets/{id}',
      'match_pattern': '/v2/pets/%',
      'aliases': [{'id': 1, 'name': '{id}'}],
      'path_segment_names': [
          {
              'name': 'v2',
              'type': 'static',
          },
          {
              'name': 'pets',
              'type': 'static',
          },
          {
              'name': ':id',
              'type': 'alias',
          },
      ],
      'response_param_names': [
          {
              'endpoint_id': _PETSTORE_EXPANDED_EID_GET_PETS_ID,
              'id': 1,
              'inferred_type': 'String',
              'is_deterministic': True,
              'is_required': True,
              'name': 'name',
              'query': 'name',
              'response_param_name_id': None,
              'values': [''],
          },
          {
              'endpoint_id': _PETSTORE_EXPANDED_EID_GET_PETS_ID,
              'id': 2,
              'inferred_type': 'String',
              'is_deterministic': True,
              'is_required': False,
              'name': 'tag',
              'query': 'tag',
              'response_param_name_id': None,
          },
          {
              'endpoint_id': _PETSTORE_EXPANDED_EID_GET_PETS_ID,
              'id': 3,
              'inferred_type': 'Integer',
              'is_deterministic': True,
              'is_required': True,
              'name': 'id',
              'query': 'id',
              'response_param_name_id': None,
              'values': [0],
          },
      ],
    }

  @pytest.fixture(scope='class')
  @classmethod
  def expected_v2_delete_pets_id_endpoint(cls) -> Dict:
    return {
      'id': _PETSTORE_EXPANDED_EID_DELETE_PETS_ID,
      'service_id': _PETSTORE_EXPANDED_SID,
      'method': 'DELETE',
      'host': 'petstore.swagger.io',
      'path': '/v2/pets/{id}',
      'match_pattern': '/v2/pets/%',
      'port': '443',
      'aliases': [{'id': 1, 'name': '{id}'}],
      'path_segment_names': [
        {
          'name': 'v2',
          'type': 'static',
        },
        {
          'name': 'pets',
          'type': 'static',
        },
        {
          'name': ':id',
          'type': 'alias',
        },
      ],
    }

  def test_adapt_from_file(self, open_api_endpoint_adapter, petstore_expanded_file_path, expected_v2_get_pets_endpoint, expected_v2_post_pets_endpoint, expected_v2_get_pets_id_endpoint, expected_v2_delete_pets_id_endpoint):
    adapter = open_api_endpoint_adapter
    file_path = petstore_expanded_file_path

    endpoints = adapter.adapt_from_file(file_path)

    assert len(endpoints) == 4

    get_pets_endpoint = endpoints[0]
    post_gets_endpoint = endpoints[1]
    get_pets_id_endpoint = endpoints[2]
    delete_pets_id_endpoint = endpoints[3]

    assert get_pets_endpoint == expected_v2_get_pets_endpoint
    assert post_gets_endpoint == expected_v2_post_pets_endpoint
    assert get_pets_id_endpoint == expected_v2_get_pets_id_endpoint
    assert delete_pets_id_endpoint == expected_v2_delete_pets_id_endpoint
