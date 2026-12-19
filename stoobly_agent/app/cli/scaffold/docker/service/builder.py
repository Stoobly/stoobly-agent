import os
import pdb
from collections import OrderedDict
from typing import Dict, List, Tuple

from stoobly_agent.config.data_dir import DATA_DIR_NAME

from ...app_config import AppConfig
from ...constants import (
  APP_DIR, PROXY_MODE_REVERSE, SERVICES_NAMESPACE,
  SERVICE_HOSTNAME, SERVICE_HOSTNAME_ENV,
  SERVICE_ID, SERVICE_PORT, SERVICE_PORT_ENV,
  SERVICE_SCHEME, SERVICE_SCHEME_ENV,
  SERVICE_UPSTREAM_HOSTNAME, SERVICE_UPSTREAM_HOSTNAME_ENV, SERVICE_UPSTREAM_PORT, SERVICE_UPSTREAM_PORT_ENV, SERVICE_UPSTREAM_SCHEME, SERVICE_UPSTREAM_SCHEME_ENV,
  STOOBLY_HOME_DIR,
  WORKFLOW_SCRIPTS, WORKFLOW_TEMPLATE
)
from ...service_config import ServiceConfig
from ...local.service.builder import ServiceBuilder
from ..app_builder import AppBuilder
from ..builder import Builder
from ..constants import APP_DIR_MOUNT_PATH, DOCKER_COMPOSE_BASE

