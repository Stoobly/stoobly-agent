from pathlib import Path

import pytest
import yaml

from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import OpenApiEndpointAdapter


def _spec(additional_properties, components=None):
  spec = {
    'openapi': '3.1.0',
    'info': {'title': 't', 'version': '1'},
    'servers': [{'url': 'http://127.0.0.1:9100'}],
    'paths': {
      '/users': {
        'post': {
          'requestBody': {
            'content': {
              'application/json': {
                'schema': {
                  'type': 'object',
                  'properties': {
                    'name': {'type': 'string'},
                    'profile': {
                      'type': 'object',
                      'properties': {'city': {'type': 'string'}},
                      'additionalProperties': additional_properties,
                    },
                  },
                  'additionalProperties': additional_properties,
                }
              }
            }
          },
          'responses': {'200': {'description': 'ok'}},
        }
      }
    },
  }
  if components is not None:
    spec['components'] = components
  return spec


def _adapt_file(tmp_path: Path, spec: dict):
  path = tmp_path / 'spec.yaml'
  path.write_text(yaml.safe_dump(spec))
  return OpenApiEndpointAdapter().adapt_from_file(path)


def _summary(endpoints):
  return [
    (param['name'], param['query'], param.get('allows_additional_properties'))
    for param in endpoints[0]['body_param_names']
  ]


@pytest.mark.openapi
class TestOpenApiEndpointAdapterBooleanAdditionalPropertiesRef():
  def test_ref_to_false_matches_literal_false(self, tmp_path):
    literal = _adapt_file(tmp_path, _spec(False))
    referenced = _adapt_file(tmp_path, _spec(
      {'$ref': '#/components/schemas/Nothing'},
      {'schemas': {'Nothing': False}},
    ))

    assert _summary(referenced) == _summary(literal)
    assert ('profile', 'profile', False) in _summary(referenced)

  def test_ref_to_true_matches_literal_true(self, tmp_path):
    literal = _adapt_file(tmp_path, _spec(True))
    referenced = _adapt_file(tmp_path, _spec(
      {'$ref': '#/components/schemas/Anything'},
      {'schemas': {'Anything': True}},
    ))

    assert _summary(referenced) == _summary(literal)
    assert ('profile', 'profile', None) in _summary(referenced)
