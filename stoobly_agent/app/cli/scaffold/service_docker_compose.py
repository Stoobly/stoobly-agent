from typing import List

from stoobly_agent.app.cli.scaffold.app import App
from stoobly_agent.app.cli.scaffold.constants import (
  SERVICES_NAMESPACE,
  WORKFLOW_CONTAINER_PROXY_ALIAS_TEMPLATE,
)
from stoobly_agent.app.cli.scaffold.service_config import ServiceConfig

class ServiceDockerCompose():
  def __init__(self, app_dir_path: str, namespace: str, workflow_name: str, service_name: str, hostname: str):
    self.service_name = service_name
    self.hostname = hostname
    self.namespace = namespace
    self.container_name = f"{namespace}-{service_name}-1"
    self.proxy_container_name = f"{namespace}-{service_name}.proxy-1"
    self.init_container_name = f"{namespace}-{service_name}.init-1"

    app = App(app_dir_path)
    self.app_dir_path = app_dir_path
    self.docker_compose_path = f"{app.app_data_dir.path}/{SERVICES_NAMESPACE}/{service_name}/{workflow_name}/docker-compose.yml"
    self.init_script_path = f"{app.app_data_dir.path}/{SERVICES_NAMESPACE}/{service_name}/{workflow_name}/init"
    self.service_dir_path = f"{app.app_data_dir.path}/{SERVICES_NAMESPACE}/{service_name}"

  def alias_proxy_container_names(self) -> List[str]:
    """Docker container names for reverse-proxy alias stoobly services."""
    config = ServiceConfig(self.service_dir_path)
    names = []
    for _hostname, _port, _service_id, alias_slug, _inherited in (
      config.alias_proxy_targets()
    ):
      compose_name = WORKFLOW_CONTAINER_PROXY_ALIAS_TEMPLATE.format(
        service_name=self.service_name,
        alias_slug=alias_slug,
      )
      names.append(f"{self.namespace}-{compose_name}-1")
    return names
