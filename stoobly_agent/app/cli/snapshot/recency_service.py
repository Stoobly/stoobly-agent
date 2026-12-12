"""Compare snapshot file mtime vs ORM updated_at to decide update vs persist."""

from datetime import datetime
from typing import List, Optional, Union

import os

from stoobly_agent.app.models.factories.resource.local_db.helpers.body_ref import (
  is_body_ref,
  resolve_body_path,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.chunk_ref import (
  is_chunk_ref,
  resolve_chunk_path,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.header_ref import (
  is_header_ref,
  resolve_header_path,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
  HISTORY_TIMESTAMP_SCALE,
  PUT_ACTION,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  RequestSnapshot,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
  ScenarioSnapshot,
)
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.lib.orm.scenario import Scenario

# DB record(s) changed more recently than the snapshot file(s) → snapshot update.
SOURCE_DB = 'db'
# Snapshot file(s) changed more recently than the DB → snapshot persist.
SOURCE_FILE = 'file'

TimestampLike = Union[str, int, float, datetime]


def request_snapshot_diff_source(
  snapshot: RequestSnapshot,
  resource: Optional[Request] = None,
) -> Optional[str]:
  """
  Which side is more recent for a request snapshot that differs from the DB.

  Returns SOURCE_DB, SOURCE_FILE, or None when times are missing or equal.
  Missing ORM resource (deleted) is treated as SOURCE_DB (update emits DELETE).

  This is a plain file-vs-DB comparison. A pending (unprocessed) PUT is not
  special-cased: after `apply` the DB updated_at is always newer than the last
  applied PUT, so treating "DB changed since the last applied PUT" as a DB win
  would misclassify a persisted-but-unapplied file edit as stale and let
  `update` overwrite it. Persist/verify avoid spurious file-side wins by
  capturing recency before they rewrite files and by restoring mtimes.
  """
  resource = resource if resource is not None else snapshot.find_resource()
  if resource is None:
    return SOURCE_DB

  db_mtime = request_resource_updated_at_ts(resource)
  file_mtime = request_snapshot_file_mtime(snapshot)
  return _compare_recency(file_mtime, db_mtime)


def scenario_snapshot_diff_source(
  snapshot: ScenarioSnapshot,
  resource: Optional[Scenario] = None,
) -> Optional[str]:
  """
  Which side is more recent for a scenario snapshot that differs from the DB.

  Returns SOURCE_DB, SOURCE_FILE, or None when times are missing or equal.
  Missing ORM resource (deleted) is treated as SOURCE_DB (update emits DELETE).

  Same plain comparison as request_snapshot_diff_source.
  """
  resource = resource if resource is not None else snapshot.find_resource()
  if resource is None:
    return SOURCE_DB

  db_mtime = scenario_resource_updated_at_ts(resource)
  file_mtime = scenario_snapshot_file_mtime(snapshot)
  return _compare_recency(file_mtime, db_mtime)


def request_snapshot_file_mtime(snapshot: RequestSnapshot) -> Optional[float]:
  """
  Max mtime of the request yaml (when present) and referenced body/header/chunk
  blobs. In-place edits under bodies/ must count as file-side changes even when
  the yaml Body-Ref path is unchanged.
  """
  times: List[float] = []
  path = getattr(snapshot, 'path', None)
  if path and os.path.isfile(path):
    times.append(os.path.getmtime(path))
  times.extend(_ref_blob_mtimes(snapshot))
  return max(times) if times else None


def scenario_snapshot_file_mtime(snapshot: ScenarioSnapshot) -> Optional[float]:
  """
  Max mtime of scenario metadata, on-disk member request yamls, and each
  member's referenced body/header/chunk blobs.
  """
  times: List[float] = []
  meta = getattr(snapshot, 'metadata_path', None)
  if meta and os.path.isfile(meta):
    times.append(os.path.getmtime(meta))

  def _collect(request_snapshot: RequestSnapshot):
    t = request_snapshot_file_mtime(request_snapshot)
    if t is not None:
      times.append(t)

  snapshot.iter_request_snapshots(_collect)
  return max(times) if times else None


def has_unprocessed_put(
  log: Optional[Log],
  resource: str,
  resource_id: str,
) -> bool:
  """True when collapsed unprocessed events include a PUT for this resource."""
  return unprocessed_put_created_at_ts(log, resource, resource_id) is not None


def unprocessed_put_created_at_ts(
  log: Optional[Log],
  resource: str,
  resource_id: str,
) -> Optional[float]:
  """Unix seconds for the collapsed unprocessed PUT, if any."""
  created_at_ms = _unprocessed_put_created_at_ms(log, resource, resource_id)
  if created_at_ms is None:
    return None
  return created_at_ms / float(HISTORY_TIMESTAMP_SCALE)


def _unprocessed_put_created_at_ms(
  log: Optional[Log],
  resource: str,
  resource_id: str,
) -> Optional[int]:
  """Millisecond epoch for the collapsed unprocessed PUT, if any."""
  if log is None:
    log = Log()
  for event in log.unprocessed_events:
    if event.action != PUT_ACTION:
      continue
    if event.resource != resource or event.resource_id != resource_id:
      continue
    return event.created_at
  return None


def pending_put_covers_files(
  log: Optional[Log],
  resource: str,
  resource_id: str,
  file_mtime: Optional[float],
) -> bool:
  """
  True when an unprocessed PUT already covers the current files.

  Used so persist is idempotent after a successful persist, without blocking a
  new persist when the user edits files after create (which also leaves a
  pending PUT).
  """
  event_ms = _unprocessed_put_created_at_ms(log, resource, resource_id)
  if event_ms is None:
    return False
  if file_mtime is None:
    return True
  # History PUT created_at is millisecond-resolution. Compare file mtime at the
  # same granularity so sub-ms filesystem clocks cannot outrun a just-written PUT
  # (persist rewrites blobs then appends the event in the same wall-clock ms).
  file_ms = int(file_mtime * HISTORY_TIMESTAMP_SCALE)
  return file_ms <= event_ms


def _ref_blob_mtimes(snapshot: RequestSnapshot) -> List[float]:
  """mtimes of Body-Ref / Header-Ref / Chunk-Ref files for a v2 request snapshot."""
  slug_dir = getattr(snapshot, 'slug_dir', None)
  entry_fn = getattr(type(snapshot), 'entry_ref_paths', None)
  entry = getattr(snapshot, 'entry', None)
  if not slug_dir or not callable(entry_fn) or not isinstance(entry, dict):
    return []

  times: List[float] = []
  for ref in entry_fn(entry):
    try:
      if is_body_ref(ref):
        src = resolve_body_path(slug_dir, ref)
      elif is_header_ref(ref):
        src = resolve_header_path(slug_dir, ref)
      elif is_chunk_ref(ref):
        src = resolve_chunk_path(slug_dir, ref)
      else:
        continue
    except ValueError:
      continue
    if os.path.isfile(src):
      times.append(os.path.getmtime(src))
  return times


def request_resource_updated_at_ts(request: Request) -> Optional[float]:
  """Max of request and response updated_at as unix seconds."""
  times = []
  t = to_unix_ts(getattr(request, 'updated_at', None))
  if t is not None:
    times.append(t)
  response = getattr(request, 'response', None)
  if response is not None:
    t = to_unix_ts(getattr(response, 'updated_at', None))
    if t is not None:
      times.append(t)
  return max(times) if times else None


def scenario_resource_updated_at_ts(scenario: Scenario) -> Optional[float]:
  """Max of scenario and member request/response updated_at as unix seconds."""
  times = []
  t = to_unix_ts(getattr(scenario, 'updated_at', None))
  if t is not None:
    times.append(t)
  for request in scenario.requests or []:
    t = request_resource_updated_at_ts(request)
    if t is not None:
      times.append(t)
  return max(times) if times else None


def to_unix_ts(value: Optional[TimestampLike]) -> Optional[float]:
  if value is None:
    return None
  if isinstance(value, (int, float)):
    return float(value)
  if isinstance(value, datetime):
    return value.timestamp()
  # pendulum DateTime and similar
  timestamp = getattr(value, 'timestamp', None)
  if callable(timestamp):
    try:
      return float(timestamp())
    except Exception:
      pass
  if isinstance(value, str):
    try:
      return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
    except ValueError:
      return None
  return None


def _compare_recency(file_mtime: Optional[float], db_mtime: Optional[float]) -> Optional[str]:
  if file_mtime is None or db_mtime is None:
    return None
  if file_mtime > db_mtime:
    return SOURCE_FILE
  if db_mtime > file_mtime:
    return SOURCE_DB
  return None


__all__ = [
  'SOURCE_DB',
  'SOURCE_FILE',
  'has_unprocessed_put',
  'pending_put_covers_files',
  'request_resource_updated_at_ts',
  'request_snapshot_diff_source',
  'request_snapshot_file_mtime',
  'scenario_resource_updated_at_ts',
  'scenario_snapshot_diff_source',
  'scenario_snapshot_file_mtime',
  'to_unix_ts',
  'unprocessed_put_created_at_ts',
]
