import os
import sys
from typing import Callable, Dict, List, Optional, Tuple

from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import LogEvent, REQUEST_RESOURCE, SCENARIO_RESOURCE
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import RequestSnapshot
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import ScenarioSnapshot
from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_types import DELETE_ACTION, PUT_ACTION, Action
from stoobly_agent.app.cli.types.snapshot_context import SnapshotContext
from stoobly_agent.config.data_dir import DataDir

def update_request_snapshots(
    file_path: Optional[str],
    action: Action = PUT_ACTION,
    lifecycle_hooks_path: Optional[str] = None,
    no_verify: bool = False,
    with_snapshot: bool = True,
    resource_uuid: Optional[str] = None,
    print_paths: bool = True,
):
    """
    Update request snapshots given a file path.
    
    Args:
        file_path: Path to a request snapshot or scenario snapshot metadata file
        lifecycle_hooks_path: Path to lifecycle hooks script
        with_snapshot: Whether to clone the event before updating
        no_verify: Whether to skip verification of requests
        print_paths: When True (default), print standalone request / scenario
            metadata paths. Callers that print their own result summary
            (e.g. snapshot update) should pass False.
    """
    if file_path is None:
        print("Error: No file path provided", file=sys.stderr)
        sys.exit(1)

    log = Log()
    data_dir = DataDir.instance()
    
    # Normalize the path
    abs_path = os.path.abspath(file_path)
    
    # Determine if it's a request snapshot or scenario snapshot
    request_snapshots_dir = data_dir.snapshots_requests_dir_path
    scenarios_dir = data_dir.snapshots_scenarios_dir_path

    request_snapshots = []
    scenario_snapshot = None
    updated_embeds = {}
    
    # Check if it's a request snapshot path
    if abs_path.startswith(request_snapshots_dir):
        request_snapshot = RequestSnapshot.from_path(abs_path, data_dir=data_dir, uuid=resource_uuid)
        if not request_snapshot:
            print(f"Error: Invalid request snapshot path format: {file_path}", file=sys.stderr)
            sys.exit(1)

        uuid = request_snapshot.uuid
        event = _find_event_by_resource_uuid(log, REQUEST_RESOURCE, uuid)
        if not event:
            print(f"Error: No event found for request snapshot {uuid}", file=sys.stderr)
            sys.exit(1)

        if not no_verify:
            _verify_request(request_snapshot)

        request_snapshots.append((request_snapshot, event))

    # Check if it's a scenario snapshot metadata path
    elif abs_path.startswith(scenarios_dir):
        scenario_snapshot = ScenarioSnapshot.from_path(abs_path, data_dir=data_dir, uuid=resource_uuid)
        if not scenario_snapshot:
            print(f"Error: Invalid scenario snapshot path format: {file_path}", file=sys.stderr)
            sys.exit(1)

        uuid = scenario_snapshot.uuid
        event = _find_event_by_resource_uuid(log, SCENARIO_RESOURCE, uuid)
        if not event:
            print(f"Error: No event found for scenario snapshot {uuid}", file=sys.stderr)
            sys.exit(1)

        def _handle(snapshot: RequestSnapshot):
            if not no_verify:
                if _verify_request(snapshot):
                    # Embed entry mutated in place; persist after the pass.
                    if getattr(snapshot, '_entry', None) is not None:
                        updated_embeds[snapshot.uuid] = snapshot._entry
            request_snapshots.append((snapshot, event))

        scenario_snapshot.iter_request_snapshots(_handle)

        if updated_embeds:
            scenario_snapshot.update_request_entries(updated_embeds)
            updated_embeds = {}
    else:
        print(f"Error: Path {file_path} is not a valid snapshot path", file=sys.stderr)
        sys.exit(1)

    snapshot_contexts = {}

    # Process request snapshots (for both request and scenario snapshots)
    if not lifecycle_hooks_path:
        if print_paths:
            snapshot_contexts = _apply_print(request_snapshots)
            # Scenario create: snapshot requests (verify above) but print the
            # scenario metadata path once — not each embedded request path.
            if scenario_snapshot and scenario_snapshot.metadata_path:
                print(scenario_snapshot.metadata_path)
        else:
            snapshot_contexts = _build_snapshot_contexts(request_snapshots)
    else:
        snapshot_contexts = _apply_lifecycle_hooks(
            request_snapshots,
            lifecycle_hooks_path=lifecycle_hooks_path,
        )

    for snapshot_context in snapshot_contexts.values():
        if snapshot_context.skip:
            continue

        if action == PUT_ACTION: 
            if snapshot_context.dirty:
                if _commit_snapshot_context(snapshot_context):
                    # Embed-only: mutated _entry in place; persist after the loop.
                    snap = snapshot_context.snapshot
                    if getattr(snap, '_entry', None) is not None:
                        updated_embeds[snap.uuid] = snap._entry

            if with_snapshot:
                new_event = snapshot_context.event.duplicate_as_put()
                log.append(str(new_event))
        elif action == DELETE_ACTION:
            if with_snapshot:
                new_event = snapshot_context.event.duplicate_as_delete()
                log.append(str(new_event))

        # If the event is a scenario, only create new event once
        if snapshot_context.event.is_scenario():
            with_snapshot = False

    if scenario_snapshot and updated_embeds:
        scenario_snapshot.update_request_entries(updated_embeds)

