import ipaddress
import re

from typing import List, Tuple, Dict, Optional, Literal

from ..mock.types import LifecycleHooksPath, OpenapiSpecificationPath, PublicDirectoryPath, ResponseFixturesPath

def parse_origin_path_item(path_item: str) -> Tuple[str, str]:
  """
  Parse a single 'path[:origin]' item and return (path, origin).
  Origin supports:
    - scheme://hostname[:port]
    - hostname:port
  """
  s = (path_item or '').strip()
  if not s:
    return (None, None)

  # Handle 'path:scheme://host[:port]' by finding colon before scheme
  if '://' in s:
    scheme_idx = s.rfind('://')
    if scheme_idx > 0:
      colon_before_scheme = s.rfind(':', 0, scheme_idx)
      if colon_before_scheme != -1:
        path = s[:colon_before_scheme].strip()
        origin = s[colon_before_scheme + 1:].strip()
        return (path, origin)
    return (s, None)

  # Handle 'path:hostname:port' (no scheme)
  colons = [i for i, ch in enumerate(s) if ch == ':']
  if len(colons) >= 2:
    first = colons[0]
    path = s[:first].strip()
    origin = s[first + 1:].strip()
    return (path, origin)

  # No origin specified
  return (s, None)

def parse_origin_paths(
  raw: str,
  kind: Optional[Literal['plain', 'public', 'fixtures', 'lifecycle_hooks', 'openapi_specification']] = 'plain'
) -> List[Dict[str, str]]:
  """
  Parse comma-separated 'path[:origin]' items into a list of dicts:
    [{ 'path': str, 'origin': Optional[str] }, ...]
  If kind is:
    - 'plain' or None: returns List[Dict[str, str]]
    - 'lifecycle_hooks': returns List[LifecycleHooksPath]
    - 'public': returns List[PublicDirectoryPath]
    - 'fixtures': returns List[ResponseFixturesPath]
  """
  if not raw:
    return []
    
  items: List[Dict[str, str]] = []
  for token in str(raw).split(','):
    path, origin = parse_origin_path_item(token)
    if path:
      items.append({'path': path, 'origin': origin})

  if kind == 'lifecycle_hooks':
    return [LifecycleHooksPath(origin=i.get('origin'), path=i.get('path')) for i in items]  # type: ignore
  elif kind == 'public':
    return [PublicDirectoryPath(origin=i.get('origin'), path=i.get('path')) for i in items]  # type: ignore
  elif kind == 'fixtures':
    return [ResponseFixturesPath(origin=i.get('origin'), path=i.get('path')) for i in items]  # type: ignore
  elif kind == 'openapi_specification':
    return [OpenapiSpecificationPath(origin=i.get('origin'), path=i.get('path')) for i in items]  # type: ignore
  else:
    return items

def parse_public_directory_paths(raw: str) -> List[PublicDirectoryPath]:
  """
  Convenience wrapper returning List[PublicDirectoryPath] using parse_origin_paths.
  """
  return parse_origin_paths(raw, kind='public')  # type: ignore

def parse_response_fixtures_paths(raw: str) -> List[ResponseFixturesPath]:
  """
  Convenience wrapper returning List[ResponseFixturesPath] using parse_origin_paths.
  """
  return parse_origin_paths(raw, kind='fixtures')  # type: ignore

def parse_lifecycle_hooks_script_paths(raw: str) -> List[LifecycleHooksPath]:
  """
  Convenience wrapper returning List[{'path': str, 'origin': Optional[str]}]
  for lifecycle hooks scripts.
  """
  return parse_origin_paths(raw, kind='lifecycle_hooks')  # type: ignore

def parse_openapi_specification_paths(raw: str) -> List[OpenapiSpecificationPath]:
  """
  Convenience wrapper returning List[OpenapiSpecificationPath] using parse_origin_paths.
  """
  return parse_origin_paths(raw, kind='openapi_specification')  # type: ignore

def _format_origin(scheme: str, host: str, port) -> str:
  """Return ``scheme://host[:port]`` with IPv6 bracketed and default ports omitted."""
  if not scheme or not host:
    return ''
  try:
    if ipaddress.ip_address(host).version == 6:
      host = f"[{host}]"
  except ValueError:
    pass
  origin = f"{scheme}://{host}"
  if port is None:
    return origin
  try:
    port_int = int(port)
  except (TypeError, ValueError):
    return origin
  if scheme == 'https' and port_int == 443:
    return origin
  if scheme == 'http' and port_int == 80:
    return origin
  return f"{origin}:{port_int}"


