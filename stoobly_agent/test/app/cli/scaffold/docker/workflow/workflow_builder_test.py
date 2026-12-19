from unittest.mock import MagicMock

from stoobly_agent.app.cli.scaffold.constants import (
  SERVICE_HOSTNAME_ENV,
  SERVICE_ID_ENV,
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
      (host, port): service_id
      for host, port, service_id in service_builder.config.alias_proxy_targets()
    }
    assert ('alias.example.com', 443) in targets
    assert ('other.example.com', 8443) in targets

    for (hostname, port), service_id in targets.items():
      name = WORKFLOW_CONTAINER_PROXY_ALIAS_TEMPLATE.format(
        service_name='myservice',
        alias_key=service_id[:12],
      )
      assert name in builder.services
      alias_service = builder.services[name]
      assert alias_service['environment'][SERVICE_HOSTNAME_ENV] == hostname
      assert alias_service['environment'][SERVICE_PORT_ENV] == str(port)
      assert alias_service['environment'][SERVICE_ID_ENV] == service_id
      assert alias_service['env_file'] == ['.env']
      labels = alias_service['labels']
      assert any(
        f'routers.{service_id}.rule=' in label and f'`{hostname}`' in label
        for label in labels
      )
      assert any(
        f'routers.{service_id}.entrypoints={port}' in label for label in labels
      )

  def test_primary_proxy_gets_templated_traefik_labels(self, tmp_path):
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

    from stoobly_agent.app.cli.scaffold.constants import (
      SERVICE_HOSTNAME,
      SERVICE_ID,
      SERVICE_PORT,
    )

    labels = builder.services[builder.proxy]['labels']
    assert any(
      f'HostSNI(`{SERVICE_HOSTNAME}`)' in label for label in labels
    )
    assert any(f'routers.{SERVICE_ID}.' in label for label in labels)
    assert any(f'entrypoints={SERVICE_PORT}' in label for label in labels)
