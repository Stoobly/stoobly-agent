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


def _rule_label(labels, router_name=SERVICE_ID):
  prefix = f'.routers.{router_name}.rule='
  return next(label for label in labels if prefix in label)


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
    assert f"traefik.http.routers.{SERVICE_ID}.service={SERVICE_ID}" in proxy['labels']
    assert f"traefik.http.services.{SERVICE_ID}.loadbalancer.server.port={SERVICE_PORT}" in proxy['labels']
    assert _rule_label(proxy['labels']) == (
      f"traefik.http.routers.{SERVICE_ID}.rule=Host(`{SERVICE_HOSTNAME}`)"
    )
    assert proxy['extends']['service'] == 'context_base'

  def test_build_proxy_base_http_includes_same_port_alias_hostnames(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='http',
      port=80,
      aliases=[
        'alias.example.com',
        'api.example.com',
      ],
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    builder.build_proxy_base()

    rule = _rule_label(builder.proxy_base_service['labels'])
    assert f"Host(`{SERVICE_HOSTNAME}`)" in rule
    assert 'Host(`alias.example.com`)' in rule
    # Alias equal to primary hostname on primary port is skipped.
    assert rule.count('api.example.com') == 0

  def test_build_proxy_base_https_uses_hostsni_and_separate_port_router(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='https',
      port=443,
      aliases=[
        'alias.example.com',
        'other.example.com:8443',
      ],
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    builder.build_proxy_base()

    labels = builder.proxy_base_service['labels']
    assert f"traefik.tcp.services.{SERVICE_ID}.loadbalancer.server.port={SERVICE_PORT}" in labels

    primary_rule = _rule_label(labels, SERVICE_ID)
    assert f"traefik.tcp.routers.{SERVICE_ID}.tls.passthrough=true" in labels
    assert f"traefik.tcp.routers.{SERVICE_ID}.service={SERVICE_ID}" in labels
    assert f"HostSNI(`{SERVICE_HOSTNAME}`)" in primary_rule
    assert 'HostSNI(`alias.example.com`)' in primary_rule
    assert 'other.example.com' not in primary_rule

    alias_router = f'{SERVICE_ID}-8443'
    assert f"traefik.tcp.routers.{alias_router}.entrypoints=8443" in labels
    assert f"traefik.tcp.routers.{alias_router}.tls.passthrough=true" in labels
    assert f"traefik.tcp.routers.{alias_router}.service={SERVICE_ID}" in labels
    alias_rule = _rule_label(labels, alias_router)
    assert alias_rule == (
      f"traefik.tcp.routers.{alias_router}.rule=HostSNI(`other.example.com`)"
    )

  def test_build_proxy_base_http_multi_port_aliases_share_backend(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='http',
      port=80,
      aliases=[
        'alias.example.com:8080',
        'other.example.com:8080',
        'third.example.com:9090',
      ],
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    builder.build_proxy_base()

    labels = builder.proxy_base_service['labels']
    assert f"traefik.http.services.{SERVICE_ID}.loadbalancer.server.port={SERVICE_PORT}" in labels
    assert _rule_label(labels, SERVICE_ID) == (
      f"traefik.http.routers.{SERVICE_ID}.rule=Host(`{SERVICE_HOSTNAME}`)"
    )

    router_8080 = f'{SERVICE_ID}-8080'
    assert f"traefik.http.routers.{router_8080}.entrypoints=8080" in labels
    assert f"traefik.http.routers.{router_8080}.service={SERVICE_ID}" in labels
    rule_8080 = _rule_label(labels, router_8080)
    assert 'Host(`alias.example.com`)' in rule_8080
    assert 'Host(`other.example.com`)' in rule_8080

    router_9090 = f'{SERVICE_ID}-9090'
    assert f"traefik.http.routers.{router_9090}.entrypoints=9090" in labels
    assert _rule_label(labels, router_9090) == (
      f"traefik.http.routers.{router_9090}.rule=Host(`third.example.com`)"
    )

  def test_write_builds_proxy_base_only_for_reverse_proxy(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='http',
      port=80,
      aliases=['alias.example.com'],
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
