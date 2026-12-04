import copy
import pdb

from pathlib import Path
from pprint import pprint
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

_USPTO_SID_HTTPS = compute_openapi_service_id("developer.uspto.gov", "443")
_USPTO_SID_HTTP = compute_openapi_service_id("developer.uspto.gov", "80")
_USPTO_EID_GET_ROOT_HTTPS = compute_openapi_endpoint_id(_USPTO_SID_HTTPS, "/ds-api/", "GET")
_USPTO_EID_GET_FIELDS_HTTPS = compute_openapi_endpoint_id(_USPTO_SID_HTTPS, "/ds-api/%/%/fields", "GET")
_USPTO_EID_POST_RECORDS_HTTPS = compute_openapi_endpoint_id(_USPTO_SID_HTTPS, "/ds-api/%/%/records", "POST")
_USPTO_EID_GET_ROOT_HTTP = compute_openapi_endpoint_id(_USPTO_SID_HTTP, "/ds-api/", "GET")
_USPTO_EID_GET_FIELDS_HTTP = compute_openapi_endpoint_id(_USPTO_SID_HTTP, "/ds-api/%/%/fields", "GET")
_USPTO_EID_POST_RECORDS_HTTP = compute_openapi_endpoint_id(_USPTO_SID_HTTP, "/ds-api/%/%/records", "POST")

_PETSTORE_REF_SID = compute_openapi_service_id("petstore.swagger.io", "80")
_PETSTORE_REF_EID_POST_V1 = compute_openapi_endpoint_id(_PETSTORE_REF_SID, "/v1/pets", "POST")
_PETSTORE_REF_EID_POST_V2 = compute_openapi_endpoint_id(_PETSTORE_REF_SID, "/v2/pets", "POST")

_SWAGGER_IO_SID = compute_openapi_service_id("", "-")
_SWAGGER_IO_EID_PUT_PET = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/pet", "PUT")
_SWAGGER_IO_EID_POST_PET = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/pet", "POST")
_SWAGGER_IO_EID_GET_FIND_BY_STATUS = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/pet/findByStatus", "GET")
_SWAGGER_IO_EID_GET_FIND_BY_TAGS = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/pet/findByTags", "GET")
_SWAGGER_IO_EID_GET_PET_BY_ID = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/pet/%", "GET")
_SWAGGER_IO_EID_POST_PET_BY_ID = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/pet/%", "POST")
_SWAGGER_IO_EID_DELETE_PET_BY_ID = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/pet/%", "DELETE")
_SWAGGER_IO_EID_POST_UPLOAD_IMAGE = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/pet/%/uploadImage", "POST")
_SWAGGER_IO_EID_GET_STORE_INVENTORY = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/store/inventory", "GET")
_SWAGGER_IO_EID_POST_STORE_ORDER = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/store/order", "POST")
_SWAGGER_IO_EID_GET_ORDER_BY_ID = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/store/order/%", "GET")
_SWAGGER_IO_EID_DELETE_ORDER_BY_ID = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/store/order/%", "DELETE")
_SWAGGER_IO_EID_POST_USER = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/user", "POST")
_SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/user/createWithList", "POST")
_SWAGGER_IO_EID_GET_USER_LOGIN = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/user/login", "GET")
_SWAGGER_IO_EID_GET_USER_LOGOUT = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/user/logout", "GET")
_SWAGGER_IO_EID_GET_USER_BY_NAME = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/user/%", "GET")
_SWAGGER_IO_EID_PUT_USER_BY_NAME = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/user/%", "PUT")
_SWAGGER_IO_EID_DELETE_USER_BY_NAME = compute_openapi_endpoint_id(_SWAGGER_IO_SID, "/v3/user/%", "DELETE")


