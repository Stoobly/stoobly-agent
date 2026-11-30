"""Update request/scenario snapshots: PUT diffs, DELETE when DB resource is gone."""

import sys
from typing import Optional, Sequence

from stoobly_agent.app.cli.helpers.request_facade import RequestFacade
from stoobly_agent.app.cli.helpers.scenario_facade import ScenarioFacade
from stoobly_agent.app.cli.helpers.validations import validate_request_key, validate_scenario_key
from stoobly_agent.app.cli.snapshot import gates as snapshot_gates
from stoobly_agent.app.cli.snapshot.apply_service import apply_pending_snapshots
from stoobly_agent.app.cli.snapshot.bulk_service import (
  MalformedLogEventError,
  MalformedRequestSnapshotError,
  request_snapshot_has_diff,
  scenario_snapshot_has_diff,
)
from stoobly_agent.app.cli.snapshot.create_service import (
  _put_request_snapshot,
  _put_scenario_snapshot,
)
from stoobly_agent.app.cli.snapshot.format_service import get_snapshot_format
from stoobly_agent.app.cli.snapshot.iter_service import (
  iter_request_snapshots_then_scenario_metadata,
  iter_scenario_snapshots,
)
from stoobly_agent.app.cli.snapshot.recency_service import (
  SOURCE_FILE,
  request_snapshot_diff_source,
  scenario_snapshot_diff_source,
)
from stoobly_agent.app.cli.snapshot.update_request_snapshots_service import update_request_snapshots
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
  DELETE_ACTION,
  LogEvent,
  PUT_ACTION,
  REQUEST_RESOURCE,
  SCENARIO_RESOURCE,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  RequestSnapshot,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
  ScenarioSnapshot,
)
from stoobly_agent.app.settings import Settings
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.lib.orm.scenario import Scenario


def update_snapshots(
  request_keys: Optional[Sequence[str]] = None,
  scenario_keys: Optional[Sequence[str]] = None,
  *,
  decode: bool = False,
  lifecycle_hooks_path: Optional[str] = None,
  no_verify: bool = False,
  prompt: bool = True,
):
  """
  Sync existing PUT snapshots to the DB.

  - Missing or is_deleted DB resource → DELETE history event (+ remove files when safe)
  - Alive and differs with DB more recent than snapshot files → PUT refresh
  - Alive and differs with snapshot files more recent → no-op (use snapshot persist)
  - Alive and same → no-op

  When anything is updated, runs `snapshot apply` so history version catches up
  (and DELETE events take effect in the DB).
  """
  request_keys = list(request_keys or ())
  scenario_keys = list(scenario_keys or ())
  snapshot_gates.reject_standalone_request_keys(request_keys, verb='Updating')
  write_kwargs = {
    'decode': decode,
    'lifecycle_hooks_path': lifecycle_hooks_path,
    'no_verify': no_verify,
  }

  try:
    if request_keys or scenario_keys:
      requests_updated, scenarios_updated = _update_keyed(
        request_keys, scenario_keys, write_kwargs, prompt=prompt
      )
    else:
      requests_updated, scenarios_updated = _update_all(write_kwargs, prompt=prompt)
  except MalformedLogEventError as e:
    print(f"Error: {e}", file=sys.stderr)
    sys.exit(1)
  except MalformedRequestSnapshotError as e:
    print(f"Error: {e}", file=sys.stderr)
    sys.exit(1)

  _print_update_summary(requests_updated, scenarios_updated)
  if requests_updated > 0 or scenarios_updated > 0:
    apply_pending_snapshots()


def _print_update_summary(requests_updated: int, scenarios_updated: int):
  if requests_updated == 0 and scenarios_updated == 0:
    print('No snapshots to update.')
    return

  print(
    f"Updated {requests_updated} request(s) and {scenarios_updated} scenario(s)."
  )


