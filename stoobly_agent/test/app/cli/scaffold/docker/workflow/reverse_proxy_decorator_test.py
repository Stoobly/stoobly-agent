import os
from unittest.mock import MagicMock

from stoobly_agent.app.cli.scaffold.constants import (
  SERVICE_HOSTNAME,
  SERVICE_PORT,
  SERVICE_UPSTREAM_HOSTNAME,
  SERVICE_UPSTREAM_PORT,
  SERVICE_UPSTREAM_SCHEME,
  STOOBLY_CERTS_DIR,
)
from stoobly_agent.app.cli.scaffold.docker.workflow.reverse_proxy_decorator import (
  ReverseProxyDecorator,
)


def _decorate(
  config_attrs,
  proxy_services=None,
  proxy_aliases=None,
  alias_targets=None,
  namespace=None,
):
  workflow_builder = MagicMock()
  for key, value in config_attrs.items():
    setattr(workflow_builder.config, key, value)
  if 'openapi_specification' not in config_attrs:
    workflow_builder.config.openapi_specification = False
  workflow_builder.config.alias_proxy_targets.return_value = alias_targets or []
  workflow_builder.proxy = 'myservice.proxy'
  if namespace is not None:
    workflow_builder.namespace = namespace
  workflow_builder.proxy_services = proxy_services or ['myservice.proxy']
  workflow_builder.proxy_aliases = proxy_aliases or []
  workflow_builder.services = {
    name: {'image': 'stoobly'} for name in workflow_builder.proxy_services
  }

  service_builder = MagicMock()
  service_builder.config = workflow_builder.config
  workflow_builder.service_builder = service_builder

  ReverseProxyDecorator(workflow_builder).decorate()
  return workflow_builder.services


