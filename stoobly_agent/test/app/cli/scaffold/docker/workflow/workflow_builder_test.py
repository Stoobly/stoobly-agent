from unittest.mock import MagicMock

from stoobly_agent.app.cli.scaffold.constants import (
  SERVICE_HOSTNAME_ENV,
  SERVICE_PORT_ENV,
  WORKFLOW_CONTAINER_PROXY_ALIAS_TEMPLATE,
)
from stoobly_agent.app.cli.scaffold.docker.workflow.builder import DockerWorkflowBuilder
from stoobly_agent.app.cli.scaffold.service_config import ServiceConfig


def _service_builder(tmp_path, **kwargs):
  service_dir = tmp_path / 'myservice'
  service_dir.mkdir()
  config = ServiceConfig(str(service_dir), **kwargs)
  config.app_config.proxy_mode = 'reverse'

  app_builder = MagicMock()
  app_builder.compose_file_path = str(tmp_path / '.docker-compose.base.yml')
  app_builder.context_base = 'context_base'
  app_builder.stoobly_base = 'stoobly_base'
  app_builder.context_docker_file_path = str(tmp_path / 'Dockerfile.context')

  from stoobly_agent.app.cli.scaffold.docker.service.builder import DockerServiceBuilder
  service_builder = DockerServiceBuilder(config, app_builder=app_builder)
  service_builder.build_proxy_base()
  service_builder.build_init_base()
  return service_builder


