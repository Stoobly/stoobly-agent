import click
import json
import os
import pdb
import sys

from datetime import datetime, timezone

from stoobly_agent.app.cli.ca_cert_cli import ca_cert_install
from stoobly_agent.app.cli.helpers.certificate_authority import CertificateAuthority
from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli.scaffold.apply_command import APPLY_FORMATS, YAML_FORMAT, apply_config
from stoobly_agent.app.cli.scaffold.create_command import (
  create_scaffold_yml,
  echo_scaffold_yml_updated,
  remove_scaffold_create_command,
  save_scaffold_command,
  saved_create_options,
  update_scaffold_create_command,
)
from stoobly_agent.app.cli.scaffold.cli_app import (
  app_from_kwargs as __app_from_kwargs,
  validate_app as __validate_app,
)
from stoobly_agent.app.cli.scaffold.app_config import AppConfig
from stoobly_agent.app.cli.scaffold.app_create_command import AppCreateCommand
from stoobly_agent.app.cli.scaffold.config import Config
from stoobly_agent.app.cli.scaffold.context_config import (
  add_context_service,
  get_context_services,
  init_app_context_config,
  init_context_dir,
  resolve_app_dir_path,
)
from stoobly_agent.app.cli.scaffold.constants import (
  APPLYING_CONFIG, APP_DOCKER_SOCKET_PATH_ENV, APP_PLUGINS_DELMITTER, APP_PLUGINS_ENV, APP_PROXY_MODE_ENV, APP_PROXY_PORT_ENV, APP_RUNTIME_ENV, APP_UI_PORT_ENV,
  CONFIG_FILE,
  PLUGIN_CYPRESS, PLUGIN_PLAYWRIGHT, PROXY_MODE_FORWARD, PROXY_MODE_REVERSE, RUNTIME_DOCKER, RUNTIME_LOCAL, RUNTIME_OPTIONS, SERVICES_NAMESPACE, WORKFLOW_DEVELOP_TYPE, WORKFLOW_MOCK_TYPE, WORKFLOW_RECORD_TYPE, WORKFLOW_TEST_TYPE
)
from stoobly_agent.app.cli.scaffold.docker_runtime import is_docker_runtime as detect_docker_runtime
from stoobly_agent.app.cli.scaffold.docker.workflow.decorators_factory import get_workflow_decorators
from stoobly_agent.app.cli.scaffold.hosts_file_manager import HostsFileManager
from stoobly_agent.app.cli.scaffold.rewrite import apply_upstream_url_rewrite
from stoobly_agent.app.cli.scaffold.service import Service
from stoobly_agent.app.cli.scaffold.service_config import ServiceConfig
from stoobly_agent.app.cli.scaffold.service_create_command import ServiceCreateCommand
from stoobly_agent.app.cli.scaffold.service_delete_command import ServiceDeleteCommand
from stoobly_agent.app.cli.scaffold.service_update_command import ServiceUpdateCommand
from stoobly_agent.app.cli.scaffold.service_workflow_validate_command import ServiceWorkflowValidateCommand
from stoobly_agent.app.cli.scaffold.templates.constants import CORE_SERVICES_DOCKER
from stoobly_agent.app.cli.scaffold.validate_exceptions import ScaffoldValidateException
from stoobly_agent.app.cli.scaffold.workflow import Workflow
from stoobly_agent.app.cli.scaffold.workflow_create_command import WorkflowCreateCommand
from stoobly_agent.app.cli.scaffold.workflow_copy_command import WorkflowCopyCommand
from stoobly_agent.app.cli.scaffold.workflow_config import WorkflowConfig
from stoobly_agent.app.cli.scaffold.workflow_namespace import WorkflowNamespace
from stoobly_agent.app.cli.scaffold.workflow_namespace_options import (
  apply_workflow_namespace_option_defaults,
  prepare_workflow_namespace_options_for_save,
  read_workflow_namespace_options,
  resolve_context_dir_path,
  save_workflow_namespace_options,
)
from stoobly_agent.app.cli.scaffold.docker.workflow.run_command import DockerWorkflowRunCommand
from stoobly_agent.app.cli.scaffold.local.workflow.run_command import LocalWorkflowRunCommand
from stoobly_agent.app.cli.scaffold.workflow_validate_command import WorkflowValidateCommand
from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_scenarios_since_service import snapshot_scenarios_since
from stoobly_agent.app.settings import Settings
from stoobly_agent.app.cli.scaffold.workflow_filter import (
  HTTP_METHODS,
  build_include_filter_rule_for_service_url,
  upsert_filter_rule,
  workflow_template_to_filter_mode,
)
from stoobly_agent.config.app_data_dir import AppDataDir
from stoobly_agent.config.constants import env_vars
from stoobly_agent.config.data_dir import DataDir, DATA_DIR_NAME
from stoobly_agent.lib.api.keys.project_key import ProjectKey
from stoobly_agent.lib.logger import bcolors, DEBUG, ERROR, INFO, Logger, WARNING
from .helpers.print_service import FORMATS, JSON_FORMAT, print_services, print_workflows, select_print_options
from .scaffold_intercept_cli import intercept
from .scaffold_request_log_cli import request
from .scaffold_setting_cli import setting
from .validators.scaffold import (
  drop_extra_hosts,
  effective_host_port,
  find_redundant_extra_hosts,
  format_primary_host_port,
  validate_alias,
  validate_app_name,
  validate_env_pair,
  validate_hostname,
  validate_namespace,
  validate_service_name,
)

LOG_ID = 'Scaffold'

is_docker_runtime = detect_docker_runtime()

@click.group(
    epilog="Run 'stoobly-agent project COMMAND --help' for more information on a command.",
    help="Manage scaffold"
)
@click.pass_context
def scaffold(ctx):
    pass

@click.group(
  epilog="Run 'stoobly-agent request response COMMAND --help' for more information on a command.",
  help="Manage app scaffold"
)
@click.pass_context
def app(ctx):
    pass

@click.group(
  epilog="Run 'stoobly-agent request response COMMAND --help' for more information on a command.",
  help="Manage service scaffold"
)
@click.pass_context
def service(ctx):
    pass

@click.group(
  epilog="Run 'stoobly-agent request response COMMAND --help' for more information on a command.",
  help="Manage workflow scaffold"
)
@click.pass_context
def workflow(ctx):
    pass

@click.group(
  epilog="Run 'stoobly-agent scaffold hostname COMMAND --help' for more information on a command.",
  help="Manage scaffold service hostnames"
)
@click.pass_context
def hostname(ctx):
    pass

@scaffold.command(
  'debug',
  hidden=True,
  help="Debug App host (Docker) vs container path resolution for denormalize_configure.",
)
@click.option(
  '--app-dir-path',
  default=os.getcwd(),
  help='Docker host app directory (volume mount source). Kept distinct from container paths.',
)
@click.option(
  '--context-dir-path',
  default=None,
  help='Path to Stoobly context directory.',
)
@click.option('--namespace', default=WORKFLOW_MOCK_TYPE, help='Workflow namespace.')
@click.option(
  '--containerized',
  is_flag=True,
  help='Resolve operational paths under STOOBLY_HOME_DIR; host_* stay as --app-dir-path.',
)
def debug(**kwargs):
  # app_dir_path kwarg is the Docker host path; with --containerized, app_dir_path is the container mount.
  host_app_dir = kwargs['app_dir_path']
  app = App(
    host_app_dir,
    app_dir_path=host_app_dir,
    context_dir_path=kwargs.get('context_dir_path'),
    containerized=kwargs['containerized'],
  )

  click.echo(f"containerized:             {app.containerized}")
  click.echo(f"app_dir_path (container):  {app.app_dir_path}")
  click.echo(f"host_app_dir_path (host):  {app.host_app_dir_path}")
  click.echo(f"context_dir_path:          {app.context_dir_path}")
  click.echo(f"host_context_dir_path:     {app.host_context_dir_path}")
  click.echo(f"runtime_app_dir_path:      {app.runtime_app_dir_path}")
  click.echo(f"host_runtime_app_dir_path: {app.host_runtime_app_dir_path}")

  if app.containerized and app.app_dir_path == app.host_app_dir_path:
    click.echo("FAIL: container app_dir_path must not equal host_app_dir_path", err=True)
    sys.exit(1)

  workflow_namespace = WorkflowNamespace(app, kwargs['namespace'])
  relative_path = os.path.relpath(workflow_namespace.path, app.app_dir_path)
  click.echo(f"workflow_namespace.path:   {workflow_namespace.path}")
  click.echo(f"relative_path:             {relative_path}")

  app.denormalize_configure(workflow_namespace)

  expected_host_runtime = os.path.join(app.host_app_dir_path, relative_path)
  click.echo("after denormalize_configure:")
  click.echo(f"  runtime_app_dir_path:      {app.runtime_app_dir_path}")
  click.echo(f"  host_runtime_app_dir_path: {app.host_runtime_app_dir_path}")

  # Container runtime follows the in-container tree; host runtime is the same relative path on the host.
  if app.runtime_app_dir_path != workflow_namespace.path:
    click.echo("FAIL: runtime_app_dir_path != workflow_namespace.path", err=True)
    sys.exit(1)
  if app.host_runtime_app_dir_path != expected_host_runtime:
    click.echo(
      f"FAIL: host_runtime_app_dir_path != join(host_app_dir_path, relative_path) "
      f"({app.host_runtime_app_dir_path} != {expected_host_runtime})",
      err=True,
    )
    sys.exit(1)
  if app.containerized and app.host_runtime_app_dir_path == app.runtime_app_dir_path:
    click.echo("FAIL: host_runtime must stay on the Docker host path, not the container path", err=True)
    sys.exit(1)