def _load_before_snapshot_change_hook(lifecycle_hooks_path: str) -> Callable[[SnapshotContext], bool]:
    """Load handle_before_snapshot_change from a lifecycle hooks script once."""
    from runpy import run_path
    from stoobly_agent.config.constants.lifecycle_hooks import BEFORE_SNAPSHOT_CHANGE

    try:
        lifecycle_hooks = run_path(lifecycle_hooks_path)
    except Exception as e:
        print(f"Error: Failed to load lifecycle hooks from {lifecycle_hooks_path}: {e}", file=sys.stderr)
        lifecycle_hooks = {}

    if BEFORE_SNAPSHOT_CHANGE not in lifecycle_hooks:
        print(f"Error: Lifecycle hook {BEFORE_SNAPSHOT_CHANGE} not found in {lifecycle_hooks_path}", file=sys.stderr)
        sys.exit(1)

    return lifecycle_hooks[BEFORE_SNAPSHOT_CHANGE]


def _apply_before_snapshot_change_hook(
    request_snapshots: List[Tuple[RequestSnapshot, LogEvent]],
    before_snapshot_change_hook: Callable[[SnapshotContext], bool],
):
    """Apply a preloaded before_snapshot_change hook to each request snapshot."""
    snapshot_contexts = {}
    for request_snapshot, event in request_snapshots:
        if request_snapshot.uuid not in snapshot_contexts:
            snapshot_context = SnapshotContext(request_snapshot, event)
            snapshot_contexts[request_snapshot.uuid] = snapshot_context

            if before_snapshot_change_hook(snapshot_context):
                snapshot_context.skip = True

    return snapshot_contexts


def _apply_lifecycle_hooks(
    request_snapshots: List[Tuple[RequestSnapshot, LogEvent]],
    lifecycle_hooks_path: str,
):
    """
    Iterate over request snapshots and apply lifecycle hooks.
    
    Args:
        request_snapshots: List of tuples (request_snapshot, event)
        lifecycle_hooks_path: Path to lifecycle hooks script
    """
    before_snapshot_change_hook = _load_before_snapshot_change_hook(lifecycle_hooks_path)
    return _apply_before_snapshot_change_hook(request_snapshots, before_snapshot_change_hook)

def _build_snapshot_contexts(
    request_snapshots: List[Tuple[RequestSnapshot, LogEvent]],
) -> Dict[str, SnapshotContext]:
    """Build SnapshotContext map without printing paths."""
    snapshot_contexts: Dict[str, SnapshotContext] = {}

    for request_snapshot, event in request_snapshots:
        snapshot_contexts[request_snapshot.uuid] = SnapshotContext(request_snapshot, event)

    return snapshot_contexts


def _apply_print(request_snapshots: List[Tuple[RequestSnapshot, LogEvent]]):
    """Build SnapshotContext map; print standalone request paths only.

    Scenario-contained requests are still snapshotted/verified by the caller,
    but their paths are not printed (they have no standalone yaml to show).
    """
    snapshot_contexts = _build_snapshot_contexts(request_snapshots)

    for request_snapshot, event in request_snapshots:
        if event.is_scenario():
            continue
        print(request_snapshot.path)

    return snapshot_contexts

def _find_event_by_resource_uuid(log: Log, resource: str, resource_uuid: str) -> LogEvent:
    """Find the most recent event for a given resource UUID."""
    for event in reversed(log.target_events):
        if event.resource != resource:
            continue
        # resource_id is bare uuid (v1) or uuid from slug|name/uuid (v2)
        if event.resource_id == resource_uuid:
            return event

    # If resource is request and no event found, check if it belongs to a scenario event
    if resource == REQUEST_RESOURCE:
        for event in reversed(log.target_events):
            if event.resource != SCENARIO_RESOURCE:
                continue

            scenario_snapshot = event.snapshot()
            # Check if the request UUID is in this scenario's request snapshots
            for request_snapshot in scenario_snapshot.request_snapshots:
                if request_snapshot.uuid == resource_uuid:
                    return event

    return None

def _is_embed_only_request(snapshot: RequestSnapshot) -> bool:
    """True for scenario-embedded requests with no standalone requests/<slug>/<uuid>.yaml."""
    from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import RequestSnapshotV2

    path = snapshot.path
    return (
        isinstance(snapshot, RequestSnapshotV2)
        and getattr(snapshot, '_entry', None) is not None
        and not (path and os.path.exists(path))
    )

