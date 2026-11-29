"""Regression: on-disk snapshot file edits must appear in snapshot diff."""

import os

import pytest
import yaml
from click.testing import CliRunner

from stoobly_agent.app.cli.scenario_cli import scenario
from stoobly_agent.app.cli.snapshot_cli import snapshot
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  RequestSnapshot,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
  ScenarioSnapshot,
)
from stoobly_agent.cli import record
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.lib.orm.scenario import Scenario
from stoobly_agent.test.test_helper import DETERMINISTIC_GET_REQUEST_URL, reset


@pytest.fixture
def runner():
  return CliRunner()


@pytest.fixture(autouse=True)
def _reset():
  return reset('stoobly-agent-test-snapshot-file-edit-diff')


@pytest.fixture
def recorded_request(runner: CliRunner):
  record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
  assert record_result.exit_code == 0
  return Request.last()


@pytest.fixture
def created_scenario(runner: CliRunner):
  create_result = runner.invoke(scenario, ['create', 'file-edit-diff-scenario'])
  assert create_result.exit_code == 0
  return Scenario.last()


@pytest.fixture
def scenario_request(runner: CliRunner, created_scenario: Scenario):
  record_result = runner.invoke(
    record, ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL]
  )
  assert record_result.exit_code == 0
  return Request.last()


class TestSnapshotDiffDetectsFileEdits:
  def test_diff_shows_standalone_request_yaml_edit(self, runner: CliRunner, recorded_request: Request):
    create = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
    assert create.exit_code == 0

    snap = RequestSnapshot.create(recorded_request.uuid)
    with open(snap.path) as fp:
      data = yaml.safe_load(fp)
    data['response']['status'] = 418
    with open(snap.path, 'w') as fp:
      yaml.safe_dump(data, fp)

    result = runner.invoke(snapshot, ['diff'])
    assert result.exit_code == 0
    assert '=== Request' in result.stdout
    assert recorded_request.key() in result.stdout

  def test_diff_shows_inline_response_body_yaml_edit(self, runner: CliRunner, recorded_request: Request):
    """Regression: editing response.body in yaml (with Body-Ref still present) must diff."""
    create = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
    assert create.exit_code == 0

    snap = RequestSnapshot.create(recorded_request.uuid)
    with open(snap.path) as fp:
      data = yaml.safe_load(fp)
    data['response']['body'] = '{"edited":"from-yaml"}'
    with open(snap.path, 'w') as fp:
      yaml.safe_dump(data, fp)

    result = runner.invoke(snapshot, ['diff', '--full'])
    assert result.exit_code == 0
    assert '=== Request' in result.stdout
    assert '~ Response body' in result.stdout
    assert 'edited' in result.stdout

  def test_diff_shows_scenario_embed_edit(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0

    snap = ScenarioSnapshot.create(created_scenario.uuid)
    with open(snap.metadata_path) as fp:
      meta = yaml.safe_load(fp)
    member_uuid = next(iter(meta['requests']))
    meta['requests'][member_uuid]['response']['status'] = 418
    with open(snap.metadata_path, 'w') as fp:
      yaml.safe_dump(meta, fp)

    result = runner.invoke(snapshot, ['diff'])
    assert result.exit_code == 0
    assert '### Scenario' in result.stdout
    assert created_scenario.key() in result.stdout

  def test_diff_shows_scenario_member_standalone_yaml_edit(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    """Regression (#925): prefer on-disk member uuid.yaml over embed for diff."""
    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0

    scenario_snap = ScenarioSnapshot.create(created_scenario.uuid)
    with open(scenario_snap.metadata_path) as fp:
      meta = yaml.safe_load(fp)
    entry = meta['requests'][scenario_request.uuid]
    divergent = yaml.safe_load(yaml.safe_dump(entry))
    divergent['response']['status'] = 418

    member_snap = RequestSnapshot.create(scenario_request.uuid)
    os.makedirs(os.path.dirname(member_snap.path), exist_ok=True)
    with open(member_snap.path, 'w') as fp:
      yaml.safe_dump(divergent, fp)

    result = runner.invoke(snapshot, ['diff'])
    assert result.exit_code == 0
    assert '### Scenario' in result.stdout
    assert created_scenario.key() in result.stdout
    assert scenario_request.key() in result.stdout
