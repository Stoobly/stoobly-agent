import os
from unittest.mock import MagicMock

from stoobly_agent.app.cli.scaffold.constants import SERVICE_HOSTNAME, SERVICE_PORT, STOOBLY_CERTS_DIR
from stoobly_agent.app.cli.scaffold.docker.workflow.reverse_proxy_decorator import ReverseProxyDecorator


def _decorate(config_attrs, proxy_services=None):
  workflow_builder = MagicMock()
  for key, value in config_attrs.items():
    setattr(workflow_builder.config, key, value)
  workflow_builder.config.openapi_specification = False
  workflow_builder.proxy = 'myservice.proxy'
  workflow_builder.proxy_services = proxy_services or ['myservice.proxy']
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

  def test_applies_command_to_alias_proxy_services(self):
    services = _decorate(
      {
        'upstream_hostname': 'api.example.com',
        'hostname': 'api.example.com',
        'scheme': 'https',
        'port': 443,
        'upstream_scheme': 'https',
        'upstream_port': 443,
      },
      proxy_services=['myservice.proxy', 'myservice.proxy.alias-abc'],
    )

    for name in ('myservice.proxy', 'myservice.proxy.alias-abc'):
      command = services[name]['command']
      assert '--proxy-port' in command
      assert f"{SERVICE_PORT}" in command
      assert os.path.join(STOOBLY_CERTS_DIR, f'{SERVICE_HOSTNAME}-joined.pem') in command
