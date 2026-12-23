import ipaddress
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

  @staticmethod
  def _is_ip_hostname(hostname: str) -> bool:
    """Return True when ``hostname`` is an IPv4/IPv6 literal (brackets optional)."""
    if not hostname or hostname.startswith('${'):
      return False
    host = hostname[1:-1] if hostname.startswith('[') and hostname.endswith(']') else hostname
    try:
      ipaddress.ip_address(host)
      return True
    except ValueError:
      return False

  @staticmethod
  def traefik_host_rule_hostname(hostname: str, tls: bool) -> str:
    """Return hostname for a Traefik ``Host`` / ``HostSNI`` rule.

    - HTTP ``Host()``: bracket IPv6 so rules match ``Host: [::1]``.
    - TLS ``HostSNI()``: IP literals become ``*`` because TLS clients connecting
      to an IP typically send no SNI, so ``HostSNI(`::1`)`` never matches.
    - Leave ``${...}`` tokens and already-bracketed HTTP hosts unchanged.
    """
    if not hostname or hostname.startswith('${'):
      return hostname

    if tls:
      if DockerServiceBuilder._is_ip_hostname(hostname):
        return '*'
      return hostname

    if hostname.startswith('['):
      return hostname

    try:
      if ipaddress.ip_address(hostname).version == 6:
        return f"[{hostname}]"
    except ValueError:
      pass
    return hostname

  def traefik_proxy_labels(
    self, service_id: str, hostname: str, port, rule_hostname: str = None
  ) -> list:
    """Return Traefik router labels for a reverse-proxy listener.

    Compose interpolates ``${VAR}`` from the project ``.env`` at parse time, not
    from a service ``environment`` block. Callers that need per-alias routers
    must pass concrete hostname/port values (or ``${SERVICE_PORT}`` /
    ``${SERVICE_ID}-{slug}`` from ``.env``) rather than relying on container
    environment overrides.

    Args:
      service_id: Traefik router/service id.
      hostname: Public hostname (used when ``rule_hostname`` is omitted).
      port: Entrypoint / backend port.
      rule_hostname: Optional explicit ``Host`` / ``HostSNI`` match value
        (e.g. ``*`` for a TLS IP catch-all). When omitted, derived from
        ``hostname`` via ``traefik_host_rule_hostname``.
    """
    matcher = 'HostSNI' if self.config.tls else 'Host'
    protocol = 'tcp' if self.config.tls else 'http'
    if rule_hostname is None:
      rule_hostname = self.traefik_host_rule_hostname(hostname, self.config.tls)
    labels = [
      'traefik.enable=true',
      f"traefik.{protocol}.routers.{service_id}.entrypoints={port}",
      f"traefik.{protocol}.routers.{service_id}.rule={matcher}(`{rule_hostname}`)",
    ]
    if self.config.tls:
      labels.append(
        f"traefik.{protocol}.routers.{service_id}.tls.passthrough=true"
      )
    labels.append(
      f"traefik.{protocol}.services.{service_id}.loadbalancer.server.port={port}"
    )
    return labels

  def build_proxy_base(self):
    if not self.config.hostname:
      return

    environment = { **self.env_dict() }
    volumes = []

    if self.config.detached:
      self.__with_detached_volumes(volumes)

    # Host-specific Traefik labels live on the workflow proxy / alias services
    # so each listener gets concrete router ids (compose does not re-interpolate
    # labels from container environment overrides).
    base = {
      'environment': environment,
      'extends': {
        'file': os.path.relpath(self.app_builder.compose_file_path, self.dir_path),
        'service': self.extends_service
      },
      'labels': ['traefik.enable=true'],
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
