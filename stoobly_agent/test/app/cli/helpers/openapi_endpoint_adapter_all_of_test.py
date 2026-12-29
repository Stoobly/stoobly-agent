
import pytest

from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import (
  OpenApiEndpointAdapter,
)


@pytest.mark.openapi
class TestOpenApiEndpointAdapterAllOf():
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

  def __body_params(self, adapter, schema):
    from openapi_core import OpenAPI

    spec_dict = {
      'openapi': '3.0.0',
      'info': {'title': 'Test', 'version': '1.0.0'},
      'paths': {
        '/cards': {
          'post': {
            'requestBody': {'content': {'application/json': {'schema': schema}}},
            'responses': {'200': {'description': 'Success'}},
          }
        }
      },
    }
    endpoints = adapter.adapt(OpenAPI.from_dict(spec_dict).spec)
    assert len(endpoints) == 1
    return endpoints[0].get('body_param_names', [])

  def test_allof_next_to_properties_at_root(self, open_api_endpoint_adapter):
    """properties and allOf on the same schema are both walked, and required applies across them (#1110)"""
    schema = {
      'type': 'object',
      'required': ['own'],
      'properties': {'own': {'type': 'string'}},
      'allOf': [
        {
          'type': 'object',
          'required': ['id'],
          'properties': {'id': {'type': 'string'}, 'note': {'type': 'string'}},
        },
      ],
    }

    body_params = self.__body_params(open_api_endpoint_adapter, schema)
    by_name = {p['name']: p for p in body_params}

    assert set(by_name) == {'own', 'id', 'note'}
    assert by_name['own']['is_required']
    assert by_name['id']['is_required']
    assert not by_name['note']['is_required']

  def test_allof_part_requires_property_declared_next_to_it(self, open_api_endpoint_adapter):
    """An allOf part can require a property that is declared next to the allOf"""
    schema = {
      'type': 'object',
      'properties': {'own': {'type': 'string'}},
      'allOf': [{'required': ['own']}],
    }

    body_params = self.__body_params(open_api_endpoint_adapter, schema)
    by_name = {p['name']: p for p in body_params}

    assert by_name['own']['is_required']

  def test_allof_next_to_properties_in_closed_nested_object(self, open_api_endpoint_adapter):
    """A nested closed object keeps the keys declared in its allOf parts as its own children"""
    schema = {
      'type': 'object',
      'properties': {
        'card': {
          'type': 'object',
          'additionalProperties': False,
          'properties': {'own': {'type': 'string'}},
          'allOf': [
            {
              'type': 'object',
              'required': ['id'],
              'properties': {'id': {'type': 'string'}},
            },
          ],
        },
      },
    }

    body_params = self.__body_params(open_api_endpoint_adapter, schema)
    by_name = {p['name']: p for p in body_params}

    card = by_name['card']
    assert card['allows_additional_properties'] is False
    assert by_name['own']['body_param_name_id'] == card['id']
    assert by_name['id']['body_param_name_id'] == card['id']
    assert by_name['id']['is_required']
    assert not by_name['own']['is_required']
