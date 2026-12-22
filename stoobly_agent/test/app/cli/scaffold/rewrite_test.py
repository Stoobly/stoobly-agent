import re
from types import SimpleNamespace

from stoobly_agent.app.cli.scaffold.rewrite import apply_upstream_url_rewrite
from stoobly_agent.app.proxy.utils.origin_path import url_match_pattern
from stoobly_agent.config.constants import method, mode
from stoobly_agent.lib.api.keys.project_key import ProjectKey
import stoobly_agent.app.cli.scaffold.rewrite as rewrite_module


def _origin_pattern(origin: str) -> str:
  return url_match_pattern(origin)

organization_id = "org-id"
project_id = "project-id"

def _settings_with_project_id(project_id: str = project_id):
  return SimpleNamespace(
    proxy=SimpleNamespace(
      intercept=SimpleNamespace(
        project_key=ProjectKey.encode(project_id, organization_id=organization_id)
      )
    )
  )


def _service_config(**overrides):
  config = SimpleNamespace(
    url="https://api.example.test",
    aliases=[],
    local=False,
    hostname="api.example.test",
    port=443,
    scheme="https",
    upstream_hostname="upstream.example.test",
    upstream_port=8443,
    upstream_scheme="https",
  )

  for key, value in overrides.items():
    setattr(config, key, value)

  # Mirror ServiceConfig.origins: primary URL plus alias origins (host[:port]).
  if 'origins' not in overrides:
    origins = []
    if config.url:
      origins.append(config.url)
    scheme = getattr(config, 'scheme', 'https') or 'https'
    primary_port = getattr(config, 'port', None)
    for alias in getattr(config, 'aliases', None) or []:
      if not alias:
        continue
      if '://' in alias:
        origin = alias
      else:
        from urllib.parse import urlparse
        parsed = urlparse(f'//{alias}')
        host = parsed.hostname or ''
        port = parsed.port if parsed.port is not None else primary_port
        origin = f"{scheme}://{host}"
        if not (
          (scheme == 'http' and port == 80) or
          (scheme == 'https' and port == 443)
        ):
          origin = f"{origin}:{port}"
      if origin and origin not in origins:
        origins.append(origin)
    config.origins = origins

  return config


def test_apply_upstream_url_rewrite_skips_when_service_url_missing(monkeypatch):
  called = []
  monkeypatch.setattr(rewrite_module.Settings, "instance", lambda: _settings_with_project_id())
  monkeypatch.setattr(rewrite_module, "set_rewrite_rule", lambda *args, **kwargs: called.append((args, kwargs)))

  service_config = _service_config(url=None)
  apply_upstream_url_rewrite(service_config)

  assert called == []


def test_apply_upstream_url_rewrite_applies_when_upstream_differs(monkeypatch):
  called = []
  monkeypatch.setattr(rewrite_module.Settings, "instance", lambda: _settings_with_project_id())
  monkeypatch.setattr(rewrite_module, "set_rewrite_rule", lambda *args, **kwargs: called.append((args, kwargs)))

  service_config = _service_config()
  apply_upstream_url_rewrite(service_config)

  assert len(called) == 1
  args, kwargs = called[0]
  assert args == (project_id,)
  assert kwargs == {
    "pattern": _origin_pattern("https://api.example.test"),
    "method": [method.GET, method.PATCH, method.POST, method.PUT, method.DELETE, method.OPTIONS],
    "mode": [mode.DEVELOP],
    "hostname": "upstream.example.test",
    "port": 8443,
    "scheme": "https",
  }


def test_apply_upstream_url_rewrite_skips_when_upstream_matches_service(monkeypatch):
  called = []
  monkeypatch.setattr(rewrite_module.Settings, "instance", lambda: _settings_with_project_id())
  monkeypatch.setattr(rewrite_module, "set_rewrite_rule", lambda *args, **kwargs: called.append((args, kwargs)))

  service_config = _service_config(
    upstream_hostname="api.example.test",
    upstream_port=443,
    upstream_scheme="https",
  )
  apply_upstream_url_rewrite(service_config)

  assert called == []


def test_apply_upstream_url_rewrite_skips_aliases(monkeypatch):
  """Aliases keep their request origin; outbound uses --proxy-regular-upstream."""
  called = []
  monkeypatch.setattr(rewrite_module.Settings, "instance", lambda: _settings_with_project_id())
  monkeypatch.setattr(rewrite_module, "set_rewrite_rule", lambda *args, **kwargs: called.append((args, kwargs)))

  # Primary matches upstream so no primary rewrite; alias must not get one either
  # (would turn https://google.com:8080 into https://www.google.com).
  service_config = _service_config(
    url="https://www.google.com",
    hostname="www.google.com",
    port=443,
    scheme="https",
    upstream_hostname="www.google.com",
    upstream_port=443,
    upstream_scheme="https",
    aliases=["google.com:8080"],
  )
  apply_upstream_url_rewrite(service_config)

  assert called == []


def test_apply_upstream_url_rewrite_primary_only_when_upstream_differs(monkeypatch):
  """When upstream differs, only the primary origin gets a develop URL rewrite."""
  called = []
  monkeypatch.setattr(rewrite_module.Settings, "instance", lambda: _settings_with_project_id())
  monkeypatch.setattr(rewrite_module, "set_rewrite_rule", lambda *args, **kwargs: called.append((args, kwargs)))

  service_config = _service_config(
    aliases=["api.staging.example.test"],
  )
  apply_upstream_url_rewrite(service_config)

  patterns = [kwargs["pattern"] for _args, kwargs in called]
  assert patterns == [_origin_pattern("https://api.example.test")]
  assert _origin_pattern("https://api.staging.example.test") not in patterns


def test_apply_upstream_url_rewrite_compares_hostnames_case_insensitively(monkeypatch):
  called = []
  monkeypatch.setattr(rewrite_module.Settings, "instance", lambda: _settings_with_project_id())
  monkeypatch.setattr(rewrite_module, "set_rewrite_rule", lambda *args, **kwargs: called.append((args, kwargs)))

  service_config = _service_config(
    hostname="API.Example.TEST",
    url="https://API.Example.TEST",
    upstream_hostname="API.Example.TEST",
    upstream_port=443,
    upstream_scheme="HTTPS",
  )
  apply_upstream_url_rewrite(service_config)

  assert called == []


def test_apply_upstream_url_rewrite_escapes_ipv6_origin(monkeypatch):
  called = []
  monkeypatch.setattr(rewrite_module.Settings, "instance", lambda: _settings_with_project_id())
  monkeypatch.setattr(rewrite_module, "set_rewrite_rule", lambda *args, **kwargs: called.append((args, kwargs)))

  origin = "https://[::1]"
  service_config = _service_config(
    url=origin,
    hostname="::1",
    origins=[origin],
  )
  apply_upstream_url_rewrite(service_config)

  assert len(called) == 1
  pattern = called[0][1]["pattern"]
  assert pattern == _origin_pattern(origin)
  assert re.fullmatch(pattern, "https://[::1]/")
  assert re.fullmatch(pattern, "https://[::1]/path")
  assert re.fullmatch(pattern, "https://::1/")
  assert re.fullmatch(pattern, "https://::1/path")
  assert not re.fullmatch(pattern, "https://1")
