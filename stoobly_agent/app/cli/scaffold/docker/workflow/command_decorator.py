import ipaddress
import os

from ...constants import (
  SERVICE_HOSTNAME, SERVICE_PORT, SERVICE_UPSTREAM_HOSTNAME,
  SERVICE_UPSTREAM_PORT, SERVICE_UPSTREAM_SCHEME, STOOBLY_CERTS_DIR,
  WORKFLOW_CONTAINER_PROXY_ALIAS_TEMPLATE,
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
      # --local: keep the public listen port (not SERVICE_UPSTREAM_PORT).
      return (
        f"upstream:{SERVICE_UPSTREAM_SCHEME}://"
        f"{SERVICE_UPSTREAM_HOSTNAME}:{SERVICE_PORT}"
      )

    if config.hostname != config.upstream_hostname or config.scheme != config.upstream_scheme or config.port != config.upstream_port:
      return f"reverse:{SERVICE_UPSTREAM_SCHEME}://{SERVICE_UPSTREAM_HOSTNAME}:{SERVICE_UPSTREAM_PORT}"

    return 'regular'

  def alias_proxy_mode(
    self, hostname: str, port, port_inherited: bool = False
  ) -> str:
    """Proxy mode for alias listeners.

    Alias containers always use reverse/upstream rather than inheriting primary
    ``regular``. Non-local aliases reverse to the **alias** origin itself (not
    the service upstream). For ``--local``, outbound is
    ``host.docker.internal`` on the alias listen port.
    """
    config = self.workflow_builder.config
    dest_port = SERVICE_PORT if port_inherited else str(port)

    if config.upstream_hostname == 'host.docker.internal':
      return (
        f"upstream:{SERVICE_UPSTREAM_SCHEME}://"
        f"{SERVICE_UPSTREAM_HOSTNAME}:{dest_port}"
      )

    scheme = config.scheme or config.upstream_scheme or 'http'
    host = self._bracket_ipv6_hostname(hostname)
    return f"reverse:{scheme}://{host}:{dest_port}"

  @staticmethod
  def _bracket_ipv6_hostname(hostname: str) -> str:
    """Return ``hostname`` with brackets when it is an unbracketed IPv6 literal."""
    if not hostname or hostname.startswith('['):
      return hostname
    try:
      if ipaddress.ip_address(hostname).version == 6:
        return f"[{hostname}]"
    except ValueError:
      pass
    return hostname

  def proxy_regular_upstream_args(
    self,
    hostname: str,
    port,
    left_side: str = None,
    destination_port=None,
  ) -> list:
    """Return ``--proxy-regular-upstream`` args when public host differs from upstream.

    Destination host/scheme use ``${SERVICE_UPSTREAM_*}`` so ``workflow up``
    .env refresh (including ``host.docker.internal`` for ``--local``) applies
    without rebuilding compose. ``destination_port`` defaults to
    ``SERVICE_UPSTREAM_PORT`` for non-local; ``--local`` passes the listen port
    so that port is maintained. ``left_side`` overrides the ``host:port`` match
    key when the primary should track ``${SERVICE_HOSTNAME}:${SERVICE_PORT}``.
    """
    config = self.workflow_builder.config
    if not hostname or port is None:
      return []

    upstream_hostname = config.upstream_hostname
    upstream_port = config.upstream_port
    upstream_scheme = config.upstream_scheme
    if not upstream_hostname or upstream_port is None or not upstream_scheme:
      return []

    try:
      public_port = int(port)
    except (TypeError, ValueError):
      return []

    if (
      hostname == upstream_hostname
      and public_port == int(upstream_port)
      and (config.scheme or upstream_scheme) == upstream_scheme
    ):
      return []

    match_key = left_side or f"{hostname}:{public_port}"
    dest_port = (
      SERVICE_UPSTREAM_PORT if destination_port is None else destination_port
    )
    return [
      '--proxy-regular-upstream',
      (
        f"{match_key}="
        f"{SERVICE_UPSTREAM_SCHEME}://{SERVICE_UPSTREAM_HOSTNAME}:{dest_port}"
      ),
    ]

  def apply_proxy_command(self, command):
    """Attach ``command`` to the primary proxy; bake concrete args for aliases.

    Compose interpolates ``${SERVICE_HOSTNAME}`` / ``${SERVICE_PORT}`` from the
    project ``.env`` (primary values). Alias containers need concrete
    ``--proxy-port``, ``--certs``, and reverse ``--proxy-mode``.
    """
    services = self.workflow_builder.services
    primary = self.workflow_builder.proxy
    proxy_service = services.get(primary) or {}
    primary_command = list(command)
    config = self.workflow_builder.config
    destination_port = (
      SERVICE_PORT
      if config.upstream_hostname == 'host.docker.internal'
      else None
    )
    primary_command.extend(
      self.proxy_regular_upstream_args(
        config.hostname,
        config.port,
        left_side=f"{SERVICE_HOSTNAME}:{SERVICE_PORT}",
        destination_port=destination_port,
      )
    )
    services[primary] = {
      **proxy_service,
      'command': primary_command,
    }
    self.apply_alias_proxy_commands(command)

  def apply_alias_proxy_commands(self, command):
    """Set per-alias proxy commands with concrete hostname/port and reverse mode."""
    services = self.workflow_builder.services
    names = getattr(self.workflow_builder, 'proxy_aliases', None) or []
    if not names:
      return

    # Prefer the same filtered target set used to create compose services.
    iter_targets = getattr(
      type(self.workflow_builder), 'iter_built_alias_proxy_targets', None
    )
    if callable(iter_targets):
      targets = list(self.workflow_builder.iter_built_alias_proxy_targets())
    else:
      targets = list(
        self.workflow_builder.config.alias_proxy_targets() or []
      )

    # Pair by compose name so skipped HTTPS IP targets cannot shift commands.
    namespace = getattr(self.workflow_builder, 'namespace', None)
    if isinstance(namespace, str) and namespace:
      targets_by_name = {
        WORKFLOW_CONTAINER_PROXY_ALIAS_TEMPLATE.format(
          service_name=namespace, alias_slug=alias_slug
        ): (hostname, port, port_inherited)
        for hostname, port, _service_id, alias_slug, port_inherited in targets
      }
      paired = [
        (targets_by_name[name][0], targets_by_name[name][1],
         targets_by_name[name][2], name)
        for name in names if name in targets_by_name
      ]
    else:
      paired = [
        (hostname, port, port_inherited, name)
        for (hostname, port, _id, _slug, port_inherited), name in zip(
          targets, names
        )
      ]

    for hostname, port, port_inherited, name in paired:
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
        result.extend([
          '--proxy-mode',
          self.alias_proxy_mode(
            hostname, port, port_inherited=port_inherited
          ),
        ])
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
      # Drop primary --proxy-regular-upstream; alias adds its own when needed.
      if arg == '--proxy-regular-upstream' and i + 1 < len(command):
        i += 2
        continue
      result.append(arg)
      i += 1
    # --local only: remap public alias host to host.docker.internal:listen_port.
    # Non-local aliases already reverse to the alias origin via proxy-mode.
    config = self.workflow_builder.config
    if config.upstream_hostname == 'host.docker.internal':
      result.extend(self.proxy_regular_upstream_args(
        hostname,
        port,
        left_side=f"{hostname}:{proxy_port}",
        destination_port=proxy_port,
      ))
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
