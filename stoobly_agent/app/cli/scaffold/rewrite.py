from urllib.parse import urlparse

from stoobly_agent.app.cli.helpers.set_rewrite_rule_service import set_rewrite_rule
from stoobly_agent.app.cli.scaffold.service_config import ServiceConfig
from stoobly_agent.app.settings import Settings
from stoobly_agent.config.constants import method, mode
from stoobly_agent.lib.api.keys.project_key import ProjectKey

def apply_upstream_url_rewrite(service_config: ServiceConfig) -> None:
  """
  If effective upstream hostname, port, or scheme differs from a service public
  origin (primary or alias), persist a develop-mode URL rewrite rule mapping
  that origin to upstream.
  """
  origins = getattr(service_config, 'origins', None)
  if not isinstance(origins, (list, tuple)):
    url = getattr(service_config, 'url', None)
    origins = [url] if url else []
  origins = [origin for origin in origins if origin]
  if not origins:
    return

  upstream_hostname = (service_config.upstream_hostname or '').lower()
  upstream_port = service_config.upstream_port
  upstream_scheme = (service_config.upstream_scheme or '').lower()

  settings: Settings = Settings.instance()
  project_key = ProjectKey(settings.proxy.intercept.project_key)
  methods = [
    method.GET, method.PATCH, method.POST, method.PUT, method.DELETE, method.OPTIONS
  ]
  modes = [mode.DEVELOP]
  from stoobly_agent.app.proxy.utils.origin_path import url_match_pattern

  for origin in origins:
    parsed = urlparse(origin)
    origin_hostname = (parsed.hostname or '').lower()
    origin_scheme = (parsed.scheme or '').lower()
    if parsed.port is not None:
      origin_port = parsed.port
    elif origin_scheme == 'https':
      origin_port = 443
    else:
      origin_port = 80

    if (
      upstream_hostname != origin_hostname
      or upstream_port != origin_port
      or upstream_scheme != origin_scheme
    ):
      set_rewrite_rule(
        project_key.id,
        # Match mitmproxy request.url (unbracketed IPv6) and bracketed origins.
        pattern=url_match_pattern(origin),
        method=methods,
        mode=modes,
        hostname=service_config.upstream_hostname,
        port=upstream_port,
        scheme=service_config.upstream_scheme,
      )