class DockerServiceBuilder(ServiceBuilder, Builder):

  def __init__(self, config: ServiceConfig, app_builder: AppBuilder = None):
    service_path = config.dir
    
    # Initialize both parent classes
    ServiceBuilder.__init__(self, config)
    Builder.__init__(self, service_path, DOCKER_COMPOSE_BASE)

    if not app_builder:
      app_config = AppConfig(config.app_config_dir_path)
      app_builder = AppBuilder(app_config)
    self.app_builder = app_builder

  @property
  def app_base(self):
    return f"{self.service_name}.app_base"

  @property
  def extends_service(self):
    if self.config.detached:
      return self.app_builder.stoobly_base
    else:
      return self.app_builder.context_base

  @property
  def init_base(self):
    return f"{self.service_name}.init_base"

  @property
  def init_base_service(self):
    return self.services.get(self.init_base)

  @property
  def proxy_base(self):
    return f"{self.service_name}.proxy_base"

  @property
  def proxy_base_service(self):
    return self.services.get(self.proxy_base)

  def build_extends_init_base(self, source_dir: str):
    return self.build_extends(self.init_base, source_dir)

  def build_extends_proxy_base(self, source_dir: str):
    return self.build_extends(self.proxy_base, source_dir)

  def build_proxy_base(self):
    if not self.config.hostname:
      return

    service_id = SERVICE_ID
    environment = { **self.env_dict() }
    labels = [
      'traefik.enable=true',
    ]
    volumes = []

    if self.config.detached:
      self.__with_detached_volumes(volumes)

    port_hostnames = self.__traefik_hostnames_by_port()
    if self.config.tls:
      labels.append(
        f"traefik.tcp.services.{service_id}.loadbalancer.server.port={SERVICE_PORT}"
      )
      for public_port, (include_primary, hosts) in port_hostnames.items():
        router_name, entrypoint = self.__traefik_router_for_port(public_port)
        labels.append(
          f"traefik.tcp.routers.{router_name}.entrypoints={entrypoint}"
        )
        labels.append(
          f"traefik.tcp.routers.{router_name}.rule="
          f"{self.__traefik_host_rule(hosts, include_primary=include_primary, sni=True)}"
        )
        labels.append(
          f"traefik.tcp.routers.{router_name}.tls.passthrough=true"
        )
        labels.append(
          f"traefik.tcp.routers.{router_name}.service={service_id}"
        )
    else:
      labels.append(
        f"traefik.http.services.{service_id}.loadbalancer.server.port={SERVICE_PORT}"
      )
      for public_port, (include_primary, hosts) in port_hostnames.items():
        router_name, entrypoint = self.__traefik_router_for_port(public_port)
        labels.append(
          f"traefik.http.routers.{router_name}.entrypoints={entrypoint}"
        )
        labels.append(
          f"traefik.http.routers.{router_name}.rule="
          f"{self.__traefik_host_rule(hosts, include_primary=include_primary, sni=False)}"
        )
        labels.append(
          f"traefik.http.routers.{router_name}.service={service_id}"
        )

    base = {
      'environment': environment,
      'extends': {
        'file': os.path.relpath(self.app_builder.compose_file_path, self.dir_path),
        'service': self.extends_service
      },
      'labels': labels,
      'working_dir': self.working_dir,
    }

    if len(volumes):
      base['volumes'] = volumes

    self.with_service(self.proxy_base, base)

  def build_init_base(self):
    environment = { **self.env_dict() }
    volumes = [f"{APP_DIR}:{APP_DIR_MOUNT_PATH}:ro"]

    if self.config.detached:
      self.__with_detached_volumes(volumes)

    self.with_service(self.init_base, {
      'command': [f"{WORKFLOW_SCRIPTS}/{WORKFLOW_TEMPLATE}/.init", 'init'],
      'environment': environment,
      'extends': {
        'file': os.path.relpath(self.app_builder.compose_file_path, self.dir_path),
        'service': self.extends_service
      },
      'volumes': volumes,
      'working_dir': self.working_dir,
    })

  def write(self):
    self.build_init_base()

    if self.config.hostname:
      # Only build the proxy base if we are reverse proxying
      if self.config.app_config.proxy_mode == PROXY_MODE_REVERSE:
        self.build_proxy_base()

    compose = {
      'services': self.services,
    }

    if self.networks:
      compose['networks'] = self.networks

    Builder.write(self, compose)

  def __with_detached_volumes(self, volumes: list):
    # Mount named volume
    volumes.append(f"{self.service_name}:{STOOBLY_HOME_DIR}/{DATA_DIR_NAME}")

    # Mount docker folder
    volumes.append(f"../:{STOOBLY_HOME_DIR}/{DATA_DIR_NAME}/{SERVICES_NAMESPACE}")

  def __traefik_router_for_port(self, public_port: int) -> Tuple[str, str]:
    """Return (router_name, entrypoint) for a public listener port.

    The primary service port keeps ``${SERVICE_ID}`` / ``${SERVICE_PORT}`` so
    primary hostname/port updates still apply without rebuilding compose.
    Alias-only ports bake the numeric port into the router name and entrypoint.
    """
    primary_port = self.config.port
    if public_port == primary_port:
      return SERVICE_ID, SERVICE_PORT
    return f"{SERVICE_ID}-{public_port}", str(public_port)

  def __traefik_hostnames_by_port(self) -> Dict[int, Tuple[bool, List[str]]]:
    """Group Traefik hostnames by public listener port.

    Returns:
      Ordered mapping of port → ``(include_primary, alias_hostnames)``.
      ``include_primary`` means the rule should use ``${SERVICE_HOSTNAME}``.
      Alias hostnames are baked from ServiceConfig. Port order is primary first,
      then alias ports in alias order.
    """
    primary_port = self.config.port
    primary_host = (self.config.hostname or '').lower()
    by_port: Dict[int, Tuple[bool, List[str]]] = OrderedDict()
    by_port[primary_port] = (True, [])

    for alias in self.config.aliases:
      hostname = self.config.hostname_from_alias(alias)
      if not hostname:
        continue

      port = self.config.port_from_alias(alias)
      if port is None:
        port = primary_port

      # Same host+port as primary is already covered by ${SERVICE_HOSTNAME}.
      if hostname.lower() == primary_host and port == primary_port:
        continue

      if port not in by_port:
        by_port[port] = (False, [])

      include_primary, hosts = by_port[port]
      if hostname not in hosts:
        hosts.append(hostname)
      by_port[port] = (include_primary, hosts)

    return by_port

  def __traefik_host_rule(
    self,
    hosts: List[str],
    include_primary: bool = False,
    sni: bool = False,
  ) -> str:
    """Build Traefik Host or HostSNI rule for one public-port router.

    Args:
      hosts: Baked alias hostnames for this router.
      include_primary: When True, include ``${SERVICE_HOSTNAME}``.
      sni: Use HostSNI (HTTPS/TCP) instead of Host (HTTP).
    """
    matcher = 'HostSNI' if sni else 'Host'
    parts = []
    if include_primary:
      parts.append(f"{matcher}(`{SERVICE_HOSTNAME}`)")
    for hostname in hosts:
      parts.append(f"{matcher}(`{hostname}`)")
    return ' || '.join(parts)

  def __with_url_environment(self, environment):
    if self.config.hostname:
      environment[SERVICE_HOSTNAME_ENV] = SERVICE_HOSTNAME

    if self.config.scheme:
      environment[SERVICE_SCHEME_ENV] = SERVICE_SCHEME

    if self.config.port:
      environment[SERVICE_PORT_ENV] = SERVICE_PORT

    if self.config.upstream_hostname:
      environment[SERVICE_UPSTREAM_HOSTNAME_ENV] = SERVICE_UPSTREAM_HOSTNAME

    if self.config.upstream_port:
      environment[SERVICE_UPSTREAM_PORT_ENV] = SERVICE_UPSTREAM_PORT

    if self.config.upstream_scheme:
      environment[SERVICE_UPSTREAM_SCHEME_ENV] = SERVICE_UPSTREAM_SCHEME
