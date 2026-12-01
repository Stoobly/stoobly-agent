"""Persist snapshots: lifecycle hook, then PUT only when snapshot differs from DB."""

from typing import Callable, Dict, List, Optional, Tuple

from stoobly_agent.app.cli.snapshot import gates as snapshot_gates
from stoobly_agent.app.cli.snapshot.apply_service import apply_pending_snapshots
from stoobly_agent.app.cli.snapshot.bulk_service import (
  request_snapshot_has_diff,
  scenario_snapshot_has_diff,
)
from stoobly_agent.app.cli.snapshot.iter_service import (
  iter_request_snapshots_then_scenario_metadata,
  iter_scenario_snapshots,
)
from stoobly_agent.app.cli.snapshot.recency_service import (
  SOURCE_DB,
  SOURCE_FILE,
  pending_put_covers_files,
  request_snapshot_diff_source,
  request_snapshot_file_mtime,
  scenario_snapshot_diff_source,
  scenario_snapshot_file_mtime,
)
from stoobly_agent.app.cli.snapshot.update_request_snapshots_service import (
  _apply_before_snapshot_change_hook,
  _build_snapshot_contexts,
  _commit_snapshot_context,
  _load_before_snapshot_change_hook,
  _reexternalize_request_snapshot,
  _verify_request,
)
from stoobly_agent.app.cli.types.snapshot_context import SnapshotContext
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
  LogEvent,
  REQUEST_RESOURCE,
  SCENARIO_RESOURCE,
)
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
  Iterate standalone request snapshots (when enabled), then scenario metadata.

  For each resource: optional verify, lifecycle hook, commit dirty state, then
  append a PUT history event only when the snapshot differs from the DB and the
  snapshot file(s) are more recent than the request/response/scenario
  `updated_at` time(s). DB-newer diffs are left for `snapshot update`.

  Before appending PUT, re-externalizes bodies/headers/chunks like
  `snapshot update` (same short hash if unchanged; new name + GC if changed).

  When anything is persisted, runs `snapshot apply` so the DB picks up the
  new history events.
  """
  log = Log()
  before_snapshot_change_hook = None
  if lifecycle_hooks_path:
    before_snapshot_change_hook = _load_before_snapshot_change_hook(lifecycle_hooks_path)

  requests_persisted = 0
  scenarios_persisted = 0

  def _on_request(snapshot: RequestSnapshot, event: LogEvent):
    nonlocal requests_persisted
    if _persist_request_snapshot(
      snapshot,
      event,
      log=log,
      before_snapshot_change_hook=before_snapshot_change_hook,
      no_verify=no_verify,
    ):
      requests_persisted += 1

  def _on_scenario(snapshot: ScenarioSnapshot, event: LogEvent):
    nonlocal scenarios_persisted
    if _persist_scenario_snapshot(
      snapshot,
      event,
      log=log,
      before_snapshot_change_hook=before_snapshot_change_hook,
      no_verify=no_verify,
    ):
      scenarios_persisted += 1

  if snapshot_gates.INCLUDE_STANDALONE_REQUESTS:
    iter_request_snapshots_then_scenario_metadata(_on_request, _on_scenario, log=log)
  else:
    iter_scenario_snapshots(_on_scenario, log=log)
  _print_persist_summary(requests_persisted, scenarios_persisted)
  if requests_persisted > 0 or scenarios_persisted > 0:
    apply_pending_snapshots()


def _print_persist_summary(requests_persisted: int, scenarios_persisted: int):
  if requests_persisted == 0 and scenarios_persisted == 0:
    print('No snapshots to persist.')
    return

  print(
    f"Persisted {requests_persisted} request(s) and {scenarios_persisted} scenario(s)."
  )


def _persist_request_snapshot(
  snapshot: RequestSnapshot,
  event: LogEvent,
  *,
  log: Log,
  before_snapshot_change_hook: Optional[Callable[[SnapshotContext], bool]],
  no_verify: bool,
) -> bool:
  # Capture recency before verify/hooks: those may rewrite files and bump mtime
  # without representing a user file edit.
  pre_source = None
  if request_snapshot_has_diff(snapshot):
    pre_source = request_snapshot_diff_source(snapshot)

  if not no_verify:
    _verify_request(snapshot)

  persists = _run_hooks([(snapshot, event)], before_snapshot_change_hook)
  snapshot_context = persists.get(snapshot.uuid)
  if not snapshot_context or snapshot_context.skip:
    return False

  if snapshot_context.dirty:
    _commit_snapshot_context(snapshot_context)

  if not request_snapshot_has_diff(snapshot):
    return False
  # DB-newer wins. Equal/unknown without a file-side signal → leave for update.
  # Hooks may introduce the first diff (pre_source unset); live SOURCE_FILE counts.
  if pre_source == SOURCE_DB:
    return False
  live_source = request_snapshot_diff_source(snapshot)
  if live_source == SOURCE_DB:
    return False
  if pre_source != SOURCE_FILE and live_source != SOURCE_FILE:
    return False
  # Already awaiting apply with no newer file edits — do not append another PUT.
  if pending_put_covers_files(
    log, REQUEST_RESOURCE, snapshot.uuid, request_snapshot_file_mtime(snapshot)
  ):
    return False
  # Align blob naming with update: content-addressed rewrite + GC.
  _reexternalize_request_snapshot(snapshot)
  log.append(str(event.duplicate_as_put()))
  return True


def _persist_scenario_snapshot(
  scenario_snapshot: ScenarioSnapshot,
  event: LogEvent,
  *,
  log: Log,
  before_snapshot_change_hook: Optional[Callable[[SnapshotContext], bool]],
  no_verify: bool,
) -> bool:
  # Capture recency before verify/hooks rewrite embeds / member files.
  pre_source = None
  if scenario_snapshot_has_diff(scenario_snapshot):
    pre_source = scenario_snapshot_diff_source(scenario_snapshot)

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

  persists = _run_hooks(request_snapshots, before_snapshot_change_hook)

  for snapshot_context in persists.values():
    if snapshot_context.skip:
      continue
    if snapshot_context.dirty:
      if _commit_snapshot_context(snapshot_context):
        snap = snapshot_context.snapshot
        if getattr(snap, '_entry', None) is not None:
          updated_embeds[snap.uuid] = snap._entry

  if updated_embeds:
    scenario_snapshot.update_request_entries(updated_embeds)

  if not scenario_snapshot_has_diff(scenario_snapshot):
    return False
  if pre_source == SOURCE_DB:
    return False
  live_source = scenario_snapshot_diff_source(scenario_snapshot)
  if live_source == SOURCE_DB:
    return False
  if pre_source != SOURCE_FILE and live_source != SOURCE_FILE:
    return False
  if pending_put_covers_files(
    log,
    SCENARIO_RESOURCE,
    scenario_snapshot.uuid,
    scenario_snapshot_file_mtime(scenario_snapshot),
  ):
    return False

  # Align blob naming with update for every member (embeds + standalones).
  rewrite_embeds: Dict = {}

  def _rewrite(member: RequestSnapshot):
    if _reexternalize_request_snapshot(member):
      if getattr(member, '_entry', None) is not None:
        rewrite_embeds[member.uuid] = member._entry

  scenario_snapshot.iter_request_snapshots(_rewrite)
  if rewrite_embeds:
    scenario_snapshot.update_request_entries(rewrite_embeds)

  log.append(str(event.duplicate_as_put()))
  return True


def _run_hooks(
  request_snapshots: List[Tuple[RequestSnapshot, LogEvent]],
  before_snapshot_change_hook: Optional[Callable[[SnapshotContext], bool]],
) -> Dict[str, SnapshotContext]:
  if not before_snapshot_change_hook:
    return _build_snapshot_contexts(request_snapshots)
  return _apply_before_snapshot_change_hook(request_snapshots, before_snapshot_change_hook)


__all__ = [
  'persist_snapshots',
]
