"""Unit tests for snapshot file vs DB recency helpers."""

import os
import time
from datetime import datetime, timezone
from typing import Optional

import pytest
import yaml
from click.testing import CliRunner

from types import SimpleNamespace
from unittest.mock import MagicMock

from stoobly_agent.app.cli.snapshot.recency_service import (
  SOURCE_DB,
  SOURCE_FILE,
  pending_put_covers_files,
  request_snapshot_diff_source,
  scenario_snapshot_diff_source,
  to_unix_ts,
)
from stoobly_agent.app.cli.scenario_cli import scenario
from stoobly_agent.app.cli.snapshot_cli import snapshot
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
  HISTORY_TIMESTAMP_SCALE,
  PUT_ACTION,
  REQUEST_RESOURCE,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  RequestSnapshot,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
  ScenarioSnapshot,
)
from stoobly_agent.cli import record
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.lib.orm.scenario import Scenario
from stoobly_agent.test.test_helper import DETERMINISTIC_GET_REQUEST_URL, reset


@pytest.fixture(scope='module', autouse=True)
def _enable_standalone_requests():
  """Exercise the gated-on path; production default is False.

  Module-scoped so class-scoped fixtures that call `snapshot create` see the gate on.
  """
  import stoobly_agent.app.cli.snapshot.gates as snapshot_gates

  previous = snapshot_gates.INCLUDE_STANDALONE_REQUESTS
  snapshot_gates.INCLUDE_STANDALONE_REQUESTS = True
  yield
  snapshot_gates.INCLUDE_STANDALONE_REQUESTS = previous


@pytest.fixture
def runner():
  return CliRunner()


@pytest.fixture(autouse=True)
def _reset():
  return reset('stoobly-agent-test-snapshot-recency')


@pytest.fixture
def recorded_request(runner: CliRunner):
  record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
  assert record_result.exit_code == 0
  return Request.last()


@pytest.fixture
def created_scenario(runner: CliRunner):
  create_result = runner.invoke(scenario, ['create', 'recency-scenario'])
  assert create_result.exit_code == 0
  return Scenario.last()


@pytest.fixture
def scenario_request(runner: CliRunner, created_scenario: Scenario):
  record_result = runner.invoke(
    record, ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL]
  )
  assert record_result.exit_code == 0
  return Request.last()


class TestToUnixTs:
  def test_parses_iso_string(self):
    ts = to_unix_ts('2026-11-30T03:37:03.943777+00:00')
    assert ts == datetime(2026, 11, 30, 3, 37, 3, 943777, tzinfo=timezone.utc).timestamp()

  def test_parses_datetime(self):
    dt = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert to_unix_ts(dt) == dt.timestamp()

  def test_none(self):
    assert to_unix_ts(None) is None


class TestPendingPutCoversFiles:
  def _log_with_put(self, resource_id: str, created_at_ms: int):
    event = SimpleNamespace(
      action=PUT_ACTION,
      resource=REQUEST_RESOURCE,
      resource_id=resource_id,
      created_at=created_at_ms,
    )
    log = MagicMock()
    log.unprocessed_events = [event]
    return log

  def test_sub_millisecond_file_mtime_still_covered(self):
    """Regression: history PUT timestamps are ms-truncated; FS mtimes are not."""
    created_at_ms = 1_700_000_000_500
    log = self._log_with_put('req-uuid', created_at_ms)
    # Same millisecond as the PUT, with extra sub-ms noise on the file clock.
    file_mtime = created_at_ms / float(HISTORY_TIMESTAMP_SCALE) + 0.0007
    assert pending_put_covers_files(log, REQUEST_RESOURCE, 'req-uuid', file_mtime) is True

  def test_full_millisecond_newer_file_is_not_covered(self):
    created_at_ms = 1_700_000_000_500
    log = self._log_with_put('req-uuid', created_at_ms)
    file_mtime = (created_at_ms + 1) / float(HISTORY_TIMESTAMP_SCALE)
    assert pending_put_covers_files(log, REQUEST_RESOURCE, 'req-uuid', file_mtime) is False


