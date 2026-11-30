"""
Cross-command ordering tests for `stoobly-agent snapshot`.

Each test chains several of: create, status, diff, update, persist, reset, apply
and asserts on the combined outcome (exit codes, history log, files and DB).

Strict `xfail`s mark product decisions still open:
- update/persist auto-apply every unprocessed event (see TestWhenAppending)
"""

import os
import threading
import time
from typing import List

import pytest
import yaml
from click.testing import CliRunner

from stoobly_agent.app.cli.scenario_cli import scenario
from stoobly_agent.app.cli.snapshot_cli import snapshot
from stoobly_agent.app.cli.snapshot.recency_service import (
  SOURCE_DB,
  SOURCE_FILE,
  request_resource_updated_at_ts,
  request_snapshot_diff_source,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
  DELETE_ACTION,
  LogEvent,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import RequestSnapshot
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import ScenarioSnapshot
from stoobly_agent.cli import record
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.lib.orm.scenario import Scenario
from stoobly_agent.test.test_helper import (
  DETERMINISTIC_GET_REQUEST_URL,
  NON_DETERMINISTIC_GET_REQUEST_URL,
  reset,
)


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
  return reset('stoobly-agent-test-snapshot-command-order')


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

# Gap between two edits so mtime / updated_at ordering is unambiguous.
EDIT_GAP_SECONDS = 0.1


def _record(runner: CliRunner, url: str = DETERMINISTIC_GET_REQUEST_URL, *extra: str) -> Request:
  result = runner.invoke(record, [*extra, url])
  assert result.exit_code == 0, result.output
  return Request.last()


def _create_request_snapshot(runner: CliRunner, request: Request):
  result = runner.invoke(snapshot, ['create'])
  assert result.exit_code == 0, result.output
  return result


def _create_scenario(runner: CliRunner, name: str) -> Scenario:
  result = runner.invoke(scenario, ['create', name])
  assert result.exit_code == 0, result.output
  return Scenario.last()


def _apply(runner: CliRunner):
  result = runner.invoke(snapshot, ['apply'])
  assert result.exit_code == 0, result.output
  return result


def _mark_all_events_processed():
  log = Log()
  log.version = log.generate_version(log.uuids())


def _set_db_response(request: Request, status: int = 502, body: bytes = b'nope'):
  current = Request.find(request.id)
  current.response.raw = (
    f'HTTP/1.1 {status} X\r\nContent-Length: {len(body)}\r\n\r\n'.encode() + body
  )
  current.response.save()


def _db_response_status(request: Request) -> int:
  raw = Request.find(request.id).response.raw
  return int(raw.split(b'\r\n', 1)[0].split(b' ')[1])


def _snapshot_yaml_path(request: Request) -> str:
  snap = RequestSnapshot.create(request.uuid)
  assert snap.exists and snap.path
  return snap.path


def _edit_snapshot_status(request: Request, status: int = 418):
  path = _snapshot_yaml_path(request)
  with open(path) as fp:
    data = yaml.safe_load(fp)
  data['response']['status'] = status
  with open(path, 'w') as fp:
    yaml.safe_dump(data, fp)


def _snapshot_yaml_status(request: Request) -> int:
  with open(_snapshot_yaml_path(request)) as fp:
    return yaml.safe_load(fp)['response']['status']


def _latest_event(resource_uuid: str) -> LogEvent:
  return [e for e in Log().events if e.resource_id == resource_uuid][-1]


def _unprocessed_uuids() -> List[str]:
  return [e.uuid for e in Log().unprocessed_events]


def _hold_lock(lock_name: str, hold_seconds: float = 3):
  """Hold a data-dir lock in a background thread; returns (thread, released_event)."""
  from filelock import FileLock

  lock_path = os.path.join(DataDir.instance().tmp_dir_path, lock_name)
  acquired = threading.Event()
  released = threading.Event()

  def _hold():
    with FileLock(lock_path):
      acquired.set()
      time.sleep(hold_seconds)
      released.set()

  thread = threading.Thread(target=_hold)
  thread.start()
  assert acquired.wait(timeout=2)
  return thread, released


class _FailingApply:
  """Stand-in for Apply whose `all()` fails, as when an earlier event is malformed."""
  last_error = 'simulated apply failure'

  def __init__(self, **options):
    pass

  def with_logger(self, _logger):
    return self

  def all(self):
    return False


# --------------------------------------------------------------------------- #
# 1. Both sides changed: whichever is newer wins, silently
# --------------------------------------------------------------------------- #

class TestFileAndDbBothChanged:
  def test_update_overwrites_older_file_edit_when_db_changed_later(self, runner: CliRunner):
    """file edit, then DB edit: `update` takes the DB and drops the file edit."""
    request = _record(runner)
    _create_request_snapshot(runner, request)
    _apply(runner)

    time.sleep(EDIT_GAP_SECONDS)
    _edit_snapshot_status(request, 418)
    time.sleep(EDIT_GAP_SECONDS)
    _set_db_response(request, 502)

    result = runner.invoke(snapshot, ['update', '--request-key', request.key()])
    assert result.exit_code == 0, result.output
    assert 'Updated 1 request(s)' in result.stdout

    assert _snapshot_yaml_status(request) == 502
    assert _db_response_status(request) == 502

  def test_update_keeps_newer_file_edit_and_persist_then_wins(self, runner: CliRunner):
    """DB edit, then file edit: `update` is a no-op, `persist` pushes the file into the DB."""
    request = _record(runner)
    _create_request_snapshot(runner, request)
    _apply(runner)

    time.sleep(EDIT_GAP_SECONDS)
    _set_db_response(request, 502)
    time.sleep(EDIT_GAP_SECONDS)
    _edit_snapshot_status(request, 418)

    update = runner.invoke(snapshot, ['update'])
    assert update.exit_code == 0, update.output
    assert update.stdout.strip() == 'No snapshots to update.'
    assert _snapshot_yaml_status(request) == 418

    persist = runner.invoke(snapshot, ['persist'])
    assert persist.exit_code == 0, persist.output
    assert 'Persisted 1 request(s)' in persist.stdout
    assert _db_response_status(request) == 418
    assert _unprocessed_uuids() == []

    status = runner.invoke(snapshot, ['status'])
    assert status.exit_code == 0
    assert status.stdout.strip() == ''

  def test_create_without_key_skips_already_snapshotted_and_keeps_file_edit(
    self, runner: CliRunner
  ):
    """Bulk create does not re-PUT existing request snapshots."""
    request = _record(runner)
    _create_request_snapshot(runner, request)

    time.sleep(EDIT_GAP_SECONDS)
    _edit_snapshot_status(request, 418)
    assert _snapshot_yaml_status(request) == 418

    before = len(Log().raw_events)
    result = runner.invoke(snapshot, ['create'])
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == ''
    assert len(Log().raw_events) == before
    assert _snapshot_yaml_status(request) == 418


# --------------------------------------------------------------------------- #
# 2. reset reads files directly
# --------------------------------------------------------------------------- #

class TestResetWithFileEdits:
  def test_reset_applies_unpersisted_file_edit_without_history_event(self, runner: CliRunner):
    """
    Characterization: the "snapshot" `reset` restores is whatever is on disk, so an
    unpersisted file edit lands in the DB with no PUT in history. A later `persist`
    then sees DB == file and has nothing to record, so the edit never reaches history.
    """
    request = _record(runner)
    _create_request_snapshot(runner, request)
    _apply(runner)
    events_before = len(Log().raw_events)

    time.sleep(EDIT_GAP_SECONDS)
    _edit_snapshot_status(request, 418)

    result = runner.invoke(snapshot, ['reset', '--request-key', request.key()])
    assert result.exit_code == 0, result.output
    assert _db_response_status(request) == 418

    persist = runner.invoke(snapshot, ['persist'])
    assert persist.exit_code == 0, persist.output
    assert persist.stdout.strip() == 'No snapshots to persist.'
    assert len(Log().raw_events) == events_before

  def test_reset_restores_db_edit_and_leaves_status_clean(self, runner: CliRunner):
    request = _record(runner)
    _create_request_snapshot(runner, request)
    _apply(runner)
    original_status = _db_response_status(request)

    time.sleep(EDIT_GAP_SECONDS)
    _set_db_response(request, 502)

    result = runner.invoke(snapshot, ['reset', '--request-key', request.key()])
    assert result.exit_code == 0, result.output
    assert _db_response_status(request) == original_status

    status = runner.invoke(snapshot, ['status'])
    assert status.exit_code == 0
    assert status.stdout.strip() == ''

  def test_reset_after_update_deleted_resource_reports_failure(self, runner: CliRunner):
    """update emits DELETE and removes files; a keyed reset has nothing to restore."""
    request = _record(runner)
    _create_request_snapshot(runner, request)
    _apply(runner)
    key = request.key()

    Request.find(request.id).update({'is_deleted': True})
    update = runner.invoke(snapshot, ['update', '--request-key', key])
    assert update.exit_code == 0, update.output
    assert Log().events[-1].action == DELETE_ACTION

    result = runner.invoke(snapshot, ['reset', '--request-key', key])
    assert result.exit_code == 1
    assert 'Completed with 1 failures' in (result.stderr or result.output)

  def test_bulk_reset_does_not_restore_resource_whose_latest_event_is_delete(self, runner: CliRunner):
    request = _record(runner)
    _create_request_snapshot(runner, request)
    _apply(runner)

    Request.find(request.id).update({'is_deleted': True})
    update = runner.invoke(snapshot, ['update'])
    assert update.exit_code == 0, update.output

    result = runner.invoke(snapshot, ['reset', '--yes'])
    assert result.exit_code == 0, result.output
    # Applying the DELETE may hard-remove the row; either way it is not restored.
    remaining = Request.find(request.id)
    assert remaining is None or bool(remaining.is_deleted) is True


# --------------------------------------------------------------------------- #
# 3. update/persist auto-apply
# --------------------------------------------------------------------------- #

class TestAutoApplyScope:
  @pytest.mark.xfail(
    strict=True,
    reason='update/persist run `apply` for ALL unprocessed events, overwriting local DB '
           'edits on resources they did not touch. request_snapshot_test.TestWhenAppending'
           '::test_it_deletes documents this ("update auto-applies: sibling PUT is '
           'processed"), so changing it needs a product decision.',
  )
  def test_update_of_one_request_does_not_apply_unrelated_pending_event(self, runner: CliRunner):
    request_a = _record(runner, DETERMINISTIC_GET_REQUEST_URL)
    request_b = _record(runner, NON_DETERMINISTIC_GET_REQUEST_URL)
    _create_request_snapshot(runner, request_a)
    _create_request_snapshot(runner, request_b)
    _apply(runner)

    # A pulled/pending PUT for A whose files carry a different status.
    time.sleep(EDIT_GAP_SECONDS)
    _edit_snapshot_status(request_a, 418)
    Log().append(str(_latest_event(request_a.uuid).duplicate_as_put()))
    pending = _unprocessed_uuids()
    assert len(pending) == 1

    # Local, un-snapshotted DB work on A, plus a real diff on B.
    time.sleep(EDIT_GAP_SECONDS)
    _set_db_response(request_a, 502)
    _set_db_response(request_b, 503)

    result = runner.invoke(snapshot, ['update', '--request-key', request_b.key()])
    assert result.exit_code == 0, result.output
    assert 'Updated 1 request(s)' in result.stdout

    assert _db_response_status(request_b) == 503
    # Expected: A's pending event is left for an explicit `snapshot apply`.
    assert _db_response_status(request_a) == 502
    assert pending[0] in _unprocessed_uuids()


class TestApplyFailureAfterPersist:
  def _persist_with_failing_apply(self, runner: CliRunner, monkeypatch) -> Request:
    """Persist a file edit while `apply` fails: leaves a pending PUT, DB still old."""
    request = _record(runner)
    _create_request_snapshot(runner, request)
    _apply(runner)

    time.sleep(EDIT_GAP_SECONDS)
    _edit_snapshot_status(request, 418)

    from stoobly_agent.app.cli.snapshot import apply_service
    from stoobly_agent.app.models.helpers.apply import Apply as RealApply

    monkeypatch.setattr(apply_service, 'Apply', _FailingApply)

    first = runner.invoke(snapshot, ['persist'])
    assert first.exit_code == 1
    assert 'Persisted 1 request(s)' in first.stdout
    assert 'simulated apply failure' in (first.stderr or first.output)
    assert len(Log().unprocessed_events) == 1
    # Restore Apply only — do not undo() (that would clear the gate fixture).
    monkeypatch.setattr(apply_service, 'Apply', RealApply)
    return request

  def test_second_persist_does_not_stack_a_duplicate_put_and_apply_recovers(
    self, runner: CliRunner, monkeypatch
  ):
    request = self._persist_with_failing_apply(runner, monkeypatch)
    events_after_first = len(Log().raw_events)

    from stoobly_agent.app.cli.snapshot import apply_service
    from stoobly_agent.app.models.helpers.apply import Apply as RealApply

    monkeypatch.setattr(apply_service, 'Apply', _FailingApply)
    second = runner.invoke(snapshot, ['persist'])
    assert second.exit_code == 0, second.output
    assert second.stdout.strip() == 'No snapshots to persist.'
    assert len(Log().raw_events) == events_after_first
    monkeypatch.setattr(apply_service, 'Apply', RealApply)

    _apply(runner)
    assert _db_response_status(request) == 418
    assert runner.invoke(snapshot, ['status']).stdout.strip() == ''

  def test_status_recommends_apply_for_a_persisted_but_unapplied_edit(
    self, runner: CliRunner, monkeypatch
  ):
    self._persist_with_failing_apply(runner, monkeypatch)

    status = runner.invoke(snapshot, ['status'])
    assert status.exit_code == 0
    assert 'snapshot apply' in status.stdout
    assert 'snapshot update' not in status.stdout

  def test_update_does_not_discard_a_persisted_but_unapplied_edit(
    self, runner: CliRunner, monkeypatch
  ):
    request = self._persist_with_failing_apply(runner, monkeypatch)

    update = runner.invoke(snapshot, ['update'])
    assert update.exit_code == 0, update.output
    assert update.stdout.strip() == 'No snapshots to update.'

    # The persisted edit survives and is still waiting for an explicit apply.
    assert _snapshot_yaml_status(request) == 418
    assert len(Log().unprocessed_events) == 1

    _apply(runner)
    assert _db_response_status(request) == 418

  def test_update_exits_nonzero_but_keeps_event_when_apply_fails(
    self, runner: CliRunner, monkeypatch
  ):
    request = _record(runner)
    _create_request_snapshot(runner, request)
    _apply(runner)

    time.sleep(EDIT_GAP_SECONDS)
    _set_db_response(request, 502)

    from stoobly_agent.app.cli.snapshot import apply_service
    monkeypatch.setattr(apply_service, 'Apply', _FailingApply)

    result = runner.invoke(snapshot, ['update'])
    assert result.exit_code == 1
    assert 'Updated 1 request(s)' in result.stdout
    assert len(Log().unprocessed_events) == 1
    assert _snapshot_yaml_status(request) == 502


# --------------------------------------------------------------------------- #
# 4. apply by uuid out of order
# --------------------------------------------------------------------------- #

class TestApplyByUuidOutOfOrder:
  def _pending_pair(self, runner: CliRunner):
    request_a = _record(runner, DETERMINISTIC_GET_REQUEST_URL)
    request_b = _record(runner, NON_DETERMINISTIC_GET_REQUEST_URL)
    _mark_all_events_processed()
    _create_request_snapshot(runner, request_a)
    _create_request_snapshot(runner, request_b)
    pending = Log().unprocessed_events
    assert len(pending) == 2
    return pending

  def test_it_leaves_only_the_other_event_pending(self, runner: CliRunner):
    first, second = self._pending_pair(runner)

    result = runner.invoke(snapshot, ['apply', second.uuid])
    assert result.exit_code == 0, result.output
    assert _unprocessed_uuids() == [first.uuid]

    _apply(runner)
    assert _unprocessed_uuids() == []

  def test_out_of_order_apply_is_reported_as_processed(self, runner: CliRunner):
    _first, second = self._pending_pair(runner)

    result = runner.invoke(snapshot, ['apply', second.uuid])
    assert result.exit_code == 0, result.output

    assert second.uuid in [e.uuid for e in Log().processed_events]


# --------------------------------------------------------------------------- #
# 5. reset --hard destroys before it knows restore will work
# --------------------------------------------------------------------------- #

class TestResetHardWithBrokenSnapshot:
  def _setup(self, runner: CliRunner):
    request_a = _record(runner, DETERMINISTIC_GET_REQUEST_URL)
    request_b = _record(runner, NON_DETERMINISTIC_GET_REQUEST_URL)
    _create_request_snapshot(runner, request_a)
    _create_request_snapshot(runner, request_b)
    _apply(runner)
    extra = _record(runner, DETERMINISTIC_GET_REQUEST_URL)

    with open(_snapshot_yaml_path(request_a), 'w') as fp:
      fp.write('junk')
    return request_a, request_b, extra

  def test_it_names_the_broken_snapshot_and_aborts_before_deleting(self, runner: CliRunner):
    request_a, request_b, _extra = self._setup(runner)

    result = runner.invoke(snapshot, ['reset', '--hard', '--yes'])
    assert result.exit_code == 1
    output = result.stderr or result.output
    assert f'request {request_a.uuid}' in output
    assert 'Nothing was deleted.' in output
    assert Request.find_by(uuid=request_b.uuid) is not None

  def test_it_still_hard_resets_when_every_snapshot_is_restorable(self, runner: CliRunner):
    request_a, request_b, extra = self._setup(runner)
    # Heal the broken snapshot by re-PUTting from the DB (bulk create skips existing).
    from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_service import (
      snapshot_request,
    )
    from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_types import (
      PUT_ACTION,
    )
    assert snapshot_request(Request.find(request_a.id), action=PUT_ACTION) is not None

    result = runner.invoke(snapshot, ['reset', '--hard', '--yes'])
    assert result.exit_code == 0, result.output
    assert Request.find_by(uuid=extra.uuid) is None
    assert Request.find_by(uuid=request_a.uuid) is not None
    assert Request.find_by(uuid=request_b.uuid) is not None

  def test_it_does_not_delete_anything_when_a_snapshot_cannot_be_restored(self, runner: CliRunner):
    request_a, _request_b, extra = self._setup(runner)

    result = runner.invoke(snapshot, ['reset', '--hard', '--yes'])
    assert result.exit_code == 1

    assert Request.find_by(uuid=extra.uuid) is not None
    assert Request.find_by(uuid=request_a.uuid) is not None


# --------------------------------------------------------------------------- #
# 6. locks
# --------------------------------------------------------------------------- #

class TestResetLocking:
  def test_concurrent_reset_commands_timeout(self, runner: CliRunner):
    request = _record(runner)
    _create_request_snapshot(runner, request)

    thread, released = _hold_lock('.snapshot-reset.lock')
    try:
      result = runner.invoke(
        snapshot, ['reset', '--request-key', request.key(), '--lock-timeout', '1']
      )
      assert result.exit_code == 1
      assert 'already running' in (result.stderr or result.output)
    finally:
      released.wait(timeout=5)
      thread.join(timeout=5)

  def test_reset_is_blocked_while_apply_lock_is_held(self, runner: CliRunner):
    request = _record(runner)
    _create_request_snapshot(runner, request)

    thread, released = _hold_lock('.snapshot-apply.lock')
    try:
      result = runner.invoke(
        snapshot, ['reset', '--request-key', request.key(), '--lock-timeout', '1']
      )
      assert result.exit_code == 1
      assert 'already running' in (result.stderr or result.output)
    finally:
      released.wait(timeout=5)
      thread.join(timeout=5)

  def test_update_writes_event_before_waiting_on_apply_lock(self, runner: CliRunner, monkeypatch):
    """
    update's file/log writes are unlocked; only the trailing apply waits on the
    lock. A lock timeout therefore leaves a rewritten snapshot and a pending PUT.
    """
    request = _record(runner)
    _create_request_snapshot(runner, request)
    _apply(runner)

    time.sleep(EDIT_GAP_SECONDS)
    _set_db_response(request, 502)

    from stoobly_agent.app.cli.snapshot import update_service
    real_apply = update_service.apply_pending_snapshots
    monkeypatch.setattr(
      update_service,
      'apply_pending_snapshots',
      lambda **kwargs: real_apply(lock_timeout=1, **kwargs),
    )

    thread, released = _hold_lock('.snapshot-apply.lock', hold_seconds=3)
    try:
      result = runner.invoke(snapshot, ['update'])
      assert result.exit_code == 1
      assert 'already running' in (result.stderr or result.output)
      assert len(Log().unprocessed_events) == 1
      assert _snapshot_yaml_status(request) == 502
    finally:
      released.wait(timeout=5)
      thread.join(timeout=5)

    # Once the lock is free a plain apply recovers.
    _apply(runner)
    assert _db_response_status(request) == 502
    assert _unprocessed_uuids() == []


# --------------------------------------------------------------------------- #
# 7. scenario membership across create / update / status
# --------------------------------------------------------------------------- #

class TestScenarioMembershipShrink:
  def test_member_removed_from_scenario_needs_update_before_create_picks_it_up(
    self, runner: CliRunner
  ):
    scenario_one = _create_scenario(runner, 'order-membership')
    keep = _record(runner, DETERMINISTIC_GET_REQUEST_URL, '--scenario-key', scenario_one.key())
    removed = _record(runner, NON_DETERMINISTIC_GET_REQUEST_URL, '--scenario-key', scenario_one.key())
    create = runner.invoke(snapshot, ['create', '--scenario-key', scenario_one.key()])
    assert create.exit_code == 0, create.output
    _apply(runner)

    time.sleep(EDIT_GAP_SECONDS)
    Request.find(removed.id).update({'scenario_id': None})

    # Scenario snapshot still embeds the removed member: it counts as snapshotted.
    status = runner.invoke(snapshot, ['status'])
    assert status.exit_code == 0
    assert 'outdated scenario' in status.stdout
    assert 'Unsnapshotted resources:' not in status.stdout

    before = len(Log().raw_events)
    create_all = runner.invoke(snapshot, ['create'])
    assert create_all.exit_code == 0, create_all.output
    assert len(Log().raw_events) == before
    assert not os.path.isfile(RequestSnapshot.create(removed.uuid).path or '')

    # update refreshes the scenario without the member...
    update = runner.invoke(snapshot, ['update'])
    assert update.exit_code == 0, update.output
    assert 'Updated 0 request(s) and 1 scenario(s).' in update.stdout

    # ...which only now surfaces the request as unsnapshotted.
    status = runner.invoke(snapshot, ['status'])
    assert status.exit_code == 0
    assert 'Unsnapshotted resources:' in status.stdout
    assert removed.key() in status.stdout
    assert keep.key() not in status.stdout

    create_all = runner.invoke(snapshot, ['create'])
    assert create_all.exit_code == 0, create_all.output
    assert os.path.isfile(RequestSnapshot.create(removed.uuid).path)
    assert runner.invoke(snapshot, ['status']).stdout.strip() == ''


# --------------------------------------------------------------------------- #
# 8. update is idempotent and leaves status clean
# --------------------------------------------------------------------------- #

class TestUpdateIdempotent:
  def test_request_update_twice_then_status_is_clean(self, runner: CliRunner):
    request = _record(runner)
    _create_request_snapshot(runner, request)
    _apply(runner)

    time.sleep(EDIT_GAP_SECONDS)
    _set_db_response(request, 502)

    first = runner.invoke(snapshot, ['update'])
    assert first.exit_code == 0, first.output
    assert 'Updated 1 request(s)' in first.stdout

    before = len(Log().raw_events)
    second = runner.invoke(snapshot, ['update'])
    assert second.exit_code == 0, second.output
    assert second.stdout.strip() == 'No snapshots to update.'
    assert len(Log().raw_events) == before

    status = runner.invoke(snapshot, ['status'])
    assert status.exit_code == 0
    assert status.stdout.strip() == ''

    persist = runner.invoke(snapshot, ['persist'])
    assert persist.exit_code == 0
    assert persist.stdout.strip() == 'No snapshots to persist.'

  def test_scenario_update_twice_then_status_is_clean(self, runner: CliRunner):
    created = _create_scenario(runner, 'order-idempotent')
    _record(runner, DETERMINISTIC_GET_REQUEST_URL, '--scenario-key', created.key())
    create = runner.invoke(snapshot, ['create', '--scenario-key', created.key()])
    assert create.exit_code == 0, create.output
    _apply(runner)

    time.sleep(EDIT_GAP_SECONDS)
    created.update({'name': 'order-idempotent-renamed'})

    first = runner.invoke(snapshot, ['update'])
    assert first.exit_code == 0, first.output
    assert 'Updated 0 request(s) and 1 scenario(s).' in first.stdout

    second = runner.invoke(snapshot, ['update'])
    assert second.exit_code == 0, second.output
    assert second.stdout.strip() == 'No snapshots to update.'

    assert runner.invoke(snapshot, ['status']).stdout.strip() == ''
    assert ScenarioSnapshot.create(created.uuid).metadata.get('name') == 'order-idempotent-renamed'


# --------------------------------------------------------------------------- #
# 9. diff / status / create against soft-deleted resources
# --------------------------------------------------------------------------- #

class TestSoftDeletedResource:
  def test_status_reports_deleted_and_bulk_diff_stays_quiet(self, runner: CliRunner):
    request = _record(runner)
    _create_request_snapshot(runner, request)
    Request.find(request.id).update({'is_deleted': True})

    status = runner.invoke(snapshot, ['status'])
    assert status.exit_code == 0
    assert 'deleted' in status.stdout

    diff = runner.invoke(snapshot, ['diff'])
    assert diff.exit_code == 0, diff.output

  def test_keyed_diff_of_soft_deleted_request_is_consistent_with_status(self, runner: CliRunner):
    request = _record(runner)
    _create_request_snapshot(runner, request)
    Request.find(request.id).update({'is_deleted': True})

    diff = runner.invoke(snapshot, ['diff', '--request-key', request.key()])
    # Current behaviour is recorded here; either of the consistent outcomes is
    # acceptable: an explicit error, or an empty diff. A content diff against a
    # deleted row is not.
    assert diff.exit_code in (0, 1), diff.output
    assert '~ Response' not in diff.output

  def test_create_rejects_request_key_option(self, runner: CliRunner):
    request = _record(runner)
    result = runner.invoke(snapshot, ['create', '--request-key', request.key()])
    assert result.exit_code != 0
    assert 'No such option' in (result.output + (result.stderr or ''))


# --------------------------------------------------------------------------- #
# 10. recency tie
# --------------------------------------------------------------------------- #

class TestRecencyTie:
  def test_equal_times_are_ambiguous_update_refreshes_and_persist_skips(self, runner: CliRunner):
    request = _record(runner)
    _create_request_snapshot(runner, request)
    _apply(runner)

    time.sleep(EDIT_GAP_SECONDS)
    _set_db_response(request, 502)

    db_ts = request_resource_updated_at_ts(Request.find(request.id))
    snap = RequestSnapshot.create(request.uuid)
    paths = [snap.path]
    # Pin every file the file-side mtime is derived from to the DB timestamp.
    for root, _dirs, files in os.walk(snap.slug_dir):
      paths.extend(os.path.join(root, name) for name in files)
    for path in paths:
      os.utime(path, (db_ts, db_ts))

    snap = RequestSnapshot.create(request.uuid)
    if request_snapshot_diff_source(snap) in (SOURCE_DB, SOURCE_FILE):
      pytest.skip('filesystem timestamp resolution does not allow an exact tie')
    assert request_snapshot_diff_source(snap) is None

    persist = runner.invoke(snapshot, ['persist'])
    assert persist.exit_code == 0, persist.output
    assert persist.stdout.strip() == 'No snapshots to persist.'

    update = runner.invoke(snapshot, ['update'])
    assert update.exit_code == 0, update.output
    assert 'Updated 1 request(s)' in update.stdout
    assert _snapshot_yaml_status(request) == 502


# --------------------------------------------------------------------------- #
# 11. scenario member that also has a standalone snapshot
# --------------------------------------------------------------------------- #

class TestCreateDoesNotSnapshotScenarioMembersStandalone:
  """Bulk / keyed create never writes a standalone yaml for a scenario member."""

  def test_bulk_create_skips_scenario_members_even_after_db_edit(self, runner: CliRunner):
    created = _create_scenario(runner, 'order-no-standalone-member')
    member = _record(runner, DETERMINISTIC_GET_REQUEST_URL, '--scenario-key', created.key())
    scenario_create = runner.invoke(snapshot, ['create', '--scenario-key', created.key()])
    assert scenario_create.exit_code == 0, scenario_create.output

    time.sleep(EDIT_GAP_SECONDS)
    _set_db_response(member, 502)

    before = len(Log().raw_events)
    result = runner.invoke(snapshot, ['create'])
    assert result.exit_code == 0, result.output
    assert len(Log().raw_events) == before
    path = RequestSnapshot.create(member.uuid).path
    assert not (path and os.path.isfile(path))

  def test_create_rejects_request_key_for_scenario_member(self, runner: CliRunner):
    created = _create_scenario(runner, 'order-reject-member-key')
    member = _record(runner, DETERMINISTIC_GET_REQUEST_URL, '--scenario-key', created.key())
    result = runner.invoke(snapshot, ['create', '--request-key', member.key()])
    assert result.exit_code != 0
    assert 'No such option' in (result.output + (result.stderr or ''))
