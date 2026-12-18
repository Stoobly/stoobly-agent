from unittest.mock import MagicMock

import pytest

from stoobly_agent.app.cli.scaffold.constants import (
  PROXY_MODE_FORWARD,
  PROXY_MODE_REVERSE,
  SERVICE_HOSTNAME,
  SERVICE_ID,
  SERVICE_PORT,
)
from stoobly_agent.app.cli.scaffold.docker.service.builder import DockerServiceBuilder
from stoobly_agent.app.cli.scaffold.service_config import ServiceConfig


def _app_builder(tmp_path):
  app_builder = MagicMock()
  app_builder.compose_file_path = str(tmp_path / '.docker-compose.base.yml')
  app_builder.context_base = 'context_base'
  app_builder.stoobly_base = 'stoobly_base'
  return app_builder


def _service_config(tmp_path, **kwargs):
  service_dir = tmp_path / 'myservice'
  service_dir.mkdir()
  return ServiceConfig(str(service_dir), **kwargs)


def _rule_label(labels):
  return next(label for label in labels if '.rule=' in label)


class TestDockerServiceBuilder:
  def test_build_proxy_base_without_hostname_is_noop(self, tmp_path):
    config = _service_config(tmp_path, scheme='http', port=80)
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    builder.build_proxy_base()

    assert builder.proxy_base_service is None

  def test_build_proxy_base_http_rule_uses_primary_hostname_env(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='http',
      port=80,
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    builder.build_proxy_base()

    proxy = builder.proxy_base_service
    assert proxy is not None
    assert f"traefik.http.routers.{SERVICE_ID}.entrypoints={SERVICE_PORT}" in proxy['labels']
    assert _rule_label(proxy['labels']) == (
      f"traefik.http.routers.{SERVICE_ID}.rule=Host(`{SERVICE_HOSTNAME}`)"
    )
    assert proxy['extends']['service'] == 'context_base'

  def test_build_proxy_base_http_includes_same_scheme_aliases(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='http',
      port=80,
      aliases=[
        'http://alias.example.com',
        'https://secure.example.com',
        'http://api.example.com',
      ],
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    builder.build_proxy_base()

    rule = _rule_label(builder.proxy_base_service['labels'])
    assert f"Host(`{SERVICE_HOSTNAME}`)" in rule
    assert 'Host(`alias.example.com`)' in rule
    # Cross-scheme alias is deferred / excluded from this router.
    assert 'secure.example.com' not in rule
    # Alias equal to primary hostname is skipped.
    assert rule.count('api.example.com') == 0

  def test_build_proxy_base_https_uses_hostsni_for_tls_aliases(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='https',
      port=443,
      aliases=[
        'https://alias.example.com',
        'http://plain.example.com',
      ],
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    builder.build_proxy_base()

    labels = builder.proxy_base_service['labels']
    assert f"traefik.tcp.routers.{SERVICE_ID}.tls.passthrough=true" in labels
    rule = _rule_label(labels)
    assert f"HostSNI(`{SERVICE_HOSTNAME}`)" in rule
    assert 'HostSNI(`alias.example.com`)' in rule
    assert 'plain.example.com' not in rule

  def test_write_builds_proxy_base_only_for_reverse_proxy(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='http',
      port=80,
      aliases=['http://alias.example.com'],
    )
    config.app_config.proxy_mode = PROXY_MODE_FORWARD
    forward_builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))
    forward_builder.write()
    assert forward_builder.proxy_base_service is None
    assert forward_builder.init_base_service is not None

    config.app_config.proxy_mode = PROXY_MODE_REVERSE
    reverse_builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))
    reverse_builder.write()
    assert reverse_builder.proxy_base_service is not None
    assert 'Host(`alias.example.com`)' in _rule_label(
      reverse_builder.proxy_base_service['labels']
    )

  def test_detached_extends_stoobly_base(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='http',
      port=80,
      detached=True,
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    builder.build_proxy_base()

    assert builder.proxy_base_service['extends']['service'] == 'stoobly_base'
