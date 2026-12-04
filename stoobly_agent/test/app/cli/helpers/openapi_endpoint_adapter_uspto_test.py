import copy
from pathlib import Path
from typing import Dict

import pytest

from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import (
  OpenApiEndpointAdapter,
  compute_openapi_endpoint_id,
  compute_openapi_service_id,
)

_USPTO_SID_HTTPS = compute_openapi_service_id("developer.uspto.gov", "443")
_USPTO_SID_HTTP = compute_openapi_service_id("developer.uspto.gov", "80")
_USPTO_EID_GET_ROOT_HTTPS = compute_openapi_endpoint_id(_USPTO_SID_HTTPS, "/ds-api/", "GET")
_USPTO_EID_GET_FIELDS_HTTPS = compute_openapi_endpoint_id(_USPTO_SID_HTTPS, "/ds-api/%/%/fields", "GET")
_USPTO_EID_POST_RECORDS_HTTPS = compute_openapi_endpoint_id(_USPTO_SID_HTTPS, "/ds-api/%/%/records", "POST")
_USPTO_EID_GET_ROOT_HTTP = compute_openapi_endpoint_id(_USPTO_SID_HTTP, "/ds-api/", "GET")
_USPTO_EID_GET_FIELDS_HTTP = compute_openapi_endpoint_id(_USPTO_SID_HTTP, "/ds-api/%/%/fields", "GET")
_USPTO_EID_POST_RECORDS_HTTP = compute_openapi_endpoint_id(_USPTO_SID_HTTP, "/ds-api/%/%/records", "POST")


@pytest.mark.openapi
class TestOpenApiEndpointAdapterUspto():
  @pytest.fixture(scope='class')
  @classmethod
  def mock_data_directory_path(cls):
    return Path(__file__).parent.parent.parent.parent / 'mock_data'

  @pytest.fixture(scope='class')
  @classmethod
  def uspto_file_path(cls, mock_data_directory_path):
    return mock_data_directory_path / "uspto.yaml"

  @pytest.fixture(scope='class')
  @classmethod
  def open_api_endpoint_adapter(cls):
    return OpenApiEndpointAdapter()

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
