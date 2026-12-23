import os
import pdb

from ...constants import OPENAPI_SPECIFICATION_FILE_NAME, SERVICE_PORT
from ...local.workflow.builder import WorkflowBuilder
from .command_decorator import CommandDecorator

# Relative to container working_dir (.../services/${SERVICE_NAME}/${WORKFLOW_NAME}).
_OPENAPI_CONTAINER_PATH = os.path.join('..', OPENAPI_SPECIFICATION_FILE_NAME)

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
      # Exists-check uses the host service path; bake a container-relative path
      # so compose is not tied to the machine that ran service create --apply.
      if os.path.exists(config.openapi_specification_path):
        command.append('--openapi-specification-path')
        command.append(_OPENAPI_CONTAINER_PATH)

    command.extend(self.https_certs_for_proxy())
    self.apply_proxy_command(command)
