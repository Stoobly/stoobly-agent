import os

from ...constants import (
  SERVICE_HOSTNAME, SERVICE_UPSTREAM_HOSTNAME, SERVICE_UPSTREAM_PORT,
  SERVICE_UPSTREAM_SCHEME, STOOBLY_CERTS_DIR,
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

  def apply_proxy_command(self, command):
    """Attach ``command`` to the primary proxy and every alias proxy service."""
    services = self.workflow_builder.services
    proxy_names = getattr(self.workflow_builder, 'proxy_services', None)
    if not proxy_names:
      proxy_names = [self.workflow_builder.proxy]

    for proxy_name in proxy_names:
      proxy_service = services.get(proxy_name) or {}
      services[proxy_name] = {
        **proxy_service,
        'command': list(command),
      }

  def https_certs_for_proxy(self):
    """Return ``--certs`` args for the container's ``${SERVICE_HOSTNAME}``.

    Alias proxy containers override ``SERVICE_HOSTNAME``, so one cert path
    works for primary and alias services.
    """
    config = self.workflow_builder.config
    if config.scheme != 'https':
      return []
    return [
      '--certs',
      os.path.join(STOOBLY_CERTS_DIR, f"{SERVICE_HOSTNAME}-joined.pem"),
    ]
