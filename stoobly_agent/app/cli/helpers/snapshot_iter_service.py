"""Iterate latest PUT request snapshots, then scenario metadata."""

from typing import Callable, Optional, Set

from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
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
  visited_requests: Set[str] = set()
  visited_scenarios: Set[str] = set()

  for event in log.target_events:
    if event.action != PUT_ACTION:
      continue
    if event.resource != REQUEST_RESOURCE:
      continue

    snapshot: RequestSnapshot = event.snapshot()
    if not snapshot.exists or snapshot.uuid in visited_requests:
      continue
    visited_requests.add(snapshot.uuid)
    on_request_snapshot(snapshot, event)

  for event in log.target_events:
    if event.action != PUT_ACTION:
      continue
    if event.resource != SCENARIO_RESOURCE:
      continue
    if event.resource_id in visited_scenarios:
      continue

    snapshot: ScenarioSnapshot = event.snapshot()
    if not snapshot.exists:
      continue
    visited_scenarios.add(event.resource_id)
    on_scenario_snapshot(snapshot, event)


__all__ = [
  'iter_request_snapshots_then_scenario_metadata',
]
