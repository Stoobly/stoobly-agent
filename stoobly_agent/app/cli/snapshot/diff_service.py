"""Show content diffs between snapshots and the DB."""

import sys
from typing import Optional, Sequence

from stoobly_agent.app.cli.helpers.diff_request_print import print_request_diff
from stoobly_agent.app.cli.helpers.diff_scenario_print import print_scenario_diff
from stoobly_agent.app.cli.snapshot import gates as snapshot_gates
from stoobly_agent.app.cli.snapshot.iter_service import (
  iter_request_snapshots_then_scenario_metadata,
  iter_scenario_snapshots,
)
from stoobly_agent.app.cli.helpers.validations import validate_request_key, validate_scenario_key
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
  MalformedLogEventError,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  MalformedRequestSnapshotError,
  RequestSnapshot,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
  ScenarioSnapshot,
)


def diff_snapshots(
  request_keys: Optional[Sequence[str]] = None,
  scenario_keys: Optional[Sequence[str]] = None,
  *,
  full: bool = False,
):
  """
  Print content diffs for request and/or scenario snapshots vs the DB.

  With keys: diff those resources (strict errors).
  With neither key type: walk standalone request snapshots (when enabled), then
  scenario metadata.
  """
  request_keys = list(request_keys or ())
  scenario_keys = list(scenario_keys or ())

  try:
    if request_keys or scenario_keys:
      _diff_keyed(request_keys, scenario_keys, full=full)
    else:
      _diff_all(full=full)
  except MalformedLogEventError as e:
    print(f"Error: {e}", file=sys.stderr)
    sys.exit(1)
  except MalformedRequestSnapshotError as e:
    print(f"Error: {e}", file=sys.stderr)
    sys.exit(1)


def _diff_keyed(request_keys: Sequence[str], scenario_keys: Sequence[str], *, full: bool):
  if request_keys and not snapshot_gates.INCLUDE_STANDALONE_REQUESTS:
    print(
      'Error: Diffing standalone requests is disabled. '
      'Use --scenario-key for scenario members, or enable '
      'INCLUDE_STANDALONE_REQUESTS.',
      file=sys.stderr,
    )
    sys.exit(1)

  emitted = False
  for key in request_keys:
    if _diff_request_keyed(key, full=full):
      emitted = True
  for key in scenario_keys:
    if _diff_scenario_keyed(key, full=full, leading_blank=emitted):
      emitted = True


def _diff_request_keyed(request_key: str, *, full: bool) -> bool:
  resolved = validate_request_key(request_key)
  snapshot = RequestSnapshot.create(resolved.id)
  if not snapshot.exists:
    print('Error: Snapshot not found for this request.', file=sys.stderr)
    sys.exit(1)

  try:
    snapshot_raw = snapshot.request
  except MalformedRequestSnapshotError as e:
    print(f"Error: {e}", file=sys.stderr)
    sys.exit(1)

  if snapshot_raw is None:
    print('Error: Snapshot file is empty or unreadable.', file=sys.stderr)
    sys.exit(1)

  current_request = snapshot.find_resource()
  if not current_request or not current_request.response:
    print('Error: Current request or response not found.', file=sys.stderr)
    sys.exit(1)

  return print_request_diff(snapshot, current_request, full=full)


def _diff_scenario_keyed(scenario_key: str, *, full: bool, leading_blank: bool = False) -> bool:
  resolved = validate_scenario_key(scenario_key)
  snapshot = ScenarioSnapshot.create(resolved.id)
  if not snapshot.exists:
    print('Error: Snapshot not found for this scenario.', file=sys.stderr)
    sys.exit(1)

  return print_scenario_diff(
    snapshot=snapshot,
    full=full,
    strict=True,
    leading_blank=leading_blank,
  )


def _diff_all(*, full: bool):
  log = Log()
  emitted = False

  def _on_request(snapshot: RequestSnapshot, _event):
    nonlocal emitted
    try:
      if snapshot.request is None:
        return
    except MalformedRequestSnapshotError as e:
      print(f"Error: {e}", file=sys.stderr)
      sys.exit(1)

    current_request = snapshot.find_resource()
    if not current_request or not current_request.response:
      return

    if print_request_diff(snapshot, current_request, full=full):
      emitted = True

  def _on_scenario(snapshot: ScenarioSnapshot, _event):
    nonlocal emitted
    if print_scenario_diff(
      snapshot=snapshot,
      full=full,
      strict=False,
      leading_blank=emitted,
    ):
      emitted = True

  if snapshot_gates.INCLUDE_STANDALONE_REQUESTS:
    iter_request_snapshots_then_scenario_metadata(_on_request, _on_scenario, log=log)
  else:
    iter_scenario_snapshots(_on_scenario, log=log)


__all__ = [
  'diff_snapshots',
]
