"""Run snapshot apply (shared by persist/update when they emit history events)."""

import os
import sys

from filelock import FileLock, Timeout

from stoobly_agent.app.models.helpers.apply import Apply
from stoobly_agent.config.data_dir import DataDir

APPLY_LOCK_FILE_NAME = '.snapshot-apply.lock'
APPLY_LOCK_TIMEOUT_MESSAGE = (
  "Error: Another snapshot apply command is already running. Please wait for it to complete."
)


def snapshot_apply_lock(lock_timeout: int = 60) -> FileLock:
  """Lock serializing every command that applies snapshot events to the DB."""
  data_dir: DataDir = DataDir.instance()
  return FileLock(os.path.join(data_dir.tmp_dir_path, APPLY_LOCK_FILE_NAME), timeout=lock_timeout)


def apply_pending_snapshots(*, force: bool = False, lock_timeout: int = 60) -> bool:
  """
  Apply all unprocessed snapshot history events to the DB.

  Uses the same lock as `stoobly-agent snapshot apply`. Returns True on
  success (including when there is nothing to apply). Exits the process on
  lock timeout or apply failure.
  """
  lock = snapshot_apply_lock(lock_timeout)

  try:
    with lock:
      apply = Apply(force=force).with_logger(print)
      completed = apply.all()
      # Apply.all() returns None when there are no unprocessed events.
      if completed is False:
        if apply.last_error:
          print(f"Error: {apply.last_error}", file=sys.stderr)
        sys.exit(1)
      return True
  except Timeout:
    print(APPLY_LOCK_TIMEOUT_MESSAGE, file=sys.stderr)
    sys.exit(1)


__all__ = [
  'APPLY_LOCK_TIMEOUT_MESSAGE',
  'apply_pending_snapshots',
  'snapshot_apply_lock',
]
