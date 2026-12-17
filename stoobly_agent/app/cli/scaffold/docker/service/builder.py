import os
import pdb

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

    if self.config.tls:
      labels.append(f"traefik.tcp.routers.{service_id}.entrypoints={SERVICE_PORT}")
      labels.append(
        f"traefik.tcp.routers.{service_id}.rule={self.__traefik_host_rule(sni=True)}"
      )
      labels.append(f"traefik.tcp.routers.{service_id}.tls.passthrough=true")
      labels.append(f"traefik.tcp.services.{service_id}.loadbalancer.server.port={SERVICE_PORT}")
    else:
      labels.append(f"traefik.http.routers.{service_id}.entrypoints={SERVICE_PORT}")
      labels.append(
        f"traefik.http.routers.{service_id}.rule={self.__traefik_host_rule(sni=False)}"
      )
      labels.append(f"traefik.http.services.{service_id}.loadbalancer.server.port={SERVICE_PORT}")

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

  def __traefik_host_rule(self, sni: bool = False) -> str:
    """Build Traefik Host or HostSNI rule covering primary and same-scheme aliases.

    Primary stays ``${SERVICE_HOSTNAME}`` so updates to the primary hostname
    still apply without rebuilding compose. Alias hostnames are baked from
    ServiceConfig at scaffold build time. Only aliases whose scheme matches
    this router (HTTPS → HostSNI, HTTP → Host) are included; cross-scheme or
    different-port Traefik routers are deferred.
    """
    matcher = 'HostSNI' if sni else 'Host'
    parts = [f"{matcher}(`{SERVICE_HOSTNAME}`)"]
    primary = (self.config.hostname or '').lower()
    want_https = sni
    for alias in self.config.aliases:
      is_https = self.config.scheme_from_origin(alias) == 'https'
      if is_https != want_https:
        continue
      hostname = self.config.hostname_from_origin(alias)
      if not hostname or hostname.lower() == primary:
        continue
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