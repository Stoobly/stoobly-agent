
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

  def test_for_nested_arrays(self, open_api_endpoint_adapter):
    """Test that a nested array keeps its element param when items is only inside allOf"""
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
                    'type': 'object',
                    'properties': {
                      'tags': {
                        'type': 'array',
                        'allOf': [
                          {'$ref': '#/components/schemas/Tags'}
                        ]
                      }
                    }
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
          'Tags': {'type': 'array', 'items': {'type': 'string'}}
        }
      }
    }

    openApi = OpenAPI.from_dict(spec_dict)
    endpoints = open_api_endpoint_adapter.adapt(openApi.spec)
    body_params = endpoints[0].get('body_param_names', [])
    params_by_query = {p['query']: p for p in body_params}
    # The array and its element should each appear exactly once
    assert len(body_params) == 2
    assert 'tags' in params_by_query
    assert 'tags[*]' in params_by_query
    # The element type should come from the items inside allOf
    assert params_by_query['tags[*]']['inferred_type'] == 'String'
    assert params_by_query['tags[*]']['name'] == 'tagsElement'

  def test_for_root_array(self, open_api_endpoint_adapter):
    """Test that a root array keeps its element param when items is only inside allOf"""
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
                    'type': 'array',
                    'allOf': [
                      {'$ref': '#/components/schemas/Tags'}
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
          'Tags': {'type': 'array', 'items': {'type': 'string'}}
        }
      }
    }

    openApi = OpenAPI.from_dict(spec_dict)
    endpoints = open_api_endpoint_adapter.adapt(openApi.spec)
    body_params = endpoints[0].get('body_param_names', [])
    params_by_query = {p['query']: p for p in body_params}
    # Only the element appears, since a root array has no name
    assert len(body_params) == 1
    assert '[*]' in params_by_query
    # The element type should come from the items inside allOf
    assert params_by_query['[*]']['inferred_type'] == 'String'
    assert params_by_query['[*]']['name'] == 'Element'

  def test_allof_merges_object_array_element_params(self, open_api_endpoint_adapter):
    """Merge children under a single array element param when split across allOf parts"""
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
                    'type': 'object',
                    'properties': {
                      'tags': {
                        'allOf': [
                          {'type': 'array', 'items': {'type': 'object', 'properties': {'id': {'type': 'string'}}}},
                          {'type': 'array', 'items': {'type': 'object', 'properties': {'name': {'type': 'string'}}}},
                        ]
                      }
                    }
                  }
                }
              }
            },
            'responses': {'200': {'description': 'Success'}}
          }
        }
      }
    }

    openApi = OpenAPI.from_dict(spec_dict)
    endpoints = open_api_endpoint_adapter.adapt(openApi.spec)
    body_params = endpoints[0].get('body_param_names', [])
    queries = [p['query'] for p in body_params]
    assert queries.count('tags[*]') == 1
    assert queries.count('tags[*].id') == 1
    assert queries.count('tags[*].name') == 1
    by_query = {p['query']: p for p in body_params}
    assert by_query['tags']['inferred_type'] == 'Array'
    elem_id = by_query['tags[*]']['id']
    assert by_query['tags[*].id']['body_param_name_id'] == elem_id
    assert by_query['tags[*].name']['body_param_name_id'] == elem_id

  def test_allof_merges_scalar_array_element_params(self, open_api_endpoint_adapter):
    """Keep scalar element type when array elements are repeated across allOf parts"""
    from openapi_core import OpenAPI

    cases = [
      {'allOf': [
        {'type': 'array', 'items': {'type': 'string'}},
        {'type': 'array', 'items': {'type': 'string'}},
      ]},
      {'type': 'array', 'items': {'allOf': [
        {'type': 'string'},
        {'type': 'string'},
      ]}},
    ]

    for tags_schema in cases:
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
                      'type': 'object',
                      'properties': {'tags': tags_schema}
                    }
                  }
                }
              },
              'responses': {'200': {'description': 'Success'}}
            }
          }
        }
      }

      openApi = OpenAPI.from_dict(spec_dict)
      endpoints = open_api_endpoint_adapter.adapt(openApi.spec)
      body_params = endpoints[0].get('body_param_names', [])
      queries = [p['query'] for p in body_params]
      assert queries.count('tags[*]') == 1
      by_query = {p['query']: p for p in body_params}
      assert by_query['tags']['inferred_type'] == 'Array'
      assert by_query['tags[*]']['inferred_type'] == 'String'

  def test_allof_merges_repeated_object_properties(self, open_api_endpoint_adapter):
    """Merge repeated scalar and nested object properties declared across object allOf parts"""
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
                      {
                        'type': 'object',
                        'properties': {
                          'id': {'type': 'string'},
                          'meta': {'type': 'object', 'properties': {'a': {'type': 'string'}}},
                        }
                      },
                      {
                        'type': 'object',
                        'required': ['id'],
                        'properties': {
                          'id': {'type': 'string'},
                          'meta': {'type': 'object', 'properties': {'b': {'type': 'integer'}}},
                        }
                      },
                    ]
                  }
                }
              }
            },
            'responses': {'200': {'description': 'Success'}}
          }
        }
      }
    }

    openApi = OpenAPI.from_dict(spec_dict)
    endpoints = open_api_endpoint_adapter.adapt(openApi.spec)
    body_params = endpoints[0].get('body_param_names', [])
    queries = [p['query'] for p in body_params]
    assert queries.count('id') == 1
    assert queries.count('meta') == 1
    assert queries.count('meta.a') == 1
    assert queries.count('meta.b') == 1
    by_query = {p['query']: p for p in body_params}
    assert by_query['id']['inferred_type'] == 'String'
    assert by_query['id']['is_required'] is True
    meta_id = by_query['meta']['id']
    assert by_query['meta.a']['body_param_name_id'] == meta_id
    assert by_query['meta.b']['body_param_name_id'] == meta_id

  def test_allof_repeated_nested_object_preserves_child_required_flags(self, open_api_endpoint_adapter):
    """Repeated nested properties must not overwrite child required flags with outer required names"""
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
                      {
                        'type': 'object',
                        'required': ['id'],
                        'properties': {
                          'id': {'type': 'string'},
                          'meta': {
                            'type': 'object',
                            'properties': {
                              'a': {'type': 'string'},
                            },
                          },
                        },
                      },
                      {
                        'type': 'object',
                        'properties': {
                          'meta': {
                            'type': 'object',
                            'required': ['b'],
                            'properties': {
                              'b': {'type': 'string'},
                              'id': {'type': 'string'},
                            },
                          },
                        },
                      },
                    ]
                  }
                }
              }
            },
            'responses': {'200': {'description': 'Success'}}
          }
        }
      }
    }

    openApi = OpenAPI.from_dict(spec_dict)
    endpoints = open_api_endpoint_adapter.adapt(openApi.spec)
    body_params = endpoints[0].get('body_param_names', [])
    by_query = {p['query']: p for p in body_params}
    assert by_query['id']['is_required'] is True
    assert by_query['meta.a']['is_required'] is False
    assert by_query['meta.b']['is_required'] is True
    assert by_query['meta.id']['is_required'] is False

  def test_sibling_properties_ending_with_element_are_both_kept(self, open_api_endpoint_adapter):
    """Sibling properties that collapse to the same query must remain distinct params"""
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
                    'type': 'object',
                    'properties': {
                      'rootElement': {'type': 'string'},
                      'childElement': {'type': 'string'},
                    },
                  }
                }
              }
            },
            'responses': {'200': {'description': 'Success'}}
          }
        }
      }
    }

    openApi = OpenAPI.from_dict(spec_dict)
    endpoints = open_api_endpoint_adapter.adapt(openApi.spec)
    body_params = endpoints[0].get('body_param_names', [])
    names = [p['name'] for p in body_params]
    assert 'rootElement' in names
    assert 'childElement' in names

  def test_allof_promotes_placeholder_object_to_array(self, open_api_endpoint_adapter):
    """Promote an allOf placeholder object to an array when a later part declares type: array"""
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
                    'type': 'object',
                    'properties': {
                      'tags': {
                        'allOf': [
                          {'description': 'x'},
                          {'type': 'array', 'items': {'type': 'string'}},
                        ]
                      }
                    },
                  }
                }
              }
            },
            'responses': {'200': {'description': 'Success'}}
          }
        }
      }
    }

    openApi = OpenAPI.from_dict(spec_dict)
    endpoints = open_api_endpoint_adapter.adapt(openApi.spec)
    body_params = endpoints[0].get('body_param_names', [])
    by_query = {p['query']: p for p in body_params}
    assert by_query['tags']['inferred_type'] == 'Array'
