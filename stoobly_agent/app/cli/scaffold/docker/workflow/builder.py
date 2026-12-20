import os
import pdb

from typing import List, Union

from ...constants import (
  SERVICE_HOSTNAME, SERVICE_HOSTNAME_ENV, SERVICE_ID,
  SERVICE_PORT, SERVICE_PORT_ENV,
  WORKFLOW_CONTAINER_INIT_TEMPLATE, WORKFLOW_CONTAINER_PROXY_ALIAS_TEMPLATE,
  WORKFLOW_CONTAINER_PROXY_TEMPLATE, WORKFLOW_NAME
)
from ...local.workflow.builder import WorkflowBuilder
from ..builder import Builder
from ..constants import DOCKER_COMPOSE_WORKFLOW
from ..service.builder import DockerServiceBuilder
from .mock_decorator import MockDecorator
from .reverse_proxy_decorator import ReverseProxyDecorator


class DockerWorkflowBuilder(Builder, WorkflowBuilder):

  def __init__(self, workflow_path: str, service_builder: DockerServiceBuilder):
    WorkflowBuilder.__init__(self, workflow_path, service_builder)
    Builder.__init__(self, workflow_path, DOCKER_COMPOSE_WORKFLOW)

    self._context = '../'
    self._profiles = [WORKFLOW_NAME]
    self._proxy_alias_names: List[str] = []

  @property
  def app(self):
    return f"{self.namespace}.app"

  @property
  def base_compose_file_path(self):
    return os.path.relpath(self.service_builder.compose_file_path, self.dir_path)

  @property
  def context(self):
    return self._context

  @property
  def context_docker_file_path(self):
    return os.path.relpath(self.service_builder.app_builder.context_docker_file_path, self.service_path)

  @property
  def init(self):
    return WORKFLOW_CONTAINER_INIT_TEMPLATE.format(service_name=self.namespace)

  @property
  def namespace(self):
    return f"{self.service_builder.service_name}"

  @property
  def profiles(self):
    return self._profiles

  @property
  def proxy(self):
    return WORKFLOW_CONTAINER_PROXY_TEMPLATE.format(service_name=self.namespace)

  @property
  def proxy_aliases(self) -> List[str]:
    """Compose service names for alias proxy containers."""
    return list(self._proxy_alias_names)

  def iter_built_alias_proxy_targets(self):
    """Yield alias targets that get a reverse proxy container.

    HTTPS IP aliases share one Traefik ``HostSNI(`*`)`` catch-all per listen
    port (no-SNI TLS cannot demux). Later IP aliases on the same port are
    skipped so compose services stay 1:1 with baked proxy commands.
    """
    tls_ip_catch_all_ports = set()
    for target in self.config.alias_proxy_targets():
      hostname, port, _service_id, _alias_slug, _port_inherited = target
      if self.config.tls and self.service_builder._is_ip_hostname(hostname):
        if port in tls_ip_catch_all_ports:
          continue
        tls_ip_catch_all_ports.add(port)
      yield target

  @property
  def proxy_services(self) -> List[str]:
    """Primary proxy plus alias proxy compose service names."""
    names = [self.proxy]
    names.extend(self._proxy_alias_names)
    return names

  def build_all(self):
    # Resources
    if self.config.detached:
      self.with_volume(self.service_builder.service_name)

    # Services
    self.build_init()

    if self.config.hostname:
      self.build_proxy() # Depends on init
      self.build_alias_proxies()

  def build_init(self):
    # If the init_base service does not exist, we can't extend from it, return
    if not self.service_builder.init_base_service:
      return

    service = {
      'extends': self.service_builder.build_extends_init_base(self.dir_path),
      'profiles': self.profiles,
    }

    self.with_service(self.init, service)

  def build_proxy(self):
    # If the proxy_base service does not exist, we can't extend from it, return
    if not self.service_builder.proxy_base_service:
      return

    depends_on = {}
    networks = {}

    service = {
      'depends_on': depends_on,
      'env_file': ['.env'],
      # Primary uses ${SERVICE_*} so service update --hostname/--port + workflow
      # up (which refreshes .env) picks up new Traefik Host/HostSNI rules without
      # rebuilding compose. Alias proxies bake concrete values instead.
      'labels': self.service_builder.traefik_proxy_labels(
        SERVICE_ID, SERVICE_HOSTNAME, SERVICE_PORT
      ),
      'extends': self.service_builder.build_extends_proxy_base(self.dir_path),
      'networks': networks,
      'profiles': self.profiles,
    }

    if self.init in self.services:
      depends_on[self.init] = {
        'condition': 'service_completed_successfully',
      }

    # Expose this container service to the public network 
    # so that it is accessible to other Stoobly services
    networks[self.egress_network_name] = {}

    self.with_service(self.proxy, service)

  def build_alias_proxies(self):
    """Create one proxy container per alias host/port for reverse mode.

    Alias services extend the app ``context_base``/``stoobly_base`` directly
    (not ``proxy_base``). Extending a stale ``proxy_base`` that still has
    templated ``HostSNI(${SERVICE_HOSTNAME})`` labels merges those onto the
    alias container after Compose interpolates them as the primary hostname.
    """
    if not self.service_builder.proxy_base_service:
      return

    proxy_base = self.service_builder.proxy_base_service
    base_volumes = list(proxy_base.get('volumes') or [])
    extends = {
      'file': os.path.relpath(
        self.service_builder.app_builder.compose_file_path, self.dir_path
      ),
      'service': self.service_builder.extends_service,
    }

    self._proxy_alias_names = []
    for hostname, port, service_id, alias_slug, port_inherited in (
      self.iter_built_alias_proxy_targets()
    ):
      rule_hostname = None
      if self.config.tls and self.service_builder._is_ip_hostname(hostname):
        rule_hostname = '*'

      name = WORKFLOW_CONTAINER_PROXY_ALIAS_TEMPLATE.format(
        service_name=self.namespace,
        alias_slug=alias_slug,
      )

      depends_on = {}
      networks = {self.egress_network_name: {}}
      # Only override hostname/port for Traefik/runtime identity. Custom
      # --env-name vars come from env_file (.env), same as primary via env_file.
      # SERVICE_ID is not set: alias Traefik router ids use ${SERVICE_ID}-{slug}
      # interpolated from the service .env.
      environment = {
        SERVICE_HOSTNAME_ENV: hostname,
        SERVICE_PORT_ENV: str(port),
      }
      # Inherited alias ports track ${SERVICE_PORT} so service update --port +
      # workflow up refreshes Traefik without rebuilding compose.
      label_port = SERVICE_PORT if port_inherited else port
      service = {
        'depends_on': depends_on,
        'env_file': ['.env'],
        'environment': environment,
        'extends': extends,
        'labels': self.service_builder.traefik_proxy_labels(
          service_id, hostname, label_port, rule_hostname=rule_hostname
        ),
        'networks': networks,
        'profiles': self.profiles,
        'working_dir': self.service_builder.working_dir,
      }
      if base_volumes:
        service['volumes'] = list(base_volumes)

      if self.init in self.services:
        depends_on[self.init] = {
          'condition': 'service_completed_successfully',
        }

      self.with_service(name, service)
      self._proxy_alias_names.append(name)

  def build(self, workflow_decorators: List[Union[MockDecorator, ReverseProxyDecorator]] = None):
    """Build the Docker workflow with all components and decorators."""

    # Build all workflow components
    self.build_all()

    # Apply workflow decorators if provided
    if isinstance(workflow_decorators, list):
      for workflow_decorator in workflow_decorators:
        workflow_decorator(self).decorate()

    # Write the compose file
    self.write()

    return self

  def write(self):
    compose = {
      'services': self.services,
    }

    if self.networks:
      compose['networks'] = self.networks

    if self.volumes:
      compose['volumes'] = self.volumes

    super().write(compose)
