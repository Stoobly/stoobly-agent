"""Unit tests for snapshot file vs DB recency helpers."""

import os
import time
from datetime import datetime, timezone

import pytest
import yaml
from click.testing import CliRunner

from stoobly_agent.app.cli.helpers.snapshot_recency_service import (
  SOURCE_DB,
  SOURCE_FILE,
  request_snapshot_diff_source,
  scenario_snapshot_diff_source,
  to_unix_ts,
)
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
  return reset('stoobly-agent-test-snapshot-recency')


@pytest.fixture
def recorded_request(runner: CliRunner):
  record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
  assert record_result.exit_code == 0
  return Request.last()


@pytest.fixture
def created_scenario(runner: CliRunner):
  create_result = runner.invoke(scenario, ['create', 'recency-scenario'])
  assert create_result.exit_code == 0
  return Scenario.last()


@pytest.fixture
def scenario_request(runner: CliRunner, created_scenario: Scenario):
  record_result = runner.invoke(
    record, ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL]
  )
  assert record_result.exit_code == 0
  return Request.last()


class TestToUnixTs:
  def test_parses_iso_string(self):
    ts = to_unix_ts('2026-11-30T03:37:03.943777+00:00')
    assert ts == datetime(2026, 11, 30, 3, 37, 3, 943777, tzinfo=timezone.utc).timestamp()

  def test_parses_datetime(self):
    dt = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    assert to_unix_ts(dt) == dt.timestamp()

  def test_none(self):
    assert to_unix_ts(None) is None


class TestRequestSnapshotDiffSource:
  def test_db_mutation_is_source_db(self, runner: CliRunner, recorded_request: Request):
    create = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
    assert create.exit_code == 0
    time.sleep(0.05)

    current = Request.find(recorded_request.id)
    current.response.raw = b'HTTP/1.1 502\r\nContent-Length: 4\r\n\r\nnope'
    current.response.save()

    snap = RequestSnapshot.create(recorded_request.uuid)
    assert request_snapshot_diff_source(snap) == SOURCE_DB

  def test_file_edit_is_source_file(self, runner: CliRunner, recorded_request: Request):
    create = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
    assert create.exit_code == 0
    time.sleep(0.05)

    snap = RequestSnapshot.create(recorded_request.uuid)
    with open(snap.path) as fp:
      data = yaml.safe_load(fp)
    data['response']['status'] = 418
    with open(snap.path, 'w') as fp:
      yaml.safe_dump(data, fp)

    assert request_snapshot_diff_source(snap) == SOURCE_FILE

  def test_missing_resource_is_source_db(self, runner: CliRunner, recorded_request: Request):
    create = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
    assert create.exit_code == 0
    snap = RequestSnapshot.create(recorded_request.uuid)
    recorded_request.delete()
    assert request_snapshot_diff_source(snap) == SOURCE_DB


class TestScenarioSnapshotDiffSource:
  def test_rename_is_source_db(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0
    time.sleep(0.05)

    created_scenario.update({'name': 'recency-scenario-renamed'})
    snap = ScenarioSnapshot.create(created_scenario.uuid)
    assert scenario_snapshot_diff_source(snap) == SOURCE_DB

  def test_embed_edit_is_source_file(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0
    time.sleep(0.05)

    snap = ScenarioSnapshot.create(created_scenario.uuid)
    with open(snap.metadata_path) as fp:
      meta = yaml.safe_load(fp)
    meta['requests'][scenario_request.uuid]['response']['status'] = 418
    with open(snap.metadata_path, 'w') as fp:
      yaml.safe_dump(meta, fp)

    assert scenario_snapshot_diff_source(snap) == SOURCE_FILE
