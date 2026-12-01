"""Reset requests/scenarios to their last snapshot state."""

import os
import sys
from typing import Optional, Sequence, Set, Tuple

import click
from filelock import FileLock, Timeout

from stoobly_agent.app.cli.helpers.validations import validate_request_key, validate_scenario_key
from stoobly_agent.app.cli.snapshot import gates as snapshot_gates
from stoobly_agent.app.cli.snapshot.apply_service import (
  APPLY_LOCK_TIMEOUT_MESSAGE,
  snapshot_apply_lock,
)
from stoobly_agent.app.models.adapters.joined_request_adapter import JoinedRequestAdapter
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
  PUT_ACTION,
  REQUEST_RESOURCE,
  SCENARIO_RESOURCE,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  MalformedRequestSnapshotError,
  RequestSnapshot,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import ScenarioSnapshot
from stoobly_agent.app.models.helpers.apply import Apply
from stoobly_agent.app.models.request_model import RequestModel
from stoobly_agent.app.models.scenario_model import ScenarioModel
from stoobly_agent.app.settings import Settings
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.lib.api.keys import RequestKey, ScenarioKey


def reset_snapshots(
  request_keys: Optional[Sequence[str]] = None,
  scenario_keys: Optional[Sequence[str]] = None,
  *,
  force: bool = False,
  hard: bool = False,
  yes: bool = False,
  lock_timeout: int = 60,
):
  """
  Reset request and/or scenario resources to their last snapshot state.

  With keys: reset those resources (no confirmation).
  With neither key type: reset all latest PUT snapshot targets (confirm unless yes).

  Holds the reset lock for the whole command. The shared apply lock is acquired
  only around DB-mutating work so interactive confirmation does not block
  concurrent `snapshot apply`.
  """
  request_keys = list(request_keys or ())
  scenario_keys = list(scenario_keys or ())
  snapshot_gates.reject_standalone_request_keys(request_keys, verb='Resetting')

  if (request_keys or scenario_keys) and hard:
    print(
      "Error: Cannot use --hard with --request-key/--scenario-key.",
      file=sys.stderr,
    )
    sys.exit(1)

  data_dir: DataDir = DataDir.instance()
  lock_file_path = os.path.join(data_dir.tmp_dir_path, '.snapshot-reset.lock')
  lock = FileLock(lock_file_path, timeout=lock_timeout)

  try:
    with lock:
      if request_keys or scenario_keys:
        _with_apply_lock(lock_timeout, lambda: _reset_keyed(request_keys, scenario_keys, force=force))
      else:
        _reset_bulk(force=force, hard=hard, yes=yes, lock_timeout=lock_timeout)
  except Timeout:
    print(
      "Error: Another snapshot reset command is already running. Please wait for it to complete.",
      file=sys.stderr,
    )
    sys.exit(1)


def _with_apply_lock(lock_timeout: int, action):
  try:
    with snapshot_apply_lock(lock_timeout):
      return action()
  except Timeout:
    print(APPLY_LOCK_TIMEOUT_MESSAGE, file=sys.stderr)
    sys.exit(1)


def _reset_keyed(request_keys: Sequence[str], scenario_keys: Sequence[str], *, force: bool):
  apply_service = Apply(force=force).with_logger(print)
  success_count = 0
  failure_count = 0

  for key in request_keys:
    validate_request_key(key)
    uuid = RequestKey(key).id
    ok = apply_service.request(uuid)
    if ok:
      success_count += 1
      print('Successfully reset the request!')
    else:
      failure_count += 1
      if apply_service.last_error:
        print(f"Error: {apply_service.last_error}", file=sys.stderr)
      else:
        print('Could not reset the request.', file=sys.stderr)

  for key in scenario_keys:
    validate_scenario_key(key)
    uuid = ScenarioKey(key).id
    ok = apply_service.scenario(uuid)
    if ok:
      success_count += 1
      print('Successfully reset the scenario!')
    else:
      failure_count += 1
      if apply_service.last_error:
        print(f"Error: {apply_service.last_error}", file=sys.stderr)
      else:
        print('Could not reset the scenario.', file=sys.stderr)

  if failure_count > 0:
    print(
      f"Completed with {failure_count} failures ({success_count} succeeded).",
      file=sys.stderr,
    )
    sys.exit(1)


def _collect_bulk_targets(*, hard: bool) -> Tuple[Set[str], Set[str]]:
  """
  Latest PUT snapshot targets for a bulk reset.

  Standalone request snapshots are omitted while INCLUDE_STANDALONE_REQUESTS is
  False, except for --hard: hard delete wipes every request, so those IDs must
  stay in the restore set to avoid permanent data loss.
  """
  log = Log()
  request_ids = set()
  scenario_ids = set()
  include_standalone = hard or snapshot_gates.INCLUDE_STANDALONE_REQUESTS

  for event in log.target_events:
    if event.action != PUT_ACTION:
      continue
    if event.resource == REQUEST_RESOURCE:
      if include_standalone:
        request_ids.add(event.resource_id)
    elif event.resource == SCENARIO_RESOURCE:
      scenario_ids.add(event.resource_id)

  return request_ids, scenario_ids


