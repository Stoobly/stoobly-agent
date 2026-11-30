"""Read-only status of snapshots vs DB (differs / unsnapshotted)."""

import os
from typing import Dict, List, Optional

from stoobly_agent.app.cli.helpers.snapshot_bulk_service import (
  MalformedLogEventError,
  MalformedRequestSnapshotError,
  request_snapshot_has_diff,
  scenario_snapshot_has_diff,
  unsnapshotted_requests,
  unsnapshotted_scenarios,
)
from stoobly_agent.app.cli.helpers.snapshot_iter_service import (
  iter_request_snapshots_then_scenario_metadata,
)
from stoobly_agent.app.cli.helpers.snapshot_recency_service import (
  SOURCE_DB,
  SOURCE_FILE,
  request_snapshot_diff_source,
  scenario_snapshot_diff_source,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
  REQUEST_RESOURCE,
  SCENARIO_RESOURCE,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  RequestSnapshot,
  RequestSnapshotV2,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
  ScenarioSnapshot,
  ScenarioSnapshotV2,
)
from stoobly_agent.lib.api.keys.project_key import LOCAL_PROJECT_ID
from stoobly_agent.lib.api.keys.request_key import RequestKey
from stoobly_agent.lib.api.keys.scenario_key import ScenarioKey
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.lib.orm.scenario import Scenario
from stoobly_agent.lib.utils.decode import decode

KIND_OUTDATED = 'outdated'
KIND_DELETED = 'deleted'


def status_snapshots(log: Optional[Log] = None) -> Dict[str, List[dict]]:
  """
  Collect snapshots that differ from the DB and DB resources not yet snapshotted.

  Returns:
    {
      'differs': [{'kind', 'resource', 'key', 'locator'}, ...],
      'unsnapshotted': [{'resource', 'locator', 'key'}, ...],
    }
  """
  log = log or Log()
  differs: List[dict] = []

  def _on_request(snapshot: RequestSnapshot, _event):
    entry = _differ_for_request(snapshot)
    if entry:
      differs.append(entry)

  def _on_scenario(snapshot: ScenarioSnapshot, _event):
    entry = _differ_for_scenario(snapshot)
    if entry:
      differs.append(entry)

  iter_request_snapshots_then_scenario_metadata(_on_request, _on_scenario, log=log)

  unsnapshotted: List[dict] = []
  for request in unsnapshotted_requests(log):
    unsnapshotted.append({
      'resource': REQUEST_RESOURCE,
      'locator': _request_locator_from_orm(request),
      'key': request.key(),
    })
  for scenario in unsnapshotted_scenarios(log):
    unsnapshotted.append({
      'resource': SCENARIO_RESOURCE,
      'locator': _scenario_locator_from_orm(scenario),
      'key': scenario.key(),
    })

  return {
    'differs': differs,
    'unsnapshotted': unsnapshotted,
  }


def print_snapshot_status(status: Dict[str, List[dict]]):
  """Print git-status-style sections: differs first, then unsnapshotted."""
  differs = status.get('differs') or []
  unsnapshotted = status.get('unsnapshotted') or []

  if differs:
    print('Snapshots that differ from the DB:')
    needs_update = any(
      entry['kind'] == KIND_DELETED or entry.get('source') in (SOURCE_DB, None)
      for entry in differs
    )
    needs_persist = any(
      entry['kind'] != KIND_DELETED and entry.get('source') in (SOURCE_FILE, None)
      for entry in differs
    )
    if needs_update:
      print('  (use "stoobly-agent snapshot update" to refresh snapshots from the DB)')
    if needs_persist:
      print(
        '  (use "stoobly-agent snapshot persist" then "snapshot apply" to apply file edits)'
      )
    for entry in differs:
      # Fixed widths so request/scenario slugs share a column (tabs alone misalign:
      # "request" is 7 chars, "scenario" is 8). Key is the 3rd column.
      print(f"\t{entry['kind']:<8} {entry['resource']:<8} {entry['key']} {entry['locator']}")

  if unsnapshotted:
    if differs:
      print()
    print('Unsnapshotted resources:')
    print('  (use "stoobly-agent snapshot create" to snapshot)')
    for entry in unsnapshotted:
      # Key is the 3rd column (after resource and locator).
      print(f"\t{entry['resource']:<8} {entry['locator']} {entry['key']}")


def _differ_for_request(snapshot: RequestSnapshot) -> Optional[dict]:
  resource = snapshot.find_resource()
  # Scenario members are reported via scenario status (membership / embeds), not
  # as standalone request differs — even if a leftover REQUEST history event or
  # uuid.yaml still exists from an earlier standalone snapshot.
  if resource is not None and getattr(resource, 'scenario_id', None):
    return None
  locator = snapshot.slug or (
    _request_locator_from_orm(resource) if resource is not None else snapshot.uuid
  )
  key = _request_key(resource, snapshot.uuid)
  if _resource_is_deleted(resource):
    return {
      'kind': KIND_DELETED,
      'resource': REQUEST_RESOURCE,
      'key': key,
      'locator': locator,
      'source': SOURCE_DB,
    }
  if request_snapshot_has_diff(snapshot):
    return {
      'kind': KIND_OUTDATED,
      'resource': REQUEST_RESOURCE,
      'key': key,
      'locator': locator,
      'source': request_snapshot_diff_source(snapshot, resource),
    }
  return None


def _differ_for_scenario(snapshot: ScenarioSnapshot) -> Optional[dict]:
  resource = snapshot.find_resource()
  key = _scenario_key(resource, snapshot.uuid)
  if _resource_is_deleted(resource):
    return {
      'kind': KIND_DELETED,
      'resource': SCENARIO_RESOURCE,
      'key': key,
      'locator': _scenario_locator_from_snapshot(snapshot),
      'source': SOURCE_DB,
    }
  if scenario_snapshot_has_diff(snapshot):
    return {
      'kind': KIND_OUTDATED,
      'resource': SCENARIO_RESOURCE,
      'key': key,
      'locator': _scenario_locator_from_snapshot(snapshot),
      'source': scenario_snapshot_diff_source(snapshot, resource),
    }
  return None


def _request_key(resource: Optional[Request], uuid: Optional[str]) -> str:
  if resource is not None:
    return resource.key()
  if uuid:
    return decode(RequestKey.encode(LOCAL_PROJECT_ID, uuid))
  return ''


def _scenario_key(resource: Optional[Scenario], uuid: Optional[str]) -> str:
  if resource is not None:
    return resource.key()
  if uuid:
    return ScenarioKey.encode(LOCAL_PROJECT_ID, uuid)
  return ''


def _resource_is_deleted(resource) -> bool:
  if resource is None:
    return True
  return bool(getattr(resource, 'is_deleted', False))


def _scenario_locator_from_snapshot(snapshot: ScenarioSnapshot) -> str:
  path = snapshot.metadata_path
  if not path:
    return ''
  basename = os.path.basename(path)
  for ext in ('.yaml', '.yml'):
    if basename.endswith(ext):
      return basename[:-len(ext)]
  return basename


def _request_locator_from_orm(request: Request) -> str:
  return RequestSnapshotV2.build_request_slug(request.method, request.path)


def _scenario_locator_from_orm(scenario: Scenario) -> str:
  return ScenarioSnapshotV2.sanitize_scenario_filename(getattr(scenario, 'name', None) or '')


__all__ = [
  'KIND_DELETED',
  'KIND_OUTDATED',
  'MalformedLogEventError',
  'MalformedRequestSnapshotError',
  'print_snapshot_status',
  'status_snapshots',
]
