"""Print scenario snapshot vs DB diffs (metadata, membership, request content)."""

import sys

from stoobly_agent.app.cli.helpers.diff_request_print import (
  analyze_request_diff,
  display_snapshot_path,
  emit_key_and_path,
  emit_labeled_diff,
  emit_request_diff,
  emit_request_diff_header,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  MalformedRequestSnapshotError,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
  ScenarioSnapshot,
)
from stoobly_agent.app.proxy.test.helpers.diff_service import diff as diff_strings
from stoobly_agent.lib.logger import bcolors


def print_scenario_diff(
  snapshot: ScenarioSnapshot,
  full: bool,
  strict: bool,
  *,
  leading_blank: bool = False,
) -> bool:
  """
  Print scenario metadata / membership / request diffs vs the DB.

  When strict=True, missing current scenario exits with an error.
  When strict=False, missing current scenario is skipped silently.
  Returns True when anything was printed.
  """
  current_scenario = snapshot.find_resource()
  if not current_scenario:
    if strict:
      print('Error: Current scenario not found.', file=sys.stderr)
      sys.exit(1)
    return False

  snapshot_meta = snapshot.metadata

  snapshot_name = snapshot_meta.get('name')
  snapshot_description = snapshot_meta.get('description')
  current_name = getattr(current_scenario, 'name', None)
  current_description = getattr(current_scenario, 'description', None)

  name_differs = (snapshot_name or '') != (current_name or '')
  description_differs = (snapshot_description or '') != (current_description or '')
  metadata_has_diff = name_differs or description_differs

  request_snapshots = []
  snapshot.iter_request_snapshots(lambda request_snapshot: request_snapshots.append(request_snapshot))

  snapshot_request_uuids = {request_snapshot.uuid for request_snapshot in request_snapshots}
  current_requests = current_scenario.requests or []
  current_request_uuids = {request.uuid for request in current_requests}

  requests_missing_snapshot = [
    request for request in current_requests if request.uuid not in snapshot_request_uuids
  ]
  request_snapshots_missing_from_scenario = [
    request_snapshot
    for request_snapshot in request_snapshots
    if request_snapshot.uuid not in current_request_uuids
  ]

  request_analyses = []
  requests_missing_resource = []
  for request_snapshot in request_snapshots:
    if request_snapshot.uuid not in current_request_uuids:
      continue
    current_request = request_snapshot.find_resource()
    if not current_request or not current_request.response:
      requests_missing_resource.append(request_snapshot)
      continue
    try:
      request_analyses.append((request_snapshot, analyze_request_diff(request_snapshot, current_request)))
    except MalformedRequestSnapshotError as e:
      print(f"Error: {e}", file=sys.stderr)
      sys.exit(1)

  has_any_diff = (
    metadata_has_diff
    or any(analysis and analysis.has_diff for _, analysis in request_analyses)
    or len(requests_missing_snapshot) > 0
    or len(request_snapshots_missing_from_scenario) > 0
    or len(requests_missing_resource) > 0
  )
  if not has_any_diff:
    return False

  if leading_blank:
    print()

  try:
    scenario_key_str = current_scenario.key()
  except Exception:
    scenario_key_str = snapshot.uuid

  # Title: name, then --- resource key (old/DB) and +++ snapshot path (new).
  print('### Scenario ', end='')
  if name_differs:
    name_diff_text = diff_strings(str(current_name or ''), str(snapshot_name or '')).rstrip('\n')
    if '\n' in name_diff_text:
      name_diff_text = name_diff_text.replace('\n', ' ')
    print(name_diff_text)
  else:
    print(current_name or snapshot_name or '')
  emit_key_and_path(
    scenario_key_str,
    display_snapshot_path(snapshot.metadata_path or ''),
  )

  request_diffs = [
    analysis for _, analysis in request_analyses if analysis and analysis.has_diff
  ]

  # Leading blank comes from each section below — do not also blank after the
  # header, or request blocks get a double gap (header blank + per-item blank).
  if full and description_differs:
    emit_labeled_diff(
      '~ Description',
      diff_strings(str(current_description or ''), str(snapshot_description or '')),
    )

  for analysis in request_diffs:
    print()
    emit_request_diff(analysis, full=full)

  for request in requests_missing_snapshot:
    print()
    method = getattr(request, 'method', None)
    if method:
      method = str(method).upper()
    status = getattr(request, 'status', None)
    status_code = str(status) if status is not None else None
    emit_request_diff_header(
      request.url or "",
      request.key(),
      f"{bcolors.FAIL}No snapshot found{bcolors.ENDC}",
      method=method,
      status_code=status_code,
    )

  for request_snapshot in request_snapshots_missing_from_scenario + requests_missing_resource:
    print()
    url_line = ''
    method = None
    status_code = None
    snapshot_path = getattr(request_snapshot, 'path', None) or ''
    try:
      py_req = request_snapshot.python_request
      if py_req is not None:
        url_line = getattr(py_req, 'url', None) or ''
        req_method = getattr(py_req, 'method', None)
        if req_method:
          method = str(req_method).upper()
    except Exception:
      pass
    try:
      py_res = request_snapshot.python_response
      if py_res is not None:
        code = getattr(py_res, 'status_code', None)
        if code is not None:
          status_code = str(code)
    except Exception:
      pass
    emit_request_diff_header(
      url_line,
      f"{bcolors.FAIL}Request not found{bcolors.ENDC}",
      snapshot_path,
      method=method,
      status_code=status_code,
    )

  return True


__all__ = [
  'print_scenario_diff',
]
