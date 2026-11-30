import os

import pytest
from click.testing import CliRunner

from stoobly_agent.app.cli.scenario_cli import scenario
from stoobly_agent.app.cli.snapshot_cli import snapshot
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import DELETE_ACTION
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import RequestSnapshot
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import ScenarioSnapshot
from stoobly_agent.cli import record
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.lib.orm.scenario import Scenario
from stoobly_agent.test.test_helper import DETERMINISTIC_GET_REQUEST_URL, reset


@pytest.fixture
def runner():
  return CliRunner()


@pytest.fixture(autouse=True)
def _reset():
  return reset('stoobly-agent-test-scenario-snapshot-create-update')


@pytest.fixture
def created_scenario(runner: CliRunner):
  create_result = runner.invoke(scenario, ['create', 'bulk-create'])
  assert create_result.exit_code == 0
  return Scenario.last()


@pytest.fixture
def recorded_request(runner: CliRunner, created_scenario: Scenario):
  record_result = runner.invoke(
    record, ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL]
  )
  assert record_result.exit_code == 0
  return Request.last()


class TestScenarioSnapshotCreateWithoutKey:
  def test_create_without_key_snapshots_unsnapshotted(
    self, runner: CliRunner, created_scenario: Scenario, recorded_request: Request
  ):
    assert not ScenarioSnapshot.create(created_scenario.uuid).exists

    result = runner.invoke(snapshot, ['create'])
    assert result.exit_code == 0, result.output

    scenario_snapshot = ScenarioSnapshot.create(created_scenario.uuid)
    assert scenario_snapshot.exists
    # Prints scenario metadata path, not embedded request paths.
    assert scenario_snapshot.metadata_path in result.stdout
    assert recorded_request.uuid not in result.stdout

    # Scenario members are embedded — no standalone request yaml / history.
    request_snapshot = RequestSnapshot.create(recorded_request.uuid)
    assert request_snapshot.exists
    assert not (request_snapshot.path and os.path.isfile(request_snapshot.path))

  def test_create_without_key_skips_already_snapshotted(
    self, runner: CliRunner, created_scenario: Scenario, recorded_request: Request
  ):
    first = runner.invoke(snapshot, ['create'])
    assert first.exit_code == 0

    log = Log()
    before = len(log.raw_events)

    result = runner.invoke(snapshot, ['create'])
    assert result.exit_code == 0
    assert result.stdout.strip() == ''

    log = Log()
    assert len(log.raw_events) == before

  def test_create_without_key_does_not_snapshot_scenario_request_standalone(
    self, runner: CliRunner, created_scenario: Scenario, recorded_request: Request
  ):
    log = Log()
    before = len(log.raw_events)

    result = runner.invoke(snapshot, ['create'])
    assert result.exit_code == 0, result.output

    log = Log()
    # One scenario PUT only — not a standalone request PUT for the member.
    assert len(log.raw_events) == before + 1
    assert log.events[-1].is_scenario()
    assert log.events[-1].resource_id == created_scenario.uuid


class TestScenarioSnapshotCreateWithKey:
  def test_create_snapshots_without_printing_request_path(
    self, runner: CliRunner, created_scenario: Scenario, recorded_request: Request
  ):
    result = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert result.exit_code == 0, result.output

    scenario_snapshot = ScenarioSnapshot.create(created_scenario.uuid)
    assert scenario_snapshot.exists
    assert scenario_snapshot.metadata_path in result.stdout
    assert recorded_request.uuid not in result.stdout

    request_snapshot = RequestSnapshot.create(recorded_request.uuid)
    assert request_snapshot.exists
    assert not (request_snapshot.path and os.path.isfile(request_snapshot.path))


class TestScenarioSnapshotUpdate:
  def test_update_without_diff_is_noop(
    self, runner: CliRunner, created_scenario: Scenario, recorded_request: Request
  ):
    snap = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert snap.exit_code == 0
    metadata_path = ScenarioSnapshot.create(created_scenario.uuid).metadata_path

    log = Log()
    before = len(log.raw_events)

    result = runner.invoke(snapshot, ['update'])
    assert result.exit_code == 0
    assert result.stdout.strip() == 'No snapshots to update.'
    assert metadata_path not in result.stdout

    log = Log()
    assert len(log.raw_events) == before

  def test_update_with_metadata_diff_rewrites_snapshot(
    self, runner: CliRunner, created_scenario: Scenario, recorded_request: Request
  ):
    snap = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert snap.exit_code == 0

    created_scenario.update({'name': 'bulk-update-renamed'})
    created_scenario = Scenario.find(created_scenario.id)
    assert created_scenario is not None

    log = Log()
    before = len(log.raw_events)

    result = runner.invoke(snapshot, ['update', '--scenario-key', created_scenario.key()])
    assert result.exit_code == 0
    assert 'Updated 0 request(s) and 1 scenario(s).' in result.stdout
    assert 'Processing Event' in result.stdout
    assert 'stoobly-agent snapshot apply' not in result.stdout
    # Renamed scenario moves the metadata file; assert no yaml path dump.
    assert '.yaml' not in result.stdout

    log = Log()
    assert len(log.raw_events) == before + 1
    assert len(log.unprocessed_events) == 0

    scenario_snapshot = ScenarioSnapshot.create(created_scenario.uuid)
    assert scenario_snapshot.metadata.get('name') == 'bulk-update-renamed'

  def test_update_emits_delete_when_resource_is_deleted(
    self, runner: CliRunner, created_scenario: Scenario, recorded_request: Request
  ):
    snap = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert snap.exit_code == 0
    metadata_path = ScenarioSnapshot.create(created_scenario.uuid).metadata_path

    created_scenario.update({'is_deleted': True})

    log = Log()
    before = len(log.raw_events)

    result = runner.invoke(snapshot, ['update', '--scenario-key', created_scenario.key()])
    assert result.exit_code == 0
    assert 'Updated 0 request(s) and 1 scenario(s).' in result.stdout
    assert 'stoobly-agent snapshot apply' not in result.stdout
    assert metadata_path not in result.stdout

    log = Log()
    assert len(log.raw_events) == before + 1
    assert log.events[-1].action == DELETE_ACTION
    assert len(log.unprocessed_events) == 0

  def test_update_skips_when_snapshot_file_is_newer(
    self, runner: CliRunner, created_scenario: Scenario, recorded_request: Request
  ):
    import yaml

    snap = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert snap.exit_code == 0

    scenario_snapshot = ScenarioSnapshot.create(created_scenario.uuid)
    with open(scenario_snapshot.metadata_path) as fp:
      meta = yaml.safe_load(fp)
    meta['requests'][recorded_request.uuid]['response']['status'] = 418
    with open(scenario_snapshot.metadata_path, 'w') as fp:
      yaml.safe_dump(meta, fp)

    log = Log()
    before = len(log.raw_events)

    result = runner.invoke(snapshot, ['update', '--scenario-key', created_scenario.key()])
    assert result.exit_code == 0
    assert result.stdout.strip() == 'No snapshots to update.'

    log = Log()
    assert len(log.raw_events) == before
    with open(scenario_snapshot.metadata_path) as fp:
      assert yaml.safe_load(fp)['requests'][recorded_request.uuid]['response']['status'] == 418
