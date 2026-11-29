import click
import os
import sys

from filelock import FileLock, Timeout

from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
  MalformedLogEventError,
  PUT_ACTION,
  REQUEST_RESOURCE,
  SCENARIO_RESOURCE,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  MalformedRequestSnapshotError,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_format import (
  FORMAT_NONE,
  FORMAT_V1,
  FORMAT_V2,
  detect_snapshot_format,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_migrate import migrate_snapshots
from stoobly_agent.app.models.helpers.apply import Apply
from stoobly_agent.app.models.request_model import RequestModel
from stoobly_agent.app.models.scenario_model import ScenarioModel
from stoobly_agent.app.settings import Settings
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.lib.api.keys import RequestKey, ScenarioKey

from .helpers.print_service import print_snapshots, select_print_options
from .helpers.snapshot_create_service import create_snapshots
from .helpers.snapshot_diff_service import diff_snapshots
from .helpers.snapshot_iter_service import (
  copy_request_snapshots,
  copy_scenario_snapshots,
)
from .helpers.snapshot_list_service import list_snapshots, snapshot_list_options
from .helpers.snapshot_persist_service import persist_snapshots
from .helpers.snapshot_status_service import print_snapshot_status, status_snapshots
from .helpers.snapshot_update_service import update_snapshots

SNAPSHOT_FORMAT_CHOICES = ['v1', 'v2']
SNAPSHOT_FORMAT_MAP = {
  'v1': FORMAT_V1,
  'v2': FORMAT_V2,
}

@click.group(
    epilog="Run 'stoobly-agent project COMMAND --help' for more information on a command.",
    help="Manage snapshots"
)
@click.pass_context
def snapshot(ctx):
    pass

@snapshot.command(
  name='list',
  help='List snapshots.',
)
@click.option(
  '--resource',
  default=REQUEST_RESOURCE,
  type=click.Choice([REQUEST_RESOURCE, SCENARIO_RESOURCE]),
  help=f'Defaults to {REQUEST_RESOURCE}.',
)
@snapshot_list_options
def list(**kwargs):
  print_options = select_print_options(kwargs)
  rows = list_snapshots(
    resource=kwargs['resource'],
    pending=kwargs.get('pending', False),
    scenario_key=kwargs.get('scenario_key'),
    search=kwargs.get('search'),
    size=kwargs.get('size'),
  )
  if rows:
    print_snapshots(rows, **print_options)

@snapshot.command(
  help="Create request and scenario snapshots (PUT). Omit keys to snapshot all without an existing snapshot.",
)
@click.option('--request-key', multiple=True, help='Request key to snapshot.')
@click.option('--scenario-key', multiple=True, help='Scenario key to snapshot.')
@click.option('--decode', is_flag=True, default=False, help='Decode response bodies when writing.')
@click.option('--lifecycle-hooks-path', help='Path to lifecycle hooks script.')
@click.option('--no-verify', is_flag=True, default=False)
def create(**kwargs):
  try:
    create_snapshots(
      request_keys=kwargs.get('request_key') or (),
      scenario_keys=kwargs.get('scenario_key') or (),
      decode=kwargs.get('decode', False),
      lifecycle_hooks_path=kwargs.get('lifecycle_hooks_path'),
      no_verify=kwargs.get('no_verify', False),
    )
  except (MalformedLogEventError, MalformedRequestSnapshotError) as e:
    __abort_with_error(e)

@snapshot.command(
  help="Update snapshots that differ from the DB, or emit DELETE when the DB resource is deleted.",
)
@click.option('--request-key', multiple=True, help='Request key to update.')
@click.option('--scenario-key', multiple=True, help='Scenario key to update.')
@click.option('--decode', is_flag=True, default=False, help='Decode response bodies when writing.')
@click.option('--lifecycle-hooks-path', help='Path to lifecycle hooks script.')
@click.option('--no-verify', is_flag=True, default=False)
def update(**kwargs):
  try:
    update_snapshots(
      request_keys=kwargs.get('request_key') or (),
      scenario_keys=kwargs.get('scenario_key') or (),
      decode=kwargs.get('decode', False),
      lifecycle_hooks_path=kwargs.get('lifecycle_hooks_path'),
      no_verify=kwargs.get('no_verify', False),
    )
  except (MalformedLogEventError, MalformedRequestSnapshotError) as e:
    __abort_with_error(e)

@snapshot.command(
  help="Show snapshots that differ from the DB and DB resources not yet snapshotted.",
)
def status(**kwargs):
  try:
    print_snapshot_status(status_snapshots())
  except (MalformedLogEventError, MalformedRequestSnapshotError) as e:
    __abort_with_error(e)

@snapshot.command(
  help="Show content diffs between snapshots and the DB.",
)
@click.option('--request-key', multiple=True, help='Request key to diff.')
@click.option('--scenario-key', multiple=True, help='Scenario key to diff.')
@click.option('--full', is_flag=True, default=False, help='Show full raw diffs.')
def diff(**kwargs):
  try:
    diff_snapshots(
      request_keys=kwargs.get('request_key') or (),
      scenario_keys=kwargs.get('scenario_key') or (),
      full=kwargs.get('full', False),
    )
  except (MalformedLogEventError, MalformedRequestSnapshotError) as e:
    __abort_with_error(e)

@snapshot.command(
  help="Apply snapshots.",
)
@click.option('--force', is_flag=True, default=False, help="Toggles whether resources are hard deleted.")
@click.option('--lock-timeout', default=60, type=int, help='Lock timeout in seconds (default: 60).')
@click.argument('uuid', required=False)
def apply(**kwargs):
  data_dir: DataDir = DataDir.instance()
  lock_file_path = os.path.join(data_dir.tmp_dir_path, '.snapshot-apply.lock')
  lock = FileLock(lock_file_path, timeout=kwargs.get('lock_timeout', 60))

  try:
    with lock:
      apply = Apply(force=kwargs['force']).with_logger(print)
      completed = True

      if kwargs.get('uuid'):
        completed = apply.single(kwargs['uuid'])
      else:
        completed = apply.all()

      if not completed:
        if apply.last_error:
          print(f"Error: {apply.last_error}", file=sys.stderr)
        sys.exit(1)
  except (MalformedLogEventError, MalformedRequestSnapshotError) as e:
    __abort_with_error(e)
  except Timeout:
    print("Error: Another snapshot apply command is already running. Please wait for it to complete.", file=sys.stderr)
    sys.exit(1)

@snapshot.command(
  help="Reset requests and scenarios to their last snapshot state."
)
@click.option('--hard', is_flag=True, default=False, help='Delete all requests and scenarios before resetting.')
@click.option('--lock-timeout', default=60, type=int, help='Lock timeout in seconds (default: 60).')
@click.option('--yes', is_flag=True, default=False, help='Proceed without confirmation.')
def reset(**kwargs):
  data_dir: DataDir = DataDir.instance()
  lock_file_path = os.path.join(data_dir.tmp_dir_path, '.snapshot-reset.lock')
  lock = FileLock(lock_file_path, timeout=kwargs.get('lock_timeout', 60))

  try:
    with lock:
      log = Log()
      apply_service = Apply().with_logger(print)

      # Determine unique resources to be reset for confirmation
      request_ids = set()
      scenario_ids = set()

      for event in log.target_events:
        if event.action != PUT_ACTION:
          continue
        if event.resource == REQUEST_RESOURCE:
          request_ids.add(event.resource_id)
        elif event.resource == SCENARIO_RESOURCE:
          scenario_ids.add(event.resource_id)

      if not kwargs.get('yes'):
        total = len(request_ids) + len(scenario_ids)
        message = f"This will reset {len(request_ids)} request(s) and {len(scenario_ids)} scenario(s) to their last snapshot state ({total} total)."
        if kwargs.get('hard'):
          message += "\nWARNING: --hard is set and will delete ALL requests and scenarios before resetting."
        message += " Continue?"
        if not click.confirm(message, default=False):
          print("Aborted.")
          return

      if kwargs.get('hard'):
        __hard_delete_all(force=True)

      processed_requests = set()
      processed_scenarios = set()
      success_count = 0
      failure_count = 0

      # Iterate latest snapshot events and reset corresponding resources
      for event in log.target_events:
        if event.action != PUT_ACTION:
          continue

        if event.resource == REQUEST_RESOURCE:
          uuid = event.resource_id
          if uuid in processed_requests:
            continue
          processed_requests.add(uuid)

          ok = apply_service.request(uuid)
          if ok:
            success_count += 1
          else:
            failure_count += 1
            if apply_service.last_error:
              print(f"Error: {apply_service.last_error}", file=sys.stderr)
        elif event.resource == SCENARIO_RESOURCE:
          uuid = event.resource_id
          if uuid in processed_scenarios:
            continue
          processed_scenarios.add(uuid)

          ok = apply_service.scenario(uuid)
          if ok:
            success_count += 1
          else:
            failure_count += 1
            if apply_service.last_error:
              print(f"Error: {apply_service.last_error}", file=sys.stderr)

      if failure_count > 0:
        print(f"Completed with {failure_count} failures ({success_count} succeeded).", file=sys.stderr)
        sys.exit(1)
  except (MalformedLogEventError, MalformedRequestSnapshotError) as e:
    __abort_with_error(e)
  except Timeout:
    print("Error: Another snapshot reset command is already running. Please wait for it to complete.", file=sys.stderr)
    sys.exit(1)

@snapshot.command(
  help="Copy snapshots to a different data directory."
)
@click.option('--request-key', multiple=True, help='')
@click.option('--scenario-key', multiple=True, help='')
@click.argument('destination', required=True)
def copy(**kwargs):
  try:
    destination = kwargs['destination']
    request_ids = [RequestKey(key).id for key in kwargs['request_key']]
    scenario_ids = [ScenarioKey(key).id for key in kwargs['scenario_key']]
    copy_scenario_snapshots(destination, scenario_ids)
    copy_request_snapshots(destination, request_ids)
  except (MalformedLogEventError, MalformedRequestSnapshotError) as e:
    __abort_with_error(e)

@snapshot.command(
  help="Prune deleted snapshots."
)
@click.option('--dry-run', is_flag=True, default=False)
def prune(**kwargs):
  try:
    log = Log()
    log.prune(kwargs['dry_run'])
  except (MalformedLogEventError, MalformedRequestSnapshotError) as e:
    __abort_with_error(e)

@snapshot.command(
  help="Persist snapshots that differ from the DB using 'handle_snapshot_persist' lifecycle hook.",
)
@click.option('--no-verify', is_flag=True, default=False)
@click.option('--lifecycle-hooks-path', help='Path to lifecycle hooks script.')
def persist(**kwargs):
  try:
    persist_snapshots(
      lifecycle_hooks_path=kwargs.get('lifecycle_hooks_path'),
      no_verify=kwargs.get('no_verify', False),
    )
  except (MalformedLogEventError, MalformedRequestSnapshotError) as e:
    __abort_with_error(e)

@snapshot.command(
  help="Migrate snapshots to v1 or v2 format.",
)
@click.option(
  '--format',
  'format',
  required=True,
  type=click.Choice(SNAPSHOT_FORMAT_CHOICES),
  help='Target snapshot format.',
)
def migrate(**kwargs):
  format_name = kwargs['format']
  target_format = SNAPSHOT_FORMAT_MAP[format_name]
  data_dir = DataDir.instance()
  result = migrate_snapshots(data_dir, format=target_format)

  if result.get('noop'):
    if detect_snapshot_format(data_dir) == FORMAT_NONE:
      print("No snapshots to migrate.")
    else:
      print(f"Snapshots are already in {format_name} format.")
    return

  print(
    f"Migrated {result['requests']} request(s) and {result['scenarios']} scenario(s) to {format_name}."
  )

def __abort_with_error(error: Exception):
  print(f"Error: {error}", file=sys.stderr)
  sys.exit(1)

def __hard_delete_all(force: bool):
  settings = Settings.instance()

  request_model = RequestModel(settings)
  request_model.as_local()
  # Delete all requests first
  while True:
    res, status = request_model.index(page=0, size=100)
    if status != 200:
      print(f"Error: Failed to list requests for hard delete (status: {status}).", file=sys.stderr)
      sys.exit(1)
    requests = res.get('list') or []
    if not requests:
      break
    for r in requests:
      request_model.destroy(r['uuid'], force=force)

  scenario_model = ScenarioModel(settings)
  scenario_model.as_local()
  # Then delete all scenarios
  while True:
    res, status = scenario_model.index(page=0, size=100)
    if status != 200:
      print(f"Error: Failed to list scenarios for hard delete (status: {status}).", file=sys.stderr)
      sys.exit(1)
    scenarios = res.get('list') or []
    if not scenarios:
      break
    for s in scenarios:
      scenario_model.destroy(s['uuid'], force=force)
