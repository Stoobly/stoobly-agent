import os
import pdb

from ...constants import (
  SERVICE_HOSTNAME, SERVICE_PORT, STOOBLY_CERTS_DIR,
)
from ...local.workflow.builder import WorkflowBuilder
from .command_decorator import CommandDecorator

class MockDecorator(CommandDecorator):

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
      '--response-fixtures-path', 'fixtures.yml',
      '--ssl-insecure',
      '--settings-watch'
    ]

    for hostname in config.https_hostnames():
      command.append('--certs')
      if hostname == config.hostname:
        cert_name = SERVICE_HOSTNAME
      else:
        cert_name = hostname
      command.append(os.path.join(STOOBLY_CERTS_DIR, f"{cert_name}-joined.pem"))

    command.append('--request-log-enable')

    services = self.workflow_builder.services
    proxy_name = self.workflow_builder.proxy
    proxy_service = services.get(proxy_name)

    if proxy_service:
      services[proxy_name] = { 
        **proxy_service,
        **{ 'command': command },
      }
