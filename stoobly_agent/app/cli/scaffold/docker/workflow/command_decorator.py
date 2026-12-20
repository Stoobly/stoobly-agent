import os

from ...constants import (
  SERVICE_HOSTNAME, SERVICE_PORT, SERVICE_UPSTREAM_HOSTNAME,
  SERVICE_UPSTREAM_PORT, SERVICE_UPSTREAM_SCHEME, STOOBLY_CERTS_DIR,
)
from ...local.workflow.builder import WorkflowBuilder

class CommandDecorator():

  def __init__(self, workflow_builder: WorkflowBuilder):
    self.__workflow_builder = workflow_builder

  @property
  def workflow_builder(self):
    return self.__workflow_builder

  @property
  def proxy_mode(self):
    config = self.workflow_builder.config

    if config.upstream_hostname == 'host.docker.internal':
      return f"upstream:{SERVICE_UPSTREAM_SCHEME}://{SERVICE_UPSTREAM_HOSTNAME}:{SERVICE_UPSTREAM_PORT}"

    if config.hostname != config.upstream_hostname or config.scheme != config.upstream_scheme or config.port != config.upstream_port:
      return f"reverse:{SERVICE_UPSTREAM_SCHEME}://{SERVICE_UPSTREAM_HOSTNAME}:{SERVICE_UPSTREAM_PORT}"

    return 'regular'

  @property
  def alias_proxy_mode(self):
    """Proxy mode for alias listeners.

    Alias hostnames are never the configured upstream, so always reverse (or
    upstream for host.docker.internal) rather than inheriting primary ``regular``.
    """
    config = self.workflow_builder.config

    if config.upstream_hostname == 'host.docker.internal':
      return f"upstream:{SERVICE_UPSTREAM_SCHEME}://{SERVICE_UPSTREAM_HOSTNAME}:{SERVICE_UPSTREAM_PORT}"

    return f"reverse:{SERVICE_UPSTREAM_SCHEME}://{SERVICE_UPSTREAM_HOSTNAME}:{SERVICE_UPSTREAM_PORT}"

  def apply_proxy_command(self, command):
    """Attach ``command`` to the primary proxy; bake concrete args for aliases.

    Compose interpolates ``${SERVICE_HOSTNAME}`` / ``${SERVICE_PORT}`` from the
    project ``.env`` (primary values). Alias containers need concrete
    ``--proxy-port``, ``--certs``, and reverse ``--proxy-mode``.
    """
    services = self.workflow_builder.services
    primary = self.workflow_builder.proxy
    proxy_service = services.get(primary) or {}
    services[primary] = {
      **proxy_service,
      'command': list(command),
    }
    self.apply_alias_proxy_commands(command)

  def apply_alias_proxy_commands(self, command):
    """Set per-alias proxy commands with concrete hostname/port and reverse mode."""
    services = self.workflow_builder.services
    targets = self.workflow_builder.config.alias_proxy_targets()
    names = getattr(self.workflow_builder, 'proxy_aliases', None) or []

    for (hostname, port, _service_id, _slug, port_inherited), name in zip(
      targets, names
    ):
      proxy_service = services.get(name) or {}
      services[name] = {
        **proxy_service,
        'command': self.command_for_alias(
          command, hostname, port, port_inherited=port_inherited
        ),
      }

  def command_for_alias(
    self, command, hostname: str, port: int, port_inherited: bool = False
  ):
    """Return a copy of ``command`` with alias hostname/port and reverse mode.

    Args:
      command: Primary proxy command list.
      hostname: Alias hostname for ``--certs``.
      port: Resolved alias listen port.
      port_inherited: When True, use ``${SERVICE_PORT}`` so primary port updates
        from ``.env`` apply without rebuilding compose.
    """
    proxy_port = SERVICE_PORT if port_inherited else str(port)
    result = []
    i = 0
    while i < len(command):
      arg = command[i]
      if arg == '--proxy-mode' and i + 1 < len(command):
        result.extend(['--proxy-mode', self.alias_proxy_mode])
        i += 2
        continue
      if arg == '--proxy-port' and i + 1 < len(command):
        result.extend(['--proxy-port', proxy_port])
        i += 2
        continue
      if arg == '--certs' and i + 1 < len(command):
        result.extend([
          '--certs',
          os.path.join(STOOBLY_CERTS_DIR, f"{hostname}-joined.pem"),
        ])
        i += 2
        continue
      result.append(arg)
      i += 1
    return result

  def https_certs_for_proxy(self):
    """Return ``--certs`` args for the primary container's ``${SERVICE_HOSTNAME}``.

    Alias proxy commands replace this path with a concrete hostname via
    ``command_for_alias``.
    """
    config = self.workflow_builder.config
    if config.scheme != 'https':
      return []
    return [
      '--certs',
      os.path.join(STOOBLY_CERTS_DIR, f"{SERVICE_HOSTNAME}-joined.pem"),
    ]
