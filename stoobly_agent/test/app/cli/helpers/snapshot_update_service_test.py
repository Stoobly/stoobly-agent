import os
from unittest.mock import patch

import pytest
import yaml

from stoobly_agent.app.cli.helpers.snapshot_update_service import (
  _delete_scenario_without_resource,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
  LogEvent,
  PUT_ACTION,
  SCENARIO_RESOURCE,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  RequestSnapshotV2,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
  ScenarioSnapshotV2,
)
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.test.test_helper import reset

SCENARIO_UUID = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'
REQUEST_UUID = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'


@pytest.fixture(autouse=True)
def settings():
  return reset()


def _minimal_entry(url: str, slug: str) -> dict:
  return {
    'method': 'GET',
    'url': url,
    'http_version': '1.1',
    'timestamp': 1,
    'headers': {},
    'response': {
      'status': 200,
      'latency': 0,
      'http_version': '1.1',
      'timestamp': 1,
      'headers': {},
    },
  }


class TestDeleteScenarioWithoutResourceRollback:
  def test_append_failure_restores_snapshot_files(self):
    data_dir = DataDir.instance()
    slug = 'GET-api-delete-rollback'
    request_snap = RequestSnapshotV2(REQUEST_UUID, data_dir, slug=slug)
    request_path = os.path.join(request_snap.slug_dir, f'{REQUEST_UUID}.yaml')
    os.makedirs(request_snap.slug_dir, exist_ok=True)
    entry = _minimal_entry('https://example.com/api/delete-rollback', slug)
    with open(request_path, 'w') as fp:
      yaml.safe_dump(entry, fp)

    scenarios_dir = data_dir.snapshots_scenarios_dir_path
    os.makedirs(scenarios_dir, exist_ok=True)
    meta_path = os.path.join(scenarios_dir, 'delete-rollback.yaml')
    with open(meta_path, 'w') as fp:
      yaml.safe_dump({
        'uuid': SCENARIO_UUID,
        'description': '',
        'requests': {REQUEST_UUID: entry},
      }, fp, sort_keys=False)

    with open(meta_path, 'r') as fp:
      original_meta = fp.read()
    with open(request_path, 'rb') as fp:
      original_request = fp.read()

    put_line = LogEvent.serialize(
      SCENARIO_RESOURCE,
      f'delete-rollback/{SCENARIO_UUID}',
      PUT_ACTION,
    )
    snap = ScenarioSnapshotV2(SCENARIO_UUID, data_dir, name='delete-rollback')
    event = LogEvent.create(put_line)

    with patch(
      'stoobly_agent.app.cli.helpers.snapshot_update_service.Log.append',
      side_effect=OSError('disk full'),
    ):
      with pytest.raises(OSError, match='disk full'):
        _delete_scenario_without_resource(snap, event)

    assert os.path.exists(meta_path)
    assert os.path.exists(request_path)
    with open(meta_path, 'r') as fp:
      assert fp.read() == original_meta
    with open(request_path, 'rb') as fp:
      assert fp.read() == original_request
