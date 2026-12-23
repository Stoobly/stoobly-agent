import os

import pytest

import stoobly_agent.app.cli.scaffold.templates as templates_pkg
from stoobly_agent.app.cli.scaffold.constants import (
  WORKFLOW_DEVELOP_TYPE,
  WORKFLOW_MOCK_TYPE,
  WORKFLOW_RECORD_TYPE,
  WORKFLOW_TEST_TYPE,
)

WORKFLOWS = (
  WORKFLOW_DEVELOP_TYPE,
  WORKFLOW_MOCK_TYPE,
  WORKFLOW_RECORD_TYPE,
  WORKFLOW_TEST_TYPE,
)


class TestWorkflowInitMkcertAliases:
  """Reverse HTTPS .init must mkcert primary and SERVICE_EXTRA_HOSTS hostnames."""

  @pytest.fixture(params=WORKFLOWS)
  def init_script(self, request):
    path = os.path.join(
      os.path.dirname(templates_pkg.__file__),
      'build',
      'workflows',
      request.param,
      '.init',
    )
    assert os.path.isfile(path), f'missing {path}'
    with open(path) as fp:
      return fp.read()

  def test_mkcerts_service_hostname(self, init_script):
    assert 'ca-cert mkcert "$SERVICE_HOSTNAME"' in init_script

  def test_mkcerts_alias_hosts_from_service_aliases(self, init_script):
    assert "IFS=','" in init_script
    assert 'for extra_host in $_extra_hosts' in init_script
    assert 'ca-cert mkcert "$host"' in init_script

  def test_parses_bracketed_ipv6_aliases(self, init_script):
    assert 'Bracketed IPv6' in init_script
    assert (
      'host="${extra_host#\\[}"' in init_script
      or 'host="${extra_host#[}"' in init_script
    )
