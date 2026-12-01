import os
import pdb
from unittest.mock import patch

import pytest

from click.testing import CliRunner

from stoobly_agent.app.cli.request_cli import request
from stoobly_agent.app.cli.snapshot_cli import snapshot
from stoobly_agent.app.cli.scenario_cli import scenario
from stoobly_agent.app.models.adapters.orm import JoinedRequestStringAdapter
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import DELETE_ACTION, PUT_ACTION
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import RequestSnapshot
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import ScenarioSnapshot
from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_service import snapshot_request
from stoobly_agent.cli import record
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.lib.orm.scenario import Scenario
from stoobly_agent.test.test_helper import DETERMINISTIC_GET_REQUEST_URL, reset


@pytest.fixture(scope='module', autouse=True)
def _enable_standalone_requests():
  """Exercise the gated-on path; production default is False.

  Module-scoped so class-scoped fixtures that call `snapshot create` see the gate on.
  """
  import stoobly_agent.app.cli.snapshot.gates as snapshot_gates

  previous = snapshot_gates.INCLUDE_STANDALONE_REQUESTS
  snapshot_gates.INCLUDE_STANDALONE_REQUESTS = True
  yield
  snapshot_gates.INCLUDE_STANDALONE_REQUESTS = previous


@pytest.fixture(scope='module')
def runner():
    return CliRunner()

