import ipaddress
import re
import sys
from typing import Iterable, List, Optional, Sequence, Tuple, Union
from urllib.parse import urlparse

from stoobly_agent.app.cli.scaffold.templates.constants import CORE_SERVICES_DOCKER

_HOSTNAME_REGEX = re.compile(r'^[a-zA-Z0-9.-]+$')
_ALLOWED_ORIGIN_SCHEMES = frozenset({'http', 'https'})


def normalize_url_origin(url: str) -> str:
  """Normalize a URL origin to ``scheme://host[:port]``.

  Lowercases scheme and host, brackets IPv6 hosts when a port is present, and
  omits default ports (``http`` → 80, ``https`` → 443). Aligns with
  ``request_origin_from_url`` plus ServiceConfig.url default-port omission.

  Args:
    url: Candidate origin string.

  Returns:
    Normalized origin string.

  Raises:
    ValueError: If ``url`` is not a valid http(s) origin.
  """
  if not url or not str(url).strip():
    raise ValueError('alias must be a URL origin (scheme://host[:port])')

  parsed = urlparse(str(url).strip())
  scheme = (parsed.scheme or '').lower()
  if scheme not in _ALLOWED_ORIGIN_SCHEMES:
    raise ValueError(
      f"alias '{url}' is invalid. Expected scheme http or https."
    )

  if parsed.username is not None or parsed.password is not None:
    raise ValueError(
      f"alias '{url}' is invalid. Userinfo is not allowed in an origin."
    )

  if parsed.path not in ('',):
    raise ValueError(
      f"alias '{url}' is invalid. Path is not allowed in an origin."
    )

  if parsed.query:
    raise ValueError(
      f"alias '{url}' is invalid. Query is not allowed in an origin."
    )

  if parsed.fragment:
    raise ValueError(
      f"alias '{url}' is invalid. Fragment is not allowed in an origin."
    )

  host = parsed.hostname
  if not host:
    raise ValueError(
      f"alias '{url}' is invalid. Hostname is required."
    )

  try:
    ip_obj = ipaddress.ip_address(host)
    is_ipv6 = ip_obj.version == 6
  except ValueError:
    is_ipv6 = False
    if not _HOSTNAME_REGEX.search(host):
      raise ValueError(f"alias '{url}' is invalid. Hostname is invalid.")

  port = parsed.port
  if port is not None and (port < 1 or port > 65535):
    raise ValueError(f"alias '{url}' is invalid. Port is out of range.")

  # Omit default ports so https://host:443 matches https://host.
  if port is not None:
    if scheme == 'http' and port == 80:
      port = None
    elif scheme == 'https' and port == 443:
      port = None

  # Bracket IPv6 literals when constructing origins (matches request_origin_from_url).
  if is_ipv6:
    host = f"[{host}]"

  origin = f"{scheme}://{host}"
  if port is not None:
    origin = f"{origin}:{port}"
  return origin


def validate_alias(
  ctx,
  param,
  aliases: Optional[Union[str, Sequence[str]]],
) -> Optional[Union[str, Tuple[str, ...]]]:
  """Click callback for repeatable ``--alias`` URL origins.

  Validates and normalizes each value. Rejects duplicates after normalization.
  Empty / omitted values are returned unchanged so update can leave aliases alone.

  Args:
    ctx: Click context.
    param: Click parameter.
    aliases: One alias, a sequence of aliases, or empty/None.

  Returns:
    Normalized alias string, tuple of normalized aliases, or the empty input.
  """
  if not aliases:
    return aliases

  values: Iterable[str]
  if isinstance(aliases, (list, tuple)):
    values = aliases
  else:
    values = [aliases]

  normalized: List[str] = []
  seen = set()
  for value in values:
    try:
      origin = normalize_url_origin(value)
    except ValueError as exc:
      print(f"Error: {exc}", file=sys.stderr)
      sys.exit(1)

    if origin in seen:
      print(
        f"Error: duplicate alias '{origin}' after normalization.",
        file=sys.stderr,
      )
      sys.exit(1)

    seen.add(origin)
    normalized.append(origin)

  if isinstance(aliases, (list, tuple)):
    return tuple(normalized)
  return normalized[0]


def validate_app_name(ctx, param, app_name: str) -> str:
  app_name_regex = re.compile(r'^[a-zA-Z0-9._-]+$')
  if not re.search(app_name_regex, app_name):
    print(f"Error: app name {app_name} is invalid.", file=sys.stderr)
    sys.exit(1)
  return app_name

def validate_env_pair(ctx, param, env_pairs):
  if not env_pairs:
    return env_pairs

  name_regex = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
  pairs = env_pairs if isinstance(env_pairs, (list, tuple)) else [env_pairs]
  for env_pair in pairs:
    if '=' not in env_pair:
      print(f"Error: env '{env_pair}' is invalid. Expected NAME=VALUE.", file=sys.stderr)
      sys.exit(1)

    name, value = env_pair.split('=', 1)
    if not name or not name_regex.match(name):
      print(
        f"Error: env name '{name}' is invalid. Expected non-empty NAME matching [A-Za-z_][A-Za-z0-9_]*.",
        file=sys.stderr,
      )
      sys.exit(1)
    if '\n' in value or '\r' in value:
      print(f"Error: env value for '{name}' must not contain newlines.", file=sys.stderr)
      sys.exit(1)
  return env_pairs

def validate_hostname(ctx, param, hostname: str) -> Optional[str]:
  if not hostname:
    return None
  if not re.search(_HOSTNAME_REGEX, hostname):
    print(f"Error: hostname {hostname} is invalid.", file=sys.stderr)
    sys.exit(1)
  return hostname

def validate_network(ctx, param, network: str) -> Optional[str]:
  if not network:
    return None
  network_regex = re.compile(r'^[a-zA-Z0-9._-]+$')
  if not re.search(network_regex, network):
    print(f"Error: network {network} is invalid.", file=sys.stderr)
    sys.exit(1)
  return network

def validate_namespace(ctx, param, namespace: str) -> Optional[str]:
  if not namespace:
    return None
  namespace_regex = re.compile(r'^[a-z0-9_-]+$')
  if not re.search(namespace_regex, namespace) or namespace[0] in ['-', '_']:
    print(f"Error: namespace {namespace} is invalid.", file=sys.stderr)
    sys.exit(1)
  return namespace

def validate_service_name(ctx, param, service_name: str) -> Optional[str]:
  if not service_name:
    return None
  if service_name in CORE_SERVICES_DOCKER:
    print(f"Error: {service_name} is a core service", file=sys.stderr)
    sys.exit(1)
  service_name_regex = re.compile(r'^[a-zA-Z0-9._-]+$')
  if not re.search(service_name_regex, service_name):
    print(f"Error: service name {service_name} is invalid.", file=sys.stderr)
    sys.exit(1)
  return service_name