def _update_keyed(
  request_keys: Sequence[str],
  scenario_keys: Sequence[str],
  write_kwargs: dict,
  *,
  prompt: bool,
):
  """
  Keyed update resolves snapshots via .create() so scenario-contained request
  snapshots are included (iter_request_snapshots is standalone-only).

  Returns (requests_updated, scenarios_updated).
  """
  log = Log()
  pending_requests = []
  pending_scenarios = []

  for key in request_keys:
    resolved = validate_request_key(key)
    snap = RequestSnapshot.create(resolved.id)
    if not snap.exists:
      print('Error: Snapshot not found for this request.', file=sys.stderr)
      sys.exit(1)
    event = _find_latest_put_event(log, REQUEST_RESOURCE, resolved.id)
    pending_requests.append((snap, event))

  for key in scenario_keys:
    resolved = validate_scenario_key(key)
    snap = ScenarioSnapshot.create(resolved.id)
    if not snap.exists:
      print('Error: Snapshot not found for this scenario.', file=sys.stderr)
      sys.exit(1)
    event = _find_latest_put_event(log, SCENARIO_RESOURCE, resolved.id)
    pending_scenarios.append((snap, event))

  write_format = None

  def _ensure_format():
    nonlocal write_format
    if write_format is None:
      write_format = get_snapshot_format(prompt=prompt)
    return write_format

  requests_updated = 0
  scenarios_updated = 0
  for snap, event in pending_requests:
    if _sync_request(snap, event, write_kwargs, ensure_format=_ensure_format, log=log):
      requests_updated += 1
  for snap, event in pending_scenarios:
    if _sync_scenario(snap, event, write_kwargs, ensure_format=_ensure_format, log=log):
      scenarios_updated += 1
  return requests_updated, scenarios_updated


def _find_latest_put_event(log: Log, resource: str, resource_uuid: str) -> Optional[LogEvent]:
  for event in reversed(log.target_events):
    if event.action != PUT_ACTION:
      continue
    if event.resource == resource and event.resource_id == resource_uuid:
      return event
  return None


def _update_all(write_kwargs: dict, *, prompt: bool):
  """Returns (requests_updated, scenarios_updated)."""
  log = Log()
  pending_requests = []
  pending_scenarios = []

  def _on_request(snapshot: RequestSnapshot, event: LogEvent):
    pending_requests.append((snapshot, event))

  def _on_scenario(snapshot: ScenarioSnapshot, event: LogEvent):
    pending_scenarios.append((snapshot, event))

  if snapshot_gates.INCLUDE_STANDALONE_REQUESTS:
    iter_request_snapshots_then_scenario_metadata(_on_request, _on_scenario, log=log)
  else:
    iter_scenario_snapshots(_on_scenario, log=log)

  if not pending_requests and not pending_scenarios:
    return 0, 0

  write_format = None

  def _ensure_format():
    nonlocal write_format
    if write_format is None:
      write_format = get_snapshot_format(prompt=prompt)
    return write_format

  requests_updated = 0
  scenarios_updated = 0
  for snapshot, event in pending_requests:
    if _sync_request(snapshot, event, write_kwargs, ensure_format=_ensure_format, log=log):
      requests_updated += 1
  for snapshot, event in pending_scenarios:
    if _sync_scenario(snapshot, event, write_kwargs, ensure_format=_ensure_format, log=log):
      scenarios_updated += 1
  return requests_updated, scenarios_updated


def _resource_is_deleted(resource) -> bool:
  if resource is None:
    return True
  return bool(getattr(resource, 'is_deleted', False))


def _sync_request(
  snapshot: RequestSnapshot,
  event: Optional[LogEvent],
  write_kwargs: dict,
  *,
  ensure_format,
  log: Optional[Log] = None,
) -> bool:
  resource = snapshot.find_resource()
  if _resource_is_deleted(resource):
    _delete_request(snapshot, event, resource, write_kwargs, ensure_format=ensure_format)
    return True
  if not request_snapshot_has_diff(snapshot):
    return False
  # Only refresh from DB when the DB change is more recent than the snapshot file.
  if request_snapshot_diff_source(snapshot, resource) == SOURCE_FILE:
    return False
  _refresh_request(resource, write_kwargs, ensure_format=ensure_format)
  return True


def _sync_scenario(
  snapshot: ScenarioSnapshot,
  event: Optional[LogEvent],
  write_kwargs: dict,
  *,
  ensure_format,
  log: Optional[Log] = None,
) -> bool:
  resource = snapshot.find_resource()
  if _resource_is_deleted(resource):
    _delete_scenario(snapshot, event, resource, write_kwargs, ensure_format=ensure_format)
    return True
  if not scenario_snapshot_has_diff(snapshot):
    return False
  # Only refresh from DB when the DB change is more recent than the snapshot file.
  if scenario_snapshot_diff_source(snapshot, resource) == SOURCE_FILE:
    return False
  _refresh_scenario(resource, write_kwargs, ensure_format=ensure_format)
  return True


def _refresh_request(resource: Request, write_kwargs: dict, *, ensure_format):
  one_kwargs = {
    **write_kwargs,
    'action': PUT_ACTION,
    'format': ensure_format(),
  }
  snapshot_path = _put_request_snapshot(resource.key(), one_kwargs)
  if snapshot_path is None:
    print(f"Error: Could not snapshot request {resource.uuid}", file=sys.stderr)
    sys.exit(1)
  update_request_snapshots(
    action=PUT_ACTION,
    file_path=snapshot_path,
    lifecycle_hooks_path=write_kwargs.get('lifecycle_hooks_path'),
    no_verify=write_kwargs.get('no_verify', False),
    with_snapshot=False,
    resource_uuid=resource.uuid,
    print_paths=False,
  )


