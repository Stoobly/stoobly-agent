import os
import re

from typing import List, Callable

from stoobly_agent.app.cli.scaffold.app_config import AppConfig
from stoobly_agent.app.cli.scaffold.workflow_run_command import WorkflowRunCommand


def _origin_match_pattern(origin: str) -> str:
  """Escape an origin so origin_matches treats it as a literal under re.fullmatch."""
  return re.escape(origin)


def iter_commands(
  commands: List[WorkflowRunCommand],
  handle_before_entrypoint: Callable = None,
  handle_command: Callable = None,
  containerized: bool = False
):
  """
  Iterate through commands and process them.
  
  Args:
    commands: List of command objects to process
    handle_before_entrypoint: Optional callback invoked once before the entrypoint
                              (on the second-to-last command). Receives
                              (lifecycle_hooks_paths, openapi_specification_paths,
                              proxy_regular_upstreams, public_directory_paths,
                              response_fixtures_paths). ``proxy_regular_upstreams``
                              is populated only for ``--local`` services.
    handle_command: Optional callback invoked for each command. Receives (command).
    containerized: Whether to compute relative paths for containerized runs.
  """
  lifecycle_hooks_paths = []
  openapi_specification_paths = []
  # Forward emits --proxy-regular-upstream only for --local, so public hosts
  # reach host.docker.internal/localhost on the same listen port (e.g.
  # local.stoobly.com:81 -> host.docker.internal:81). Non-local forward keeps
  # the client request host (aliases share intercept bindings only).
  proxy_regular_upstreams = []
  public_directory_paths = []
  response_fixtures_paths = []

  for command in commands:
    url = command.service_config.url
    service_config = command.service_config
    origins = _service_origins(service_config, url)

    if _is_local_upstream(service_config):
      upstream_hostname = service_config.upstream_hostname
      upstream_port = service_config.upstream_port
      upstream_scheme = service_config.upstream_scheme
      for hostname, port, scheme in _service_host_port_pairs(service_config):
        if (
          hostname != upstream_hostname or
          port != upstream_port or
          scheme != upstream_scheme
        ):
          # Keep the public listen port; do not collapse :81 to upstream_port.
          proxy_regular_upstreams.append('--proxy-regular-upstream')
          proxy_regular_upstreams.append(
            f"{hostname}:{port}={upstream_scheme}://{upstream_hostname}:{port}"
          )

    if origins:
      if os.path.exists(command.public_dir_path):
        if containerized:
          # denormalized paths are mounted as volumes in the container as normalized paths
          # Since this is containerized, use the normalized path 
          public_dir_path = os.path.relpath(
            command.normalize_path(command.public_dir_path),
            command.normalize_path(command.app.app_dir_path)
          )
        else:
          public_dir_path = command.public_dir_path

        for origin in origins:
          public_directory_paths.append('--public-dir-path')
          public_directory_paths.append(
            f"{public_dir_path}:{_origin_match_pattern(origin)}"
          )

      if os.path.exists(command.response_fixtures_path):
        if containerized:
          response_fixtures_path = os.path.relpath(
            command.normalize_path(command.response_fixtures_path),
            command.normalize_path(command.app.app_dir_path)
          )
        else:
          response_fixtures_path = command.response_fixtures_path

        for origin in origins:
          response_fixtures_paths.append('--response-fixtures-path')
          response_fixtures_paths.append(
            f"{response_fixtures_path}:{_origin_match_pattern(origin)}"
          )

      openapi_specification_path = command.openapi_specification_path
      if openapi_specification_path and os.path.exists(openapi_specification_path):
        if containerized:
          openapi_specification_path = os.path.relpath(
            command.normalize_path(openapi_specification_path),
            command.normalize_path(command.app.app_dir_path)
          )

        for origin in origins:
          openapi_specification_paths.append('--openapi-specification-path')
          openapi_specification_paths.append(
            f"{openapi_specification_path}:{_origin_match_pattern(origin)}"
          )

      # Resolve lifecycle hooks script path from command property
      lifecycle_hooks_path = command.lifecycle_hooks_path
      if os.path.exists(lifecycle_hooks_path):
        if containerized:
          relative_hooks_path = os.path.relpath(
            command.normalize_path(lifecycle_hooks_path),
            command.normalize_path(command.app.app_dir_path)
          )
        else:
          relative_hooks_path = lifecycle_hooks_path

        for origin in origins:
          lifecycle_hooks_paths.append('--lifecycle-hooks-path')
          lifecycle_hooks_paths.append(
            f"{relative_hooks_path}:{_origin_match_pattern(origin)}"
          )

  for command in commands:
    if handle_command:
      handle_command(command)
    
    # If second from last command, run up_command i.e. right before entrypoint
    if len(commands) >= 2 and command == commands[-2]:
      if handle_before_entrypoint:
        handle_before_entrypoint(
          lifecycle_hooks_paths,
          openapi_specification_paths,
          proxy_regular_upstreams,
          public_directory_paths,
          response_fixtures_paths,
        )

def _service_origins(service_config, url: str) -> List[str]:
  """Primary + alias origins; tolerate mocks without an origins property."""
  origins = getattr(service_config, 'origins', None)
  if isinstance(origins, (list, tuple)):
    return [origin for origin in origins if origin]
  return [url] if url else []

def _is_local_upstream(service_config) -> bool:
  """True when the service uses --local upstream (host.docker.internal/localhost)."""
  if getattr(service_config, 'local', None) is True:
    return True
  upstream = getattr(service_config, 'upstream_hostname', None) or ''
  return upstream in ('host.docker.internal', 'localhost')

def _service_host_port_pairs(service_config) -> List[tuple]:
  """(hostname, port, scheme) for primary and aliases; tolerate mocks."""
  pairs_fn = getattr(service_config, 'origin_host_port_pairs', None)
  if callable(pairs_fn):
    pairs = pairs_fn()
    if isinstance(pairs, list):
      return pairs

  hostname = getattr(service_config, 'hostname', None)
  if not hostname:
    return []
  return [(
    hostname,
    getattr(service_config, 'port', None),
    getattr(service_config, 'scheme', None),
  )]

def run_options(app_config: AppConfig, **extra_options):
  """
  Base run options for forward proxy mode for local and docker runtimes.

  Args:
    app_config: AppConfig object
    extra_options: Extra options to add to the run options

  Returns:
    List of run options
  """
  options = []

  # Add log level if provided
  if extra_options.get('log_level'):
    options.extend(['--log-level', extra_options['log_level']])
  
  options.extend(['--proxy-port', f"{app_config.proxy_port}"])
  options.extend(['--ui-port', f"{app_config.ui_port}"])
  options.extend(['--request-log-enable'])
  options.extend(['--settings-watch'])
  options.extend(['--ssl-insecure']) # For local self-signed HTTPS services, insecure SSL/TLS certificates are allowed

  if extra_options.get('proxy_regular_upstreams'):
    options.extend(extra_options['proxy_regular_upstreams'])

  if extra_options.get('public_directory_paths'):
    options.extend(extra_options['public_directory_paths'])

  if extra_options.get('response_fixtures_paths'):
    options.extend(extra_options['response_fixtures_paths'])

  if extra_options.get('openapi_specification_paths'):
    options.extend(extra_options['openapi_specification_paths'])

  if extra_options.get('lifecycle_hooks_paths'):
    options.extend(extra_options['lifecycle_hooks_paths'])

  return options
