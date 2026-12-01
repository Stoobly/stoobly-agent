"""Temporary in-code gates for snapshot CLI behavior.

Flip these to True to restore the previous behavior while the product decision
settles. Prefer removing the gate (and the False branch) once the default is
permanent.
"""

import sys
from typing import Sequence


# When False, standalone requests (not in a scenario) are omitted from:
# - `snapshot create` (bulk; only unsnapshotted scenarios are created)
# - `snapshot status` (differs + unsnapshotted)
# - `snapshot diff` / `update` / `reset` / `persist` (bulk)
# - `--request-key` on `diff` / `update` / `reset` / `copy`
# Exception: `snapshot reset --hard` still restores standalone request snapshots
# after wiping the DB, so gated-off IDs are not permanently deleted.
# Scenario create/status/diff/update/reset/copy is unchanged; scenario members
# stay under their scenario.
INCLUDE_STANDALONE_REQUESTS = False


def reject_standalone_request_keys(request_keys: Sequence[str], *, verb: str) -> None:
  """Exit if `--request-key` was passed while standalone requests are gated off."""
  if request_keys and not INCLUDE_STANDALONE_REQUESTS:
    print(
      f'Error: {verb} standalone requests is disabled. '
      'Use --scenario-key for scenario members, or enable '
      'INCLUDE_STANDALONE_REQUESTS.',
      file=sys.stderr,
    )
    sys.exit(1)


__all__ = [
  'INCLUDE_STANDALONE_REQUESTS',
  'reject_standalone_request_keys',
]