class TestRequestSnapshot():
    @pytest.fixture(scope='class', autouse=True)
    @classmethod
    def settings(cls):
      return reset()

    class TestWhenReplacing():

      @pytest.fixture(scope='class')
      @classmethod
      def recorded_request(cls, runner: CliRunner):
        record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
        assert record_result.exit_code == 0
        return Request.last()

      def test_it_snapshots(self, runner: CliRunner, recorded_request: Request):
        snapshot_result = runner.invoke(snapshot, ['create'])
        assert snapshot_result.exit_code == 0

        request_snapshot = RequestSnapshot.create(recorded_request.uuid)

        # Assert the snapshot path is printed to stdout
        assert snapshot_result.stdout.strip() == request_snapshot.path

        raw_request = request_snapshot.request
        expected_raw_request = JoinedRequestStringAdapter(recorded_request).adapt()

        assert raw_request == expected_raw_request

        log = Log()

        events = log.raw_events
        assert len(events) == 1

        unprocessed_events = log.unprocessed_events
        assert len(unprocessed_events) == 1

      def test_it_replaces(self, runner: CliRunner, recorded_request: Request):
        # create no longer accepts --request-key; force a second PUT via the write path.
        assert snapshot_request(recorded_request, action=PUT_ACTION) is not None

        request_snapshot = RequestSnapshot.create(recorded_request.uuid)
        raw_request = request_snapshot.request

        expected_raw_request = JoinedRequestStringAdapter(recorded_request).adapt()

        assert raw_request == expected_raw_request

        log = Log()

        events = log.raw_events
        assert len(events) == 2

        unprocessed_events = log.unprocessed_events
        assert len(unprocessed_events) == 1

      def test_it_deletes(self, runner: CliRunner, recorded_request: Request):
        recorded_request.update({'is_deleted': True})
        snapshot_result = runner.invoke(snapshot, ['update', '--request-key', recorded_request.key()])
        assert snapshot_result.exit_code == 0

        log = Log()

        events = log.raw_events
        assert len(events) == 3

        unprocessed_events = log.unprocessed_events
        assert len(unprocessed_events) == 0

    class TestWhenAppending():

      @pytest.fixture(scope='class')
      @classmethod
      def recorded_request_one(cls, runner: CliRunner):
        record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
        assert record_result.exit_code == 0
        return Request.last()

      @pytest.fixture(scope='class')
      @classmethod
      def recorded_request_two(cls, runner: CliRunner):
        record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
        assert record_result.exit_code == 0
        return Request.last()

      def test_it_appends(self, runner: CliRunner, recorded_request_one: Request, recorded_request_two: Request):
        snapshot_result = runner.invoke(snapshot, ['create'])
        assert snapshot_result.exit_code == 0

        snapshot_result = runner.invoke(snapshot, ['create'])
        assert snapshot_result.exit_code == 0

        log = Log()

        events = log.raw_events
        assert len(events) == 2

        unprocessed_events = log.unprocessed_events
        assert len(unprocessed_events) == 2

      def test_it_deletes(self, runner: CliRunner, recorded_request_one: Request, recorded_request_two: Request):
        recorded_request_one.update({'is_deleted': True})
        snapshot_result = runner.invoke(snapshot, ['update', '--request-key', recorded_request_one.key()])
        assert snapshot_result.exit_code == 0

        log = Log()

        events = log.raw_events
        assert len(events) == 3
        assert log.events[-1].action == DELETE_ACTION
        assert log.events[-1].resource_id == recorded_request_one.uuid

        # update auto-applies: sibling PUT is processed; dangling DELETE is not applied
        unprocessed_events = log.unprocessed_events
        assert len(unprocessed_events) == 0
        assert Request.find_by(uuid=recorded_request_two.uuid) is not None

    class TestWhenDeleteFirst():

      @pytest.fixture(scope='class')
      @classmethod
      def recorded_request(cls, runner: CliRunner):
        record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
        assert record_result.exit_code == 0
        return Request.last()

      def test_initial_delete(self, runner: CliRunner, recorded_request: Request):
        # Orphan DELETE (no prior PUT) is not exposed via snapshot update; exercise
        # the write path directly so log collapse / unprocessed filtering still covered.
        from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_service import (
          snapshot_request,
        )

        assert snapshot_request(recorded_request, action=DELETE_ACTION) is not None

        log = Log()

        events = log.raw_events
        assert len(events) == 1

        unprocessed_events = log.unprocessed_events
        assert len(unprocessed_events) == 0

      def test_puts(self, runner: CliRunner, recorded_request: Request):
        snapshot_result = runner.invoke(snapshot, ['create'])
        assert snapshot_result.exit_code == 0

        log = Log()

        events = log.raw_events
        assert len(events) == 2

        unprocessed_events = log.unprocessed_events
        assert len(unprocessed_events) == 1
        assert unprocessed_events[0].action == PUT_ACTION

      def test_final_delete(self, runner: CliRunner, recorded_request: Request):
        recorded_request.update({'is_deleted': True})
        snapshot_result = runner.invoke(snapshot, ['update', '--request-key', recorded_request.key()])
        assert snapshot_result.exit_code == 0

        log = Log()

        events = log.events
        assert len(events) == 3

        collapsed_events = log.collapse(events)
        assert len(collapsed_events) == 1
        unprocessed_events = log.unprocessed_events
        assert len(unprocessed_events) == 0

    class TestWhenDeleteWhileScenarioReferences():
      '''
      Request DELETE create keeps the snapshot file when a scenario still references it.
      '''

      @pytest.fixture(scope='class', autouse=True)
      @classmethod
      def settings(cls):
        return reset()

      @pytest.fixture(scope='class')
      @classmethod
      def created_scenario(cls, runner: CliRunner):
        create_result = runner.invoke(scenario, ['create', 'keeps-request'])
        assert create_result.exit_code == 0
        return Scenario.last()

      @pytest.fixture(scope='class', autouse=True)
      @classmethod
      def recorded_request(cls, runner: CliRunner, created_scenario: Scenario):
        record_result = runner.invoke(
          record,
          ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL],
        )
        assert record_result.exit_code == 0
        return Request.last()

      def test_it_keeps_request_file(
        self,
        runner: CliRunner,
        created_scenario: Scenario,
        recorded_request: Request,
      ):
        scenario_result = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
        assert scenario_result.exit_code == 0

        # Scenario embeds the request; request DELETE must not drop scenario data
        assert RequestSnapshot.create(recorded_request.uuid).request is not None
        assert ScenarioSnapshot.create(created_scenario.uuid).exists

        from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_service import (
          snapshot_request,
        )

        assert snapshot_request(recorded_request, action=DELETE_ACTION) is not None
        assert RequestSnapshot.create(recorded_request.uuid).request is not None
        assert ScenarioSnapshot.create(created_scenario.uuid).exists
        assert Log().events[-1].action == DELETE_ACTION

    class TestWhenLogAppendFailsRollsBack():
      '''
      If history append fails after rewriting a request snapshot, file contents are restored.
      '''

      @pytest.fixture(scope='class', autouse=True)
      @classmethod
      def settings(cls):
        return reset()

      @pytest.fixture(scope='class')
      @classmethod
      def recorded_request(cls, runner: CliRunner):
        record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
        assert record_result.exit_code == 0
        return Request.last()

      def test_it_restores_previous_contents(self, recorded_request: Request):
        from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import RequestSnapshotV2

        snapshot_request(recorded_request, action=PUT_ACTION)
        path = RequestSnapshot.create(recorded_request.uuid).path
        with open(path, 'rb') as fp:
          original_on_disk = fp.read()

        def write_distinct(self, text):
          self._ensure_parent(self.path)
          with open(self.path, 'wb') as fp:
            fp.write(b'NEW_CONTENT_SHOULD_NOT_PERSIST')

        with patch.object(RequestSnapshotV2, 'write_raw', write_distinct):
          with patch.object(Log, 'put', side_effect=RuntimeError('log append failed')):
            snapshot_request(recorded_request, action=PUT_ACTION)

        with open(path, 'rb') as fp:
          assert fp.read() == original_on_disk

      def test_it_rejects_invalid_action(self, recorded_request: Request):
        assert snapshot_request(recorded_request, action='INVALID') is None