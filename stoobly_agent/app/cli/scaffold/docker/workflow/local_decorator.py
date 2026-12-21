from ...local.workflow.builder import WorkflowBuilder

class LocalDecorator():

  def __init__(self, workflow_builder: WorkflowBuilder):
    self.__workflow_builder = workflow_builder

  @property
  def workflow_builder(self):
    return self.__workflow_builder

  @property
  def service_builder(self):
    return self.workflow_builder.service_builder

  def decorate(self):
    services = self.workflow_builder.services
    proxy_names = getattr(self.workflow_builder, 'proxy_services', None)
    if not proxy_names:
      proxy_names = [self.workflow_builder.proxy]

    host_mapping = 'host.docker.internal:host-gateway'
    for proxy_name in proxy_names:
      if proxy_name not in services:
        services[proxy_name] = {}

      if 'extra_hosts' not in services[proxy_name]:
        services[proxy_name]['extra_hosts'] = []

      if host_mapping not in services[proxy_name]['extra_hosts']:
        services[proxy_name]['extra_hosts'].append(host_mapping)
