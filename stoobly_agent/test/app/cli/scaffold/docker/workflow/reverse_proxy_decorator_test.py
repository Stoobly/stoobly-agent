import os
from unittest.mock import MagicMock

from stoobly_agent.app.cli.scaffold.constants import SERVICE_HOSTNAME, STOOBLY_CERTS_DIR
from stoobly_agent.app.cli.scaffold.docker.workflow.reverse_proxy_decorator import ReverseProxyDecorator


def _decorate(config_attrs):
  workflow_builder = MagicMock()
  for key, value in config_attrs.items():
    setattr(workflow_builder.config, key, value)
  workflow_builder.config.openapi_specification = False
  workflow_builder.proxy = 'proxy'
  workflow_builder.services = {'proxy': {'image': 'stoobly'}}

  service_builder = MagicMock()
  service_builder.config = workflow_builder.config
  workflow_builder.service_builder = service_builder

  ReverseProxyDecorator(workflow_builder).decorate()
  return workflow_builder.services['proxy']['command']


class TestReverseProxyDecorator:
  def test_includes_public_and_fixtures_paths(self):
    command = _decorate({
      'upstream_hostname': 'example.com',
      'hostname': 'example.com',
      'scheme': 'http',
      'port': 80,
      'upstream_scheme': 'http',
      'upstream_port': 80,
      'https_hostnames': lambda: [],
    })

    assert '--public-dir-path' in command
    assert 'public' in command
    assert '--response-fixtures-path' in command
    assert 'fixtures.yml' in command

  def test_passes_certs_for_primary_and_https_aliases(self):
    command = _decorate({
      'upstream_hostname': 'api.example.com',
      'hostname': 'api.example.com',
      'scheme': 'https',
      'port': 443,
      'upstream_scheme': 'https',
      'upstream_port': 443,
      'https_hostnames': lambda: ['api.example.com', 'alias.example.com'],
    })

    cert_flags = [i for i, part in enumerate(command) if part == '--certs']
    assert len(cert_flags) == 2
    assert command[cert_flags[0] + 1] == os.path.join(
      STOOBLY_CERTS_DIR, f'{SERVICE_HOSTNAME}-joined.pem'
    )
    assert command[cert_flags[1] + 1] == os.path.join(
      STOOBLY_CERTS_DIR, 'alias.example.com-joined.pem'
    )