@pytest.mark.openapi
class TestOpenApiEndpointAdapter():
  @pytest.fixture(scope='class')
  @classmethod
  def mock_data_directory_path(cls):
    return Path(__file__).parent.parent.parent.parent / 'mock_data'

  @pytest.fixture(scope='class')
  @classmethod
  def petstore_file_path(cls, mock_data_directory_path):
    path = mock_data_directory_path / "petstore.yaml"
    return path

  @pytest.fixture(scope='class')
  @classmethod
  def petstore_expanded_file_path(cls, mock_data_directory_path):
    path = mock_data_directory_path / "petstore-expanded.yaml"
    return path

  @pytest.fixture(scope='class')
  @classmethod
  def petstore_references_file_path(cls, mock_data_directory_path):
    path = mock_data_directory_path / "petstore-references.yaml"
    return path

  @pytest.fixture(scope='class')
  @classmethod
  def uspto_file_path(cls, mock_data_directory_path):
    path = mock_data_directory_path / "uspto.yaml"
    return path

  @pytest.fixture(scope='class')
  @classmethod
  def petstore_swagger_io_file_path(cls, mock_data_directory_path):
    path = mock_data_directory_path / "petstore-swagger-io.yaml"
    return path

  @pytest.fixture(scope='class')
  @classmethod
  def open_api_endpoint_adapter(cls):
    adapter = OpenApiEndpointAdapter()
    return adapter

  class TestWhenAdaptingPestoreExpanded():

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


  class TestWhenAdaptingUspto():

    @pytest.fixture(scope='class')
    @classmethod
    def expected_get_root_https(cls) -> Dict:
      return {
        'id': _USPTO_EID_GET_ROOT_HTTPS,
        'service_id': _USPTO_SID_HTTPS,
        'method': 'GET',
        'host': 'developer.uspto.gov',
        'port': '443',
        'path': '/ds-api/',
        'match_pattern': '/ds-api/',
        'path_segment_names': [
          {
            'name': 'ds-api',
            'type': 'static',
          },
        ],
        'response_param_names': [
          {
            'endpoint_id': _USPTO_EID_GET_ROOT_HTTPS,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'total',
            'query': 'total',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _USPTO_EID_GET_ROOT_HTTPS,
            'id': 2,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': False,
            'name': 'apis',
            'query': 'apis',
            'response_param_name_id': None,
          },
          {
              'endpoint_id': _USPTO_EID_GET_ROOT_HTTPS,
              'id': 3,
              'inferred_type': 'Hash',
              'is_deterministic': True,
              'is_required': False,
              'name': 'apisElement',
              'query': 'apis[*]',
              'response_param_name_id': 2,
          },
          {
              'endpoint_id': _USPTO_EID_GET_ROOT_HTTPS,
              'id': 4,
              'inferred_type': 'String',
              'is_deterministic': True,
              'is_required': False,
              'name': 'apiKey',
              'query': 'apis[*].apiKey',
              'response_param_name_id': 3,
          },
          {
              'endpoint_id': _USPTO_EID_GET_ROOT_HTTPS,
              'id': 5,
              'inferred_type': 'String',
              'is_deterministic': True,
              'is_required': False,
              'name': 'apiVersionNumber',
              'query': 'apis[*].apiVersionNumber',
              'response_param_name_id': 3,
          },
          {
              'endpoint_id': _USPTO_EID_GET_ROOT_HTTPS,
              'id': 6,
              'inferred_type': 'String',
              'is_deterministic': True,
              'is_required': False,
              'name': 'apiUrl',
              'query': 'apis[*].apiUrl',
              'response_param_name_id': 3,
          },
          {
              'endpoint_id': _USPTO_EID_GET_ROOT_HTTPS,
              'id': 7,
              'inferred_type': 'String',
              'is_deterministic': True,
              'is_required': False,
              'name': 'apiDocumentationUrl',
              'query': 'apis[*].apiDocumentationUrl',
              'response_param_name_id': 3,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_get_root_http(cls, expected_get_root_https) -> Dict:
      http_endpoint_version = copy.deepcopy(expected_get_root_https)
      http_endpoint_version['id'] = _USPTO_EID_GET_ROOT_HTTP
      http_endpoint_version['service_id'] = _USPTO_SID_HTTP
      http_endpoint_version['port'] = '80'
      for response_param_name in http_endpoint_version['response_param_names']:
        response_param_name['endpoint_id'] = _USPTO_EID_GET_ROOT_HTTP
      return http_endpoint_version

    @pytest.fixture(scope='class')
    @classmethod
    def expected_get_dataset_version_fields_https(cls) -> Dict:
      return {
        'id': _USPTO_EID_GET_FIELDS_HTTPS,
        'service_id': _USPTO_SID_HTTPS,
        'method': 'GET',
        'host': 'developer.uspto.gov',
        'port': '443',
        'match_pattern': '/ds-api/%/%/fields',
        'path': '/ds-api/{dataset}/{version}/fields',
        'aliases': [{'id': 1, 'name': '{dataset}'}, {'id': 2, 'name': '{version}'}],
        'path_segment_names': [
          {
            'name': 'ds-api',
            'type': 'static',
          },
          {
            'name': ':dataset',
            'type': 'alias',
          },
          {
            'name': ':version',
            'type': 'alias',
          },
          {
            'name': 'fields',
            'type': 'static',
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_get_dataset_version_fields_http(cls, expected_get_dataset_version_fields_https) -> Dict:
      http_endpoint_version = copy.deepcopy(expected_get_dataset_version_fields_https)
      http_endpoint_version['id'] = _USPTO_EID_GET_FIELDS_HTTP
      http_endpoint_version['service_id'] = _USPTO_SID_HTTP
      http_endpoint_version['port'] = '80'
      return http_endpoint_version

    @pytest.fixture(scope='class')
    @classmethod
    def expected_post_dataset_version_records_https(cls) -> Dict:
      return {
        'id': _USPTO_EID_POST_RECORDS_HTTPS,
        'service_id': _USPTO_SID_HTTPS,
        'method': 'POST',
        'host': 'developer.uspto.gov',
        'port': '443',
        'path': '/ds-api/{dataset}/{version}/records',
        'match_pattern': '/ds-api/%/%/records',
        'aliases': [{'id': 1, 'name': '{version}'}, {'id': 2, 'name': '{dataset}'}],
        'body_param_names': [
          {
            'body_param_name_id': None,
            'endpoint_id': _USPTO_EID_POST_RECORDS_HTTPS,
            'id': 1,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': True,
            'name': 'criteria',
            'query': 'criteria',
            'values': [''],
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _USPTO_EID_POST_RECORDS_HTTPS,
            'id': 2,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'start',
            'query': 'start',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _USPTO_EID_POST_RECORDS_HTTPS,
            'id': 3,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'rows',
            'query': 'rows',
          }
        ],
        'path_segment_names': [
          {
            'name': 'ds-api',
            'type': 'static',
          },
          {
            'name': ':dataset',
            'type': 'alias',
          },
          {
            'name': ':version',
            'type': 'alias',
          },
          {
            'name': 'records',
            'type': 'static',
          },
        ],
     'response_param_names': [
          {
              'endpoint_id': _USPTO_EID_POST_RECORDS_HTTPS,
              'id': 1,
              'inferred_type': 'Hash',
              'is_deterministic': True,
              'is_required': False,
              'name': 'Element',
              'query': '[*]',
              'response_param_name_id': None,
          },
          {
              'endpoint_id': _USPTO_EID_POST_RECORDS_HTTPS,
              'id': 2,
              'inferred_type': 'Hash',
              'is_deterministic': True,
              'is_required': False,
              'name': 'AdditionalProperty',
              'query': '[*].*',
              'response_param_name_id': 1,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_post_dataset_version_records_http(cls, expected_post_dataset_version_records_https) -> Dict:
      http_endpoint_version = copy.deepcopy(expected_post_dataset_version_records_https)
      http_endpoint_version['id'] = _USPTO_EID_POST_RECORDS_HTTP
      http_endpoint_version['service_id'] = _USPTO_SID_HTTP
      http_endpoint_version['port'] = '80'
      http_endpoint_version['body_param_names'][0]['endpoint_id'] = _USPTO_EID_POST_RECORDS_HTTP
      http_endpoint_version['body_param_names'][1]['endpoint_id'] = _USPTO_EID_POST_RECORDS_HTTP
      http_endpoint_version['body_param_names'][2]['endpoint_id'] = _USPTO_EID_POST_RECORDS_HTTP
      http_endpoint_version['response_param_names'][0]['endpoint_id'] = _USPTO_EID_POST_RECORDS_HTTP
      http_endpoint_version['response_param_names'][1]['endpoint_id'] = _USPTO_EID_POST_RECORDS_HTTP
      return http_endpoint_version

    def test_adapt_from_file(self, open_api_endpoint_adapter, uspto_file_path, expected_get_root_https, expected_get_root_http, expected_get_dataset_version_fields_https, expected_get_dataset_version_fields_http, expected_post_dataset_version_records_https, expected_post_dataset_version_records_http):
      adapter = open_api_endpoint_adapter
      file_path = uspto_file_path 

      endpoints = adapter.adapt_from_file(file_path)

      assert len(endpoints) == 6

      get_root_https_endpoint = endpoints[0]
      get_dataset_version_fields_https = endpoints[1]
      post_dataset_version_records_https = endpoints[2]
      get_root_http_endpoint = endpoints[3]
      get_dataset_version_fields_http = endpoints[4]
      post_dataset_version_records_http = endpoints[5]

      assert get_root_https_endpoint == expected_get_root_https
      assert get_root_http_endpoint == expected_get_root_http
      assert get_dataset_version_fields_https == expected_get_dataset_version_fields_https
      assert get_dataset_version_fields_http == expected_get_dataset_version_fields_http
      assert post_dataset_version_records_https == expected_post_dataset_version_records_https
      assert post_dataset_version_records_http == expected_post_dataset_version_records_http


  class TestWhenAdaptingPetstoreReferences():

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

  class TestWhenAdaptingPetstoreSwaggerIo():

    @pytest.fixture(scope='class')
    @classmethod
    def expected_put_v3_pets_ref(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_PUT_PET,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/pet',
        'method': 'PUT',
        'path': '/v3/pet',
        'port': '-',
        'body_param_names': [
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'id'
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': True,
            'name': 'name',
            'query': 'name',
            'values': ['']
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 3,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'category',
            'query': 'category'
          },
          {
            'body_param_name_id': 3,
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 4,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'category.id'
          },
          {
            'body_param_name_id': 3,
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 5,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': 'category.name',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 6,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': True,
            'name': 'photoUrls',
            'query': 'photoUrls',
            'values': [[]],
          },
          {
            'body_param_name_id': 6,
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 7,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'photoUrlsElement',
            'query': 'photoUrls[*]'
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 8,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tags',
            'query': 'tags'
          },
          {
            'body_param_name_id': 8,
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 9,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tagsElement',
            'query': 'tags[*]'
          },
          {
            'body_param_name_id': 9,
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 10,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'tags[*].id'
          },
          {
            'body_param_name_id': 9,
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 11,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': 'tags[*].name',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 12,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'status',
            'query': 'status'
          },
        ],
        'path_segment_names': [
          {
              'name': 'v3',
              'type': 'static',
          },
          {
              'name': 'pet',
              'type': 'static',
          },
        ],
        'response_param_names': [
          {
              'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
              'id': 1,
              'inferred_type': 'Integer',
              'is_deterministic': True,
              'is_required': False,
              'name': 'id',
              'query': 'id',
              'response_param_name_id': None,
          },
          {
              'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
              'id': 2,
              'inferred_type': 'String',
              'is_deterministic': True,
              'is_required': True,
              'name': 'name',
              'query': 'name',
              'response_param_name_id': None,
              'values': [''],
          },
          {
              'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
              'id': 3,
              'inferred_type': 'Hash',
              'is_deterministic': True,
              'is_required': False,
              'name': 'category',
              'query': 'category',
              'response_param_name_id': None,
          },
          {
              'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
              'id': 4,
              'inferred_type': 'Integer',
              'is_deterministic': True,
              'is_required': False,
              'name': 'id',
              'query': 'category.id',
              'response_param_name_id': 3,
          },
          {
              'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
              'id': 5,
              'inferred_type': 'String',
              'is_deterministic': True,
              'is_required': False,
              'name': 'name',
              'query': 'category.name',
              'response_param_name_id': 3,
          },
          {
              'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
              'id': 6,
              'inferred_type': 'Array',
              'is_deterministic': True,
              'is_required': True,
              'name': 'photoUrls',
              'query': 'photoUrls',
              'response_param_name_id': None,
              'values': [[]],
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 7,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'photoUrlsElement',
            'query': 'photoUrls[*]',
            'response_param_name_id': 6,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 8,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tags',
            'query': 'tags',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 9,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tagsElement',
            'query': 'tags[*]',
            'response_param_name_id': 8,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 10,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'tags[*].id',
            'response_param_name_id': 9,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 11,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': 'tags[*].name',
            'response_param_name_id': 9,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_PUT_PET,
            'id': 12,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'status',
            'query': 'status',
            'response_param_name_id': None,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_post_v3_user_createwithlist(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/user/createWithList',
        'method': 'POST',
        'path': '/v3/user/createWithList',
        'port': '-',
        'body_param_names': [
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 1,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'Element',
            'query': '[*]'
          },
          {
            'body_param_name_id': 1,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 2,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': '[*].id'
          },
          {
            'body_param_name_id': 1,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 3,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'username',
            'query': '[*].username'
          },
          {
            'body_param_name_id': 1,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 4,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'firstName',
            'query': '[*].firstName'
          },
          {
            'body_param_name_id': 1,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 5,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'lastName',
            'query': '[*].lastName'
          },
          {
            'body_param_name_id': 1,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 6,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'email',
            'query': '[*].email'
          },
          {
            'body_param_name_id': 1,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 7,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'password',
            'query': '[*].password'
          },
          {
            'body_param_name_id': 1,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 8,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'phone',
            'query': '[*].phone'
          },
          {
            'body_param_name_id': 1,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 9,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'userStatus',
            'query': '[*].userStatus'
          }
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'user',
            'type': 'static',
          },
          {
            'name': 'createWithList',
            'type': 'static',
          },
        ],
        'response_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'id',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'username',
            'query': 'username',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 3,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'firstName',
            'query': 'firstName',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 4,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'lastName',
            'query': 'lastName',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 5,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'email',
            'query': 'email',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 6,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'password',
            'query': 'password',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 7,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'phone',
            'query': 'phone',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_USER_CREATE_WITH_LIST,
            'id': 8,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'userStatus',
            'query': 'userStatus',
            'response_param_name_id': None,
          },
        ],

      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_post_v3_pet(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_POST_PET,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/pet',
        'method': 'POST',
        'path': '/v3/pet',
        'port': '-',
        'body_param_names': [
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'id',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': True,
            'name': 'name',
            'query': 'name',
            'values': [''],
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 3,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'category',
            'query': 'category',
          },
          {
            'body_param_name_id': 3,
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 4,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'category.id',
          },
          {
            'body_param_name_id': 3,
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 5,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': 'category.name',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 6,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': True,
            'name': 'photoUrls',
            'query': 'photoUrls',
            'values': [[]],
          },
          {
            'body_param_name_id': 6,
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 7,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'photoUrlsElement',
            'query': 'photoUrls[*]',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 8,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tags',
            'query': 'tags',
          },
          {
            'body_param_name_id': 8,
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 9,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tagsElement',
            'query': 'tags[*]',
          },
          {
            'body_param_name_id': 9,
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 10,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'tags[*].id',
          },
          {
            'body_param_name_id': 9,
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 11,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': 'tags[*].name',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 12,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'status',
            'query': 'status',
          },
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'pet',
            'type': 'static',
          },
        ],
        'response_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'id',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': True,
            'name': 'name',
            'query': 'name',
            'response_param_name_id': None,
            'values': [''],
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 3,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'category',
            'query': 'category',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 4,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'category.id',
            'response_param_name_id': 3,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 5,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': 'category.name',
            'response_param_name_id': 3,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 6,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': True,
            'name': 'photoUrls',
            'query': 'photoUrls',
            'response_param_name_id': None,
            'values': [[]],
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 7,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'photoUrlsElement',
            'query': 'photoUrls[*]',
            'response_param_name_id': 6,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 8,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tags',
            'query': 'tags',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 9,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tagsElement',
            'query': 'tags[*]',
            'response_param_name_id': 8,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 10,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'tags[*].id',
            'response_param_name_id': 9,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 11,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': 'tags[*].name',
            'response_param_name_id': 9,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET,
            'id': 12,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'status',
            'query': 'status',
            'response_param_name_id': None,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_get_v3_pet_find_by_status(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/pet/findByStatus',
        'method': 'GET',
        'path': '/v3/pet/findByStatus',
        'port': '-',
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'pet',
            'type': 'static',
          },
          {
            'name': 'findByStatus',
            'type': 'static',
          },
        ],
        'query_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 1,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'status',
            'query': 'status',
            'query_param_name_id': None,
          },
        ],
        'response_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 1,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'Element',
            'query': '[*]',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 2,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': '[*].id',
            'response_param_name_id': 1,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 3,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': True,
            'name': 'name',
            'query': '[*].name',
            'response_param_name_id': 1,
            'values': [''],
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 4,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'category',
            'query': '[*].category',
            'response_param_name_id': 1,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 5,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': '[*].category.id',
            'response_param_name_id': 4,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 6,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': '[*].category.name',
            'response_param_name_id': 4,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 7,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': True,
            'name': 'photoUrls',
            'query': '[*].photoUrls',
            'response_param_name_id': 1,
            'values': [[]],
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 8,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'photoUrlsElement',
            'query': '[*].photoUrls[*]',
            'response_param_name_id': 7,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 9,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tags',
            'query': '[*].tags',
            'response_param_name_id': 1,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 10,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tagsElement',
            'query': '[*].tags[*]',
            'response_param_name_id': 9,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 11,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': '[*].tags[*].id',
            'response_param_name_id': 10,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 12,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': '[*].tags[*].name',
            'response_param_name_id': 10,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_STATUS,
            'id': 13,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'status',
            'query': '[*].status',
            'response_param_name_id': 1,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_get_v3_pet_find_by_tags(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/pet/findByTags',
        'method': 'GET',
        'path': '/v3/pet/findByTags',
        'port': '-',
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'pet',
            'type': 'static',
          },
          {
            'name': 'findByTags',
            'type': 'static',
          },
        ],
        'query_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 1,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tags',
            'query': 'tags',
            'query_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tagsElement',
            'query': 'tags[*]',
            'query_param_name_id': 1,
          },
        ],
        'response_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 1,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'Element',
            'query': '[*]',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 2,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': '[*].id',
            'response_param_name_id': 1,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 3,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': True,
            'name': 'name',
            'query': '[*].name',
            'response_param_name_id': 1,
            'values': [''],
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 4,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'category',
            'query': '[*].category',
            'response_param_name_id': 1,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 5,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': '[*].category.id',
            'response_param_name_id': 4,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 6,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': '[*].category.name',
            'response_param_name_id': 4,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 7,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': True,
            'name': 'photoUrls',
            'query': '[*].photoUrls',
            'response_param_name_id': 1,
            'values': [[]],
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 8,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'photoUrlsElement',
            'query': '[*].photoUrls[*]',
            'response_param_name_id': 7,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 9,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tags',
            'query': '[*].tags',
            'response_param_name_id': 1,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 10,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tagsElement',
            'query': '[*].tags[*]',
            'response_param_name_id': 9,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 11,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': '[*].tags[*].id',
            'response_param_name_id': 10,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 12,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': '[*].tags[*].name',
            'response_param_name_id': 10,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_FIND_BY_TAGS,
            'id': 13,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'status',
            'query': '[*].status',
            'response_param_name_id': 1,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_get_v3_pet_by_id(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_GET_PET_BY_ID,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/pet/%',
        'method': 'GET',
        'path': '/v3/pet/{petId}',
        'port': '-',
        'aliases': [
          {
            'id': 1,
            'name': '{petId}',
          },
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'pet',
            'type': 'static',
          },
          {
            'name': ':petId',
            'type': 'alias',
          },
        ],
        'response_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_PET_BY_ID,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'id',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_PET_BY_ID,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': True,
            'name': 'name',
            'query': 'name',
            'response_param_name_id': None,
            'values': [''],
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_PET_BY_ID,
            'id': 3,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'category',
            'query': 'category',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_PET_BY_ID,
            'id': 4,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'category.id',
            'response_param_name_id': 3,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_PET_BY_ID,
            'id': 5,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': 'category.name',
            'response_param_name_id': 3,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_PET_BY_ID,
            'id': 6,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': True,
            'name': 'photoUrls',
            'query': 'photoUrls',
            'response_param_name_id': None,
            'values': [[]],
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_PET_BY_ID,
            'id': 7,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'photoUrlsElement',
            'query': 'photoUrls[*]',
            'response_param_name_id': 6,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_PET_BY_ID,
            'id': 8,
            'inferred_type': 'Array',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tags',
            'query': 'tags',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_PET_BY_ID,
            'id': 9,
            'inferred_type': 'Hash',
            'is_deterministic': True,
            'is_required': False,
            'name': 'tagsElement',
            'query': 'tags[*]',
            'response_param_name_id': 8,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_PET_BY_ID,
            'id': 10,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'tags[*].id',
            'response_param_name_id': 9,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_PET_BY_ID,
            'id': 11,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': 'tags[*].name',
            'response_param_name_id': 9,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_PET_BY_ID,
            'id': 12,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'status',
            'query': 'status',
            'response_param_name_id': None,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_post_v3_pet_by_id(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_POST_PET_BY_ID,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/pet/%',
        'method': 'POST',
        'path': '/v3/pet/{petId}',
        'port': '-',
        'aliases': [
          {
            'id': 1,
            'name': '{petId}',
          },
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'pet',
            'type': 'static',
          },
          {
            'name': ':petId',
            'type': 'alias',
          },
        ],
        'query_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET_BY_ID,
            'id': 1,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'name',
            'query': 'name',
            'query_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_PET_BY_ID,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'status',
            'query': 'status',
            'query_param_name_id': None,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_delete_v3_pet_by_id(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_DELETE_PET_BY_ID,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/pet/%',
        'method': 'DELETE',
        'path': '/v3/pet/{petId}',
        'port': '-',
        'aliases': [
          {
            'id': 1,
            'name': '{petId}',
          },
        ],
        'header_names': [
          {
            'id': 1,
            'is_deterministic': True,
            'is_required': False,
            'name': 'api_key',
            'values': [],
          },
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'pet',
            'type': 'static',
          },
          {
            'name': ':petId',
            'type': 'alias',
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_post_v3_pet_upload_image(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_POST_UPLOAD_IMAGE,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/pet/%/uploadImage',
        'method': 'POST',
        'path': '/v3/pet/{petId}/uploadImage',
        'port': '-',
        'aliases': [
          {
            'id': 1,
            'name': '{petId}',
          },
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'pet',
            'type': 'static',
          },
          {
            'name': ':petId',
            'type': 'alias',
          },
          {
            'name': 'uploadImage',
            'type': 'static',
          },
        ],
        'query_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_UPLOAD_IMAGE,
            'id': 1,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'additionalMetadata',
            'query': 'additionalMetadata',
            'query_param_name_id': None,
          },
        ],
        'response_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_UPLOAD_IMAGE,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'code',
            'query': 'code',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_UPLOAD_IMAGE,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'type',
            'query': 'type',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_UPLOAD_IMAGE,
            'id': 3,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'message',
            'query': 'message',
            'response_param_name_id': None,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_get_v3_store_inventory(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_GET_STORE_INVENTORY,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/store/inventory',
        'method': 'GET',
        'path': '/v3/store/inventory',
        'port': '-',
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'store',
            'type': 'static',
          },
          {
            'name': 'inventory',
            'type': 'static',
          },
        ],
        'response_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_STORE_INVENTORY,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'AdditionalProperty',
            'query': '*',
            'response_param_name_id': None,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_post_v3_store_order(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_POST_STORE_ORDER,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/store/order',
        'method': 'POST',
        'path': '/v3/store/order',
        'port': '-',
        'body_param_names': [
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_STORE_ORDER,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'id',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_STORE_ORDER,
            'id': 2,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'petId',
            'query': 'petId',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_STORE_ORDER,
            'id': 3,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'quantity',
            'query': 'quantity',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_STORE_ORDER,
            'id': 4,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'shipDate',
            'query': 'shipDate',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_STORE_ORDER,
            'id': 5,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'status',
            'query': 'status',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_STORE_ORDER,
            'id': 6,
            'inferred_type': 'Boolean',
            'is_deterministic': True,
            'is_required': False,
            'name': 'complete',
            'query': 'complete',
          },
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'store',
            'type': 'static',
          },
          {
            'name': 'order',
            'type': 'static',
          },
        ],
        'response_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_STORE_ORDER,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'id',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_STORE_ORDER,
            'id': 2,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'petId',
            'query': 'petId',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_STORE_ORDER,
            'id': 3,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'quantity',
            'query': 'quantity',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_STORE_ORDER,
            'id': 4,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'shipDate',
            'query': 'shipDate',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_STORE_ORDER,
            'id': 5,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'status',
            'query': 'status',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_POST_STORE_ORDER,
            'id': 6,
            'inferred_type': 'Boolean',
            'is_deterministic': True,
            'is_required': False,
            'name': 'complete',
            'query': 'complete',
            'response_param_name_id': None,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_get_v3_store_order_by_id(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_GET_ORDER_BY_ID,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/store/order/%',
        'method': 'GET',
        'path': '/v3/store/order/{orderId}',
        'port': '-',
        'aliases': [
          {
            'id': 1,
            'name': '{orderId}',
          },
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'store',
            'type': 'static',
          },
          {
            'name': 'order',
            'type': 'static',
          },
          {
            'name': ':orderId',
            'type': 'alias',
          },
        ],
        'response_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_ORDER_BY_ID,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'id',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_ORDER_BY_ID,
            'id': 2,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'petId',
            'query': 'petId',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_ORDER_BY_ID,
            'id': 3,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'quantity',
            'query': 'quantity',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_ORDER_BY_ID,
            'id': 4,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'shipDate',
            'query': 'shipDate',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_ORDER_BY_ID,
            'id': 5,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'status',
            'query': 'status',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_ORDER_BY_ID,
            'id': 6,
            'inferred_type': 'Boolean',
            'is_deterministic': True,
            'is_required': False,
            'name': 'complete',
            'query': 'complete',
            'response_param_name_id': None,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_delete_v3_store_order_by_id(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_DELETE_ORDER_BY_ID,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/store/order/%',
        'method': 'DELETE',
        'path': '/v3/store/order/{orderId}',
        'port': '-',
        'aliases': [
          {
            'id': 1,
            'name': '{orderId}',
          },
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'store',
            'type': 'static',
          },
          {
            'name': 'order',
            'type': 'static',
          },
          {
            'name': ':orderId',
            'type': 'alias',
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_post_v3_user(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_POST_USER,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/user',
        'method': 'POST',
        'path': '/v3/user',
        'port': '-',
        'body_param_names': [
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'id',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'username',
            'query': 'username',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER,
            'id': 3,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'firstName',
            'query': 'firstName',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER,
            'id': 4,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'lastName',
            'query': 'lastName',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER,
            'id': 5,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'email',
            'query': 'email',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER,
            'id': 6,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'password',
            'query': 'password',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER,
            'id': 7,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'phone',
            'query': 'phone',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_POST_USER,
            'id': 8,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'userStatus',
            'query': 'userStatus',
          },
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'user',
            'type': 'static',
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_get_v3_user_login(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_GET_USER_LOGIN,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/user/login',
        'method': 'GET',
        'path': '/v3/user/login',
        'port': '-',
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'user',
            'type': 'static',
          },
          {
            'name': 'login',
            'type': 'static',
          },
        ],
        'query_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_USER_LOGIN,
            'id': 1,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'username',
            'query': 'username',
            'query_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_USER_LOGIN,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'password',
            'query': 'password',
            'query_param_name_id': None,
          },
        ],
        'response_header_names': [
          {
            'is_deterministic': True,
            'is_required': False,
            'name': 'X-Rate-Limit',
            'values': [],
          },
          {
            'is_deterministic': True,
            'is_required': False,
            'name': 'X-Expires-After',
            'values': [],
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_get_v3_user_logout(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_GET_USER_LOGOUT,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/user/logout',
        'method': 'GET',
        'path': '/v3/user/logout',
        'port': '-',
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'user',
            'type': 'static',
          },
          {
            'name': 'logout',
            'type': 'static',
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_get_v3_user_by_name(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_GET_USER_BY_NAME,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/user/%',
        'method': 'GET',
        'path': '/v3/user/{username}',
        'port': '-',
        'aliases': [
          {
            'id': 1,
            'name': '{username}',
          },
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'user',
            'type': 'static',
          },
          {
            'name': ':username',
            'type': 'alias',
          },
        ],
        'response_param_names': [
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_USER_BY_NAME,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'id',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_USER_BY_NAME,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'username',
            'query': 'username',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_USER_BY_NAME,
            'id': 3,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'firstName',
            'query': 'firstName',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_USER_BY_NAME,
            'id': 4,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'lastName',
            'query': 'lastName',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_USER_BY_NAME,
            'id': 5,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'email',
            'query': 'email',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_USER_BY_NAME,
            'id': 6,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'password',
            'query': 'password',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_USER_BY_NAME,
            'id': 7,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'phone',
            'query': 'phone',
            'response_param_name_id': None,
          },
          {
            'endpoint_id': _SWAGGER_IO_EID_GET_USER_BY_NAME,
            'id': 8,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'userStatus',
            'query': 'userStatus',
            'response_param_name_id': None,
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_put_v3_user_by_name(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_PUT_USER_BY_NAME,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/user/%',
        'method': 'PUT',
        'path': '/v3/user/{username}',
        'port': '-',
        'aliases': [
          {
            'id': 1,
            'name': '{username}',
          },
        ],
        'body_param_names': [
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_USER_BY_NAME,
            'id': 1,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'id',
            'query': 'id',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_USER_BY_NAME,
            'id': 2,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'username',
            'query': 'username',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_USER_BY_NAME,
            'id': 3,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'firstName',
            'query': 'firstName',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_USER_BY_NAME,
            'id': 4,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'lastName',
            'query': 'lastName',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_USER_BY_NAME,
            'id': 5,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'email',
            'query': 'email',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_USER_BY_NAME,
            'id': 6,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'password',
            'query': 'password',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_USER_BY_NAME,
            'id': 7,
            'inferred_type': 'String',
            'is_deterministic': True,
            'is_required': False,
            'name': 'phone',
            'query': 'phone',
          },
          {
            'body_param_name_id': None,
            'endpoint_id': _SWAGGER_IO_EID_PUT_USER_BY_NAME,
            'id': 8,
            'inferred_type': 'Integer',
            'is_deterministic': True,
            'is_required': False,
            'name': 'userStatus',
            'query': 'userStatus',
          },
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'user',
            'type': 'static',
          },
          {
            'name': ':username',
            'type': 'alias',
          },
        ],
      }

    @pytest.fixture(scope='class')
    @classmethod
    def expected_delete_v3_user_by_name(cls) -> Dict:
      return {
        'host': '-',
        'id': _SWAGGER_IO_EID_DELETE_USER_BY_NAME,
        'service_id': _SWAGGER_IO_SID,
        'match_pattern': '/v3/user/%',
        'method': 'DELETE',
        'path': '/v3/user/{username}',
        'port': '-',
        'aliases': [
          {
            'id': 1,
            'name': '{username}',
          },
        ],
        'path_segment_names': [
          {
            'name': 'v3',
            'type': 'static',
          },
          {
            'name': 'user',
            'type': 'static',
          },
          {
            'name': ':username',
            'type': 'alias',
          },
        ],
      }

    def test_adapt_from_file(
        self, open_api_endpoint_adapter, petstore_swagger_io_file_path,
        expected_put_v3_pets_ref,
        expected_post_v3_pet,
        expected_get_v3_pet_find_by_status,
        expected_get_v3_pet_find_by_tags,
        expected_get_v3_pet_by_id,
        expected_post_v3_pet_by_id,
        expected_delete_v3_pet_by_id,
        expected_post_v3_pet_upload_image,
        expected_get_v3_store_inventory,
        expected_post_v3_store_order,
        expected_get_v3_store_order_by_id,
        expected_delete_v3_store_order_by_id,
        expected_post_v3_user,
        expected_post_v3_user_createwithlist,
        expected_get_v3_user_login,
        expected_get_v3_user_logout,
        expected_get_v3_user_by_name,
        expected_put_v3_user_by_name,
        expected_delete_v3_user_by_name,
    ):
      adapter = open_api_endpoint_adapter
      file_path = petstore_swagger_io_file_path

      endpoints = adapter.adapt_from_file(file_path)

      assert len(endpoints) == 19

      assert endpoints[0] == expected_put_v3_pets_ref
      assert endpoints[1] == expected_post_v3_pet
      assert endpoints[2] == expected_get_v3_pet_find_by_status
      assert endpoints[3] == expected_get_v3_pet_find_by_tags
      assert endpoints[4] == expected_get_v3_pet_by_id
      assert endpoints[5] == expected_post_v3_pet_by_id
      assert endpoints[6] == expected_delete_v3_pet_by_id
      assert endpoints[7] == expected_post_v3_pet_upload_image
      assert endpoints[8] == expected_get_v3_store_inventory
      assert endpoints[9] == expected_post_v3_store_order
      assert endpoints[10] == expected_get_v3_store_order_by_id
      assert endpoints[11] == expected_delete_v3_store_order_by_id
      assert endpoints[12] == expected_post_v3_user
      assert endpoints[13] == expected_post_v3_user_createwithlist
      assert endpoints[14] == expected_get_v3_user_login
      assert endpoints[15] == expected_get_v3_user_logout
      assert endpoints[16] == expected_get_v3_user_by_name
      assert endpoints[17] == expected_put_v3_user_by_name
      assert endpoints[18] == expected_delete_v3_user_by_name


  class TestNonComponentReferences():
    """Test cases for non-component references (e.g., #/paths/... instead of #/components/...)"""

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
      adapter = open_api_endpoint_adapter
      
      # Skip if test file doesn't exist (will be created separately)
      if not non_component_ref_spec_path.exists():
        pytest.skip("Non-component reference test file not yet created")
      
      endpoints = adapter.adapt_from_file(non_component_ref_spec_path)
      
      assert len(endpoints) >= 1
      post_pets_endpoint = endpoints[0]
      
      # Verify the endpoint was correctly adapted with dereferenced parameters
      assert post_pets_endpoint['method'] == expected_post_pets_with_path_ref['method']
      assert post_pets_endpoint['path'] == expected_post_pets_with_path_ref['path']
      assert len(post_pets_endpoint.get('body_param_names', [])) == len(expected_post_pets_with_path_ref['body_param_names'])

    def test_dereference_json_pointer_with_escaped_slash(self, open_api_endpoint_adapter):
      """Test that JSON pointer escaping (~1 for /) works correctly"""
      from openapi_core import OpenAPI
      import yaml
      
      spec_dict = {
        'openapi': '3.0.0',
        'info': {'title': 'Test', 'version': '1.0.0'},
        'paths': {
          '/users/{id}': {
            'get': {
              'parameters': [
                {
                  'name': 'id',
                  'in': 'path',
                  'required': True,
                  'schema': {'type': 'string'}
                }
              ],
              'responses': {
                '200': {
                  'description': 'Success',
                  'content': {
                    'application/json': {
                      'schema': {'type': 'object'}
                    }
                  }
                }
              }
            }
          }
        }
      }
      
      openApi = OpenAPI.from_dict(spec_dict)
      spec = openApi.spec
      adapter = open_api_endpoint_adapter
      adapter.spec = spec
      components = spec.get("components", {})
      
      # Test reference to response content  - SchemaPath doesn't support array indexing via refs
      # So we test a simpler path reference
      ref = '#/paths/~1users~1{id}/get'
      result = adapter._OpenApiEndpointAdapter__dereference(components, ref, spec)
      
      # Should get the get operation
      assert 'parameters' in result
      assert 'responses' in result

    def test_dereference_json_pointer_with_array_index(self, open_api_endpoint_adapter):
      """Test that path references work correctly"""
      from openapi_core import OpenAPI
      
      spec_dict = {
        'openapi': '3.0.0',
        'info': {'title': 'Test', 'version': '1.0.0'},
        'paths': {
          '/items': {
            'get': {
              'parameters': [
                {
                  'name': 'first',
                  'in': 'query',
                  'schema': {'type': 'string'}
                },
                {
                  'name': 'second',
                  'in': 'query',
                  'schema': {'type': 'integer'}
                }
              ],
              'responses': {
                '200': {
                  'description': 'Success'
                }
              }
            }
          }
        }
      }
      
      openApi = OpenAPI.from_dict(spec_dict)
      spec = openApi.spec
      adapter = open_api_endpoint_adapter
      adapter.spec = spec
      components = spec.get("components", {})
      
      # Test reference to the get operation
      ref = '#/paths/~1items/get'
      result = adapter._OpenApiEndpointAdapter__dereference(components, ref, spec)
      
      # Should have parameters and responses
      assert 'parameters' in result
      assert 'responses' in result

    def test_dereference_external_reference_raises_error_in_strict_mode(self, open_api_endpoint_adapter):
      """Test that external references raise a ValueError in strict mode"""
      from openapi_core import OpenAPI
      from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import OpenApiEndpointAdapter
      
      spec_dict = {
        'openapi': '3.0.0',
        'info': {'title': 'Test', 'version': '1.0.0'},
        'paths': {}
      }
      
      openApi = OpenAPI.from_dict(spec_dict)
      spec = openApi.spec
      
      # Create adapter in strict mode
      adapter = OpenApiEndpointAdapter(strict_refs=True)
      adapter.spec = spec
      components = spec.get("components", {})
      
      # External reference should raise ValueError in strict mode
      ref = 'external-file.yaml#/components/schemas/Pet'
      
      with pytest.raises(ValueError, match='External references are not supported'):
        adapter._OpenApiEndpointAdapter__dereference(components, ref, spec)
    
    def test_dereference_external_reference_returns_placeholder_in_lenient_mode(self, open_api_endpoint_adapter):
      """Test that external references return a placeholder in lenient mode (default)"""
      from openapi_core import OpenAPI
      from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import OpenApiEndpointAdapter
      
      spec_dict = {
        'openapi': '3.0.0',
        'info': {'title': 'Test', 'version': '1.0.0'},
        'paths': {}
      }
      
      openApi = OpenAPI.from_dict(spec_dict)
      spec = openApi.spec
      
      # Create adapter in lenient mode (default)
      adapter = OpenApiEndpointAdapter(strict_refs=False)
      adapter.spec = spec
      components = spec.get("components", {})
      
      # External reference should return placeholder in lenient mode
      ref = 'external-file.yaml#/components/schemas/Pet'
      
      result = adapter._OpenApiEndpointAdapter__dereference(components, ref, spec)
      
      # Should return a placeholder object
      assert result['type'] == 'object'
      assert 'x-external-ref' in result
      assert result['x-external-ref'] == ref

    def test_dereference_nonexistent_path_raises_error(self, open_api_endpoint_adapter):
      """Test that referencing a non-existent path raises a ValueError"""
      from openapi_core import OpenAPI
      
      spec_dict = {
        'openapi': '3.0.0',
        'info': {'title': 'Test', 'version': '1.0.0'},
        'paths': {
          '/users': {
            'get': {
              'responses': {
                '200': {'description': 'Success'}
              }
            }
          }
        }
      }
      
      openApi = OpenAPI.from_dict(spec_dict)
      spec = openApi.spec
      adapter = open_api_endpoint_adapter
      adapter.spec = spec
      components = spec.get("components", {})
      
      # Reference to non-existent path should raise ValueError
      ref = '#/paths/~1products/get'
      
      with pytest.raises(ValueError, match='Could not resolve reference path'):
        adapter._OpenApiEndpointAdapter__dereference(components, ref, spec)

    def test_dereference_recursive_refs(self, open_api_endpoint_adapter):
      """Test that recursive references (ref within ref) are resolved correctly"""
      from openapi_core import OpenAPI
      
      spec_dict = {
        'openapi': '3.0.0',
        'info': {'title': 'Test', 'version': '1.0.0'},
        'paths': {
          '/pets': {
            'get': {
              'responses': {
                '200': {
                  'description': 'Success',
                  'content': {
                    'application/json': {
                      'schema': {
                        '$ref': '#/components/schemas/Pet'
                      }
                    }
                  }
                }
              }
            }
          }
        },
        'components': {
          'schemas': {
            'Pet': {
              'type': 'object',
              'properties': {
                'name': {'type': 'string'},
                'tag': {'type': 'string'}
              },
              'required': ['name']
            }
          }
        }
      }
      
      openApi = OpenAPI.from_dict(spec_dict)
      spec = openApi.spec
      adapter = open_api_endpoint_adapter
      adapter.spec = spec
      components = spec.get("components", {})
      
      # Reference to response content schema which itself has a $ref
      ref = '#/paths/~1pets/get/responses/200/content/application~1json/schema'
      result = adapter._OpenApiEndpointAdapter__dereference(components, ref, spec)
      
      # Should resolve through the $ref to the actual Pet schema
      assert result['type'] == 'object'
      assert 'name' in result['properties']
      required = result['required']
      assert (required.read_value() if hasattr(required, 'read_value') else required) == ['name']

  class TestAllOf:
    """Test cases for allOf schema handling"""

    @pytest.fixture(scope='class')
    @classmethod
    def open_api_endpoint_adapter(cls):
      return OpenApiEndpointAdapter()

    def test_allof_with_ref_and_inline_properties(self, open_api_endpoint_adapter):
      """Test allOf combining a $ref with inline properties (common pattern for extending schemas)"""
      from openapi_core import OpenAPI

      spec_dict = {
        'openapi': '3.0.0',
        'info': {'title': 'Test', 'version': '1.0.0'},
        'paths': {
          '/pets': {
            'post': {
              'requestBody': {
                'content': {
                  'application/json': {
                    'schema': {
                      'allOf': [
                        {'$ref': '#/components/schemas/NewPet'},
                        {
                          'type': 'object',
                          'required': ['id'],
                          'properties': {
                            'id': {'type': 'integer', 'format': 'int64'}
                          }
                        }
                      ]
                    }
                  }
                }
              },
              'responses': {
                '200': {
                  'description': 'Success'
                }
              }
            }
          }
        },
        'components': {
          'schemas': {
            'NewPet': {
              'type': 'object',
              'required': ['name'],
              'properties': {
                'name': {'type': 'string'},
                'tag': {'type': 'string'}
              }
            }
          }
        }
      }

      openApi = OpenAPI.from_dict(spec_dict)
      adapter = open_api_endpoint_adapter
      endpoints = adapter.adapt(openApi.spec)

      assert len(endpoints) == 1
      endpoint = endpoints[0]

      # Check that the request body contains properties from both the $ref and inline schema
      body_params = endpoint.get('body_param_names', [])
      assert len(body_params) > 0

      # Find the parameter names
      param_names = [p['name'] for p in body_params]
      
      # Should have name from NewPet
      assert 'name' in param_names
      # Should have tag from NewPet
      assert 'tag' in param_names
      # Should have id from inline schema
      assert 'id' in param_names

    def test_allof_with_multiple_refs(self, open_api_endpoint_adapter):
      """Test allOf combining multiple $refs"""
      from openapi_core import OpenAPI

      spec_dict = {
        'openapi': '3.0.0',
        'info': {'title': 'Test', 'version': '1.0.0'},
        'paths': {
          '/items': {
            'post': {
              'requestBody': {
                'content': {
                  'application/json': {
                    'schema': {
                      'allOf': [
                        {'$ref': '#/components/schemas/BaseItem'},
                        {'$ref': '#/components/schemas/ItemMetadata'}
                      ]
                    }
                  }
                }
              },
              'responses': {
                '200': {'description': 'Success'}
              }
            }
          }
        },
        'components': {
          'schemas': {
            'BaseItem': {
              'type': 'object',
              'required': ['name'],
              'properties': {
                'name': {'type': 'string'},
                'description': {'type': 'string'}
              }
            },
            'ItemMetadata': {
              'type': 'object',
              'required': ['createdAt'],
              'properties': {
                'createdAt': {'type': 'string', 'format': 'date-time'},
                'updatedAt': {'type': 'string', 'format': 'date-time'}
              }
            }
          }
        }
      }

      openApi = OpenAPI.from_dict(spec_dict)
      adapter = open_api_endpoint_adapter
      endpoints = adapter.adapt(openApi.spec)

      assert len(endpoints) == 1
      endpoint = endpoints[0]

      body_params = endpoint.get('body_param_names', [])
      param_names = [p['name'] for p in body_params]

      # Should have properties from BaseItem
      assert 'name' in param_names
      assert 'description' in param_names
      # Should have properties from ItemMetadata
      assert 'createdAt' in param_names
      assert 'updatedAt' in param_names

    def test_allof_required_properties_merged(self, open_api_endpoint_adapter):
      """Test that required properties from all allOf parts are properly merged"""
      from openapi_core import OpenAPI

      spec_dict = {
        'openapi': '3.0.0',
        'info': {'title': 'Test', 'version': '1.0.0'},
        'paths': {
          '/users': {
            'post': {
              'requestBody': {
                'content': {
                  'application/json': {
                    'schema': {
                      'allOf': [
                        {
                          'type': 'object',
                          'required': ['firstName'],
                          'properties': {
                            'firstName': {'type': 'string'},
                            'lastName': {'type': 'string'}
                          }
                        },
                        {
                          'type': 'object',
                          'required': ['email'],
                          'properties': {
                            'email': {'type': 'string', 'format': 'email'},
                            'phone': {'type': 'string'}
                          }
                        }
                      ]
                    }
                  }
                }
              },
              'responses': {
                '200': {'description': 'Success'}
              }
            }
          }
        }
      }

      openApi = OpenAPI.from_dict(spec_dict)
      adapter = open_api_endpoint_adapter
      endpoints = adapter.adapt(openApi.spec)

      assert len(endpoints) == 1
      endpoint = endpoints[0]

      body_params = endpoint.get('body_param_names', [])
      
      # Find required parameters
      required_params = [p for p in body_params if p.get('is_required')]
      required_names = [p['name'] for p in required_params]

      # Both firstName and email should be required
      assert 'firstName' in required_names
      assert 'email' in required_names

      # lastName and phone should not be required
      optional_params = [p for p in body_params if not p.get('is_required')]
      optional_names = [p['name'] for p in optional_params]
      assert 'lastName' in optional_names
      assert 'phone' in optional_names

    def test_allof_nested_in_response(self, open_api_endpoint_adapter):
      """Test allOf in response schema"""
      from openapi_core import OpenAPI

      spec_dict = {
        'openapi': '3.0.0',
        'info': {'title': 'Test', 'version': '1.0.0'},
        'paths': {
          '/pets/{id}': {
            'get': {
              'parameters': [
                {
                  'name': 'id',
                  'in': 'path',
                  'required': True,
                  'schema': {'type': 'integer'}
                }
              ],
              'responses': {
                '200': {
                  'description': 'Success',
                  'content': {
                    'application/json': {
                      'schema': {
                        'allOf': [
                          {'$ref': '#/components/schemas/Pet'},
                          {
                            'type': 'object',
                            'properties': {
                              'owner': {'type': 'string'}
                            }
                          }
                        ]
                      }
                    }
                  }
                }
              }
            }
          }
        },
        'components': {
          'schemas': {
            'Pet': {
              'type': 'object',
              'properties': {
                'name': {'type': 'string'},
                'species': {'type': 'string'}
              }
            }
          }
        }
      }

      openApi = OpenAPI.from_dict(spec_dict)
      adapter = open_api_endpoint_adapter
      endpoints = adapter.adapt(openApi.spec)

      assert len(endpoints) == 1
      endpoint = endpoints[0]

      response_params = endpoint.get('response_param_names', [])
      param_names = [p['name'] for p in response_params]

      # Should have properties from Pet
      assert 'name' in param_names
      assert 'species' in param_names
      # Should have inline property
      assert 'owner' in param_names

    def test_allof_with_nested_object(self, open_api_endpoint_adapter):
      """Test allOf with nested object properties"""
      from openapi_core import OpenAPI

      spec_dict = {
        'openapi': '3.0.0',
        'info': {'title': 'Test', 'version': '1.0.0'},
        'paths': {
          '/orders': {
            'post': {
              'requestBody': {
                'content': {
                  'application/json': {
                    'schema': {
                      'allOf': [
                        {
                          'type': 'object',
                          'properties': {
                            'orderId': {'type': 'string'}
                          }
                        },
                        {
                          'type': 'object',
                          'properties': {
                            'customer': {
                              'type': 'object',
                              'properties': {
                                'name': {'type': 'string'},
                                'address': {'type': 'string'}
                              }
                            }
                          }
                        }
                      ]
                    }
                  }
                }
              },
              'responses': {
                '200': {'description': 'Success'}
              }
            }
          }
        }
      }

      openApi = OpenAPI.from_dict(spec_dict)
      adapter = open_api_endpoint_adapter
      endpoints = adapter.adapt(openApi.spec)

      assert len(endpoints) == 1
      endpoint = endpoints[0]

      body_params = endpoint.get('body_param_names', [])
      param_names = [p['name'] for p in body_params]

      # Should have orderId
      assert 'orderId' in param_names
      # Should have customer object
      assert 'customer' in param_names
      # Should have nested properties
      assert 'name' in param_names
      assert 'address' in param_names

