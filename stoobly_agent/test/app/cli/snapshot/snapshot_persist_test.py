import os
import pytest
import time

from click.testing import CliRunner

from stoobly_agent.app.cli.request_cli import request
from stoobly_agent.app.cli.scenario_cli import scenario
from stoobly_agent.app.cli.snapshot_cli import snapshot
from stoobly_agent.app.models.adapters.joined_request_adapter import JoinedRequestAdapter
from stoobly_agent.app.models.adapters.raw_http_request_adapter import RawHttpRequestAdapter
from stoobly_agent.app.models.adapters.raw_http_response_adapter import RawHttpResponseAdapter
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import LogEvent
from stoobly_agent.cli import record
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.lib.orm.scenario import Scenario
from stoobly_agent.test.test_helper import DETERMINISTIC_GET_REQUEST_URL, reset

@pytest.fixture(scope='module')
def runner():
  return CliRunner()

class TestPersist():
  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def settings(cls):
    return reset()

  class TestDbNewerSkipsPut():

    @pytest.fixture(scope='class')
    @classmethod
    def recorded_request(cls, runner: CliRunner):
      record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
      assert record_result.exit_code == 0
      return Request.last()

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def put_event(cls, runner: CliRunner, recorded_request: Request):
      snapshot_result = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
      assert snapshot_result.exit_code == 0

      # DB newer than snapshot file → persist must not append PUT
      time.sleep(0.05)
      response = recorded_request.response
      response.raw = b'HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\ndiff'
      response.save()

      log = Log()
      events = log.events
      return events[len(events) - 1]

    def test_it_does_not_append_put_when_db_is_newer(self, runner: CliRunner, put_event: LogEvent):
      persist_result = runner.invoke(snapshot, ['persist'])
      assert persist_result.exit_code == 0
      assert persist_result.stdout.strip() == 'No snapshots to persist.'

      log = Log()
      assert len(log.events) == 1
      assert log.events[0].uuid == put_event.uuid

  class TestNoDiffSkipsPut():

    @pytest.fixture(scope='class')
    @classmethod
    def recorded_request(cls, runner: CliRunner):
      record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
      assert record_result.exit_code == 0
      return Request.last()

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def put_event(cls, runner: CliRunner, recorded_request: Request):
      snapshot_result = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
      assert snapshot_result.exit_code == 0

      log = Log()
      events = log.events
      return events[len(events) - 1]

    def test_it_does_not_append_put_when_unchanged(self, runner: CliRunner, put_event: LogEvent):
      persist_result = runner.invoke(snapshot, ['persist'])
      assert persist_result.exit_code == 0

      log = Log()
      assert len(log.events) == 1
      assert log.events[0].uuid == put_event.uuid

    def test_it_prints_no_snapshots_summary(self, runner: CliRunner, put_event: LogEvent):
      persist_result = runner.invoke(snapshot, ['persist'])
      assert persist_result.exit_code == 0
      assert persist_result.stdout.strip() == 'No snapshots to persist.'
      assert put_event.snapshot().path not in persist_result.stdout

  class TestEventColumns():

    @pytest.fixture(scope='class')
    @classmethod
    def recorded_request(cls, runner: CliRunner):
      record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
      assert record_result.exit_code == 0
      return Request.last()

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def put_event(cls, runner: CliRunner, recorded_request: Request):
      import yaml

      snapshot_result = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
      assert snapshot_result.exit_code == 0

      # Diverge snapshot file from DB so persist emits a PUT (file must be newer)
      time.sleep(1)
      snap = Log().events[-1].snapshot()
      with open(snap.path) as fp:
        data = yaml.safe_load(fp)
      data['response']['status'] = 418
      with open(snap.path, 'w') as fp:
        yaml.safe_dump(data, fp)

      log = Log()
      events = log.events
      return events[len(events) - 1]

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def persist_result(cls, runner: CliRunner, put_event: LogEvent):
      result = runner.invoke(snapshot, ['persist'])
      assert result.exit_code == 0
      return result

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def updated_event(cls, persist_result):
      log = Log()
      events = log.events
      assert len(events) == 2
      return events[1]

    def test_it_has_different_uuid(self, updated_event: LogEvent, put_event: LogEvent):
      assert updated_event.uuid != put_event.uuid 

    def test_it_has_same_action(self, updated_event: LogEvent, put_event: LogEvent):
      assert updated_event.action == put_event.action

    def test_it_has_same_resource(self, updated_event: LogEvent, put_event: LogEvent):
      assert updated_event.resource == put_event.resource

    def test_it_has_same_resource_uuid(self, updated_event: LogEvent, put_event: LogEvent):
      assert updated_event.resource_uuid == put_event.resource_uuid

    def test_it_has_different_created_at(self, updated_event: LogEvent, put_event: LogEvent):
      assert updated_event.created_at != put_event.created_at

    def test_it_prints_result_summary_and_applies(self, persist_result, put_event: LogEvent):
      output = persist_result.stdout
      assert 'Persisted 1 request(s) and 0 scenario(s).' in output
      assert 'Processing Event' in output
      assert 'stoobly-agent snapshot apply' not in output
      assert put_event.snapshot().path not in output
      assert len(Log().unprocessed_events) == 0

  class TestVerifyOption():

    @pytest.fixture(scope='class')
    @classmethod
    def recorded_request(cls, runner: CliRunner):
      record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
      assert record_result.exit_code == 0
      return Request.last()

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def put_event(cls, runner: CliRunner, recorded_request: Request):
      snapshot_result = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
      assert snapshot_result.exit_code == 0

      log = Log()
      events = log.events
      return events[len(events) - 1]

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def snapshot_contents(cls, put_event: LogEvent):
      snapshot = put_event.snapshot()
      data_path = snapshot.path
      # Trailing junk after the YAML document (still parseable as a second doc / ignored noise)
      with open(data_path, 'a') as fp:
        fp.write('\n#trailing-junk\n')

      with open(data_path, 'rb') as fp:
        return fp.read()

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def persist_result(cls, runner: CliRunner, put_event: LogEvent, snapshot_contents: bytes):
      time.sleep(1) # Simulate update at different time

      result = runner.invoke(snapshot, ['persist'])
      assert result.exit_code == 0
      return result

    def test_it_updates_snapshot_contents(
      self, snapshot_contents: bytes, put_event: LogEvent, persist_result
    ):
      snapshot = put_event.snapshot()
      contents = snapshot.request
      new_response = self.__to_python_response(contents)
      content_length = str(len(new_response.content)).encode()

      assert content_length in contents

      with open(snapshot.path, 'rb') as fp:
        disk = fp.read()
      # Trailing junk from setup should be removed after verify/update rewrite
      assert b'#trailing-junk' in snapshot_contents
      assert b'#trailing-junk' not in disk

    def __to_python_response(self, raw_request):
      adapter = JoinedRequestAdapter(raw_request)
      response_string = adapter.build_response_string().get()
      return RawHttpResponseAdapter(response_string).to_response()

  class TestWithLifecycleHooks():

    @pytest.fixture(scope='class')
    @classmethod
    def recorded_request(cls, runner: CliRunner):
      record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
      assert record_result.exit_code == 0
      return Request.last()

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def put_event(cls, runner: CliRunner, recorded_request: Request):
      snapshot_result = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
      assert snapshot_result.exit_code == 0

      log = Log()
      events = log.events
      return events[len(events) - 1]

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def persist_result(cls, runner: CliRunner, put_event: LogEvent):
      time.sleep(1) # Simulate update at different time

      current_dir = os.path.dirname(os.path.abspath(__file__))
      lifecycle_hooks_path = os.path.join(current_dir, 'lifecycle_hooks_persist.py')

      result = runner.invoke(
        snapshot,
        ['persist', '--lifecycle-hooks-path', lifecycle_hooks_path],
        catch_exceptions=False,
      )
      assert result.exit_code == 0
      return result

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def persisted_event(cls, persist_result, put_event: LogEvent):
      log = Log()
      events = log.events
      assert len(events) == 2
      assert events[0].uuid == put_event.uuid
      return events[1]

    @pytest.fixture(scope='class')
    @classmethod
    def persisted_request(cls, runner: CliRunner, recorded_request: Request):
      apply_result = runner.invoke(snapshot, ['apply'], catch_exceptions=False)
      assert apply_result.exit_code == 0

      request = Request.find(recorded_request.id)
      assert request != None

      return request

    def test_it_has_different_uuid(self, persisted_event: LogEvent, put_event: LogEvent):
      assert persisted_event.uuid != put_event.uuid 

    def test_it_has_same_action(self, persisted_event: LogEvent, put_event: LogEvent):
      assert persisted_event.action == put_event.action

    def test_it_has_same_resource(self, persisted_event: LogEvent, put_event: LogEvent):
      assert persisted_event.resource == put_event.resource

    def test_it_has_same_resource_uuid(self, persisted_event: LogEvent, put_event: LogEvent):
      assert persisted_event.resource_uuid == put_event.resource_uuid

    def test_it_has_different_created_at(self, persisted_event: LogEvent, put_event: LogEvent):
      assert persisted_event.created_at != put_event.created_at

    def test_it_persists_request(self, persisted_request: Request):
      python_request = RawHttpRequestAdapter(persisted_request.raw).to_request()
      assert python_request.headers['X-Test'] == '1'

    def test_it_persists_response(self, persisted_request: Request):
      python_response = RawHttpResponseAdapter(persisted_request.response.raw).to_response()
      assert python_response.content == b'Test'

    def test_it_prints_result_summary_and_applies(self, persist_result, put_event: LogEvent):
      output = persist_result.stdout
      assert 'Persisted 1 request(s) and 0 scenario(s).' in output
      assert 'Processing Event' in output
      assert 'stoobly-agent snapshot apply' not in output
      assert put_event.snapshot().path not in output
      assert len(Log().unprocessed_events) == 0

  class TestWithLifecycleHooksAndScenario():

    @pytest.fixture(scope='class')
    @classmethod
    def created_scenario(cls, runner: CliRunner):
        create_result = runner.invoke(scenario, ['create', 'test'])
        assert create_result.exit_code == 0
        return Scenario.last()

    @pytest.fixture(scope='class')
    @classmethod
    def recorded_request_one(cls, runner: CliRunner, created_scenario: Scenario):
      record_result = runner.invoke(record, ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL])
      assert record_result.exit_code == 0
      return Request.last()

    @pytest.fixture(scope='class')
    @classmethod
    def recorded_request_two(cls, runner: CliRunner):
      record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
      assert record_result.exit_code == 0
      return Request.last()

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def put_event(cls, runner: CliRunner, recorded_request_one: Request):
      snapshot_result = runner.invoke(snapshot, ['create', '--scenario-key', recorded_request_one.scenario.key()])
      assert snapshot_result.exit_code == 0

      log = Log()
      events = log.events
      return events[len(events) - 1]

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def put_event_two(cls, runner: CliRunner, recorded_request_two: Request):
      snapshot_result = runner.invoke(snapshot, ['create', '--request-key', recorded_request_two.key()])
      assert snapshot_result.exit_code == 0

      log = Log()
      events = log.events
      return events[len(events) - 1]

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def persist_result(
      cls, runner: CliRunner, put_event: LogEvent, put_event_two: LogEvent, created_scenario: Scenario
    ):
      time.sleep(1) # Simulate update at different time

      current_dir = os.path.dirname(os.path.abspath(__file__))
      lifecycle_hooks_path = os.path.join(current_dir, 'lifecycle_hooks_persist.py')

      # Persist walks all request snapshots first, then scenario metadata
      result = runner.invoke(snapshot,
        ['persist', '--lifecycle-hooks-path', lifecycle_hooks_path]
      )
      assert result.exit_code == 0
      return result

    @pytest.fixture(autouse=True, scope='class')
    @classmethod
    def persisted_events(cls, persist_result, put_event: LogEvent, put_event_two: LogEvent):
      log = Log()
      events = log.events

      assert len(events) == 4
      assert events[0].uuid == put_event.uuid
      assert events[1].uuid == put_event_two.uuid
      return events[2], events[3]

    @pytest.fixture(scope='class')
    @classmethod
    def persisted_request_event(cls, persisted_events):
      return persisted_events[0]

    @pytest.fixture(scope='class')
    @classmethod
    def persisted_scenario_event(cls, persisted_events):
      return persisted_events[1]

    @pytest.fixture(scope='class')
    @classmethod
    def persisted_request(cls, runner: CliRunner, recorded_request_one: Request):
      apply_result = runner.invoke(snapshot, ['apply'], catch_exceptions=False)
      assert apply_result.exit_code == 0

      request = Request.find(recorded_request_one.id)
      assert request != None

      return request

    def test_it_persists_standalone_request_first(
      self, persisted_request_event: LogEvent, put_event_two: LogEvent
    ):
      assert persisted_request_event.uuid != put_event_two.uuid
      assert persisted_request_event.resource_uuid == put_event_two.resource_uuid
      assert persisted_request_event.is_request()

    def test_it_persists_scenario_second(
      self, persisted_scenario_event: LogEvent, put_event: LogEvent
    ):
      assert persisted_scenario_event.uuid != put_event.uuid
      assert persisted_scenario_event.resource_uuid == put_event.resource_uuid
      assert persisted_scenario_event.is_scenario()

    def test_it_persists_request(self, persisted_request: Request):
      python_request = RawHttpRequestAdapter(persisted_request.raw).to_request()
      assert python_request.headers['X-Test'] == '1'

    def test_it_persists_response(self, persisted_request: Request):
      python_response = RawHttpResponseAdapter(persisted_request.response.raw).to_response()
      assert python_response.content == b'Test'

    def test_it_prints_result_summary_and_applies(
      self, persist_result, put_event: LogEvent, put_event_two: LogEvent
    ):
      output = persist_result.stdout
      assert 'Persisted 1 request(s) and 1 scenario(s).' in output
      assert 'Processing Event' in output
      assert 'stoobly-agent snapshot apply' not in output
      assert put_event.snapshot().metadata_path not in output
      assert put_event_two.snapshot().path not in output
      assert len(Log().unprocessed_events) == 0
