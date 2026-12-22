# Wraps the .config.yml file in the service folder
import hashlib
import ipaddress
import os
import pdb
import re
from typing import List, Optional, Tuple
from urllib.parse import urlparse

from .app_config import AppConfig
from .config import Config
from .constants import (
  OPENAPI_SPECIFICATION_FILE_NAME,
  SERVICE_ALIASES_ENV,
  SERVICE_EXTRA_HOSTS_ENV,
  SERVICE_DETACHED_ENV,
  SERVICE_HOSTNAME_ENV,
  SERVICE_ID,
  SERVICE_ID_ENV,
  SERVICE_LOCAL_ENV,
  SERVICE_NAME_ENV,
  SERVICE_OPENAPI_SPECIFICATION_ENV,
  SERVICE_PRIORITY_ENV,
  SERVICE_PORT_ENV,
  SERVICE_SCHEME_ENV,
  SERVICE_UPSTREAM_HOSTNAME_ENV,
  SERVICE_UPSTREAM_PORT_ENV,
  SERVICE_UPSTREAM_SCHEME_ENV,
)

class ServiceConfig(Config):

  def __init__(self, dir: str, **kwargs):
    super().__init__(dir)

    self.__app_config = AppConfig(self.app_config_dir_path)
    self.__aliases = []
    self.__detached = None
    self.__hostname = None
    self.__local = None
    self.__name = None
    self.__openapi_specification = None
    self.__port = None
    self.__priority = None
    self.__scheme = None
    self.__upstream_hostname = None
    self.__upstream_port = None
    self.__upstream_scheme = None

    self.load()

    # Click always passes extra_host=() when --extra-host is omitted. Do not
    # overwrite hosts loaded from disk with an empty tuple (create --apply).
    # ``alias`` / ``aliases`` remain accepted for older scaffold.yml / callers.
    if kwargs.get('extra_host'):
      self.aliases = kwargs.get('extra_host')
    elif kwargs.get('alias'):
      self.aliases = kwargs.get('alias')
    elif 'aliases' in kwargs and kwargs.get('aliases') is not None:
      self.aliases = kwargs.get('aliases')
    elif 'extra_hosts' in kwargs and kwargs.get('extra_hosts') is not None:
      self.aliases = kwargs.get('extra_hosts')

    if 'detached' in kwargs:
      self.__detached = bool(kwargs.get('detached'))
    
    if 'hostname' in kwargs:
      self.__hostname = kwargs.get('hostname')

    if 'local' in kwargs:
      self.__local = kwargs.get('local')

    if 'name' in kwargs:
      self.__name = kwargs.get('name')
    elif 'service_name' in kwargs:
      self.__name = kwargs.get('service_name')

    if 'port' in kwargs:
      self.__port = kwargs.get('port')

    if 'priority' in kwargs:
      self.__priority = kwargs.get('priority')

    if 'scheme' in kwargs:
      self.__scheme = kwargs.get('scheme')

    if 'openapi_specification' in kwargs:
      self.__openapi_specification = kwargs.get('openapi_specification')

    if 'upstream_hostname' in kwargs:
      self.__upstream_hostname = kwargs.get('upstream_hostname')

    if 'upstream_port' in kwargs:
      self.__upstream_port = kwargs.get('upstream_port')

    if 'upstream_scheme' in kwargs:
      self.__upstream_scheme = kwargs.get('upstream_scheme')

  @property
  def aliases(self) -> list:
    """Ordered alternative hosts (``host[:port]``) for this service."""
    return list(self.__aliases or [])

  @aliases.setter
  def aliases(self, v):
    if v is None:
      self.__aliases = []
      return

    if isinstance(v, str):
      self.__aliases = [v]
      return

    self.__aliases = list(v)

  @property
  def app_config(self):
    return self.__app_config

  @property
  def app_config_dir_path(self):
    return os.path.dirname(self.dir)

  @property
  def detached(self) -> bool:
    return not not self.__detached

  @detached.setter
  def detached(self, v):
    self.__detached = v

  @property
  def id(self):
    return hashlib.md5(self.url.encode()).hexdigest()

  @property
  def hostname(self):
    return (self.__hostname or '').strip()

  @hostname.setter
  def hostname(self, v):
    self.__hostname = v

  @property
  def local(self):
    return self.__local

  @local.setter
  def local(self, v: bool):
    self.__local = not not v

  @property
  def name(self):
    return self.__name

  @name.setter
  def name(self, v: str):
    if not v:
      return

    SERVICE_NAME_PATTERN = re.compile(r'^[a-z0-9]([a-z0-9._-]*[a-z0-9])?$')

    if not bool(SERVICE_NAME_PATTERN.fullmatch(v)):
      raise ValueError(f"{v} must match {SERVICE_NAME_PATTERN}")

    self.__name = v

  @property
  def port(self) -> int:
    if not self.__port:
      if self.__scheme == 'https':
        return 443
      else:
        return 80

    return self.__port

  @port.setter
  def port(self, v: int):
    if v == None:
      self.__port = v
    else:
      v = int(v)
      if v > 0 and v <= 65535:
        self.__port = v

  @property
  def priority(self):
    _priority = self.__priority
    _priority = float('inf') if _priority == None else float(_priority)

    if _priority == float('inf'):
      return _priority

    return float(_priority)

  @priority.setter
  def priority(self, v):
    self.__priority = v

  @property
  def scheme(self):
    if not self.__scheme and self.__port:
      if self.port == 443:
        return 'https'
      else:
        return 'http'

    return (self.__scheme or 'https').strip()

  @scheme.setter
  def scheme(self, v):
    if v and not v in ['http', 'https']:
      raise ValueError('scheme must be http or https')
    self.__scheme = v

  @property
  def tls(self) -> bool:
    return self.__scheme == 'https'

  @property
  def openapi_specification(self):
    return not not self.__openapi_specification

  @openapi_specification.setter
  def openapi_specification(self, v):
    self.__openapi_specification = not not v

  @property
  def openapi_specification_path(self):
    return os.path.join(self.dir, OPENAPI_SPECIFICATION_FILE_NAME)

  @property
  def upstream_hostname(self) -> str:
    if self.local:
      if self.app_config.runtime_docker:
        return 'host.docker.internal'
      return 'localhost'
    return self.__upstream_hostname or self.hostname

  @upstream_hostname.setter
  def upstream_hostname(self, v: str):
    self.__upstream_hostname = v

  @property
  def upstream_port(self) -> int:
    return self.__upstream_port or self.port

  @upstream_port.setter
  def upstream_port(self, v: int):
    if v == None:
      self.__upstream_port = v
    else:
      v = int(v)
      if v > 0 and v <= 65535:
        self.__upstream_port = v
      else:
        raise ValueError('upstream port must be between 0 and 65535')

  @property
  def upstream_scheme(self):
    return self.__upstream_scheme or self.scheme

  @upstream_scheme.setter
  def upstream_scheme(self, v): 
    self.__upstream_scheme = v

  @property
  def url(self):
    if not self.hostname:
      return ''

    _url = f"{self.scheme}://{self.hostname}"

    if not self.port:
      return _url

    if self.scheme == 'http' and self.port == 80: 
      return _url

    if self.scheme == 'https' and self.port == 443:
      return _url

    return f"{_url}:{self.port}"

  def origin_for_alias(self, alias: str) -> str:
    """Build a full URL origin for an alias using the primary scheme.

    Args:
      alias: Stored ``host`` or ``host:port`` alias.

    Returns:
      ``scheme://host[:port]`` with default ports omitted. IPv6 hosts are
      bracketed (``https://[::1]``) so ``urlparse`` can read the port.
    """
    host = self.hostname_from_alias(alias)
    if not host:
      return ''

    port = self.port_from_alias(alias)
    if port is None:
      port = self.port

    try:
      if ipaddress.ip_address(host).version == 6:
        host = f"[{host}]"
    except ValueError:
      pass

    scheme = self.scheme
    origin = f"{scheme}://{host}"
    if scheme == 'http' and port == 80:
      return origin
    if scheme == 'https' and port == 443:
      return origin
    return f"{origin}:{port}"

  @property
  def origins(self) -> List[str]:
    """Primary URL plus alias origins. Empty primary is omitted; order preserved."""
    result = []
    seen = set()
    if self.url:
      result.append(self.url)
      seen.add(self.url)
    for alias in self.aliases:
      origin = self.origin_for_alias(alias)
      if origin and origin not in seen:
        result.append(origin)
        seen.add(origin)
    return result

  @property
  def hostnames(self) -> List[str]:
    """Distinct hostnames from primary and aliases (primary first)."""
    result = []
    seen = set()
    if self.hostname:
      result.append(self.hostname)
      seen.add(self.hostname.lower())
    for alias in self.aliases:
      host = self.hostname_from_alias(alias)
      if host and host.lower() not in seen:
        result.append(host)
        seen.add(host.lower())
    return result

  @staticmethod
  def hostname_from_alias(alias: str) -> str:
    """Return the hostname from a ``host[:port]`` alias, or empty string."""
    if not alias:
      return ''
    return urlparse(f'//{alias}').hostname or ''

  @staticmethod
  def port_from_alias(alias: str) -> Optional[int]:
    """Return the explicit port from a ``host[:port]`` alias, or None."""
    if not alias:
      return None
    return urlparse(f'//{alias}').port

  @staticmethod
  def hostname_from_origin(origin: str) -> str:
    """Return the hostname from a URL origin, or empty string."""
    if not origin:
      return ''
    return urlparse(origin).hostname or ''

  @staticmethod
  def scheme_from_origin(origin: str) -> str:
    """Return the scheme from a URL origin, or empty string."""
    if not origin:
      return ''
    return (urlparse(origin).scheme or '').lower()

  @staticmethod
  def port_from_origin(origin: str) -> Optional[int]:
    """Return the effective port from a URL origin (defaults for http/https)."""
    if not origin:
      return None
    parsed = urlparse(origin)
    if parsed.port is not None:
      return parsed.port
    scheme = (parsed.scheme or '').lower()
    if scheme == 'https':
      return 443
    if scheme == 'http':
      return 80
    return None

  def https_hostnames(self) -> List[str]:
    """Hostnames that should have TLS certs (primary and aliases when HTTPS)."""
    result = []
    seen = set()
    if self.hostname and self.scheme == 'https':
      result.append(self.hostname)
      seen.add(self.hostname.lower())
      for alias in self.aliases:
        host = self.hostname_from_alias(alias)
        if host and host.lower() not in seen:
          result.append(host)
          seen.add(host.lower())
    return result

  def origin_host_port_pairs(self) -> List[Tuple[str, int, str]]:
    """Return (hostname, port, scheme) for primary and each alias."""
    pairs = []
    seen = set()
    if self.hostname:
      key = (self.hostname.lower(), self.port, self.scheme)
      pairs.append((self.hostname, self.port, self.scheme))
      seen.add(key)
    for alias in self.aliases:
      host = self.hostname_from_alias(alias)
      port = self.port_from_alias(alias)
      if port is None:
        port = self.port
      scheme = self.scheme
      if not host or port is None or not scheme:
        continue
      key = (host.lower(), port, scheme)
      if key in seen:
        continue
      pairs.append((host, port, scheme))
      seen.add(key)
    return pairs

  @staticmethod
  def slugify_alias_hostname(hostname: str) -> str:
    """Return a compose-safe slug for an alias hostname.

    Examples:
      ``google.com`` → ``google_com``
      ``[::1]`` → ``1``
    """
    host = (hostname or '').strip().lower()
    if host.startswith('[') and ']' in host:
      host = host[1:host.index(']')]
    slug = re.sub(r'[^a-z0-9]+', '_', host).strip('_')
    return slug or 'alias'

  def alias_proxy_targets(self) -> List[Tuple[str, int, str, str, bool]]:
    """Return alias proxy targets for reverse Docker.

    Each tuple is
    ``(hostname, port, service_id, compose_slug, port_inherited)``.

    Skips aliases that match the primary hostname and port. ``service_id`` is
    ``${SERVICE_ID}-{compose_slug}`` for Traefik router naming (Compose
    interpolates ``SERVICE_ID`` from the service ``.env``). ``compose_slug`` is
    a human-readable hostname slug (with ``_{port}`` when needed for
    uniqueness) used in ``{service}.{slug}.proxy``. ``port_inherited`` is True
    when the alias omitted ``:port`` and should track ``${SERVICE_PORT}``.
    """
    targets = []
    seen = set()
    used_slugs = set()
    primary_host = (self.hostname or '').lower()
    primary_port = self.port
    for alias in self.aliases:
      host = self.hostname_from_alias(alias)
      explicit_port = self.port_from_alias(alias)
      port_inherited = explicit_port is None
      port = primary_port if port_inherited else explicit_port
      if not host or port is None:
        continue
      if host.lower() == primary_host and port == primary_port:
        continue
      key = (host.lower(), port)
      if key in seen:
        continue
      seen.add(key)
      base_slug = self.slugify_alias_hostname(host)
      slug = base_slug
      if slug in used_slugs:
        slug = f"{base_slug}_{port}"
      suffix = 2
      while slug in used_slugs:
        slug = f"{base_slug}_{port}_{suffix}"
        suffix += 1
      used_slugs.add(slug)
      service_id = f"{SERVICE_ID}-{slug}"
      targets.append((host, port, service_id, slug, port_inherited))
    return targets

  def load(self, config = None):
    config = config or self.read()

    self.aliases = (
      config.get(SERVICE_EXTRA_HOSTS_ENV)
      or config.get(SERVICE_ALIASES_ENV)
      or []
    )
    self.detached = config.get(SERVICE_DETACHED_ENV)
    self.hostname = config.get(SERVICE_HOSTNAME_ENV)
    self.local = config.get(SERVICE_LOCAL_ENV)
    self.name = config.get(SERVICE_NAME_ENV)
    self.openapi_specification = config.get(SERVICE_OPENAPI_SPECIFICATION_ENV)
    self.port = config.get(SERVICE_PORT_ENV)
    self.priority = config.get(SERVICE_PRIORITY_ENV)
    self.scheme = config.get(SERVICE_SCHEME_ENV)
    self.upstream_hostname = config.get(SERVICE_UPSTREAM_HOSTNAME_ENV)
    self.upstream_port = config.get(SERVICE_UPSTREAM_PORT_ENV)
    self.upstream_scheme = config.get(SERVICE_UPSTREAM_SCHEME_ENV)

  def to_dict(self):
    return {
      'scheme': self.scheme if self.hostname else '',
      'hostname': self.hostname,
      'port': self.port,
      'priority': self.priority,
      'local': self.local,
      'detached': self.detached,
      'openapi_specification': self.openapi_specification,
      'upstream_scheme': self.upstream_scheme,
      'upstream_hostname': self.upstream_hostname,
      'upstream_port': self.upstream_port,
      'aliases': self.aliases,
    }

  def write(self):
    config = {}

    if self.aliases:
      config[SERVICE_EXTRA_HOSTS_ENV] = self.aliases

    if self.hostname:
      config[SERVICE_HOSTNAME_ENV] = self.hostname

    if self.local:
      config[SERVICE_LOCAL_ENV] = True

    if self.name:
      config[SERVICE_NAME_ENV] = self.name

    if self.openapi_specification:
      config[SERVICE_OPENAPI_SPECIFICATION_ENV] = True

    if self.port:
      config[SERVICE_PORT_ENV] = self.port

    if self.priority:
      config[SERVICE_PRIORITY_ENV] = self.priority

    if self.scheme:
      config[SERVICE_SCHEME_ENV] = self.scheme

    if self.upstream_hostname:
      config[SERVICE_UPSTREAM_HOSTNAME_ENV] = self.upstream_hostname

    if self.upstream_port:
      config[SERVICE_UPSTREAM_PORT_ENV] = self.upstream_port

    if self.upstream_scheme:
      config[SERVICE_UPSTREAM_SCHEME_ENV] = self.upstream_scheme

    config[SERVICE_DETACHED_ENV] = bool(self.detached)
    config[SERVICE_ID_ENV] = self.id

    super().write(config)