import os
import pdb

from ...constants import SERVICE_PORT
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

    command.extend(self.https_certs_for_proxy())
    self.apply_proxy_command(command)