class TestReverseProxyDecorator:
  def test_includes_public_and_fixtures_paths(self):
    services = _decorate({
      'upstream_hostname': 'example.com',
      'hostname': 'example.com',
      'scheme': 'http',
      'port': 80,
      'upstream_scheme': 'http',
      'upstream_port': 80,
    })

    command = services['myservice.proxy']['command']
    assert '--public-dir-path' in command
    assert 'public' in command
    assert '--response-fixtures-path' in command
    assert 'fixtures.yml' in command

  def test_openapi_uses_container_relative_path(self, tmp_path):
    openapi = tmp_path / 'openapi.yml'
    openapi.write_text('openapi: 3.0.0\n')
    services = _decorate({
      'upstream_hostname': 'example.com',
      'hostname': 'example.com',
      'scheme': 'http',
      'port': 80,
      'upstream_scheme': 'http',
      'upstream_port': 80,
      'openapi_specification': True,
      'openapi_specification_path': str(openapi),
    })

    command = services['myservice.proxy']['command']
    assert '--openapi-specification-path' in command
    assert command[command.index('--openapi-specification-path') + 1] == (
      '../openapi.yml'
    )
    assert str(openapi) not in command

  def test_openapi_omitted_when_host_file_missing(self):
    services = _decorate({
      'upstream_hostname': 'example.com',
      'hostname': 'example.com',
      'scheme': 'http',
      'port': 80,
      'upstream_scheme': 'http',
      'upstream_port': 80,
      'openapi_specification': True,
      'openapi_specification_path': '/nonexistent/openapi.yml',
    })

    command = services['myservice.proxy']['command']
    assert '--openapi-specification-path' not in command

  def test_https_uses_service_hostname_cert_token(self):
    services = _decorate({
      'upstream_hostname': 'api.example.com',
      'hostname': 'api.example.com',
      'scheme': 'https',
      'port': 443,
      'upstream_scheme': 'https',
      'upstream_port': 443,
    })

    command = services['myservice.proxy']['command']
    assert command.count('--certs') == 1
    assert os.path.join(STOOBLY_CERTS_DIR, f'{SERVICE_HOSTNAME}-joined.pem') in command
    assert f"{SERVICE_PORT}" in command

  def test_alias_proxy_bakes_concrete_port_certs_and_reverse_mode(self):
    """Aliases must not reuse primary regular mode or ${SERVICE_*} host tokens."""
    alias_name = 'myservice.alias_example_com.proxy'
    services = _decorate(
      {
        'upstream_hostname': 'api.example.com',
        'hostname': 'api.example.com',
        'scheme': 'https',
        'port': 443,
        'upstream_scheme': 'https',
        'upstream_port': 443,
      },
      proxy_services=['myservice.proxy', alias_name],
      proxy_aliases=[alias_name],
      alias_targets=[
        ('alias.example.com', 8443, 'abc', 'alias_example_com', False),
      ],
    )

    primary = services['myservice.proxy']['command']
    assert primary[primary.index('--proxy-mode') + 1] == 'regular'
    assert f"{SERVICE_PORT}" in primary
    assert os.path.join(STOOBLY_CERTS_DIR, f'{SERVICE_HOSTNAME}-joined.pem') in primary

    alias_cmd = services[alias_name]['command']
    expected_mode = 'reverse:https://alias.example.com:8443'
    assert alias_cmd[alias_cmd.index('--proxy-mode') + 1] == expected_mode
    assert alias_cmd[alias_cmd.index('--proxy-port') + 1] == '8443'
    assert os.path.join(
      STOOBLY_CERTS_DIR, 'alias.example.com-joined.pem'
    ) in alias_cmd
    assert SERVICE_HOSTNAME not in ' '.join(
      a for a in alias_cmd if isinstance(a, str) and 'joined.pem' in a
    )
    assert '--proxy-regular-upstream' not in alias_cmd

  def test_google_style_alias_reverses_to_alias_not_service(self):
    """Alias google.com:8080 reverse-proxies to itself; Traefik demuxes Host."""
    alias_name = 'google.google_com.proxy'
    services = _decorate(
      {
        'upstream_hostname': 'www.google.com',
        'hostname': 'www.google.com',
        'scheme': 'https',
        'port': 443,
        'upstream_scheme': 'https',
        'upstream_port': 443,
      },
      proxy_services=['myservice.proxy', alias_name],
      proxy_aliases=[alias_name],
      alias_targets=[
        ('google.com', 8080, 'abc', 'google_com', False),
      ],
    )

    alias_cmd = services[alias_name]['command']
    assert alias_cmd[alias_cmd.index('--proxy-mode') + 1] == (
      'reverse:https://google.com:8080'
    )
    assert alias_cmd[alias_cmd.index('--proxy-port') + 1] == '8080'
    assert '--proxy-regular-upstream' not in alias_cmd
    assert f"{SERVICE_UPSTREAM_HOSTNAME}:{SERVICE_UPSTREAM_PORT}" not in (
      alias_cmd[alias_cmd.index('--proxy-mode') + 1]
    )

  def test_ipv6_extra_host_reverse_spec_is_bracketed(self):
    """mitmproxy rejects reverse:https://::1:port; bracket the host."""
    alias_name = 'myservice.1.proxy'
    services = _decorate(
      {
        'upstream_hostname': 'api.example.com',
        'hostname': 'api.example.com',
        'scheme': 'http',
        'port': 80,
        'upstream_scheme': 'http',
        'upstream_port': 80,
      },
      proxy_services=['myservice.proxy', alias_name],
      proxy_aliases=[alias_name],
      alias_targets=[('::1', 8080, 'abc', '1', False)],
    )

    alias_cmd = services[alias_name]['command']
    assert alias_cmd[alias_cmd.index('--proxy-mode') + 1] == (
      'reverse:http://[::1]:8080'
    )

  def test_inherited_alias_port_tracks_service_port_env(self):
    """Aliases without :port should use ${SERVICE_PORT} for update refresh."""
    alias_name = 'myservice.google_com.proxy'
    services = _decorate(
      {
        'upstream_hostname': 'www.google.com',
        'hostname': 'www.google.com',
        'scheme': 'https',
        'port': 443,
        'upstream_scheme': 'https',
        'upstream_port': 443,
      },
      proxy_services=['myservice.proxy', alias_name],
      proxy_aliases=[alias_name],
      alias_targets=[('google.com', 443, 'abc', 'google_com', True)],
    )
    alias_cmd = services[alias_name]['command']
    assert alias_cmd[alias_cmd.index('--proxy-port') + 1] == SERVICE_PORT
    assert alias_cmd[alias_cmd.index('--proxy-mode') + 1] == (
      f"reverse:https://google.com:{SERVICE_PORT}"
    )

  def test_local_alias_gets_proxy_regular_upstream_mapping(self):
    """--local reverse proxies remap host:port and keep the public listen port."""
    alias_name = 'web.stoobly_com.proxy'
    # Destination uses SERVICE_PORT (listen), not SERVICE_UPSTREAM_PORT.
    local_spec = (
      f"{SERVICE_UPSTREAM_SCHEME}://"
      f"{SERVICE_UPSTREAM_HOSTNAME}:{SERVICE_PORT}"
    )
    services = _decorate(
      {
        'upstream_hostname': 'host.docker.internal',
        'hostname': 'local.stoobly.com',
        'scheme': 'http',
        'port': 81,
        'upstream_scheme': 'http',
        'upstream_port': 80,
      },
      proxy_services=['myservice.proxy', alias_name],
      proxy_aliases=[alias_name],
      alias_targets=[('stoobly.com', 81, 'abc', 'stoobly_com', True)],
    )

    primary = services['myservice.proxy']['command']
    assert primary[primary.index('--proxy-mode') + 1] == (
      f"upstream:{local_spec}"
    )
    assert '--proxy-regular-upstream' in primary
    assert (
      f"{SERVICE_HOSTNAME}:{SERVICE_PORT}={local_spec}"
    ) in primary

    alias_cmd = services[alias_name]['command']
    assert alias_cmd[alias_cmd.index('--proxy-mode') + 1] == (
      f"upstream:{local_spec}"
    )
    assert '--proxy-regular-upstream' in alias_cmd
    assert f"stoobly.com:{SERVICE_PORT}={local_spec}" in alias_cmd

  def test_local_explicit_alias_port_is_maintained(self):
    """Explicit --extra-host host:port keeps that port in mode and remap SPEC."""
    alias_name = 'web.stoobly_com_8443.proxy'
    alias_spec = (
      f"{SERVICE_UPSTREAM_SCHEME}://"
      f"{SERVICE_UPSTREAM_HOSTNAME}:8443"
    )
    services = _decorate(
      {
        'upstream_hostname': 'host.docker.internal',
        'hostname': 'local.stoobly.com',
        'scheme': 'http',
        'port': 81,
        'upstream_scheme': 'http',
        'upstream_port': 80,
      },
      proxy_services=['myservice.proxy', alias_name],
      proxy_aliases=[alias_name],
      alias_targets=[('stoobly.com', 8443, 'abc', 'stoobly_com_8443', False)],
    )

    alias_cmd = services[alias_name]['command']
    assert alias_cmd[alias_cmd.index('--proxy-port') + 1] == '8443'
    assert alias_cmd[alias_cmd.index('--proxy-mode') + 1] == (
      f"upstream:{alias_spec}"
    )
    assert f"stoobly.com:8443={alias_spec}" in alias_cmd

  def test_matching_primary_upstream_skips_regular_upstream_flag(self):
    """When primary host:port equals upstream, regular mode needs no remap."""
    services = _decorate({
      'upstream_hostname': 'example.com',
      'hostname': 'example.com',
      'scheme': 'http',
      'port': 80,
      'upstream_scheme': 'http',
      'upstream_port': 80,
    })
    assert '--proxy-regular-upstream' not in services['myservice.proxy']['command']

  def test_hostname_alias_after_skipped_ip_keeps_correct_command(self):
    """Pair by compose name so a skipped HTTPS IP does not shift later aliases."""
    ip_name = 'myservice.127_0_0_1.proxy'
    host_name = 'myservice.alias_example_com.proxy'
    # Builder would skip the second IP on 443; only first IP + hostname exist.
    services = _decorate(
      {
        'upstream_hostname': 'api.example.com',
        'hostname': 'api.example.com',
        'scheme': 'https',
        'port': 443,
        'upstream_scheme': 'https',
        'upstream_port': 443,
      },
      proxy_services=['myservice.proxy', ip_name, host_name],
      proxy_aliases=[ip_name, host_name],
      alias_targets=[
        ('127.0.0.1', 443, 'ip1', '127_0_0_1', True),
        ('::1', 443, 'ip2', '1', True),  # skipped at build time
        ('alias.example.com', 8443, 'host', 'alias_example_com', False),
      ],
      namespace='myservice',
    )

    host_cmd = services[host_name]['command']
    assert host_cmd[host_cmd.index('--proxy-port') + 1] == '8443'
    assert os.path.join(
      STOOBLY_CERTS_DIR, 'alias.example.com-joined.pem'
    ) in host_cmd
