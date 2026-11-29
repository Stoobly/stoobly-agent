"""Iterate and copy latest PUT request / scenario snapshots."""

import os
import sys
from typing import Callable, Collection, Optional, Set

from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
  LogEvent,
  PUT_ACTION,
  REQUEST_RESOURCE,
  SCENARIO_RESOURCE,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  RequestSnapshot,
  RequestSnapshotV2,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
  ScenarioSnapshot,
)
from stoobly_agent.config.data_dir import DataDir


def _standalone_request_snapshot_present(snapshot: RequestSnapshot) -> bool:
  """
  True when a on-disk standalone request snapshot exists.

  Does not count scenario-embed hydration: RequestSnapshotV2.exists is True for
  embed-only members, but those are not standalone REQUEST resources.
  """
  if isinstance(snapshot, RequestSnapshotV2):
    found = snapshot._find_v2_path()
    return bool(found and os.path.exists(found))

  path = getattr(snapshot, 'path', None)
  if path is not None:
    return bool(path and os.path.exists(path))

  # Unit-test fakes expose only `.exists`.
  return bool(getattr(snapshot, 'exists', False))


def iter_request_snapshots(
  on_snapshot: Callable[[RequestSnapshot, LogEvent], None],
  log: Optional[Log] = None,
  resource_ids: Optional[Collection[str]] = None,
) -> Set[str]:
  """
  Call on_snapshot for each distinct latest PUT request snapshot (standalone).

  If resource_ids is set, only those request uuids are considered.
  Returns the set of resource ids that were handed to on_snapshot.
  """
  log = log or Log()
  wanted = None if resource_ids is None else set(resource_ids)
  visited: Set[str] = set()
  found: Set[str] = set()

  for event in log.target_events:
    if event.action != PUT_ACTION:
      continue
    if event.resource != REQUEST_RESOURCE:
      continue
    if event.resource_id in visited:
      continue
    if wanted is not None and event.resource_id not in wanted:
      continue

    snapshot: RequestSnapshot = event.snapshot()
    if not _standalone_request_snapshot_present(snapshot):
      continue

    visited.add(event.resource_id)
    found.add(event.resource_id)
    on_snapshot(snapshot, event)

  return found


def iter_scenario_snapshots(
  on_snapshot: Callable[[ScenarioSnapshot, LogEvent], None],
  log: Optional[Log] = None,
  resource_ids: Optional[Collection[str]] = None,
) -> Set[str]:
  """
  Call on_snapshot for each distinct latest PUT scenario snapshot (metadata).

  If resource_ids is set, only those scenario uuids are considered.
  Returns the set of resource ids that were handed to on_snapshot.
  """
  log = log or Log()
  wanted = None if resource_ids is None else set(resource_ids)
  visited: Set[str] = set()
  found: Set[str] = set()

  for event in log.target_events:
    if event.action != PUT_ACTION:
      continue
    if event.resource != SCENARIO_RESOURCE:
      continue
    if event.resource_id in visited:
      continue
    if wanted is not None and event.resource_id not in wanted:
      continue

    snapshot: ScenarioSnapshot = event.snapshot()
    if not snapshot.exists:
      continue

    visited.add(event.resource_id)
    found.add(event.resource_id)
    on_snapshot(snapshot, event)

  return found


def iter_request_snapshots_then_scenario_metadata(
  on_request_snapshot: Callable[[RequestSnapshot, LogEvent], None],
  on_scenario_snapshot: Callable[[ScenarioSnapshot, LogEvent], None],
  log: Optional[Log] = None,
):
  """
  Phase 1: distinct latest PUT request snapshots (standalone only).
  Phase 2: distinct latest PUT scenario snapshots (metadata).

  Scenario-contained requests are not visited in phase 1; callers handle them
  when processing the scenario in phase 2.
  """
  log = log or Log()
  iter_request_snapshots(on_request_snapshot, log=log)
  iter_scenario_snapshots(on_scenario_snapshot, log=log)


def copy_request_snapshots(
  destination: str,
  resource_ids: Collection[str],
  log: Optional[Log] = None,
):
  """
  Copy latest PUT request snapshots for resource_ids into destination.

  No-op when resource_ids is empty.
  """
  if not resource_ids:
    return

  log = log or Log()
  destination_log = Log(DataDir.instance(destination))
  ids = list(resource_ids)

  def _copy(snapshot: RequestSnapshot, event: LogEvent):
    snapshot.copy(destination)
    orm_resource = snapshot.find_resource()
    if not orm_resource:
      print(f"Could not find request {event.resource_id}", file=sys.stderr)
      return
    # Match history to copied file layout (empty dest must not default to v2)
    destination_log.put(orm_resource, format=snapshot.format)

  found = iter_request_snapshots(_copy, log=log, resource_ids=ids)

  for resource_id in ids:
    if resource_id not in found:
      print(f"No snapshot found for {resource_id}", file=sys.stderr)


def copy_scenario_snapshots(
  destination: str,
  resource_ids: Collection[str],
  log: Optional[Log] = None,
):
  """
  Copy latest PUT scenario snapshots for resource_ids into destination.

  No-op when resource_ids is empty.
  """
  if not resource_ids:
    return

  log = log or Log()
  destination_log = Log(DataDir.instance(destination))
  ids = list(resource_ids)

  def _copy(snapshot: ScenarioSnapshot, event: LogEvent):
    snapshot.copy(destination)
    orm_resource = snapshot.find_resource()
    if not orm_resource:
      print(f"Could not find scenario {event.resource_id}", file=sys.stderr)
      return
    # Match history to copied file layout (empty dest must not default to v2)
    destination_log.put(orm_resource, format=snapshot.format)

  found = iter_scenario_snapshots(_copy, log=log, resource_ids=ids)

  for resource_id in ids:
    if resource_id not in found:
      print(f"No snapshot found for {resource_id}", file=sys.stderr)


__all__ = [
  'copy_request_snapshots',
  'copy_scenario_snapshots',
  'iter_request_snapshots',
  'iter_request_snapshots_then_scenario_metadata',
  'iter_scenario_snapshots',
]
