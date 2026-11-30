"""Read-only status of snapshots vs DB (differs / unsnapshotted)."""

import os
from typing import Dict, List, Optional

from stoobly_agent.app.cli.snapshot.bulk_service import (
  MalformedLogEventError,
  MalformedRequestSnapshotError,
  request_snapshot_has_diff,
  scenario_snapshot_has_diff,
  unsnapshotted_requests,
  unsnapshotted_scenarios,
)
from stoobly_agent.app.cli.snapshot import gates as snapshot_gates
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
    entry = _differ_for_request(snapshot, log=log)
    if entry:
      differs.append(entry)

  def _on_scenario(snapshot: ScenarioSnapshot, _event):
    entry = _differ_for_scenario(snapshot, log=log)
    if entry:
      differs.append(entry)

  if snapshot_gates.INCLUDE_STANDALONE_REQUESTS:
    iter_request_snapshots_then_scenario_metadata(_on_request, _on_scenario, log=log)
  else:
    iter_scenario_snapshots(_on_scenario, log=log)

  unsnapshotted: List[dict] = []
  if snapshot_gates.INCLUDE_STANDALONE_REQUESTS:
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
    file_differs = [
      entry for entry in differs
      if entry['kind'] != KIND_DELETED and entry.get('source') == SOURCE_FILE
    ]
    # Ambiguous (None) still tips both; pending file-side PUTs tip apply instead.
    needs_persist = any(
      entry['kind'] != KIND_DELETED and entry.get('source') is None
      for entry in differs
    ) or any(not entry.get('pending') for entry in file_differs)
    needs_apply = bool(file_differs) and all(entry.get('pending') for entry in file_differs)
    if needs_update:
      print('  (use "stoobly-agent snapshot update" to update snapshots with DB changes)')
    if needs_persist:
      print('  (use "stoobly-agent snapshot persist" to persist file edits)')
    if needs_apply:
      print('  (use "stoobly-agent snapshot apply" to apply persisted changes to the DB)')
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


def _differ_for_request(snapshot: RequestSnapshot, log: Optional[Log] = None) -> Optional[dict]:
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
      'pending': False,
    }
  if request_snapshot_has_diff(snapshot):
    source = request_snapshot_diff_source(snapshot, resource)
    return {
      'kind': KIND_OUTDATED,
      'resource': REQUEST_RESOURCE,
      'key': key,
      'locator': locator,
      'source': source,
      'pending': source == SOURCE_FILE and pending_put_covers_files(
        log,
        REQUEST_RESOURCE,
        snapshot.uuid,
        request_snapshot_file_mtime(snapshot),
      ),
    }
  return None


def _differ_for_scenario(snapshot: ScenarioSnapshot, log: Optional[Log] = None) -> Optional[dict]:
  resource = snapshot.find_resource()
  key = _scenario_key(resource, snapshot.uuid)
  if _resource_is_deleted(resource):
    return {
      'kind': KIND_DELETED,
      'resource': SCENARIO_RESOURCE,
      'key': key,
      'locator': _scenario_locator_from_snapshot(snapshot),
      'source': SOURCE_DB,
      'pending': False,
    }
  if scenario_snapshot_has_diff(snapshot):
    source = scenario_snapshot_diff_source(snapshot, resource)
    return {
      'kind': KIND_OUTDATED,
      'resource': SCENARIO_RESOURCE,
      'key': key,
      'locator': _scenario_locator_from_snapshot(snapshot),
      'source': source,
      'pending': source == SOURCE_FILE and pending_put_covers_files(
        log,
        SCENARIO_RESOURCE,
        snapshot.uuid,
        scenario_snapshot_file_mtime(snapshot),
      ),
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
