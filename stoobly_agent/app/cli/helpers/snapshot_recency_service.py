"""Compare snapshot file mtime vs ORM updated_at to decide update vs persist."""

from datetime import datetime
from typing import Optional, Union

import os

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
  path = getattr(snapshot, 'path', None)
  if path and os.path.isfile(path):
    return os.path.getmtime(path)
  return None


def scenario_snapshot_file_mtime(snapshot: ScenarioSnapshot) -> Optional[float]:
  """Max mtime of scenario metadata and any on-disk member request yaml files."""
  times = []
  meta = getattr(snapshot, 'metadata_path', None)
  if meta and os.path.isfile(meta):
    times.append(os.path.getmtime(meta))

  def _collect(request_snapshot: RequestSnapshot):
    path = getattr(request_snapshot, 'path', None)
    if path and os.path.isfile(path):
      times.append(os.path.getmtime(path))

  snapshot.iter_request_snapshots(_collect)
  return max(times) if times else None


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
