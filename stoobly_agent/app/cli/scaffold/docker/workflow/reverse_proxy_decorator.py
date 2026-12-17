import os
import pdb

from ...constants import SERVICE_HOSTNAME, SERVICE_PORT, STOOBLY_CERTS_DIR
from ...local.workflow.builder import WorkflowBuilder
from .command_decorator import CommandDecorator

class ReverseProxyDecorator(CommandDecorator):

  def __init__(self, workflow_builder: WorkflowBuilder):
    super().__init__(workflow_builder)

  @property
  def service_builder(self):
    return self.workflow_builder.service_builder

  def decorate(self):
    config = self.service_builder.config

    command = [
      '--headless',
      '--lifecycle-hooks-path', 'lifecycle_hooks.py',
      '--proxy-mode', self.proxy_mode,
      '--proxy-port', f"{SERVICE_PORT}",
      '--public-dir-path', 'public',
      '--request-log-enable',
      '--response-fixtures-path', 'fixtures.yml',
      '--ssl-insecure',
      '--settings-watch'
    ]

    if config.openapi_specification:
      openapi_specification_path = config.openapi_specification_path
      if os.path.exists(openapi_specification_path):
        command.append('--openapi-specification-path')
        command.append(openapi_specification_path)

    for hostname in config.https_hostnames():
      command.append('--certs')
      if hostname == config.hostname:
        cert_name = SERVICE_HOSTNAME
      else:
        cert_name = hostname
      command.append(os.path.join(STOOBLY_CERTS_DIR, f"{cert_name}-joined.pem"))

    services = self.workflow_builder.services
    proxy_name = self.workflow_builder.proxy
    proxy_service = services.get(proxy_name)

    additional_properties = { 'command': command }

    if proxy_service:
      services[proxy_name] = { 
        **proxy_service,
        **additional_properties,
      }