def _update_embed_entry(snapshot: RequestSnapshot, raw_request: bytes) -> bool:
    """
    Rebuild snapshot._entry from joined raw and mutate in place.

    Does not create a standalone request yaml. Caller must persist via
    scenario_snapshot.update_request_entries(...).
    """
    from stoobly_agent.app.models.adapters.raw_joined import SnapshotEntryAdapter

    slug_dir = snapshot.slug_dir
    if not slug_dir:
        return False

    os.makedirs(slug_dir, exist_ok=True)
    new_entry = SnapshotEntryAdapter.from_joined(raw_request, slug_dir).adapt()
    # Mutate in place so the dict shared with the loaded scenario meta
    # (and any other holders) stays current.
    snapshot._entry.clear()
    snapshot._entry.update(new_entry)
    return True

def _commit_snapshot_context(snapshot_context) -> bool:
    """
    Persist dirty lifecycle request/response onto the snapshot.

    Returns True when an embedded scenario entry was updated in place and the
    scenario YAML must be written back. Never creates a standalone
    requests/<slug>/<uuid>.yaml for embed-only scenario requests (migrate would
    delete it and leave the stale embed).
    """
    from stoobly_agent.app.proxy.record.join_request_service import join_request_from_request_response
    
    snapshot = snapshot_context.snapshot
    request_uuid = snapshot.uuid
    joined_request = join_request_from_request_response(
        snapshot_context.request, 
        snapshot_context.response, 
        id=request_uuid
    )
    raw_request = joined_request.build()

    if _is_embed_only_request(snapshot):
        return _update_embed_entry(snapshot, raw_request)

    snapshot.write_raw(raw_request)
    return False


def _reexternalize_request_snapshot(snapshot: RequestSnapshot) -> bool:
    """
    Rewrite from reconstituted joined bytes so bodies/headers/chunks are
    content-addressed like snapshot update: unchanged content keeps the same
    short hash; changed content gets a new name; gc_unreferenced_refs drops
    unreferenced blobs (including stale in-place edits under the old name).

    Returns True when an embed-only entry was updated and scenario YAML must
    be written back. Does not preserve mtimes (used when committing persist).
    """
    raw_request = snapshot.request
    if not raw_request:
        return False

    if _is_embed_only_request(snapshot):
        return _update_embed_entry(snapshot, raw_request)

    snapshot.write_raw(raw_request)
    return False


def _verify_request(snapshot: RequestSnapshot) -> bool:
    """
    Verify and fix a request snapshot if needed.

    Returns True when an embedded scenario entry was updated in place and the
    scenario YAML must be written back.

    Normalization rewrites must not bump file mtimes: recency (update vs persist)
    compares snapshot mtime to ORM updated_at, and a verify-only rewrite would
    otherwise make stale files look newer than a real DB edit.
    """
    from stoobly_agent.app.cli.helpers.verify_raw_request_service import verify_raw_request
    from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import RequestSnapshotV2

    raw_request = snapshot.request
    if not raw_request:
        return False

    verified_raw_request = verify_raw_request(raw_request)

    # Embedded scenario entries have no standalone file — normalize the shared
    # entry in place (do not create requests/<slug>/<uuid>.yaml). Caller must
    # persist scenario metadata when this returns True.
    if _is_embed_only_request(snapshot):
        if raw_request != verified_raw_request:
            return _update_embed_entry(snapshot, verified_raw_request)
        return False

    # Always rewrite v2 so on-disk form is normalized (strips trailing junk, re-externalizes bodies)
    if raw_request != verified_raw_request or isinstance(snapshot, RequestSnapshotV2):
        prior_mtimes = _snapshot_file_mtimes(snapshot)
        snapshot.write_raw(verified_raw_request)
        _restore_file_mtimes(prior_mtimes)
    return False


def _snapshot_file_mtimes(snapshot: RequestSnapshot) -> dict:
    """Capture atime/mtime for the request yaml and referenced blobs before rewrite."""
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

    paths = []
    path = getattr(snapshot, 'path', None)
    if path and os.path.isfile(path):
        paths.append(path)

    slug_dir = getattr(snapshot, 'slug_dir', None)
    entry = getattr(snapshot, 'entry', None)
    entry_fn = getattr(type(snapshot), 'entry_ref_paths', None)
    if slug_dir and callable(entry_fn) and isinstance(entry, dict):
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
                paths.append(src)

    times = {}
    for file_path in paths:
        try:
            st = os.stat(file_path)
        except OSError:
            continue
        times[file_path] = (st.st_atime, st.st_mtime)
    return times


def _restore_file_mtimes(times: dict):
    for file_path, (atime, mtime) in times.items():
        if not os.path.isfile(file_path):
            continue
        try:
            os.utime(file_path, (atime, mtime))
        except OSError:
            pass
