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
    assert (
      f"traefik.http.services.{SERVICE_ID}.loadbalancer.server.port={SERVICE_PORT}"
      in proxy['labels']
    )
    assert proxy['extends']['service'] == 'context_base'

  def test_build_proxy_base_https_uses_hostsni(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='https',
      port=443,
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    builder.build_proxy_base()

    labels = builder.proxy_base_service['labels']
    assert f"traefik.tcp.routers.{SERVICE_ID}.tls.passthrough=true" in labels
    assert _rule_label(labels) == (
      f"traefik.tcp.routers.{SERVICE_ID}.rule=HostSNI(`{SERVICE_HOSTNAME}`)"
    )

  def test_build_proxy_base_labels_do_not_bake_alias_hostnames(self, tmp_path):
    """Alias hostnames are separate containers that override SERVICE_* env."""
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='http',
      port=80,
      aliases=['alias.example.com', 'other.example.com:8080'],
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    builder.build_proxy_base()

    rule = _rule_label(builder.proxy_base_service['labels'])
    assert rule == (
      f"traefik.http.routers.{SERVICE_ID}.rule=Host(`{SERVICE_HOSTNAME}`)"
    )
    assert 'alias.example.com' not in rule
    assert 'other.example.com' not in rule

  def test_write_builds_proxy_base_only_for_reverse_proxy(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='http',
      port=80,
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
