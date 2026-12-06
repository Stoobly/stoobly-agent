from pathlib import Path
from typing import Dict

import pytest

from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import (
  OpenApiEndpointAdapter,
  compute_openapi_endpoint_id,
  compute_openapi_service_id,
)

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
class TestOpenApiEndpointAdapterPetstoreSwaggerIo():
  @pytest.fixture(scope='class')
  @classmethod
  def mock_data_directory_path(cls):
    return Path(__file__).parent.parent.parent.parent / 'mock_data'

  @pytest.fixture(scope='class')
  @classmethod
  def petstore_swagger_io_file_path(cls, mock_data_directory_path):
    return mock_data_directory_path / "petstore-swagger-io.yaml"

  @pytest.fixture(scope='class')
  @classmethod
  def open_api_endpoint_adapter(cls):
    return OpenApiEndpointAdapter()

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