@app.command(
  help="Scaffold application"
)
@click.option('--app-dir-path', default=os.getcwd(), help='Path to create the app scaffold.')
@click.option(
  '--context-dir-path',
  multiple=True,
  type=click.Path(exists=True, file_okay=False, dir_okay=True),
  help='Path to a Stoobly context directory. May be specified multiple times.',
)
@click.option('--docker-socket-path', default='/var/run/docker.sock', type=click.Path(file_okay=True, dir_okay=False), help='Path to Docker socket. Required to exist when --runtime is docker.')
@click.option('--env', multiple=True, callback=validate_env_pair, help='Environment variable NAME=VALUE. May be specified multiple times.')
@click.option('--plugin', multiple=True, type=click.Choice([PLUGIN_CYPRESS, PLUGIN_PLAYWRIGHT]), help='Scaffold integrations.')
@click.option('--proxy-mode', default=PROXY_MODE_FORWARD, type=click.Choice([PROXY_MODE_FORWARD, PROXY_MODE_REVERSE]), help='Determines how to proxy requests to the upstream service(s).')
@click.option('--proxy-port', default=8080, type=click.IntRange(1, 65535), help='Proxy service port.')
@click.option('--quiet', is_flag=True, help='Disable log output.')
@click.option('--runtime', type=click.Choice(RUNTIME_OPTIONS), default=RUNTIME_LOCAL, help=f"Runtime environments to support (default: {RUNTIME_LOCAL}).")
@click.option('--apply', is_flag=True, default=False, hidden=True, help='Create scaffold files. Without this, only write to scaffold.yml.')
@click.option('--ui-port', default=4200, type=click.IntRange(1, 65535), help='UI service port.')
@click.argument('app_name', callback=validate_app_name)
def create(**kwargs):
  saved_keys, saved_source = __with_saved_app_create_options(kwargs)

  # Validate that reverse proxy mode is only used with docker runtime
  if kwargs.get('runtime') == RUNTIME_LOCAL and kwargs.get('proxy_mode') == PROXY_MODE_REVERSE:
    error_message = f"Error: {PROXY_MODE_REVERSE.capitalize()} proxy mode is only supported for {RUNTIME_DOCKER} runtime."
    if 'proxy_mode' in saved_keys:
      error_message += f" {PROXY_MODE_REVERSE.capitalize()} was saved in {saved_source}, pass --proxy-mode {PROXY_MODE_FORWARD} to change it."
    click.echo(error_message, err=True)
    sys.exit(1)

  # Existence depends on runtime; Click cannot express that on the option type alone.
  # Use exists (not isfile): Docker sockets are Unix domain sockets, which are not regular files.
  if kwargs.get('runtime') == RUNTIME_DOCKER:
    docker_socket_path = kwargs.get('docker_socket_path')
    if not docker_socket_path or not os.path.exists(docker_socket_path):
      click.echo(
        f"Error: Invalid value for '--docker-socket-path': Path '{docker_socket_path}' does not exist.",
        err=True,
      )
      if 'docker_socket_path' in saved_keys:
        click.echo(
          f"This path was saved in {saved_source}, pass --docker-socket-path to set the socket on this machine.",
          err=True,
        )
      sys.exit(1)
    if os.path.isdir(docker_socket_path):
      click.echo(
        f"Error: Invalid value for '--docker-socket-path': Path '{docker_socket_path}' is a directory.",
        err=True,
      )
      sys.exit(1)

  # Because we are creating a new app, we need to skip finding the app dir
  app = App(kwargs['app_dir_path'] or os.getcwd(), skip_find_app_dir=True)

  if kwargs.get('apply'):
    if not kwargs['quiet']:
      if os.path.exists(app.scaffold_namespace_path):
        print(f"{app.app_dir_path} already exists, updating scaffold maintained files...")
      else:
        print(f"Creating scaffold in {app.app_dir_path}")

    res = AppCreateCommand(app, **kwargs).build()

    context_dir_paths = kwargs.get('context_dir_path') or ()
    for context_dir_path in context_dir_paths:
      init_context_dir(context_dir_path, app.app_dir_path)

    init_app_context_config(app.app_dir_path, context_dir_paths)

    for warning in res['warnings']:
      print(f"{bcolors.WARNING}WARNING{bcolors.ENDC}: {warning}")

  __maybe_save_scaffold_command(app, 'app', 'create', kwargs)