class TestDockerWorkflowBuilderAliasProxies:
  def test_builds_one_proxy_service_per_alias_host_port(self, tmp_path):
    service_builder = _service_builder(
      tmp_path,
      hostname='api.example.com',
      scheme='https',
      port=443,
      aliases=[
        'alias.example.com',
        'other.example.com:8443',
        'api.example.com',  # same as primary — skipped
      ],
    )
    workflow_path = tmp_path / 'myservice' / 'mock'
    workflow_path.mkdir()
    builder = DockerWorkflowBuilder(str(workflow_path), service_builder)
    builder.build_all()

    assert builder.proxy in builder.services
    assert len(builder.proxy_aliases) == 2
    assert builder.proxy_services == [builder.proxy] + builder.proxy_aliases

    targets = {
      (host, port): (service_id, slug, inherited)
      for host, port, service_id, slug, inherited in (
        service_builder.config.alias_proxy_targets()
      )
    }
    assert ('alias.example.com', 443) in targets
    assert ('other.example.com', 8443) in targets
    assert targets[('alias.example.com', 443)][1] == 'alias_example_com'
    assert targets[('alias.example.com', 443)][2] is True
    assert targets[('other.example.com', 8443)][1] == 'other_example_com'
    assert targets[('other.example.com', 8443)][2] is False
    assert targets[('alias.example.com', 443)][0] == '${SERVICE_ID}-alias_example_com'
    assert targets[('other.example.com', 8443)][0] == '${SERVICE_ID}-other_example_com'

    for (hostname, port), (service_id, alias_slug, inherited) in targets.items():
      name = WORKFLOW_CONTAINER_PROXY_ALIAS_TEMPLATE.format(
        service_name='myservice',
        alias_slug=alias_slug,
      )
      assert name == f'myservice.{alias_slug}.proxy'
      assert name in builder.services
      alias_service = builder.services[name]
      assert alias_service['environment'] == {
        SERVICE_HOSTNAME_ENV: hostname,
        SERVICE_PORT_ENV: str(port),
      }
      assert alias_service['env_file'] == ['.env']
      # Must not extend proxy_base (stale templated HostSNI would merge in).
      assert alias_service['extends']['service'] == 'context_base'
      labels = alias_service['labels']
      assert any(
        f'routers.{service_id}.rule=' in label and f'`{hostname}`' in label
        for label in labels
      )
      expected_port = '${SERVICE_PORT}' if inherited else str(port)
      assert any(
        f'routers.{service_id}.entrypoints={expected_port}' in label
        for label in labels
      )
      assert not any('${SERVICE_HOSTNAME}' in label for label in labels)

  def test_alias_environment_omits_env_name_vars(self, tmp_path):
    service_builder = _service_builder(
      tmp_path,
      hostname='api.example.com',
      scheme='https',
      port=443,
      aliases=['alias.example.com'],
    )
    service_builder.with_env(['TEST'])
    service_builder.build_proxy_base()
    assert 'TEST' in service_builder.proxy_base_service['environment']

    workflow_path = tmp_path / 'myservice' / 'mock'
    workflow_path.mkdir()
    builder = DockerWorkflowBuilder(str(workflow_path), service_builder)
    builder.build_all()

    alias_name = builder.proxy_aliases[0]
    assert 'TEST' not in builder.services[alias_name]['environment']
    assert builder.services[alias_name]['env_file'] == ['.env']

  def test_alias_labels_use_alias_hostname_not_primary(self, tmp_path):
    service_builder = _service_builder(
      tmp_path,
      hostname='www.google.com',
      scheme='https',
      port=443,
      aliases=['google.com'],
    )
    workflow_path = tmp_path / 'myservice' / 'record'
    workflow_path.mkdir()
    builder = DockerWorkflowBuilder(str(workflow_path), service_builder)
    builder.build_all()

    targets = service_builder.config.alias_proxy_targets()
    assert len(targets) == 1
    hostname, port, service_id, alias_slug, inherited = targets[0]
    assert hostname == 'google.com'
    assert alias_slug == 'google_com'
    assert inherited is True
    assert service_id == '${SERVICE_ID}-google_com'

    name = WORKFLOW_CONTAINER_PROXY_ALIAS_TEMPLATE.format(
      service_name='myservice',
      alias_slug=alias_slug,
    )
    assert name == 'myservice.google_com.proxy'
    labels = builder.services[name]['labels']
    rule = next(label for label in labels if '.rule=' in label)
    assert rule == (
      f'traefik.tcp.routers.{service_id}.rule=HostSNI(`google.com`)'
    )
    assert any(
      f'entrypoints=${{SERVICE_PORT}}' in label for label in labels
    )

  def test_alias_compose_slug_disambiguates_same_host_different_ports(self, tmp_path):
    service_builder = _service_builder(
      tmp_path,
      hostname='www.google.com',
      scheme='https',
      port=443,
      aliases=['google.com', 'google.com:8443'],
    )
    targets = service_builder.config.alias_proxy_targets()
    slugs = [slug for _h, _p, _id, slug, _inh in targets]
    assert slugs == ['google_com', 'google_com_8443']
    assert 'myservice.google_com.proxy' == (
      WORKFLOW_CONTAINER_PROXY_ALIAS_TEMPLATE.format(
        service_name='myservice', alias_slug='google_com'
      )
    )

  def test_primary_proxy_uses_env_interpolated_traefik_labels(self, tmp_path):
    service_builder = _service_builder(
      tmp_path,
      hostname='api.example.com',
      scheme='https',
      port=443,
      aliases=['alias.example.com'],
    )
    workflow_path = tmp_path / 'myservice' / 'mock'
    workflow_path.mkdir()
    builder = DockerWorkflowBuilder(str(workflow_path), service_builder)
    builder.build_all()

    labels = builder.services[builder.proxy]['labels']
    assert any(
      'HostSNI(`${SERVICE_HOSTNAME}`)' in label for label in labels
    )
    assert any('routers.${SERVICE_ID}.' in label for label in labels)
    assert any('entrypoints=${SERVICE_PORT}' in label for label in labels)

  def test_tls_ip_aliases_single_wildcard_hostsni_per_port(self, tmp_path):
    """Only one HTTPS IP alias proxy per port (HostSNI(`*`) catch-all)."""
    service_builder = _service_builder(
      tmp_path,
      hostname='api.example.com',
      scheme='https',
      port=443,
      aliases=['[::1]', '127.0.0.1'],
    )
    workflow_path = tmp_path / 'myservice' / 'record'
    workflow_path.mkdir()
    builder = DockerWorkflowBuilder(str(workflow_path), service_builder)
    builder.build_all()

    assert len(builder.proxy_aliases) == 1
    labels = builder.services[builder.proxy_aliases[0]]['labels']
    rule = next(label for label in labels if '.rule=' in label)
    assert 'HostSNI(`*`)' in rule