def _refresh_scenario(resource: Scenario, write_kwargs: dict, *, ensure_format):
  one_kwargs = {
    **write_kwargs,
    'action': PUT_ACTION,
    'format': ensure_format(),
  }
  snapshot_path = _put_scenario_snapshot(resource.key(), one_kwargs)
  if snapshot_path is None:
    print(f"Error: Could not snapshot scenario {resource.uuid}", file=sys.stderr)
    sys.exit(1)
  update_request_snapshots(
    action=PUT_ACTION,
    file_path=snapshot_path,
    lifecycle_hooks_path=write_kwargs.get('lifecycle_hooks_path'),
    no_verify=write_kwargs.get('no_verify', False),
    with_snapshot=False,
    resource_uuid=resource.uuid,
    print_paths=False,
  )


def _delete_request(
  snapshot: RequestSnapshot,
  event: Optional[LogEvent],
  resource: Optional[Request],
  write_kwargs: dict,
  *,
  ensure_format,
):
  write_format = ensure_format()
  if resource is not None:
    options = {
      'action': DELETE_ACTION,
      'format': write_format,
      'decode': write_kwargs.get('decode', False),
    }
    response, status = RequestFacade(Settings.instance()).snapshot(resource.key(), options)
    if status != 200:
      print(f"Error: Could not delete request snapshot: {response}", file=sys.stderr)
      sys.exit(1)
    snapshot_path = response
  else:
    if event is None:
      print(f"Error: Could not delete request snapshot {snapshot.uuid}", file=sys.stderr)
      sys.exit(1)
    snapshot_path = _delete_request_without_resource(snapshot, event)

  update_request_snapshots(
    action=DELETE_ACTION,
    file_path=snapshot_path,
    lifecycle_hooks_path=write_kwargs.get('lifecycle_hooks_path'),
    no_verify=write_kwargs.get('no_verify', False),
    with_snapshot=False,
    resource_uuid=snapshot.uuid,
    print_paths=False,
  )


def _delete_scenario(
  snapshot: ScenarioSnapshot,
  event: Optional[LogEvent],
  resource: Optional[Scenario],
  write_kwargs: dict,
  *,
  ensure_format,
):
  write_format = ensure_format()
  if resource is not None:
    options = {
      'action': DELETE_ACTION,
      'format': write_format,
      'decode': write_kwargs.get('decode', False),
    }
    response, status = ScenarioFacade(Settings.instance()).snapshot(resource.key(), options)
    if status != 200:
      print(f"Error: Could not delete scenario snapshot: {response}", file=sys.stderr)
      sys.exit(1)
    snapshot_path = response
  else:
    if event is None:
      print(f"Error: Could not delete scenario snapshot {snapshot.uuid}", file=sys.stderr)
      sys.exit(1)
    snapshot_path = _delete_scenario_without_resource(snapshot, event)

  update_request_snapshots(
    action=DELETE_ACTION,
    file_path=snapshot_path,
    lifecycle_hooks_path=write_kwargs.get('lifecycle_hooks_path'),
    no_verify=write_kwargs.get('no_verify', False),
    with_snapshot=False,
    resource_uuid=snapshot.uuid,
    print_paths=False,
  )


def _delete_request_without_resource(
  snapshot: RequestSnapshot,
  event: LogEvent,
) -> str:
  """Hard-missing ORM row: remove snapshot file when safe and append DELETE from event."""
  log = Log()
  snapshot.backup()
  log.remove_request_snapshot(snapshot, log.scenario_inverted_index)
  try:
    log.append(str(event.duplicate_as_delete()))
  except Exception:
    snapshot.rollback()
    raise
  return snapshot.path


def _delete_scenario_without_resource(
  snapshot: ScenarioSnapshot,
  event: LogEvent,
) -> str:
  """Hard-missing ORM row: remove scenario snapshot files and append DELETE from event."""
  log = Log()
  snapshot.backup_metadata()
  snapshot.backup_requests()
  inverted = log.scenario_inverted_index
  snapshot.remove_requests(
    lambda snap: log.remove_request_snapshot(
      snap,
      inverted,
      ignore_scenario_ids=[snapshot.uuid],
    )
  )
  metadata_path = snapshot.metadata_path
  try:
    log.append(str(event.duplicate_as_delete()))
    snapshot.remove_metadata()
  except Exception:
    snapshot.rollback_metadata()
    snapshot.rollback_requests()
    raise
  return metadata_path


__all__ = [
  'update_snapshots',
]
