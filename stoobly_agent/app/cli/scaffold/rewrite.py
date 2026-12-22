from urllib.parse import urlparse

from stoobly_agent.app.cli.helpers.set_rewrite_rule_service import set_rewrite_rule
from stoobly_agent.app.cli.scaffold.service_config import ServiceConfig
from stoobly_agent.app.settings import Settings
from stoobly_agent.config.constants import method, mode
from stoobly_agent.lib.api.keys.project_key import ProjectKey

def apply_upstream_url_rewrite(service_config: ServiceConfig) -> None:
  """
  If effective upstream differs from the **primary** public origin, persist a
  develop-mode URL rewrite rule mapping that primary origin to upstream.

  Alias origins are not rewritten here. A request to an alias (e.g.
  ``https://google.com:8080`` when the primary is ``https://www.google.com``)
  must keep that alias URL. Non-local forward does not remap aliases; ``--local``
  forward remaps public hosts to ``host.docker.internal``/``localhost`` on the
  same listen port via ``--proxy-regular-upstream``. Reverse non-local alias
  containers reverse to the alias origin itself; ``--local`` uses
  ``host.docker.internal`` on the alias listen port.
  """
  origin = getattr(service_config, 'url', None) or ''
  if not origin:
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
