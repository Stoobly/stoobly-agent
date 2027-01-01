import ipaddress
import re
import sys
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, Union
from urllib.parse import urlparse

from stoobly_agent.app.cli.scaffold.templates.constants import CORE_SERVICES_DOCKER

_HOSTNAME_REGEX = re.compile(r'^[a-zA-Z0-9.-]+$')


def normalize_alias_host(value: str) -> str:
  """Normalize an ``--extra-host`` value to ``host`` or ``host:port``.

  Lowercases the hostname, brackets IPv6 hosts when a port is present, and
  keeps an explicit port when provided. Scheme is not accepted; extra-hosts
  inherit the primary service scheme.

  Args:
    value: Candidate host or host:port string.

  Returns:
    Normalized ``host`` or ``host:port``.

  Raises:
    ValueError: If ``value`` is not a valid host[:port].
  """
  if not value or not str(value).strip():
    raise ValueError('extra-host must be host[:port]')

  raw = str(value).strip()
  if '://' in raw:
    raise ValueError(
      f"extra-host '{value}' is invalid. Expected host[:port], not a URL origin."
    )

  if '/' in raw:
    raise ValueError(
      f"extra-host '{value}' is invalid. Path is not allowed."
    )

  if '?' in raw:
    raise ValueError(
      f"extra-host '{value}' is invalid. Query is not allowed."
    )

  if '#' in raw:
    raise ValueError(
      f"extra-host '{value}' is invalid. Fragment is not allowed."
    )

  if '@' in raw:
    raise ValueError(
      f"extra-host '{value}' is invalid. Userinfo is not allowed."
    )

  # urlparse needs a netloc; treat the value as //host[:port].
  parsed = urlparse(f'//{raw}')
  host = parsed.hostname
  if not host:
    raise ValueError(
      f"extra-host '{value}' is invalid. Hostname is required."
    )

  try:
    ip_obj = ipaddress.ip_address(host)
    is_ipv6 = ip_obj.version == 6
  except ValueError:
    is_ipv6 = False
    if not _HOSTNAME_REGEX.search(host):
      raise ValueError(f"extra-host '{value}' is invalid. Hostname is invalid.")

  port = parsed.port
  if port is not None and (port < 1 or port > 65535):
    raise ValueError(f"extra-host '{value}' is invalid. Port is out of range.")

  host = host.lower()
  if is_ipv6:
    host = f"[{host}]"

  if port is not None:
    return f"{host}:{port}"
  return host


def format_primary_host_port(hostname: str, port: Optional[int], scheme: str) -> str:
  """Format the primary service as ``host`` or ``host:port`` for extra-host compare.

  Omits default ports (``http`` → 80, ``https`` → 443) so they match extra-hosts
  that omit the port.

  Args:
    hostname: Primary hostname.
    port: Primary port, or None to use the scheme default.
    scheme: Primary scheme (``http`` or ``https``).

  Returns:
    Normalized ``host`` or ``host:port``.
  """
  scheme = (scheme or 'https').lower()
  if port is None:
    port = 443 if scheme == 'https' else 80

  try:
    ip_obj = ipaddress.ip_address(hostname)
    is_ipv6 = ip_obj.version == 6
  except ValueError:
    is_ipv6 = False

  host = hostname.lower()
  if is_ipv6:
    host = f"[{host}]"

  if (scheme == 'http' and port == 80) or (scheme == 'https' and port == 443):
    return host
  return f"{host}:{port}"


def effective_host_port(host_port: str, default_port: int) -> Tuple[str, int]:
  """Return ``(host, port)`` for a normalized ``host`` or ``host:port`` value.

  Uses ``default_port`` (the primary service port) when no port is given, so
  ``api.example.com`` and ``api.example.com:443`` compare equal on port 443.

  Args:
    host_port: Normalized ``host`` or ``host:port`` (IPv6 hosts bracketed).
    default_port: Port to use when ``host_port`` has none.

  Returns:
    Lowercased host (IPv6 bracketed) and its effective port.
  """
  parsed = urlparse(f'//{host_port}')
  host = (parsed.hostname or '').lower()
  try:
    if ipaddress.ip_address(host).version == 6:
      host = f"[{host}]"
  except ValueError:
    pass
  port = parsed.port if parsed.port is not None else int(default_port)
  return host, port


def find_redundant_extra_hosts(
  extra_hosts: Sequence[str], primary_host: str, default_port: int
) -> Dict[int, str]:
  """Find extra hosts which repeat the primary host or an earlier extra host.

  Args:
    extra_hosts: Normalized ``host`` or ``host:port`` values.
    primary_host: Primary service ``host`` or ``host:port``.
    default_port: Port of values without one.

  Returns:
    Why each redundant value is redundant, keyed by its index in ``extra_hosts``.
  """
  primary_key = effective_host_port(primary_host, default_port)
  seen = set()
  redundant = {}
  for index, extra_host in enumerate(extra_hosts):
    key = effective_host_port(extra_host, default_port)
    if key == primary_key:
      redundant[index] = 'matches the primary service host'
    elif key in seen:
      redundant[index] = 'duplicates another extra-host'
    seen.add(key)
  return redundant


def drop_extra_hosts(
  extra_hosts: Sequence[str], redundant: Dict[int, str]
) -> Tuple[str, ...]:
  """Drop redundant saved extra hosts, printing a warning for each.

  Hosts typed on the command line are rejected instead, but versions up to 2.11.2
  saved these, and they are harmless at runtime.

  Args:
    extra_hosts: Saved extra hosts.
    redundant: Result of :func:`find_redundant_extra_hosts`.

  Returns:
    The remaining extra hosts, in order.
  """
  for index, reason in sorted(redundant.items()):
    print(
      f"Warning: ignoring extra-host '{extra_hosts[index]}', it {reason}.",
      file=sys.stderr,
    )
  return tuple(
    extra_host for index, extra_host in enumerate(extra_hosts)
    if index not in redundant
  )


def validate_alias(
  ctx,
  param,
  aliases: Optional[Union[str, Sequence[str]]],
) -> Optional[Union[str, Tuple[str, ...]]]:
  """Click callback for repeatable ``--extra-host`` host[:port] values.

  Validates and normalizes each value. Rejects duplicates after normalization.
  Empty / omitted values are returned unchanged so update can leave hosts alone.

  Args:
    ctx: Click context.
    param: Click parameter.
    aliases: One host, a sequence of hosts, or empty/None.

  Returns:
    Normalized host string, tuple of normalized hosts, or the empty input.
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
      host = normalize_alias_host(value)
    except ValueError as exc:
      print(f"Error: {exc}", file=sys.stderr)
      sys.exit(1)

    if host in seen:
      print(
        f"Error: duplicate extra-host '{host}' after normalization.",
        file=sys.stderr,
      )
      sys.exit(1)

    seen.add(host)
    normalized.append(host)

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
