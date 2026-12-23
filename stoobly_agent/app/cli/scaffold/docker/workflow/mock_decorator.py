import pdb

from ...constants import SERVICE_PORT
from ...local.workflow.builder import WorkflowBuilder
from .command_decorator import CommandDecorator

class MockDecorator(CommandDecorator):

  def __init__(self, workflow_builder: WorkflowBuilder):
    super().__init__(workflow_builder)

  @property
  def service_builder(self):
    return self.workflow_builder.service_builder

  def decorate(self):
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

    command.extend(self.https_certs_for_proxy())
    command.append('--request-log-enable')
    self.apply_proxy_command(command)
