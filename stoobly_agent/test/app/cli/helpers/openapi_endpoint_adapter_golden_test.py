"""
Golden snapshot tests for OpenApiEndpointAdapter.

Each OpenAPI spec in mock_data is adapted and compared to a JSON snapshot in
mock_data/openapi_golden. The snapshots pin ids, parent ids, param order and
inferred types so refactors of the adapter cannot change its output unnoticed.

To regenerate after an intended behavior change:
  UPDATE_OPENAPI_GOLDEN=1 pytest stoobly_agent/test/app/cli/helpers/openapi_endpoint_adapter_golden_test.py
"""
import json
import os

from pathlib import Path

import pytest

from stoobly_agent.app.cli.helpers.openapi_endpoint_adapter import OpenApiEndpointAdapter

MOCK_DATA_DIR = Path(__file__).parent.parent.parent.parent / 'mock_data'
GOLDEN_DIR = MOCK_DATA_DIR / 'openapi_golden'
UPDATE_ENV_VAR = 'UPDATE_OPENAPI_GOLDEN'

SPEC_FILES = [
  'dogs.ceo.openapi.invalid-message-additional-type.yaml',
  'dogs.ceo.openapi.invalid-status-type.yaml',
  'dogs.ceo.openapi.unmatched-path.yaml',
  'dogs.ceo.openapi.yaml',
  'localhost-users-optional-query.yaml',
  'nested-required-scope.yaml',
  'petstore-additional-props.yaml',
  'petstore-expanded.yaml',
  'petstore-missing-info.yaml',
  'petstore-missing-oauth2-scopes.yaml',
  'petstore-missing-servers.yaml',
  'petstore-references.yaml',
  'petstore-swagger-io.yaml',
  'petstore.yaml',
  'uspto.yaml',
]


def _to_plain(value):
  """Converts SchemaPath values and other mappings/sequences into JSON-friendly data."""
  if hasattr(value, 'read_value'):
    value = value.read_value()

  if isinstance(value, dict) or (hasattr(value, 'items') and hasattr(value, 'keys')):
    return {str(k): _to_plain(v) for k, v in value.items()}
  if isinstance(value, (list, tuple)):
    return [_to_plain(v) for v in value]
  if value is None or isinstance(value, (bool, int, float, str)):
    return value
  return repr(value)


def _serialize(endpoints) -> str:
  return json.dumps(_to_plain(endpoints), indent=2, sort_keys=True) + '\n'


@pytest.mark.openapi
@pytest.mark.parametrize('spec_file', SPEC_FILES)
def test_adapter_output_matches_golden(spec_file):
  endpoints = OpenApiEndpointAdapter().adapt_from_file(MOCK_DATA_DIR / spec_file)
  actual = _serialize(endpoints)

  golden_path = GOLDEN_DIR / f"{Path(spec_file).stem}.json"

  if os.environ.get(UPDATE_ENV_VAR):
    golden_path.parent.mkdir(parents=True, exist_ok=True)
    golden_path.write_text(actual)

  assert golden_path.exists(), f"Missing golden file {golden_path}; run with {UPDATE_ENV_VAR}=1 to create it"
  assert actual == golden_path.read_text(), (
    f"Adapter output for {spec_file} differs from {golden_path.name}. "
    f"If the change is intended, regenerate with {UPDATE_ENV_VAR}=1."
  )


@pytest.mark.openapi
def test_every_spec_fixture_has_golden_coverage():
  """New OpenAPI fixtures in mock_data should be added to SPEC_FILES."""
  ignored = {'test_fixtures.yaml'}
  fixtures = {
    p.name for p in MOCK_DATA_DIR.glob('*.yaml') if p.name not in ignored
  }
  assert fixtures == set(SPEC_FILES)