def _reset_bulk(*, force: bool, hard: bool, yes: bool, lock_timeout: int):
  request_ids, scenario_ids = _collect_bulk_targets(hard=hard)

  if hard:
    # --hard deletes first; make sure every snapshot can be restored so a broken
    # snapshot cannot leave the DB wiped.
    _abort_if_unrestorable(request_ids, scenario_ids)

  if not yes:
    total = len(request_ids) + len(scenario_ids)
    message = (
      f"This will reset {len(request_ids)} request(s) and {len(scenario_ids)} scenario(s) "
      f"to their last snapshot state ({total} total)."
    )
    if hard:
      message += "\nWARNING: --hard is set and will delete ALL requests and scenarios before resetting."
    message += " Continue?"
    if not click.confirm(message, default=False):
      print("Aborted.")
      return

  _with_apply_lock(
    lock_timeout,
    lambda: _execute_bulk_reset(
      request_ids,
      scenario_ids,
      force=force,
      hard=hard,
    ),
  )


def _execute_bulk_reset(request_ids: Set[str], scenario_ids: Set[str], *, force: bool, hard: bool):
  apply_service = Apply(force=force).with_logger(print)
  log = Log()

  if hard:
    _hard_delete_all(force=True)

  processed_requests = set()
  processed_scenarios = set()
  success_count = 0
  failure_count = 0

  for event in log.target_events:
    if event.action != PUT_ACTION:
      continue

    if event.resource == REQUEST_RESOURCE:
      uuid = event.resource_id
      if uuid not in request_ids or uuid in processed_requests:
        continue
      processed_requests.add(uuid)

      ok = apply_service.request(uuid)
      if ok:
        success_count += 1
      else:
        failure_count += 1
        if apply_service.last_error:
          print(f"Error: {apply_service.last_error}", file=sys.stderr)
    elif event.resource == SCENARIO_RESOURCE:
      uuid = event.resource_id
      if uuid not in scenario_ids or uuid in processed_scenarios:
        continue
      processed_scenarios.add(uuid)

      ok = apply_service.scenario(uuid)
      if ok:
        success_count += 1
      else:
        failure_count += 1
        if apply_service.last_error:
          print(f"Error: {apply_service.last_error}", file=sys.stderr)

  if failure_count > 0:
    print(
      f"Completed with {failure_count} failures ({success_count} succeeded).",
      file=sys.stderr,
    )
    sys.exit(1)


def _abort_if_unrestorable(request_ids, scenario_ids):
  problems = _unrestorable_snapshots(request_ids, scenario_ids)
  if not problems:
    return

  for problem in problems:
    print(f"Error: {problem}", file=sys.stderr)
  print(
    f"Error: Cannot reset --hard: {len(problems)} snapshot(s) cannot be restored. "
    "Nothing was deleted.",
    file=sys.stderr,
  )
  sys.exit(1)


def _unrestorable_snapshots(request_ids, scenario_ids):
  """Describe snapshots `snapshot apply` would reject, mirroring Apply's checks."""
  problems = []

  for uuid in sorted(request_ids):
    snapshot = RequestSnapshot.create(uuid)
    problem = _raw_request_problem(snapshot)
    if problem:
      problems.append(f"request {uuid}: {problem}")

  for uuid in sorted(scenario_ids):
    snapshot = ScenarioSnapshot.create(uuid)
    if not snapshot.metadata:
      problems.append(f"scenario {uuid}: snapshot not found")
      continue

    try:
      members = snapshot.request_snapshots
    except MalformedRequestSnapshotError as e:
      problems.append(f"scenario {uuid}: {e}")
      continue

    for member in members:
      problem = _raw_request_problem(member, require_joined=True)
      if problem:
        problems.append(f"scenario {uuid}, request {member.uuid}: {problem}")

  return problems


def _raw_request_problem(snapshot: RequestSnapshot, require_joined: bool = False):
  try:
    raw_request = snapshot.request
  except MalformedRequestSnapshotError as e:
    return str(e)

  if not raw_request:
    return 'snapshot not found'

  if require_joined and len(JoinedRequestAdapter.raw_request_split(raw_request)) != 2:
    return 'contains an invalid request'

  return None


def _hard_delete_all(force: bool):
  settings = Settings.instance()

  request_model = RequestModel(settings)
  request_model.as_local()
  while True:
    res, status = request_model.index(page=0, size=100)
    if status != 200:
      print(
        f"Error: Failed to list requests for hard delete (status: {status}).",
        file=sys.stderr,
      )
      sys.exit(1)
    requests = res.get('list') or []
    if not requests:
      break
    for r in requests:
      request_model.destroy(r['uuid'], force=force)

  scenario_model = ScenarioModel(settings)
  scenario_model.as_local()
  while True:
    res, status = scenario_model.index(page=0, size=100)
    if status != 200:
      print(
        f"Error: Failed to list scenarios for hard delete (status: {status}).",
        file=sys.stderr,
      )
      sys.exit(1)
    scenarios = res.get('list') or []
    if not scenarios:
      break
    for s in scenarios:
      scenario_model.destroy(s['uuid'], force=force)