def split_unbracketed_ipv6_netloc(netloc: str):
  """Split an unbracketed IPv6 ``netloc`` into ``(host, port)``.

  ``urlparse`` leaves ``hostname``/``port`` unusable for ``https://::1/...`` and
  can treat ``::1:8443`` as a single IPv6 address. Prefer ``host:port`` when the
  trailing segment is decimal digits and the remainder is a valid IPv6 host.

  Args:
    netloc: Authority without userinfo (e.g. ``::1`` or ``::1:8443``).

  Returns:
    ``(host, port)`` or ``(None, None)`` when recovery fails.
  """
  if not netloc:
    return None, None
  host_part, sep, maybe_port = netloc.rpartition(':')
  if sep and maybe_port.isdigit():
    try:
      ipaddress.ip_address(host_part)
      return host_part, int(maybe_port)
    except ValueError:
      pass
  try:
    ipaddress.ip_address(netloc)
    return netloc, None
  except ValueError:
    return None, None


def request_origin_from_url(url: str) -> str:
  """
  Build origin from URL string: 'scheme://host[:port]'

  Bracketed IPv6 URLs parse normally. Unbracketed mitmproxy-style URLs such as
  ``https://::1/path`` have ``hostname is None``; recover host (and optional
  port) from ``netloc``.
  """
  try:
    from urllib.parse import urlparse
    parsed = urlparse(url)
    if not parsed.scheme:
      return ''
    host = parsed.hostname
    port = None
    port_error = False
    try:
      port = parsed.port
    except ValueError:
      port = None
      port_error = True
    netloc = (parsed.netloc or '').rsplit('@', 1)[-1]
    # urlparse mishandles unbracketed IPv6 (hostname None, or truncated like
    # ``2001`` with a ValueError on ``.port``). Recover from netloc.
    needs_ipv6_recovery = (
      netloc
      and '[' not in netloc
      and netloc.count(':') >= 2
      and (not host or port_error)
    )
    if needs_ipv6_recovery:
      host, recovered_port = split_unbracketed_ipv6_netloc(netloc)
      if host is None:
        return ''
      if recovered_port is not None:
        port = recovered_port
    return _format_origin(parsed.scheme, host, port)
  except Exception:
    return ''

def request_origin_from_request(request) -> str:
  """
  Extract origin from a mitmproxy Request.

  Prefer ``scheme`` / ``host`` / ``port`` attributes: mitmproxy builds
  ``request.url`` with unbracketed IPv6 (``https://::1/path``), which
  ``urlparse`` cannot read.
  """
  try:
    scheme = getattr(request, 'scheme', None)
    host = getattr(request, 'host', None)
    port = getattr(request, 'port', None)
    origin = _format_origin(scheme, host, port)
    if origin:
      return origin
  except Exception:
    pass
  try:
    return request_origin_from_url(getattr(request, 'url', '') or '')
  except Exception:
    return ''


def url_match_pattern(origin: str) -> str:
  """Return a ``re.fullmatch`` pattern for ``origin`` plus an optional path.

  Configured origins use bracketed IPv6 (``https://[::1]``). mitmproxy
  ``request.url`` uses the unbracketed form (``https://::1/path``). For IPv6
  hosts the pattern accepts either spelling.

  Args:
    origin: Absolute origin such as ``https://[::1]`` or ``https://api.example.com:8443``.

  Returns:
    Regex that matches the origin with an optional path suffix.
  """
  if not origin:
    return ''
  from urllib.parse import urlparse
  parsed = urlparse(origin)
  host = parsed.hostname
  if not parsed.scheme or not host:
    return f'{re.escape(origin)}/?.*?'
  try:
    is_ipv6 = ipaddress.ip_address(host).version == 6
  except ValueError:
    is_ipv6 = False
  # Optional path/query/fragment. Require `/`, `?`, or `#` so a default-port
  # origin does not match `:port`, while still matching facade URLs that strip
  # a trailing slash before the query (``https://host?q=1``).
  path_suffix = '(?:[/?#].*)?'
  if not is_ipv6:
    return f'{re.escape(origin)}{path_suffix}'
  host_pat = rf'\[?{re.escape(host)}\]?'
  port_pat = re.escape(f':{parsed.port}') if parsed.port is not None else ''
  return rf'{re.escape(parsed.scheme)}://{host_pat}{port_pat}{path_suffix}'


def origin_matches(pattern: str, req_origin: str) -> bool:
  """
  Regex match origin pattern to request origin.
  
  Security note:
  - The `pattern` is expected to come from a trusted configuration source, not untrusted user input.
  - Catastrophic backtracking in regular expressions can cause performance issues; if the pattern
    is untrusted, validate or constrain it before use.
  
  Falls back to equality on invalid regex.
  """
  try:
    return bool(re.fullmatch(pattern, req_origin))
  except re.error:
    return pattern == req_origin
