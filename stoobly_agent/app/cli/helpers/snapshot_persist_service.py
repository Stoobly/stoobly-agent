"""Persist snapshots: lifecycle hook, then PUT only when snapshot differs from DB."""

from typing import Callable, Dict, List, Optional, Tuple

from stoobly_agent.app.cli.helpers.snapshot_bulk_service import (
  request_snapshot_has_diff,
  scenario_snapshot_has_diff,
)
from stoobly_agent.app.cli.helpers.snapshot_iter_service import (
  iter_request_snapshots_then_scenario_metadata,
)
from stoobly_agent.app.cli.helpers.update_request_snapshots_service import (
  _apply_snapshot_persist_hook,
  _build_snapshot_persists,
  _commit_snapshot_persist,
  _load_snapshot_persist_hook,
  _verify_request,
)
from stoobly_agent.app.cli.types.snapshot_persist import SnapshotPersist
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import LogEvent
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  RequestSnapshot,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
  ScenarioSnapshot,
)


def persist_snapshots(
  lifecycle_hooks_path: Optional[str] = None,
  no_verify: bool = False,
):
  """
  Iterate all standalone request snapshots, then scenario metadata.

  For each resource: optional verify, lifecycle hook, commit dirty state, then
  append a PUT history event only when the snapshot differs from the DB.

  Prints a result summary (counts of persisted resources) and recommends
  `snapshot apply` when anything was persisted.
  """
  log = Log()
  snapshot_persist_hook = None
  if lifecycle_hooks_path:
    snapshot_persist_hook = _load_snapshot_persist_hook(lifecycle_hooks_path)

  requests_persisted = 0
  scenarios_persisted = 0

  def _on_request(snapshot: RequestSnapshot, event: LogEvent):
    nonlocal requests_persisted
    if _persist_request_snapshot(
      snapshot,
      event,
      log=log,
      snapshot_persist_hook=snapshot_persist_hook,
      no_verify=no_verify,
    ):
      requests_persisted += 1

  def _on_scenario(snapshot: ScenarioSnapshot, event: LogEvent):
    nonlocal scenarios_persisted
    if _persist_scenario_snapshot(
      snapshot,
      event,
      log=log,
      snapshot_persist_hook=snapshot_persist_hook,
      no_verify=no_verify,
    ):
      scenarios_persisted += 1

  iter_request_snapshots_then_scenario_metadata(_on_request, _on_scenario, log=log)
  _print_persist_summary(requests_persisted, scenarios_persisted)


def _print_persist_summary(requests_persisted: int, scenarios_persisted: int):
  if requests_persisted == 0 and scenarios_persisted == 0:
    print('No snapshots to persist.')
    return

  print(
    f"Persisted {requests_persisted} request(s) and {scenarios_persisted} scenario(s)."
  )
  print('  (use "stoobly-agent snapshot apply" to apply changes to the DB)')


def _persist_request_snapshot(
  snapshot: RequestSnapshot,
  event: LogEvent,
  *,
  log: Log,
  snapshot_persist_hook: Optional[Callable[[SnapshotPersist], bool]],
  no_verify: bool,
) -> bool:
  if not no_verify:
    _verify_request(snapshot)

  persists = _run_hooks([(snapshot, event)], snapshot_persist_hook)
  snapshot_persist = persists.get(snapshot.uuid)
  if not snapshot_persist or snapshot_persist.skip:
    return False

  if snapshot_persist.dirty:
    _commit_snapshot_persist(snapshot_persist)

  if request_snapshot_has_diff(snapshot):
    log.append(str(event.duplicate_as_put()))
    return True

  return False


def _persist_scenario_snapshot(
  scenario_snapshot: ScenarioSnapshot,
  event: LogEvent,
  *,
  log: Log,
  snapshot_persist_hook: Optional[Callable[[SnapshotPersist], bool]],
  no_verify: bool,
) -> bool:
  request_snapshots: List[Tuple[RequestSnapshot, LogEvent]] = []
  updated_embeds: Dict = {}

  def _handle(snapshot: RequestSnapshot):
    if not no_verify:
      if _verify_request(snapshot):
        if getattr(snapshot, '_entry', None) is not None:
          updated_embeds[snapshot.uuid] = snapshot._entry
    request_snapshots.append((snapshot, event))

  scenario_snapshot.iter_request_snapshots(_handle)

  if updated_embeds:
    scenario_snapshot.update_request_entries(updated_embeds)
    updated_embeds = {}

  persists = _run_hooks(request_snapshots, snapshot_persist_hook)

  for snapshot_persist in persists.values():
    if snapshot_persist.skip:
      continue
    if snapshot_persist.dirty:
      if _commit_snapshot_persist(snapshot_persist):
        snap = snapshot_persist.snapshot
        if getattr(snap, '_entry', None) is not None:
          updated_embeds[snap.uuid] = snap._entry

  if updated_embeds:
    scenario_snapshot.update_request_entries(updated_embeds)

  if scenario_snapshot_has_diff(scenario_snapshot):
    log.append(str(event.duplicate_as_put()))
    return True

  return False


def _run_hooks(
  request_snapshots: List[Tuple[RequestSnapshot, LogEvent]],
  snapshot_persist_hook: Optional[Callable[[SnapshotPersist], bool]],
) -> Dict[str, SnapshotPersist]:
  if not snapshot_persist_hook:
    return _build_snapshot_persists(request_snapshots)
  return _apply_snapshot_persist_hook(request_snapshots, snapshot_persist_hook)


__all__ = [
  'persist_snapshots',
]
