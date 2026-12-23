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

  def test_build_proxy_base_only_enables_traefik(self, tmp_path):
    """Router labels belong on workflow proxy/alias services, not proxy_base."""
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
    assert proxy['labels'] == ['traefik.enable=true']
    assert proxy['extends']['service'] == 'context_base'

  def test_traefik_proxy_labels_http_host_rule(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='http',
      port=80,
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    labels = builder.traefik_proxy_labels(SERVICE_ID, SERVICE_HOSTNAME, SERVICE_PORT)

    assert f"traefik.http.routers.{SERVICE_ID}.entrypoints={SERVICE_PORT}" in labels
    assert _rule_label(labels) == (
      f"traefik.http.routers.{SERVICE_ID}.rule=Host(`{SERVICE_HOSTNAME}`)"
    )
    assert (
      f"traefik.http.services.{SERVICE_ID}.loadbalancer.server.port={SERVICE_PORT}"
      in labels
    )

  def test_traefik_proxy_labels_https_hostsni(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='https',
      port=443,
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    labels = builder.traefik_proxy_labels(SERVICE_ID, SERVICE_HOSTNAME, SERVICE_PORT)

    assert f"traefik.tcp.routers.{SERVICE_ID}.tls.passthrough=true" in labels
    assert _rule_label(labels) == (
      f"traefik.tcp.routers.{SERVICE_ID}.rule=HostSNI(`{SERVICE_HOSTNAME}`)"
    )

  def test_traefik_proxy_labels_bake_concrete_alias_values(self, tmp_path):
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='http',
      port=80,
      aliases=['alias.example.com'],
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    labels = builder.traefik_proxy_labels('abc123', 'alias.example.com', 8080)

    assert 'traefik.http.routers.abc123.entrypoints=8080' in labels
    assert _rule_label(labels) == (
      'traefik.http.routers.abc123.rule=Host(`alias.example.com`)'
    )

  def test_traefik_http_host_rule_brackets_ipv6_alias(self, tmp_path):
    """HTTP Host() must match Host: [::1] from clients."""
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='http',
      port=80,
      aliases=['::1'],
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    labels = builder.traefik_proxy_labels('ipv6abc', '::1', 80)

    assert _rule_label(labels) == (
      'traefik.http.routers.ipv6abc.rule=Host(`[::1]`)'
    )

  def test_traefik_tls_ip_alias_uses_wildcard_hostsni(self, tmp_path):
    """TLS to an IP sends no SNI; HostSNI(`*`) catches those connections."""
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='https',
      port=443,
      aliases=['::1', '127.0.0.1'],
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    ipv6_labels = builder.traefik_proxy_labels('ipv6tls', '::1', 443)
    assert _rule_label(ipv6_labels) == (
      'traefik.tcp.routers.ipv6tls.rule=HostSNI(`*`)'
    )

    ipv4_labels = builder.traefik_proxy_labels('ipv4tls', '127.0.0.1', 8443)
    assert _rule_label(ipv4_labels) == (
      'traefik.tcp.routers.ipv4tls.rule=HostSNI(`*`)'
    )

  def test_traefik_tls_ip_rule_hostname_override_avoids_duplicate_wildcard(
    self, tmp_path
  ):
    """Callers can force a non-wildcard rule when catch-all is already used."""
    config = _service_config(
      tmp_path,
      hostname='api.example.com',
      scheme='https',
      port=443,
    )
    builder = DockerServiceBuilder(config, app_builder=_app_builder(tmp_path))

    labels = builder.traefik_proxy_labels(
      'secondip', '127.0.0.1', 443, rule_hostname='127.0.0.1'
    )
    assert _rule_label(labels) == (
      'traefik.tcp.routers.secondip.rule=HostSNI(`127.0.0.1`)'
    )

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