@service.command(
  help="Scaffold a service",
)
@click.option(
  '--extra-host',
  multiple=True,
  callback=validate_alias,
  help=(
    'Additional public host (host[:port]) for this service. '
    'Inherits the primary scheme. Does not replace the primary '
    '--hostname/--port. May be specified multiple times.'
  ),
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option(
  '--context-dir-path',
  multiple=True,
  type=click.Path(exists=True, file_okay=False, dir_okay=True),
  help='Path to a Stoobly context directory. May be specified multiple times.',
)
@click.option(
  '--detached',
  is_flag=True,
  hidden=True,
  help='Use isolated and non-persistent context directory. (deprecated)',
)
@click.option('--env-name', multiple=True, help='Specify an environment variable name. May be specified multiple times.')
@click.option('--hostname', callback=validate_hostname, help='Service hostname.')
@click.option('--local', is_flag=True, help='Specifies upstream service is local. Overrides `--upstream-hostname` option.')
@click.option('--openapi-specification', is_flag=True, help='Enable using OpenAPI specification for this service.')
@click.option('--port', type=click.IntRange(1, 65535), help='Service port.')
@click.option('--priority', default=5, type=click.FloatRange(1.0, 9.0), help='Determines the service run order. Lower values run first.')
@click.option('--quiet', is_flag=True, help='Disable log output.')
@click.option('--apply', is_flag=True, default=False, hidden=True, help='Create scaffold files. Without this, only write to scaffold.yml.')
@click.option('--scheme', type=click.Choice(['http', 'https']), help='Defaults to https if hostname is set.')
@click.option('--upstream-hostname', callback=validate_hostname, help='Upstream service hostname.')
@click.option('--upstream-port', type=click.IntRange(1, 65535), help='Upstream service port.')
@click.option('--upstream-scheme', type=click.Choice(['http', 'https']), help='Upstream service scheme.')
@click.option('--workflow', multiple=True, type=click.Choice([WORKFLOW_DEVELOP_TYPE, WORKFLOW_MOCK_TYPE, WORKFLOW_RECORD_TYPE, WORKFLOW_TEST_TYPE]), help='Include pre-defined workflows.')
@click.argument('service_name', callback=validate_service_name)
def create(**kwargs):
  # `scaffold apply` replays hosts which an older version may have saved
  saved = click.get_current_context().meta.get(APPLYING_CONFIG, False)
  had_extra_hosts = bool(kwargs.get('extra_host'))
  __validate_service_extra_hosts(kwargs, saved=saved)
  if had_extra_hosts and not kwargs['extra_host']:
    # All were dropped. An empty extra_host keeps the hosts already on disk.
    kwargs['aliases'] = []

  if kwargs.get('apply'):
    app = App(kwargs['app_dir_path'])
    __validate_app(app)
    service = Service(kwargs['service_name'], app)

    if not kwargs['quiet'] and os.path.exists(service.dir_path):
      print(f"{service.dir_path} already exists, updating scaffold maintained files...")

    __scaffold_build(app, **kwargs)

    for context_dir_path in kwargs.get('context_dir_path') or ():
      add_context_service(context_dir_path, app.app_dir_path, kwargs['service_name'])
  else:
    # Pin to app_dir/cwd so declare-only writes land in that scaffold.yml even
    # before app create --apply has created services/.config.yml.
    app = App(kwargs.get('app_dir_path') or os.getcwd(), skip_find_app_dir=True)
    __maybe_save_scaffold_command(app, 'service', 'create', kwargs)

@service.command(
  help="List services",
  name="list"
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly data directory.')
@click.option('--format', type=click.Choice(FORMATS), help='Format output.')
@click.option('--select', multiple=True, help='Select column(s) to display.')
@click.option('--service', multiple=True, help='Select specific services.')
@click.option('--without-headers', is_flag=True, default=False, help='Disable printing column headers.')
@click.option('--all', is_flag=True, default=False, help='Display all services including core and user defined services')
@click.option('--workflow', multiple=True, help='Specify workflow(s) to filter the services by. Defaults to all.')
def _list(**kwargs):
  app = App(kwargs['app_dir_path'], **kwargs)
  __apply_context_service_defaults(app.context_dir_path, kwargs)
  __validate_app(app)

  without_core = not kwargs['all']
  services = __get_services(app, service=kwargs['service'],  without_core=without_core, workflow=kwargs['workflow'])

  rows = []
  for service_name in services:
    service = Service(service_name, app)
    __validate_service_dir(service.dir_path)

    service_config = ServiceConfig(service.dir_path)
    rows.append({
      'name': service_name,
      **service_config.to_dict()
    })

  print_services(rows, **select_print_options(kwargs))

@service.command(
  help="Show information about a service",
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--format', type=click.Choice(FORMATS), help='Format output.')
@click.option('--without-headers', is_flag=True, default=False, help='Disable printing column headers.')
@click.argument('service_name')
@click.pass_context
def show(ctx, **kwargs):
  service_name = kwargs['service_name']
  del kwargs['service_name']
  kwargs['service'] = [service_name]

  # Invoke list with 1 service
  ctx.invoke(_list, **kwargs)

@service.command(
  help="Delete a service",
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.argument('service_name')
def delete(**kwargs):
  app = App(kwargs['app_dir_path'])
  __validate_app(app)

  service = Service(kwargs['service_name'], app)

  if not os.path.exists(service.dir_path):
    print(f"Service does not exist, so not deleting")
  else:
    print(f"Deleting service: {service.service_name}")
    __scaffold_delete(app, **kwargs)
    print(f"Successfully deleted service: {service.service_name}")

  # Always apply + remove the matching service create step (no --apply).
  scaffold_path = remove_scaffold_create_command(
    app.app_data_dir.scaffold_file_path,
    'service',
    kwargs,
  )
  click.echo(f"Updated {scaffold_path}")

@service.command(
  help="Update a service config"
)
@click.option(
  '--extra-host',
  multiple=True,
  callback=validate_alias,
  help=(
    'Additional public host (host[:port]) for this service. '
    'Inherits the primary scheme. When provided, replaces the full '
    'extra-host list. Does not replace the primary --hostname/--port. '
    'May be specified multiple times.'
  ),
)
@click.option(
  '--clear-extra-hosts',
  is_flag=True,
  default=False,
  help='Remove all extra hosts from this service. Cannot be combined with --extra-host.',
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option(
  '--context-dir-path',
  multiple=True,
  type=click.Path(exists=True, file_okay=False, dir_okay=True),
  help='Path to a Stoobly context directory. May be specified multiple times.',
)
@click.option(
  '--detached',
  type=bool,
  default=None,
  hidden=True,
  help='Use isolated and non-persistent context directory. (deprecated)',
)
@click.option('--hostname', callback=validate_hostname, help='Service hostname.')
@click.option('--local', type=bool, default=None, help='Specifies upstream service is local. Overrides `--upstream-hostname` option.')
@click.option('--name', callback=validate_service_name, type=click.STRING, help='New name of the service to update to.')
@click.option('--openapi-specification', type=bool, default=None, help='Enable using OpenAPI specification for this service.')
@click.option('--port', type=click.IntRange(1, 65535), help='Service port.')
@click.option('--priority', type=click.FloatRange(1.0, 9.0), help='Determines the service run order. Lower values run first.')
@click.option('--scheme', type=click.Choice(['http', 'https']), help='Defaults to https if hostname is set.')
@click.option('--upstream-hostname', callback=validate_hostname, help='Upstream service hostname.')
@click.option('--upstream-port', type=click.IntRange(1, 65535), help='Upstream service port.')
@click.option('--upstream-scheme', type=click.Choice(['http', 'https']), help='Upstream service scheme.')
@click.argument('service_name')
def update(**kwargs):
  if kwargs.get('clear_extra_hosts') and kwargs.get('extra_host'):
    print(
      "Error: --clear-extra-hosts cannot be combined with --extra-host.",
      file=sys.stderr,
    )
    sys.exit(1)

  context_dir_paths = kwargs.get('context_dir_path') or ()
  # App expects a single existing context path. New context dirs are initialized later
  # via add_context_service (same as service create --apply).
  app_kwargs = dict(kwargs)
  app_context = None
  for context_dir_path in context_dir_paths:
    if os.path.exists(os.path.join(context_dir_path, DATA_DIR_NAME)):
      app_context = context_dir_path
      break
  app_kwargs['context_dir_path'] = app_context
  app = App(kwargs['app_dir_path'], **app_kwargs)
  __validate_app(app)

  service = Service(kwargs['service_name'], app)

  __validate_service_dir(service.dir_path)

  service_config = ServiceConfig(service.dir_path)

  # Noted before the fields change, to tell which saved hosts are already redundant
  saved_extra_hosts = service_config.aliases
  redundant_before = __redundant_extra_hosts(service_config, saved_extra_hosts)

  # If false and service_config.detached is True, then ask for confirmation
  if kwargs['detached'] != None:
      service_config.detached = kwargs['detached']

  if kwargs['hostname']:
    service_config.hostname = kwargs['hostname']

  if kwargs['local'] != None:
    service_config.local = kwargs['local']

  if kwargs['port']:
    service_config.port = kwargs['port']

  if kwargs['priority']:
    service_config.priority = kwargs['priority']

  if kwargs['openapi_specification'] != None:
    service_config.openapi_specification = kwargs['openapi_specification']

  if kwargs['scheme']:
    service_config.scheme = kwargs['scheme']

  if kwargs['upstream_hostname']:
    service_config.upstream_hostname = kwargs['upstream_hostname']

  if kwargs['upstream_port']:
    service_config.upstream_port = kwargs['upstream_port']

  if kwargs['upstream_scheme']:
    service_config.upstream_scheme = kwargs['upstream_scheme']

  if kwargs['name']:
    old_service_name = service.service_name
    new_service_name = kwargs['name']

    print(f"Renaming service from: {old_service_name}, to: {new_service_name}")

    kwargs['service_path'] = service.dir_path
    command = ServiceUpdateCommand(app, **kwargs)
    service = command.rename(new_service_name)
    service_config = command.service_config

    print(f"Successfully renamed service to: {new_service_name}")

  # Apply after rename: rename reloads ServiceConfig from disk and would discard
  # an earlier in-memory extra-hosts assignment. Omitting --extra-host leaves
  # them unchanged, apart from dropping redundant saved ones.
  if kwargs.get('clear_extra_hosts'):
    service_config.aliases = []
  elif kwargs.get('extra_host'):
    service_config.aliases = list(kwargs['extra_host'])
  else:
    # Only drop hosts which are redundant both before and after this update. Ones
    # it makes distinct are kept, ones it makes redundant are rejected below.
    redundant_after = __redundant_extra_hosts(service_config, saved_extra_hosts)
    service_config.aliases = list(drop_extra_hosts(
      saved_extra_hosts,
      {i: reason for i, reason in redundant_after.items() if i in redundant_before},
    ))

  # Re-check after primary field mutations too: --port/--scheme/--hostname can
  # collide inherited HTTPS IP extra-hosts onto the same listen port.
  if service_config.aliases:
    __validate_service_extra_hosts(
      {
        'extra_host': tuple(service_config.aliases),
        'hostname': service_config.hostname,
        'scheme': service_config.scheme,
        'port': service_config.port,
      },
      service_config=service_config,
    )

  service_config.write()

  # Always apply + merge into the matching service create step (no --apply).
  scaffold_path = update_scaffold_create_command(
    app.app_data_dir.scaffold_file_path,
    'service',
    kwargs,
  )

  # Same as service create --apply: register the service on each context dir.
  for context_dir_path in context_dir_paths:
    add_context_service(context_dir_path, app.app_dir_path, service.service_name)

  click.echo(f"Updated {scaffold_path}")

@workflow.command(
  help="Create workflow for service(s)"
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly data directory.')
@click.option('--quiet', is_flag=True, help='Disable log output.')
@click.option('--apply', is_flag=True, default=False, hidden=True, help='Create scaffold files. Without this, only write to scaffold.yml.')
@click.option('--service', multiple=True, help='Specify the service(s) to create the workflow for.')
@click.option('--template', required=True, type=click.Choice([WORKFLOW_DEVELOP_TYPE, WORKFLOW_MOCK_TYPE, WORKFLOW_RECORD_TYPE, WORKFLOW_TEST_TYPE]), help='Select which workflow to use as a template.')
@click.argument('workflow_name')
def create(**kwargs):
  if kwargs.get('apply'):
    app = App(kwargs['app_dir_path'], **kwargs)
    __apply_context_service_defaults(app.context_dir_path, kwargs)

    for service_name in kwargs['service']:
      config = { **kwargs }
      del config['service']
      config['service_name'] = service_name

      service = Service(service_name, app)
      __validate_service_dir(service.dir_path)

      workflow_dir_path = service.workflow_dir_path(kwargs['workflow_name'])

      if not kwargs['quiet'] and os.path.exists(workflow_dir_path):
        print(f"{workflow_dir_path} already exists, updating scaffold maintained files...")

      __workflow_create(app, **config)
  else:
    # Pin to app_dir/cwd so declare-only writes land in that scaffold.yml even
    # before app create --apply has created services/.config.yml.
    app = App(kwargs.get('app_dir_path') or os.getcwd(), skip_find_app_dir=True)
    __apply_context_service_defaults(app.context_dir_path, kwargs)
    __maybe_save_scaffold_command(app, 'workflow', 'create', kwargs)

@workflow.command(
  help="Copy a workflow for service(s)",
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly data directory.')
@click.option('--apply', is_flag=True, default=False, hidden=True, help='Apply without saving to scaffold.yml.')
@click.option('--service', multiple=True, help='Specify service(s) to add the workflow to.')
@click.argument('workflow_name')
@click.argument('destination_workflow_name')
def copy(**kwargs):
  app = App(kwargs['app_dir_path'], **kwargs)
  __validate_app(app)
  __apply_context_service_defaults(app.context_dir_path, kwargs)

  for service_name in kwargs['service']:
    config = { **kwargs }
    del config['service']
    config['service_name'] = service_name

    command = WorkflowCopyCommand(app, **config)

    if not command.app_dir_exists:
      print(f"Error: {command.app_dir_path} does not exist", file=sys.stderr)
      sys.exit(1)

    command.copy(kwargs['destination_workflow_name'])

  __maybe_save_scaffold_command(app, 'workflow', 'copy', kwargs)

@workflow.command(
  help="Show information about running workflow(s)"
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--format', type=click.Choice(FORMATS), help='Format output.')
@click.option('--namespace', callback=validate_namespace, help='Workflow namespace. Only valid when workflow_name is provided.')
@click.option('--select', multiple=True, help='Select column(s) to display. Only applies with --format.')
@click.option('--verbose', '-v', is_flag=True, default=False, help='Show detailed information, including services. Ignored when --format is set.')
@click.option('--without-headers', is_flag=True, default=False, help='Disable printing column headers. Only applies with --format.')
@click.argument('workflow_name', required=False, default=None)
@click.pass_context
def show(ctx, **kwargs):
  workflow_name = kwargs.get('workflow_name')
  # Keep the explicit CLI namespace for filtering. __with_namespace_defaults fills
  # namespace from workflow_name for option lookup only; omitting --namespace must
  # still list all matching workflows (including custom namespaces).
  namespace_filter = kwargs.get('namespace')

  if namespace_filter and not workflow_name:
    click.echo("Error: --namespace requires a workflow_name argument.", err=True)
    sys.exit(1)

  if workflow_name:
    __with_namespace_defaults(kwargs)
    app = __app_from_kwargs(kwargs)
    __validate_app(app)
    app = __with_workflow_namespace_option_defaults(app, kwargs, ctx=ctx)
  else:
    app = App(kwargs['app_dir_path'])
    __validate_app(app)

  app_config = AppConfig(app.scaffold_namespace_path)
  verbose = kwargs.get('verbose', False)

  found_workflows = __find_running_workflows(app, app_config)

  if workflow_name:
    found_workflows = [w for w in found_workflows if w['workflow_name'] == workflow_name]
    if namespace_filter:
      found_workflows = [w for w in found_workflows if w['namespace'] == namespace_filter]

  # Stable order for every output format
  found_workflows.sort(key=lambda w: (w['namespace'], w['workflow_name']))

  if kwargs.get('format'):
    rows = [__workflow_status_row(w, app_config) for w in found_workflows]
    print_options = select_print_options(kwargs)
    # Print nothing for an empty table; JSON still prints []
    if rows or print_options['format'] == JSON_FORMAT:
      print_workflows(rows, **print_options)
    return

  if not found_workflows:
    if workflow_name and namespace_filter:
      click.echo(f"No running workflow found for '{workflow_name}' with namespace '{namespace_filter}'.")
    elif workflow_name:
      click.echo(f"No running workflow found for '{workflow_name}'.")
    else:
      click.echo("No workflows are currently running.")
    return

  for workflow_info in found_workflows:
    __print_workflow_status(workflow_info, app, app_config, verbose)
    if len(found_workflows) > 1:
      click.echo()  # Blank line between multiple workflows

@workflow.command(
  help="Stop and tear down a scaffold workflow",
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly data directory.')
@click.option('--containerized', is_flag=True, hidden=True, help='Set if run from within a container.')
@click.option('--dry-run', default=False, is_flag=True, help='If set, runs validation and logs only.')
@click.option('--hostname-uninstall-confirm', default=None, type=click.Choice(['y', 'Y', 'n', 'N']), hidden=not is_docker_runtime, help='Confirm answer to hostname uninstall prompt.')
@click.option('--log-level', default=INFO, type=click.Choice([DEBUG, INFO, WARNING, ERROR]), help='''
    Log levels can be "debug", "info", "warning", or "error"
''')
@click.option('--namespace', callback=validate_namespace, help='Workflow namespace.')
@click.option('--script-path', help='Path to intermediate script path.')
@click.option('--service', multiple=True, help='Select which services to log. Defaults to all.')
@click.option('--user-id', default=os.getuid(), help='OS user ID of the owner of context dir path.')
@click.argument('workflow_name')
@click.pass_context
def down(ctx, **kwargs):
  os.environ[env_vars.LOG_LEVEL] = kwargs['log_level']

  containerized = kwargs['containerized']
  __with_namespace_defaults(kwargs)

  app = __app_from_kwargs(kwargs)
  __validate_app(app)
  app = __with_workflow_namespace_option_defaults(app, kwargs, ctx=ctx, mkdir=False)

  __apply_context_service_defaults(app.context_dir_path, kwargs)

  workflow_namespace = WorkflowNamespace(app, kwargs['namespace'], mkdir=False)

  if not kwargs.get('dry_run'):
    if not os.path.exists(workflow_namespace.path):
      print(f"Error: Workflow '{kwargs['workflow_name']}' is not running.", file=sys.stderr)
      sys.exit(1)

  services = __get_services(
    app, service=kwargs['service'], workflow=[kwargs['workflow_name']]
  )

  mkdir = not kwargs.get('dry_run')
  script = __build_script(app, mkdir=mkdir, workflow_namespace=workflow_namespace, **kwargs)

  try:
    # Determine which workflow command to use based on app configuration
    app_config = AppConfig(app.scaffold_namespace_path)

    if app.is_denormalized(workflow_namespace) and not kwargs.get('dry_run'):
      app.denormalize_configure(workflow_namespace)

    # UTC ISO-8601 instant used as updated_since when snapshotting scenarios on down (non-test workflows).
    # Local: PID file ctime (approximates when the marker was written for the detached run).
    # Docker: Unix epoch seconds from the workflow .timestamp file (see DockerWorkflowRunCommand.__create_timestamp_file);
    #   if read/parse fails, falls back to that file's ctime. Left unset when the marker file is absent.
    workflow_up_timestamp = None

    if app_config.runtime_local:
      # Use LocalWorkflowRunCommand for local execution
      workflow_command = LocalWorkflowRunCommand(
        app,
        services=services,
        script=script,
        workflow_namespace=workflow_namespace,
        **kwargs
      )

      pid_file_path = workflow_command.pid_file_path
      if os.path.exists(pid_file_path):
        workflow_up_timestamp = datetime.fromtimestamp(
          os.path.getctime(pid_file_path),
          tz=timezone.utc
        ).isoformat()
    else:
      # Use DockerWorkflowRunCommand for Docker execution
      workflow_command = DockerWorkflowRunCommand(
        app,
        services=services,
        script=script,
        workflow_namespace=workflow_namespace,
        **kwargs
      )

      timestamp_file_path = workflow_command.timestamp_file_path
      if os.path.exists(timestamp_file_path):
        try:
          with open(timestamp_file_path, 'r') as f:
            unix_ts = float(f.read().strip())
        except (OSError, ValueError) as e:
          Logger.instance(LOG_ID).warning(
            f"Could not read workflow timestamp from {timestamp_file_path}: {e}; using file ctime"
          )
          unix_ts = os.path.getctime(timestamp_file_path)
        workflow_up_timestamp = datetime.fromtimestamp(unix_ts, tz=timezone.utc).isoformat()

    # Snapshot / hostname steps must not skip workflow teardown: down() runs in finally.
    try:
      # Persist snapshots for scenarios updated at or after workflow_up_timestamp (snapshot_scenarios_since).
      if workflow_command.workflow_template == WORKFLOW_RECORD_TYPE and not kwargs['dry_run']:
        if workflow_up_timestamp:
          try:
            snapshot_results = snapshot_scenarios_since(
              workflow_up_timestamp,
              data_dir_path=app.context_dir_path,
            )

            for snapshot_result in snapshot_results:
              scenario = snapshot_result[0]
              scenario_key = scenario.get('key')
              scenario_name = scenario.get('name')

              Logger.instance(LOG_ID).info(
                f"{bcolors.OKBLUE}Created{bcolors.ENDC} snapshot for scenario {scenario_key} {scenario_name}"
              )
          except Exception as e:
            Logger.instance(LOG_ID).warning(
              f"Snapshotting scenarios before workflow down failed: {e}"
            )

      if not containerized and not kwargs['dry_run']:
        if app_config.runtime_docker:
          # Because test workflow is completely containerized, we don't need to prompt to install hostnames in /etc/hosts
          # Entrypoint container will be within the container network
          if workflow_command.workflow_template != WORKFLOW_TEST_TYPE:
            try:
              # Prompt confirm to install hostnames
              __hostname_uninstall_with_prompt(
                  app,
                  hostname_uninstall_confirm=kwargs.get('hostname_uninstall_confirm'),
                  service=kwargs['service'],
                  validate=True,
                  workflow=[kwargs['workflow_name']],
                )
            except Exception as e:
              Logger.instance(LOG_ID).warning(
                f"Hostname uninstall before workflow down failed: {e}"
              )

    finally:
      # Execute the workflow down
      command_args = { 'print_service_header': lambda service_name: __print_header(f"service {service_name}") }
      workflow_command.down(
        **command_args,
        **kwargs
      )

    # Options are no longer valid (after successful down; still run if pre-down work failed)
    data_dir: DataDir = DataDir.instance()
    if containerized and os.path.exists(data_dir.mitmproxy_options_json_path):
      os.remove(data_dir.mitmproxy_options_json_path)
  finally:
    if script:
      script.close()

@workflow.command(
  help="Show or follow logs from workflow service(s)",
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--containerized', is_flag=True, hidden=True, help='Set if run from within a container.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly data directory.')
@click.option('--dry-run', default=False, is_flag=True, help='If set, runs validation and logs only.')
@click.option('--follow', is_flag=True, help='Follow log output.')
@click.option('--log-level', default=INFO, type=click.Choice([DEBUG, INFO, WARNING, ERROR]), help='''
    Log levels can be "debug", "info", "warning", or "error"
''')
@click.option('--namespace', callback=validate_namespace, help='Workflow namespace.')
@click.option('--script-path', help='Path to intermediate script path.')
@click.option('--service', multiple=True, help='Select which services to log. Defaults to all.')
@click.option('--tail', type=click.IntRange(min=0), help='Number of lines to show from the end of each log. Defaults to the full log, or the last 10 lines with --follow on the local runtime.')
@click.argument('workflow_name')
@click.pass_context
def tail(ctx, **kwargs):
  os.environ[env_vars.LOG_LEVEL] = kwargs['log_level']

  __with_namespace_defaults(kwargs)

  app = __app_from_kwargs(kwargs)
  __validate_app(app)
  app = __with_workflow_namespace_option_defaults(app, kwargs, ctx=ctx, mkdir=False)

  __apply_context_service_defaults(app.context_dir_path, kwargs)

  workflow_namespace = WorkflowNamespace(app, kwargs['namespace'], mkdir=False)

  if not kwargs.get('dry_run'):
    if not os.path.exists(workflow_namespace.path):
      print(f"Error: Workflow '{kwargs['workflow_name']}' is not running.", file=sys.stderr)
      sys.exit(1)

  services = __get_services(
    app, service=kwargs['service'], workflow=[kwargs['workflow_name']]
  )

  script = __build_script(app, mkdir=False, workflow_namespace=workflow_namespace, **kwargs)

  try:
    # Determine which workflow command to use based on app configuration
    app_config = AppConfig(app.scaffold_namespace_path)
    if app_config.runtime_local:
      # Use LocalWorkflowRunCommand for local execution
      workflow_command = LocalWorkflowRunCommand(
        app,
        services=services,
        script=script,
        workflow_namespace=workflow_namespace,
        **kwargs
      )
    else:
      # Use DockerWorkflowRunCommand for Docker execution
      workflow_command = DockerWorkflowRunCommand(
        app,
        services=services,
        script=script,
        workflow_namespace=workflow_namespace,
        **kwargs
      )

    # Execute the workflow logs
    command_args = { 'print_service_header': lambda service_name: __print_header(f"service {service_name}") }
    workflow_command.logs(
      **command_args,
      **kwargs
    )
  finally:
    if script:
      script.close()

@workflow.command(
  help="Start a scaffold workflow and bring up service(s)",
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--ca-certs-dir-path', default=None, help='Path to ca certs directory used to sign SSL certs. Defaults to the app ca_certs dir (APP_DIR/.stoobly/ca_certs).')
@click.option('--ca-certs-install-confirm', default=None, type=click.Choice(['y', 'Y', 'n', 'N']), help='Confirm answer to CA certificate installation prompt.')
@click.option('--certs-dir-path', help='Path to certs directory. Defaults to the app certs dir (APP_DIR/.stoobly/certs).')
@click.option('--containerized', is_flag=True, hidden=True, help='Set if run from within a container.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly data directory.')
@click.option('--copy-on-workflow-up', is_flag=True, help='Copy app scaffold from --app-dir-path to isolated tmp path on workflow up.')
@click.option('--detached', is_flag=True, help='If set, will run the highest priority service in the background.')
@click.option('--dry-run', default=False, is_flag=True, help='If set, runs validation and logs only.')
@click.option('--hostname-install-confirm', default=None, type=click.Choice(['y', 'Y', 'n', 'N']), hidden=not is_docker_runtime, help='Confirm answer to hostname installation prompt.')
@click.option('--log-level', default=INFO, type=click.Choice([DEBUG, INFO, WARNING, ERROR]), help='''
    Log levels can be "debug", "info", "warning", or "error"
''')
@click.option(
  '--mkcert',
  is_flag=True,
  help=(
    'Generate SSL certs for HTTPS services (primary and aliases). '
    'Also runs by default on workflow up for missing certs.'
  ),
)
@click.option('--namespace', callback=validate_namespace, help='Workflow namespace.')
@click.option('--no-publish', is_flag=True, hidden=not is_docker_runtime, help='Do not publish all ports.')
@click.option('--script-path', help='Path to intermediate script path.')
@click.option('--service', multiple=True, help='Select which services to run. Defaults to all.')
@click.option('--user-id', default=os.getuid(), help='OS user ID of the owner of context dir path.')
@click.option('--verbose', is_flag=True)
@click.argument('workflow_name')
def up(**kwargs):
  os.environ[env_vars.LOG_LEVEL] = kwargs['log_level']

  containerized = kwargs['containerized']
  dry_run = kwargs['dry_run']
  __with_namespace_defaults(kwargs)

  app = __app_from_kwargs(kwargs)
  __validate_app(app)

  __apply_context_service_defaults(app.context_dir_path, kwargs)

  # Capture first-time CA state before host-side mkcert; CertificateAuthority.sign
  # creates CA files when missing and would otherwise skip the install prompt.
  first_time_ca = (
    not containerized
    and not dry_run
    and (
      not os.path.exists(app.ca_certs_dir_path)
      or not os.listdir(app.ca_certs_dir_path)
    )
  )

  # Always sign missing HTTPS certs (primary + aliases) on the host before up.
  # Reverse Docker .init also mkcerts, but published agent images can lag the
  # CLI templates; alias proxies need {alias}-joined.pem mounted from APP_DIR.
  if not dry_run:
    mkcert_services = __get_services(
      app, service=kwargs['service'], without_core=True, workflow=[kwargs['workflow_name']]
    )
    __services_mkcert(app, mkcert_services)

  # Determine which workflow command to use based on app configuration
  services = __get_services(
    app, service=kwargs['service'], workflow=[kwargs['workflow_name']]
  )
  workflow_namespace = WorkflowNamespace(app, kwargs['namespace'])
  script = __build_script(app, workflow_namespace=workflow_namespace, **kwargs)

  try:
    app_config = AppConfig(app.scaffold_namespace_path)

    if kwargs.get('copy_on_workflow_up'):
      app.denormalize_up(workflow_namespace, migrate=True)

    if app_config.runtime_local:
      # Use LocalWorkflowRunCommand for local execution
      workflow_command = LocalWorkflowRunCommand(
        app, 
        services=services, 
        script=script,
        workflow_namespace=workflow_namespace,
        **kwargs
      )
    else:
      # Use DockerWorkflowRunCommand for Docker execution
      workflow_command = DockerWorkflowRunCommand(
        app, 
        services=services, 
        script=script,
        workflow_namespace=workflow_namespace,
        **kwargs
      )

    if not containerized and not dry_run:
      if first_time_ca:
        # To improve FTUE, prompt install CA certificate for record workflow
        if workflow_command.workflow_template == WORKFLOW_RECORD_TYPE:
          # Install CA certs for record workflow
          __prompt_ca_cert_install(
            app,
            workflow_name=kwargs['workflow_name'],
            ca_certs_install_confirm=kwargs.get('ca_certs_install_confirm')
          )

      if app_config.runtime_docker:
        # To improve UX, prompt install hostnames for record and mock workflows
        # Because test workflow is complete containerized, we don't need to prompt to install hostnames in /etc/hosts
        # Entrypoint container will be within the container network
        if workflow_command.workflow_template != WORKFLOW_TEST_TYPE:
          __hostname_install_with_prompt(
            app,
            hostname_install_confirm=kwargs.get('hostname_install_confirm'),
            service=kwargs['service'],
            validate=True,
            workflow=[kwargs['workflow_name']],
          )

      options = {}

      if os.getcwd() != app.dir_path:
        options['app_dir_path'] = app.dir_path

      if kwargs['namespace'] != kwargs['workflow_name']:
        options['namespace'] = kwargs['namespace']

      options_str = ' '.join([f"--{key} {value}" for key, value in options.items()])
      if options_str:
        options_str = f" {options_str}"

      Logger.instance(LOG_ID).info(f"To view logs, run `stoobly-agent scaffold workflow tail{options_str} {kwargs['workflow_name']}`")
    
    # Execute the workflow
    command_args = { 'print_service_header': lambda service_name: __print_header(f"service {service_name}") }
    workflow_command.up(
      **command_args,
      **kwargs
    )

    # Persist shared options for dependent commands (down/tail/show).
    if not dry_run:
      save_workflow_namespace_options(
        workflow_namespace,
        prepare_workflow_namespace_options_for_save(app, kwargs),
      )
  finally:
    if script:
      script.close()

@workflow.command(
  help="Generate SSL certs for workflow service(s)"
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--ca-certs-dir-path', default=None, help='Path to ca certs directory used to sign SSL certs. Defaults to the app ca_certs dir (APP_DIR/.stoobly/ca_certs).')
@click.option('--certs-dir-path', help='Path to certs directory. Defaults to the app certs dir (APP_DIR/.stoobly/certs).')
@click.option('--containerized', is_flag=True, hidden=True, help='Set if run from within a container.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly data directory.')
@click.option('--service', multiple=True, help='Select specific services. Defaults to all.')
@click.argument('workflow_name')
def mkcert(**kwargs):
  app = App(kwargs['app_dir_path'], **kwargs)

  __validate_app(app)
  __apply_context_service_defaults(app.context_dir_path, kwargs)

  services = __get_services(
    app, service=kwargs['service'], without_core=True, workflow=[kwargs['workflow_name']]
  )
  __services_mkcert(app, services)

@workflow.command(
  help="DEPRECATED: --regular-proxy-mode supersedes this command"
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--containerized', is_flag=True, hidden=True, help='Set if run from within a container.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly data directory.')
@click.option('--service', multiple=True, help='Select specific services. Defaults to all.')
@click.argument('workflow_name')
def rewrite(**kwargs):
  app = App(kwargs['app_dir_path'], **kwargs)
  __validate_app(app)

  __apply_context_service_defaults(app.context_dir_path, kwargs)

  # DEPRECATED: --regular-proxy-mode supersedes this command
  # In the future, this command should instead used to apply scaffold.yml service rewrite rules
  #services = __get_services(
  #  app, service=kwargs['service'], without_core=True, workflow=[kwargs['workflow_name']]
  #)
  #__services_rewrite(app, services, kwargs['workflow_name'])

@workflow.command(
  'filter',
  help="Update filter rules to allow service URL(s)"
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--containerized', is_flag=True, hidden=True, help='Set if run from within a container.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly data directory.')
@click.option('--service', multiple=True, help='Select specific services. Defaults to all.')
@click.argument('workflow_name')
def _filter(**kwargs):
  app = App(kwargs['app_dir_path'], **kwargs)
  __validate_app(app)

  __apply_context_service_defaults(app.context_dir_path, kwargs)

  services = __get_services(
    app, service=kwargs['service'], without_core=True, workflow=[kwargs['workflow_name']]
  )
  __services_filter(app, services, kwargs['workflow_name'])

@workflow.command(
  help="Validate a scaffold workflow"
)
@click.option('--app-dir-path', default=None, help='Path to validate the app scaffold.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly data directory.')
@click.option('--namespace', callback=validate_namespace, help='Workflow namespace.')
@click.argument('workflow_name')
def validate(**kwargs):
  __with_namespace_defaults(kwargs)

  app = App(kwargs['app_dir_path'], **kwargs)
  __validate_app(app)

  workflow = Workflow(kwargs['workflow_name'], app)

  config = { **kwargs }
  config['service_name'] = 'build'

  try:
    command = WorkflowValidateCommand(app, **config)
    command.validate()
  except ScaffoldValidateException as sve:
    print(f"{bcolors.FAIL}\nFatal scaffold validation exception:{bcolors.ENDC}\n{sve}", file=sys.stderr)
    print("\nSee the scaffold workflow troubleshooting guide at: https://docs.stoobly.com/guides/how-to-integrate-e2e-testing/how-to-run-a-workflow/troubleshooting", file=sys.stderr)
    sys.exit(1)

  try:
    for service in workflow.services_ran:
      if service not in CORE_SERVICES_DOCKER:
        config['service_name'] = service
        command = ServiceWorkflowValidateCommand(app, **config)
        command.validate()
  except ScaffoldValidateException as sve:
    print(f"{bcolors.FAIL}\nFatal scaffold validation exception:{bcolors.ENDC}\n{sve}", file=sys.stderr)
    print("\nSee the scaffold workflow troubleshooting guide at: https://docs.stoobly.com/guides/how-to-integrate-e2e-testing/how-to-run-a-workflow/troubleshooting", file=sys.stderr)
    sys.exit(1)

  print(f"{bcolors.OKCYAN}✔ Done validating Stoobly scaffold and services, success!{bcolors.ENDC}")

@hostname.command(
  help="Update the system hosts file for all scaffold service hostnames"
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly data directory.')
@click.option('--hostname-install-confirm', default=None, type=click.Choice(['y', 'Y', 'n', 'N']), hidden=not is_docker_runtime, help='Confirm answer to hostname installation prompt.')
@click.option('--service', multiple=True, help='Select specific services. Defaults to all.')
@click.option('--validate', is_flag=True, help='Validate installation of hostnames.')
@click.option('--workflow', multiple=True, help='Specify services by workflow(s). Defaults to all.')
def install(**kwargs):
  app = App(kwargs['app_dir_path'], **kwargs)
  __apply_context_service_defaults(app.context_dir_path, kwargs)

  __hostname_install_with_prompt(
    app,
    hostname_install_confirm=kwargs.get('hostname_install_confirm'),
    service=kwargs['service'],
    validate=kwargs.get('validate'),
    workflow=kwargs['workflow'],
  )

@hostname.command(
  help="Delete from the system hosts file all scaffold service hostnames"
)
@click.option('--app-dir-path', default=None, help='Path to application directory.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly data directory.')
@click.option('--hostname-uninstall-confirm', default=None, type=click.Choice(['y', 'Y', 'n', 'N']), hidden=not is_docker_runtime, help='Confirm answer to hostname uninstall prompt.')
@click.option('--service', multiple=True, help='Select specific services. Defaults to all.')
@click.option('--validate', is_flag=True, help='Validate uninstallation of hostnames.')
@click.option('--workflow', multiple=True, help='Specify services by workflow(s). Defaults to all.')
def uninstall(**kwargs):
  app = App(kwargs['app_dir_path'], **kwargs)
  __apply_context_service_defaults(app.context_dir_path, kwargs)

  __hostname_uninstall_with_prompt(
    app,
    hostname_uninstall_confirm=kwargs.get('hostname_uninstall_confirm'),
    service=kwargs['service'],
    validate=kwargs.get('validate'),
    workflow=kwargs['workflow'],
  )

@scaffold.command(
  help="Describe scaffold configuration",
)
@click.option('--app-dir-path', default=None, help='Override app directory when context config is absent.')
@click.option('--context-dir-path', default=None, help='Path to Stoobly context directory.')
def describe(**kwargs):
  # Do not pass app_dir_path as App's positional path because that anchors context resolution to
  # the app dir instead of the cwd-discovered / --context-dir-path context.
  app = App(None, context_dir_path=kwargs.get('context_dir_path'))
  context_dir = os.path.abspath(app.context_dir_path)

  try:
    app_dir = resolve_app_dir_path(context_dir, kwargs.get('app_dir_path'))
  except ValueError as e:
    click.echo(f"Error: {e}", err=True)
    sys.exit(1)

  __print_scaffold_describe(context_dir, app_dir)

@scaffold.command(
  'create',
  help="Create a default .stoobly/scaffold.yml",
)
def scaffold_create():
  path = create_scaffold_yml()
  click.echo(f"Created {path}")
  click.echo("Review the file, then run: stoobly-agent scaffold apply")

@scaffold.command(
  help="Apply scaffold commands from a config file",
)
@click.option('--dry-run', default=False, is_flag=True, help='If set, runs validation and logs only.')
@click.option('--format', 'format', type=click.Choice(APPLY_FORMATS), default=YAML_FORMAT, show_default=True, help='Config file format.')
@click.argument(
  'path',
  type=click.Path(exists=True, file_okay=True, dir_okay=False),
  required=False,
  # Prefer APP/.stoobly/scaffold.yml (where create/update write). AppDataDir falls
  # back to the nearest context DataDir when no scaffold app has been created yet.
  default=lambda: AppDataDir.instance().scaffold_file_path,
)
@click.pass_context
def apply(ctx, path, format, dry_run):
  apply_config(ctx, scaffold, path, format, dry_run=dry_run)

scaffold.add_command(app)
scaffold.add_command(service)
scaffold.add_command(workflow)
scaffold.add_command(hostname)
scaffold.add_command(intercept)
scaffold.add_command(request)
scaffold.add_command(setting)

def __prompt_ca_cert_install(app: App, workflow_name: str, ca_certs_install_confirm: str = None):
  """Prompt user to install CA certificate for record workflow."""

  if ca_certs_install_confirm:
    confirm = ca_certs_install_confirm
  else:
    confirm = input(f"Installing CA certificate is required for {workflow_name}ing requests, continue? (y/N) ")

  if confirm == "y" or confirm == "Y":
    ca_cert_install(app.ca_certs_dir_path)
  else:
    print("You can install the CA certificate later by running: stoobly-agent ca-cert install")

def __build_script(app: App, mkdir: bool = True, workflow_namespace: WorkflowNamespace = None, **kwargs):
  script_path = kwargs['script_path']
  if not script_path:
    if workflow_namespace is None:
      workflow_namespace = WorkflowNamespace(app, kwargs.get('namespace') or kwargs['workflow_name'], mkdir=mkdir)
    script_path = workflow_namespace.run_script_path

  script_dir = os.path.dirname(script_path)
  if not os.path.exists(script_dir):
    if not mkdir:
      return None
    os.makedirs(script_dir, exist_ok=True)

  # Truncate
  with open(script_path, 'w'):
    pass

  return open(script_path, 'a')

def __maybe_save_scaffold_command(app: App, resource: str, action: str, kwargs: dict):
  if kwargs.get('apply'):
    return

  scaffold_path = save_scaffold_command(
    app.app_data_dir.scaffold_file_path,
    resource,
    action,
    kwargs,
  )
  echo_scaffold_yml_updated(scaffold_path)

def __applied_app_create_options(app: App, ctx: click.Context) -> dict:
  """Read app create options back from an applied app, skipping values the command rejects."""
  if not os.path.isdir(app.scaffold_namespace_path):
    return {}

  app_config = Config(app.scaffold_namespace_path).read() or {}
  plugins = app_config.get(APP_PLUGINS_ENV)
  socket_path = app_config.get(APP_DOCKER_SOCKET_PATH_ENV)
  values = {
    'docker_socket_path': os.path.join(app.app_dir_path, socket_path) if socket_path else None,
    'plugin': plugins.split(APP_PLUGINS_DELMITTER) if plugins else None,
    'proxy_mode': app_config.get(APP_PROXY_MODE_ENV),
    'proxy_port': app_config.get(APP_PROXY_PORT_ENV),
    'runtime': app_config.get(APP_RUNTIME_ENV),
    'ui_port': app_config.get(APP_UI_PORT_ENV),
  }

  options = {}
  for param in ctx.command.params:
    value = values.get(param.name)
    if not value:
      continue
    try:
      options[param.name] = param.type_cast_value(ctx, value)
    except click.BadParameter:
      continue
  return options

def __with_saved_app_create_options(kwargs: dict):
  """Fill options left at their default from the app's saved create step.

  Re-running app create (e.g. to switch --runtime) must not drop or reset what was saved
  before, and validation must see the options that will be saved (#964). Apps with no saved
  step are filled from their applied config instead (#1027).

  Returns the filled keys and where their values came from.
  """
  from click.core import ParameterSource

  if kwargs.get('apply'):
    return set(), None

  app = App(kwargs['app_dir_path'] or os.getcwd(), skip_find_app_dir=True)
  saved = saved_create_options(app.app_data_dir.scaffold_file_path, 'app', kwargs['app_name'])
  ctx = click.get_current_context()
  source = 'scaffold.yml'
  if not saved:
    saved = __applied_app_create_options(app, ctx)
    source = "the app's current config"
  filled = set()
  for key, value in saved.items():
    if key not in kwargs:
      continue
    if ctx.get_parameter_source(key) not in (ParameterSource.DEFAULT, ParameterSource.DEFAULT_MAP):
      continue
    kwargs[key] = tuple(value) if isinstance(value, list) else value
    filled.add(key)
  return filled, source

def __apply_context_service_defaults(context_dir_path, kwargs):
  if kwargs.get('service'):
    return

  context_services = get_context_services(context_dir_path)
  if context_services:
    kwargs['service'] = tuple(context_services)

def __with_workflow_namespace_option_defaults(app: App, kwargs, ctx=None, mkdir: bool = False):
  """Apply shared options saved in the workflow namespace, then rebuild App if paths changed."""
  workflow_namespace = WorkflowNamespace(app, kwargs['namespace'], mkdir=mkdir)
  if not os.path.exists(workflow_namespace.path):
    return app

  applied = apply_workflow_namespace_option_defaults(workflow_namespace, kwargs, ctx=ctx)
  if not applied:
    return app

  if 'app_dir_path' in applied or 'context_dir_path' in applied:
    app = __app_from_kwargs(kwargs)
    __validate_app(app)

  return app

def __get_services(app: App, **kwargs):
  selected_services = list(kwargs['service'])

  if not selected_services:
    selected_services = app.services
  else:
    # Only add core services that exist, local runtime has no gateway or stoobly_ui
    selected_services += [service for service in CORE_SERVICES_DOCKER if service in app.services]
    missing_services = [service for service in selected_services if service not in app.services]

    if missing_services:
      # Warn if an invalid service is provided
      Logger.instance(LOG_ID).warning(f"Service(s) {','.join(missing_services)} are not found")

    # Remove services that don't exist
      selected_services = list(set(selected_services) - set(missing_services))

  # If without_score is set, filter out CORE_SERVICES
  if kwargs.get('without_core'):
    selected_services = list(set(selected_services) - set(CORE_SERVICES_DOCKER))

  # If workflow is set, keep only services in the workflow
  if kwargs.get('workflow'):
    workflow_services = []
    for workflow_name in kwargs['workflow']:
      workflow = Workflow(workflow_name, app)
      workflow_services += workflow.services

    # Intersection
    selected_services = list(filter(lambda x: x in workflow_services, selected_services))

  services = list(set(selected_services))
  services.sort()

  return services

def __get_hostnames(app: App, **kwargs):
  """Get list of hostnames from services in the workflow.

  Uses the caller's resolved App so --context-dir-path is preserved (do not rebuild
  App from app_dir_path alone — that drops context and can fail App.valid).
  """
  __validate_app(app)

  services = __get_services(
    app, service=kwargs['service'], without_core=True, workflow=kwargs['workflow']
  )

  hostnames = []
  seen = set()
  for service_name in services:
    service = Service(service_name, app)
    __validate_service_dir(service.dir_path)

    service_config = ServiceConfig(service.dir_path)
    for hostname in service_config.hostnames:
      key = hostname.lower()
      if key in seen:
        continue
      seen.add(key)
      hostnames.append(hostname)

  return hostnames

def __hostname_install_with_prompt(
  app: App,
  workflow: tuple,
  service: tuple,
  hostname_install_confirm: str = None,
  validate: bool = False,
  hosts_file_path: str = '/etc/hosts',
):
  """Prompt user to install hostnames and install them if confirmed."""

  hostnames = __get_hostnames(app, service=service, workflow=workflow)

  if validate:
    # Check app_config.proxy_mode is reverse
    app_config = AppConfig(app.scaffold_namespace_path)

    if app_config.proxy_mode != PROXY_MODE_REVERSE:
      return

    hosts_file_manager = HostsFileManager(hosts_file_path=hosts_file_path)
    if hosts_file_manager.hostname_installed(hostnames):
      return

  hostname_install_confirm = hostname_install_confirm or os.environ.get('STOOBLY_HOSTNAME_INSTALL_CONFIRM')

  # Prompt confirm to install hostnames
  if hostname_install_confirm:
    confirm = hostname_install_confirm
  else:
    confirm = input(f"Do you want to install hostname(s) in {hosts_file_path}? (y/N) ")

  if confirm == "y" or confirm == "Y":
    __hostname_install(
      hosts_file_path=hosts_file_path,
      hostnames=hostnames,
    )

def __hostname_uninstall_with_prompt(
  app: App,
  workflow: tuple,
  service: tuple,
  hostname_uninstall_confirm: str = None,
  validate: bool = False,
  hosts_file_path: str = '/etc/hosts',
):
  """Prompt user to uninstall hostnames and uninstall them if confirmed."""

  hostnames = __get_hostnames(app, service=service, workflow=workflow)

  if validate:
    # Check app_config.proxy_mode is reverse
    app_config = AppConfig(app.scaffold_namespace_path)

    if app_config.proxy_mode != PROXY_MODE_REVERSE:
      return

    hosts_file_manager = HostsFileManager(hosts_file_path=hosts_file_path)
    if not hosts_file_manager.hostname_installed(hostnames):
      return

  hostname_uninstall_confirm = hostname_uninstall_confirm or os.environ.get('STOOBLY_HOSTNAME_UNINSTALL_CONFIRM')

  # Prompt confirm to uninstall hostnames
  if hostname_uninstall_confirm:
    confirm = hostname_uninstall_confirm
  else:
    confirm = input(f"Do you want to uninstall hostname(s) in {hosts_file_path}? (y/N) ")

  if confirm == "y" or confirm == "Y":
    __hostname_uninstall(
      hosts_file_path=hosts_file_path,
      hostnames=hostnames,
    )

def __prepare_temp_hosts(hosts_file_path: str) -> str:
  """Create a temp hosts file seeded from the destination, readable even if destination requires sudo."""
  import shutil
  import subprocess
  import tempfile

  tmp_dir = tempfile.gettempdir()
  temp_hosts_path = os.path.join(tmp_dir, f"stoobly-hosts-{os.getpid()}")

  # Seed temp hosts file with the current destination contents.
  if os.path.exists(hosts_file_path):
    try:
      shutil.copy2(hosts_file_path, temp_hosts_path)
    except PermissionError:
      # If we can't read the destination, fall back to `sudo cp` for just the read/copy.
      subprocess.run(["sudo", "cp", hosts_file_path, temp_hosts_path], check=True)
  else:
    open(temp_hosts_path, 'a').close()

  return temp_hosts_path

def __sudo_backup_and_replace(hosts_file_path: str, temp_hosts_path: str):
  """Backup destination (if /etc/hosts) and copy temp file into place via sudo."""
  import subprocess
  import tempfile
  import os

  if os.path.exists(hosts_file_path):
    # Backup hosts file
    backup_path = os.path.join(tempfile.gettempdir(), f"hosts.bak")
    is_readable = os.access(hosts_file_path, os.R_OK)
    if not is_readable:
      subprocess.run(["sudo", "cp", hosts_file_path, backup_path], check=True)
    else:
      subprocess.run(["cp", hosts_file_path, backup_path], check=True)

  # Replace destination from temp
  # Use sudo only when necessary: if destination is /etc/hosts or not writable
  dest_exists = os.path.exists(hosts_file_path)
  dest_dir = os.path.dirname(hosts_file_path) or "."
  is_writable = os.access(hosts_file_path, os.W_OK) if dest_exists else os.access(dest_dir, os.W_OK)

  if not is_writable:
    subprocess.run(["sudo", "cp", temp_hosts_path, hosts_file_path], check=True)
  else:
    subprocess.run(["cp", temp_hosts_path, hosts_file_path], check=True)

def __hostname_install(**kwargs):
  hostnames = kwargs.get('hostnames')
  if not hostnames:
    return

  hosts_file_path = os.path.abspath(kwargs.get('hosts_file_path') or '/etc/hosts')
  temp_hosts_path = __prepare_temp_hosts(hosts_file_path)
  try:
    # Apply changes to the temp file (not the destination).
    hosts_file_manager = HostsFileManager(hosts_file_path=temp_hosts_path)
    hosts_file_manager.install_hostnames(hostnames)
    # Backup (if needed) and replace destination from temp
    __sudo_backup_and_replace(hosts_file_path, temp_hosts_path)
  finally:
    try:
      if os.path.exists(temp_hosts_path):
        os.remove(temp_hosts_path)
    except OSError:
      pass

def __hostname_uninstall(**kwargs):
  hostnames = kwargs.get('hostnames')
  if not hostnames:
    return

  hosts_file_path = os.path.abspath(kwargs.get('hosts_file_path') or '/etc/hosts')
  temp_hosts_path = __prepare_temp_hosts(hosts_file_path)
  try:
    # Apply changes to the temp file (not the destination).
    hosts_file_manager = HostsFileManager(hosts_file_path=temp_hosts_path)
    hosts_file_manager.uninstall_hostnames(hostnames)
    # Backup (if needed) and replace destination from temp
    __sudo_backup_and_replace(hosts_file_path, temp_hosts_path)
  finally:
    try:
      if os.path.exists(temp_hosts_path):
        os.remove(temp_hosts_path)
    except OSError:
      pass

def __print_header(text: str):
  Logger.instance(LOG_ID).info(f"{bcolors.OKBLUE}{text}{bcolors.ENDC}")

def __scaffold_build(app, **kwargs):
  command = ServiceCreateCommand(app, **kwargs)

  command.build()

def __scaffold_delete(app, **kwargs):
  command = ServiceDeleteCommand(app, **kwargs)

  command.delete()

def __services_mkcert(app: App, services):
  for service_name in services:
    service = Service(service_name, app)
    __validate_service_dir(service.dir_path)

    service_config = ServiceConfig(service.dir_path)
    https_hostnames = service_config.https_hostnames()
    if not https_hostnames:
      continue

    ca = CertificateAuthority(app.ca_certs_dir_path)
    for hostname in https_hostnames:
      if not ca.signed(hostname, app.certs_dir_path):
        Logger.instance(LOG_ID).info(f"Creating cert for {hostname}")
        ca.sign(hostname, app.certs_dir_path)

def __services_rewrite(app: App, services, workflow_name: str):
  for service_name in services:
    service = Service(service_name, app)
    __validate_service_dir(service.dir_path)

    workflow_dir_path = service.workflow_dir_path(workflow_name)
    workflow_config = WorkflowConfig(workflow_dir_path)
    workflow_template = workflow_config.template or workflow_name

    # Skip rewrite for docker runtime local services in test workflows
    # In such a case, UPSTREAM_HOSTNAME will be set to host.docker.internal
    service_config = ServiceConfig(service.dir_path)
    if (
      workflow_template == WORKFLOW_TEST_TYPE and
      service_config.local and
      service_config.app_config.runtime == RUNTIME_DOCKER
    ):
      continue

    apply_upstream_url_rewrite(service_config)

def __services_filter(app: App, services, workflow_name: str):
  # Filter rules belong on the context the proxy mounts, not cwd/app by accident.
  settings = Settings.instance(app.context_dir_path)
  project_key = ProjectKey(settings.proxy.intercept.project_key)
  project_id = project_key.id
  filter_rules = settings.proxy.filter.filter_rules(project_id)

  for service_name in services:
    service = Service(service_name, app)
    __validate_service_dir(service.dir_path)

    workflow_dir_path = service.workflow_dir_path(workflow_name)
    workflow_config = WorkflowConfig(workflow_dir_path)
    workflow_template = workflow_config.template or workflow_name
    # For custom workflows, template is set using the --template option
    filter_mode = workflow_template_to_filter_mode(workflow_template)

    service_config = ServiceConfig(service.dir_path)
    for origin in service_config.origins:
      new_rule = build_include_filter_rule_for_service_url(
        service_url=origin,
        filter_mode=filter_mode,
        methods=HTTP_METHODS,
      )
      upsert_filter_rule(filter_rules=filter_rules, new_rule=new_rule)

  settings.proxy.filter.set_filter_rules(project_id, filter_rules)
  settings.commit()

def __default_port(port, scheme) -> int:
  """Return the port of a primary service host which may not specify one."""
  if port is not None:
    return port
  return 80 if (scheme or 'https').lower() == 'http' else 443

def __redundant_extra_hosts(service_config: ServiceConfig, extra_hosts: list) -> dict:
  """Find the redundant extra hosts under the service's current primary host."""
  if not extra_hosts or not service_config.hostname:
    return {}

  return find_redundant_extra_hosts(
    extra_hosts,
    format_primary_host_port(
      service_config.hostname, service_config.port, service_config.scheme
    ),
    __default_port(service_config.port, service_config.scheme),
  )

def __validate_service_extra_hosts(
  kwargs, service_config: ServiceConfig = None, saved: bool = False
):
  """Require a primary hostname and reject extra-hosts equal to the primary host.

  Args:
    kwargs: Click command kwargs (uses ``extra_host``, ``hostname``, ``scheme``,
      ``port``).
    service_config: When updating, the service config after primary field mutations.
    saved: The extra hosts come from a file rather than the command line, so
      redundant ones are removed from ``kwargs['extra_host']`` with a warning
      instead of rejected.
  """
  extra_hosts = kwargs.get('extra_host') or ()
  if not extra_hosts:
    return

  hostname = kwargs.get('hostname')
  if not hostname and service_config is not None:
    hostname = service_config.hostname

  if not hostname:
    print(
      "Error: --extra-host requires a primary --hostname.",
      file=sys.stderr,
    )
    sys.exit(1)

  if service_config is not None:
    scheme = service_config.scheme
    port = service_config.port
    hostname = service_config.hostname or hostname
  else:
    scheme = kwargs.get('scheme') or 'https'
    port = kwargs.get('port')

  primary_host = format_primary_host_port(hostname, port, scheme)

  # Compare by effective host:port. An extra-host without a port inherits the
  # primary port, so 'api.example.com' and 'api.example.com:443' are the same.
  default_port = __default_port(port, scheme)
  if saved:
    redundant = find_redundant_extra_hosts(extra_hosts, primary_host, default_port)
    extra_hosts = drop_extra_hosts(extra_hosts, redundant)
    kwargs['extra_host'] = extra_hosts

  primary_key = effective_host_port(primary_host, default_port)
  for extra_host in extra_hosts:
    if effective_host_port(extra_host, default_port) == primary_key:
      print(
        f"Error: extra-host '{extra_host}' matches the primary service host.",
        file=sys.stderr,
      )
      sys.exit(1)

  # HTTPS IP extra-hosts share one Traefik HostSNI(`*`) catch-all per listen port
  # (TLS to an IP typically sends no SNI). Reject extras on the same port.
  if (scheme or '').lower() == 'https':
    import ipaddress
    from urllib.parse import urlparse as _urlparse

    def _is_ip_host(host: str) -> bool:
      if not host:
        return False
      try:
        ipaddress.ip_address(host)
        return True
      except ValueError:
        return False

    def _listen_port(host_port: str, default_port) -> int:
      parsed = _urlparse(f'//{host_port}')
      if parsed.port is not None:
        return parsed.port
      if default_port is not None:
        return int(default_port)
      return 443

    primary_port = port if port is not None else 443
    occupied = {}
    if _is_ip_host(hostname):
      occupied[_listen_port(primary_host, primary_port)] = primary_host

    for extra_host in extra_hosts:
      host = _urlparse(f'//{extra_host}').hostname or ''
      if not _is_ip_host(host):
        continue
      listen_port = _listen_port(extra_host, primary_port)
      prior = occupied.get(listen_port)
      if prior is not None:
        print(
          (
            f"Error: HTTPS IP extra-hosts '{prior}' and '{extra_host}' cannot "
            f"share listen port {listen_port} (TLS has no SNI to demux them)."
          ),
          file=sys.stderr,
        )
        sys.exit(1)
      occupied[listen_port] = extra_host

  # Runs after the HTTPS IP check so that case keeps its more specific message.
  seen = set()
  for extra_host in extra_hosts:
    key = effective_host_port(extra_host, default_port)
    if key in seen:
      print(
        f"Error: duplicate extra-host '{extra_host}' after normalization.",
        file=sys.stderr,
      )
      sys.exit(1)
    seen.add(key)

def __validate_service_dir(service_dir_path):
  if not os.path.exists(service_dir_path):
    print(f"Error: '{service_dir_path}' does not exist, please scaffold this service", file=sys.stderr)
    sys.exit(1)

def __with_namespace_defaults(kwargs):
  if not kwargs.get('namespace'):
    kwargs['namespace'] = kwargs.get('workflow_name')

def __workflow_create(app, **kwargs):
  command = WorkflowCreateCommand(app, **kwargs)

  service_config = command.service_config
  workflow_decorators = get_workflow_decorators(kwargs['template'], service_config)

  command.build(
    template=kwargs['template'],
    workflow_decorators=workflow_decorators
  )

def __with_workflow_namespace(app: App, namespace: str):
  workflow_namespace = WorkflowNamespace(app, namespace)
  workflow_namespace.copy_dotenv()
  return workflow_namespace

def __is_docker_workflow_running(namespace: str) -> bool:
  """Check if any containers are running for this workflow namespace."""
  import docker
  from docker import errors as docker_errors

  docker_client = None
  try:
    docker_client = docker.from_env()
    # Filter containers by compose project name (namespace)
    containers = docker_client.containers.list(
      filters={'label': f'com.docker.compose.project={namespace}'}
    )
    # Check if any are running
    return any(c.status == 'running' for c in containers)
  except docker_errors.DockerException:
    return False  # Docker not available or error
  finally:
    if docker_client:
      docker_client.close()

def __find_running_workflows(app: App, app_config: AppConfig):
  """Scan for running workflows and return their info."""
  found_workflows = []
  tmp_dir_path = app.app_data_dir.tmp_dir_path

  if not os.path.exists(tmp_dir_path):
    return found_workflows

  # Determine file extension based on runtime
  if app_config.runtime_local:
    file_extension = '.pid'
  else:
    file_extension = '.timestamp'

  # Scan tmp directory for workflow status files
  try:
    folders = os.listdir(tmp_dir_path)
  except PermissionError:
    return found_workflows

  for folder in folders:
    folder_path = os.path.join(tmp_dir_path, folder)

    if not os.path.isdir(folder_path):
      continue

    try:
      files = os.listdir(folder_path)
    except PermissionError:
      continue

    for file in files:
      if not file.endswith(file_extension):
        continue

      file_path = os.path.join(folder_path, file)
      workflow_name = file.removesuffix(file_extension)
      context_dir_path = __saved_context_dir_path(app, folder)

      # For local runtime, verify process is running
      if app_config.runtime_local:
        try:
          with open(file_path, 'r') as f:
            pid = int(f.read().strip())
          # Check if process is running (signal 0 doesn't kill)
          os.kill(pid, 0)
          found_workflows.append({
            'workflow_name': workflow_name,
            'namespace': folder,
            'file_path': file_path,
            'pid': pid,
            'context_dir_path': context_dir_path,
          })
        except (OSError, ProcessLookupError, ValueError):
          continue
      else:
        # For Docker runtime, verify containers are running
        if not __is_docker_workflow_running(folder):
          continue
        found_workflows.append({
          'workflow_name': workflow_name,
          'namespace': folder,
          'file_path': file_path,
          'context_dir_path': context_dir_path,
        })

  return found_workflows

def __saved_context_dir_path(app: App, namespace: str):
  """Context dir saved by the last real (non --dry-run) workflow up in the namespace options.yml.

  None if it wasn't saved or can't be read. A workflow started from a --dry-run script doesn't
  update options.yml, so it reports the previous up's context, if any.
  """
  saved = read_workflow_namespace_options(WorkflowNamespace(app, namespace, mkdir=False))
  return resolve_context_dir_path(saved.get('app_dir_path'), saved.get('context_dir_path'))

def __workflow_status_row(workflow_info: dict, app_config: AppConfig) -> dict:
  """Build a machine-readable row for a running workflow."""
  row = {
    'name': workflow_info['workflow_name'],
    'namespace': workflow_info['namespace'],
  }

  if app_config.runtime_local:
    row['runtime'] = 'local'
    row['pid'] = workflow_info['pid']
  else:
    row['runtime'] = 'docker'
    try:
      with open(workflow_info['file_path'], 'r') as f:
        timestamp = float(f.read().strip())
      row['started'] = datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()
    except (IOError, ValueError):
      row['started'] = None

  row['context'] = workflow_info.get('context_dir_path')

  return row

def __print_workflow_status(workflow_info: dict, app: App, app_config: AppConfig, verbose: bool):
  """Print status for a single workflow."""
  workflow_name = workflow_info['workflow_name']
  namespace = workflow_info['namespace']

  # Header bar
  header = f"  Workflow: {workflow_name}"
  bar = "═" * 45
  click.echo(bar)
  click.echo(header)
  click.echo(bar)

  # Status with green color for "running"
  status_value = click.style("running", fg="green")

  # Aligned key-value pairs
  click.echo(f"  {'Status':<12}{status_value}")
  click.echo(f"  {'Namespace':<12}{namespace}")
  click.echo(f"  {'Context':<12}{workflow_info.get('context_dir_path') or 'unknown'}")

  if app_config.runtime_local:
    click.echo(f"  {'Runtime':<12}local")
    click.echo(f"  {'PID':<12}{workflow_info['pid']}")
  else:
    # Read timestamp for Docker runtime
    # Same UTC ISO-8601 value as the table and JSON output
    started = __workflow_status_row(workflow_info, app_config)['started'] or "unknown"
    click.echo(f"  {'Runtime':<12}docker")
    click.echo(f"  {'Started':<12}{started}")

  if verbose:
    __show_workflow_services(workflow_name, app)

def __show_workflow_services(workflow_name: str, app: App):
  """Show services for a workflow."""
  services = __get_services(app, service=(), without_core=True, workflow=(workflow_name,))

  if services:
    click.echo()
    click.echo("Services")
    click.echo("─" * 45)
    rows = []
    for service_name in services:
      service = Service(service_name, app)
      if not os.path.exists(service.dir_path):
        continue
      config = ServiceConfig(service.dir_path)
      rows.append({
        'name': service_name,
        **config.to_dict()
      })

    print_services(rows)

def __context_config_file_path(context_dir_path: str) -> str:
  return os.path.join(context_dir_path, DATA_DIR_NAME, CONFIG_FILE)

def __app_config_file_path(app_dir_path: str) -> str:
  return os.path.join(app_dir_path, DATA_DIR_NAME, SERVICES_NAMESPACE, CONFIG_FILE)

def __read_config_file(path: str) -> dict:
  if not os.path.exists(path):
    return None

  config = Config(os.path.dirname(path), file_name=os.path.basename(path)).read()
  return config or {}

def __path_relative_to_cwd(path: str, base_dir: str) -> str:
  """Resolve ``path`` against ``base_dir``, then return it relative to cwd."""
  return os.path.relpath(
    os.path.abspath(os.path.join(os.path.abspath(base_dir), path)),
    os.getcwd(),
  )

def __relativize_scaffold_paths(config: dict, base_dir: str) -> dict:
  """Rewrite scaffold path fields so they are relative to cwd.

  ``scaffold.app_dir_path`` and ``scaffold.context_dir_paths`` are stored
  relative to ``base_dir`` (the config's owning directory); resolve each
  against that base, then express relative to the current working directory.
  """
  if not config:
    return config

  result = dict(config)
  scaffold = result.get('scaffold')
  if not isinstance(scaffold, dict):
    return result

  updated = dict(scaffold)

  app_dir_path = scaffold.get('app_dir_path')
  if isinstance(app_dir_path, str) and app_dir_path:
    updated['app_dir_path'] = __path_relative_to_cwd(app_dir_path, base_dir)

  context_dir_paths = scaffold.get('context_dir_paths')
  if isinstance(context_dir_paths, list):
    updated['context_dir_paths'] = [
      __path_relative_to_cwd(path, base_dir)
      for path in context_dir_paths
    ]

  result['scaffold'] = updated
  return result

def __build_scaffold_describe_output(context_dir: str, app_dir: str) -> dict:
  context_config_path = __context_config_file_path(context_dir)
  app_services_config_path = __app_config_file_path(app_dir)
  app_scaffold_config_path = __context_config_file_path(app_dir)
  context_config = __read_config_file(context_config_path)
  app_services_config = __read_config_file(app_services_config_path) or {}
  app_scaffold_config = __read_config_file(app_scaffold_config_path) or {}

  app_config = __relativize_scaffold_paths(
    {**app_services_config, **app_scaffold_config},
    app_dir,
  )

  output = {
    'context_dir_path': context_dir,
    'app_dir_path': app_dir,
    'app_config': app_config,
  }

  if context_config is not None:
    output['context_config'] = __relativize_scaffold_paths(context_config, context_dir)

  return output

def __print_scaffold_describe(context_dir: str, app_dir: str):
  output = __build_scaffold_describe_output(context_dir, app_dir)
  click.echo(json.dumps(output, indent=2, sort_keys=True))