class TestRequestSnapshotDiffSource:
  def test_db_mutation_is_source_db(self, runner: CliRunner, recorded_request: Request):
    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0
    time.sleep(0.05)

    current = Request.find(recorded_request.id)
    current.response.raw = b'HTTP/1.1 502\r\nContent-Length: 4\r\n\r\nnope'
    current.response.save()

    snap = RequestSnapshot.create(recorded_request.uuid)
    assert request_snapshot_diff_source(snap) == SOURCE_DB

  def test_file_edit_is_source_file(self, runner: CliRunner, recorded_request: Request):
    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0
    time.sleep(0.05)

    snap = RequestSnapshot.create(recorded_request.uuid)
    with open(snap.path) as fp:
      data = yaml.safe_load(fp)
    data['response']['status'] = 418
    with open(snap.path, 'w') as fp:
      yaml.safe_dump(data, fp)

    assert request_snapshot_diff_source(snap) == SOURCE_FILE

  def test_missing_resource_is_source_db(self, runner: CliRunner, recorded_request: Request):
    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0
    snap = RequestSnapshot.create(recorded_request.uuid)
    recorded_request.delete()
    assert request_snapshot_diff_source(snap) == SOURCE_DB

  def test_body_blob_edit_is_source_file_even_when_db_newer_than_yaml(
    self, runner: CliRunner, recorded_request: Request
  ):
    """In-place bodies/<hash> edits must count even if yaml mtime lags the DB."""
    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0

    snap = RequestSnapshot.create(recorded_request.uuid)
    body_path = _first_body_blob_path(snap)
    assert body_path

    # Make DB newer than the yaml without touching bodies/.
    time.sleep(0.05)
    current = Request.find(recorded_request.id)
    current.response.raw = b'HTTP/1.1 502\r\nContent-Length: 4\r\n\r\nnope'
    current.response.save()
    assert request_snapshot_diff_source(snap) == SOURCE_DB

    time.sleep(0.05)
    with open(body_path, 'ab') as fp:
      fp.write(b'-edited')

    assert request_snapshot_diff_source(RequestSnapshot.create(recorded_request.uuid)) == SOURCE_FILE

  def test_db_update_after_apply_then_stale_persist_is_source_db(
    self, runner: CliRunner, recorded_request: Request
  ):
    """
    Regression: verify/persist can bump yaml mtime past DB updated_at. When the
    DB changed since the last applied PUT, pending file PUTs must not win.
    """
    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0
    apply = runner.invoke(snapshot, ['apply'])
    assert apply.exit_code == 0

    time.sleep(0.05)
    current = Request.find(recorded_request.id)
    current.response.raw = b'HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\ntest2'
    current.response.save()

    snap = RequestSnapshot.create(recorded_request.uuid)
    assert request_snapshot_diff_source(snap) == SOURCE_DB

    # Mistaken persist: verify rewrites files (mtime bump) and may append PUT.
    persist = runner.invoke(snapshot, ['persist'])
    assert persist.exit_code == 0
    assert 'No snapshots to persist.' in persist.stdout

    # Even if files were touched, DB-since-apply still wins for update.
    assert request_snapshot_diff_source(RequestSnapshot.create(recorded_request.uuid)) == SOURCE_DB
    update = runner.invoke(snapshot, ['update'])
    assert update.exit_code == 0
    assert 'Updated 1 request(s)' in update.stdout

  def test_body_edit_after_update_is_source_file(
    self, runner: CliRunner, recorded_request: Request
  ):
    """File edits after update (which auto-applies) must still tip persist."""
    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0
    apply = runner.invoke(snapshot, ['apply'])
    assert apply.exit_code == 0

    time.sleep(0.05)
    current = Request.find(recorded_request.id)
    current.response.raw = b'HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\ntest2'
    current.response.save()

    update = runner.invoke(snapshot, ['update'])
    assert update.exit_code == 0
    assert 'Updated 1 request(s)' in update.stdout
    assert 'Processing Event' in update.stdout
    assert len(Log().unprocessed_events) == 0

    time.sleep(0.05)
    snap = RequestSnapshot.create(recorded_request.uuid)
    body_path = _first_body_blob_path(snap)
    assert body_path
    with open(body_path, 'ab') as fp:
      fp.write(b'-edited')

    assert request_snapshot_diff_source(RequestSnapshot.create(recorded_request.uuid)) == SOURCE_FILE
    status = runner.invoke(snapshot, ['status'])
    assert status.exit_code == 0
    assert 'snapshot persist' in status.stdout
    assert 'snapshot update' not in status.stdout


class TestScenarioSnapshotDiffSource:
  def test_rename_is_source_db(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0
    time.sleep(0.05)

    created_scenario.update({'name': 'recency-scenario-renamed'})
    snap = ScenarioSnapshot.create(created_scenario.uuid)
    assert scenario_snapshot_diff_source(snap) == SOURCE_DB

  def test_embed_edit_is_source_file(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0
    time.sleep(0.05)

    snap = ScenarioSnapshot.create(created_scenario.uuid)
    with open(snap.metadata_path) as fp:
      meta = yaml.safe_load(fp)
    meta['requests'][scenario_request.uuid]['response']['status'] = 418
    with open(snap.metadata_path, 'w') as fp:
      yaml.safe_dump(meta, fp)

    assert scenario_snapshot_diff_source(snap) == SOURCE_FILE

  def test_member_body_blob_edit_is_source_file_even_when_db_newer_than_yaml(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    """Scenario status must treat bodies/<hash> edits as file-side (persist)."""
    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0

    # Embed-only: hydrate entry via scenario iteration for slug_dir + refs.
    scenario_snap = ScenarioSnapshot.create(created_scenario.uuid)
    body_path = None

    def _find(request_snapshot: RequestSnapshot):
      nonlocal body_path
      if request_snapshot.uuid == scenario_request.uuid:
        body_path = _first_body_blob_path(request_snapshot)

    scenario_snap.iter_request_snapshots(_find)
    assert body_path

    time.sleep(0.05)
    current = Request.find(scenario_request.id)
    current.response.raw = b'HTTP/1.1 502\r\nContent-Length: 4\r\n\r\nnope'
    current.response.save()
    assert scenario_snapshot_diff_source(scenario_snap) == SOURCE_DB

    time.sleep(0.05)
    with open(body_path, 'ab') as fp:
      fp.write(b'-edited')

    assert scenario_snapshot_diff_source(
      ScenarioSnapshot.create(created_scenario.uuid)
    ) == SOURCE_FILE


def _first_body_blob_path(snapshot: RequestSnapshot) -> Optional[str]:
  from stoobly_agent.app.models.factories.resource.local_db.helpers.body_ref import (
    is_body_ref,
    resolve_body_path,
  )

  slug_dir = getattr(snapshot, 'slug_dir', None)
  entry = getattr(snapshot, 'entry', None)
  if not slug_dir or not isinstance(entry, dict):
    return None
  for ref in RequestSnapshot.entry_ref_paths(entry):
    if not is_body_ref(ref):
      continue
    path = resolve_body_path(slug_dir, ref)
    if os.path.isfile(path):
      return path
  return None
