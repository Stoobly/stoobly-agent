"""Temporary in-code gates for snapshot CLI behavior.

Flip these to True to restore the previous behavior while the product decision
settles. Prefer removing the gate (and the False branch) once the default is
permanent.
"""

# When False, standalone requests (not in a scenario) are omitted from:
# - `snapshot create` (bulk; only unsnapshotted scenarios are created)
# - `snapshot status` (differs + unsnapshotted)
# - `snapshot diff` (bulk and `--request-key`)
# Scenario create/status/diff is unchanged; scenario members stay under their
# scenario.
INCLUDE_STANDALONE_REQUESTS = False

# Back-compat alias while call sites migrate.
INCLUDE_STANDALONE_REQUESTS_IN_STATUS_AND_DIFF = INCLUDE_STANDALONE_REQUESTS
