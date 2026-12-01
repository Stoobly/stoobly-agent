"""Create request/scenario snapshots (PUT only)."""

import sys
from typing import Iterable, Optional, Sequence

from stoobly_agent.app.cli.helpers.request_facade import RequestFacade
from stoobly_agent.app.cli.helpers.scenario_facade import ScenarioFacade
from stoobly_agent.app.cli.snapshot import gates as snapshot_gates
from stoobly_agent.app.cli.snapshot.bulk_service import (
  MalformedLogEventError,
  unsnapshotted_requests,
  unsnapshotted_scenarios,
)
from stoobly_agent.app.cli.snapshot.format_service import get_snapshot_format
from stoobly_agent.app.cli.snapshot.update_request_snapshots_service import update_request_snapshots
from stoobly_agent.app.cli.helpers.validations import validate_request_key, validate_scenario_key
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import PUT_ACTION
from stoobly_agent.app.settings import Settings
from stoobly_agent.lib.api.keys import RequestKey, ScenarioKey
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.lib.orm.scenario import Scenario


def create_snapshots(
  scenario_keys: Optional[Sequence[str]] = None,
  *,
  decode: bool = False,
  lifecycle_hooks_path: Optional[str] = None,
  no_verify: bool = False,
  prompt: bool = True,
):
  """
  PUT-create request and/or scenario snapshots.

  With scenario keys: snapshot those scenarios (overwrite allowed).
  With no keys: snapshot all unsnapshotted scenarios, and (when
  `INCLUDE_STANDALONE_REQUESTS`) unsnapshotted standalone requests.
  Scenario-owned requests are covered by scenario create only — there is no
  keyed create for individual requests.
  """
  scenario_keys = list(scenario_keys or ())
  write_kwargs = {
    'action': PUT_ACTION,
    'decode': decode,
    'lifecycle_hooks_path': lifecycle_hooks_path,
    'no_verify': no_verify,
  }

  if scenario_keys:
    write_format = get_snapshot_format(prompt=prompt)
    for key in scenario_keys:
      _create_scenario(key, {**write_kwargs, 'format': write_format})
    return

  try:
    request_targets: Iterable[Request] = (
      unsnapshotted_requests()
      if snapshot_gates.INCLUDE_STANDALONE_REQUESTS
      else []
    )
    scenario_targets: Iterable[Scenario] = unsnapshotted_scenarios()
  except MalformedLogEventError as e:
    print(f"Error: {e}", file=sys.stderr)
    sys.exit(1)

  request_targets = list(request_targets)
  scenario_targets = list(scenario_targets)
  if not request_targets and not scenario_targets:
    return

  write_format = get_snapshot_format(prompt=prompt)
  for target in request_targets:
    _create_request(target.key(), {**write_kwargs, 'format': write_format})
  for target in scenario_targets:
    _create_scenario(target.key(), {**write_kwargs, 'format': write_format})


def _create_request(request_key: str, write_kwargs: dict):
  request_uuid = RequestKey(request_key).id
  snapshot_path = _put_request_snapshot(request_key, write_kwargs)
  if snapshot_path is None:
    print("Error: Could not snapshot request", file=sys.stderr)
    sys.exit(1)
  update_request_snapshots(
    action=PUT_ACTION,
    file_path=snapshot_path,
    lifecycle_hooks_path=write_kwargs.get('lifecycle_hooks_path'),
    no_verify=write_kwargs.get('no_verify', False),
    with_snapshot=False,
    resource_uuid=request_uuid,
  )


def _create_scenario(scenario_key: str, write_kwargs: dict):
  scenario_uuid = ScenarioKey(scenario_key).id
  snapshot_path = _put_scenario_snapshot(scenario_key, write_kwargs)
  if snapshot_path is None:
    print("Error: Could not snapshot scenario", file=sys.stderr)
    sys.exit(1)
  update_request_snapshots(
    action=PUT_ACTION,
    file_path=snapshot_path,
    lifecycle_hooks_path=write_kwargs.get('lifecycle_hooks_path'),
    no_verify=write_kwargs.get('no_verify', False),
    with_snapshot=False,
    resource_uuid=scenario_uuid,
  )


def _put_request_snapshot(request_key: str, write_kwargs: dict):
  """Create a PUT snapshot for a single request. Returns snapshot path."""
  validate_request_key(request_key)

  request = RequestFacade(Settings.instance())
  status = request.show(request_key, {})[1]
  if status == 404:
    print("Error: Could not find request", file=sys.stderr)
    sys.exit(1)

  options = {k: v for k, v in write_kwargs.items() if k not in ('lifecycle_hooks_path', 'no_verify')}
  if 'format' not in options:
    options['format'] = get_snapshot_format(prompt=options.pop('prompt', True))
  else:
    options.pop('prompt', None)

  response, status = request.snapshot(request_key, options)
  if status != 200:
    print(f"Error: Could not snapshot request: {response}", file=sys.stderr)
    sys.exit(1)
  return response


def _put_scenario_snapshot(scenario_key: str, write_kwargs: dict):
  """Create a PUT snapshot for a single scenario. Returns metadata path."""
  validate_scenario_key(scenario_key)

  scenario = ScenarioFacade(Settings.instance())
  status = scenario.show(scenario_key)[1]
  if status == 404:
    print("Error: Could not find scenario", file=sys.stderr)
    sys.exit(1)

  options = {k: v for k, v in write_kwargs.items() if k not in ('lifecycle_hooks_path', 'no_verify')}
  if 'format' not in options:
    options['format'] = get_snapshot_format(prompt=options.pop('prompt', True))
  else:
    options.pop('prompt', None)

  response, status = scenario.snapshot(scenario_key, options)
  if status != 200:
    print(f"Error: Could not snapshot scenario: {response}", file=sys.stderr)
    sys.exit(1)
  return response


__all__ = [
  'create_snapshots',
  '_put_request_snapshot',
  '_put_scenario_snapshot',
]
