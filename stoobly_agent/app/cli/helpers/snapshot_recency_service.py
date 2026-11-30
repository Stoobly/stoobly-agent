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
  """
  resource = resource if resource is not None else snapshot.find_resource()
  if resource is None:
    return SOURCE_DB
  return _compare_recency(
    request_snapshot_file_mtime(snapshot),
    request_resource_updated_at_ts(resource),
  )


def scenario_snapshot_diff_source(
  snapshot: ScenarioSnapshot,
  resource: Optional[Scenario] = None,
) -> Optional[str]:
  """
  Which side is more recent for a scenario snapshot that differs from the DB.

  Returns SOURCE_DB, SOURCE_FILE, or None when times are missing or equal.
  Missing ORM resource (deleted) is treated as SOURCE_DB (update emits DELETE).
  """
  resource = resource if resource is not None else snapshot.find_resource()
  if resource is None:
    return SOURCE_DB
  return _compare_recency(
    scenario_snapshot_file_mtime(snapshot),
    scenario_resource_updated_at_ts(resource),
  )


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
  'request_resource_updated_at_ts',
  'request_snapshot_diff_source',
  'request_snapshot_file_mtime',
  'scenario_resource_updated_at_ts',
  'scenario_snapshot_diff_source',
  'scenario_snapshot_file_mtime',
  'to_unix_ts',
]
