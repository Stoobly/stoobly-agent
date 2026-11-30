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
      snapshot_result = runner.invoke(snapshot, ['create'])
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
      snapshot_result = runner.invoke(snapshot, ['create'])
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

      snapshot_result = runner.invoke(snapshot, ['create'])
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
      snapshot_result = runner.invoke(snapshot, ['create'])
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
      snapshot_result = runner.invoke(snapshot, ['create'])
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
      snapshot_result = runner.invoke(snapshot, ['create'])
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


class TestPersistRehashesBodyBlobs:
  """Persist must re-externalize bodies like update (short hash + GC)."""

  @pytest.fixture
  def runner(self):
    return CliRunner()

  @pytest.fixture(autouse=True)
  def _reset(self):
    return reset('stoobly-agent-test-snapshot-persist-rehash')

  def test_persist_rehashes_inplace_body_edit(self, runner: CliRunner):
    import re
    import time

    from stoobly_agent.app.models.factories.resource.local_db.helpers.body_ref import (
      CONTENT_HASH_HEX_LEN,
      content_hash,
    )
    from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
      RequestSnapshot,
    )

    record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
    assert record_result.exit_code == 0
    recorded_request = Request.last()

    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0

    snap = RequestSnapshot.create(recorded_request.uuid)
    bodies_dir = os.path.join(snap.slug_dir, 'bodies')
    old_names = [n for n in os.listdir(bodies_dir) if os.path.isfile(os.path.join(bodies_dir, n))]
    assert len(old_names) == 1
    old_name = old_names[0]
    old_path = os.path.join(bodies_dir, old_name)

    edited = b'persist-rehash-body-content'
    time.sleep(0.05)
    with open(old_path, 'wb') as fp:
      fp.write(edited)

    # Default verify path and --no-verify both must rehash before PUT.
    result = runner.invoke(snapshot, ['persist', '--no-verify'])
    assert result.exit_code == 0
    assert 'Persisted 1 request(s)' in result.stdout

    expected = content_hash(edited)
    live = [n for n in os.listdir(bodies_dir) if os.path.isfile(os.path.join(bodies_dir, n))]
    assert expected in live
    assert all(len(n) == CONTENT_HASH_HEX_LEN for n in live)
    with open(os.path.join(bodies_dir, expected), 'rb') as fp:
      assert fp.read() == edited
    # Stale filename whose bytes no longer match the name must be GC'd when unreferenced.
    if old_name != expected:
      assert old_name not in live

    snap = RequestSnapshot.create(recorded_request.uuid)
    with open(snap.path) as fp:
      yaml_text = fp.read()
    body_refs = re.findall(r'/bodies/([0-9a-f]+)', yaml_text)
    assert body_refs
    assert all(len(h) == CONTENT_HASH_HEX_LEN for h in body_refs)
    assert expected in body_refs

  def test_persist_rehashes_scenario_embed_inplace_body_edit(self, runner: CliRunner):
    import re
    import time

    from stoobly_agent.app.models.factories.resource.local_db.helpers.body_ref import (
      CONTENT_HASH_HEX_LEN,
      content_hash,
      is_body_ref,
      resolve_body_path,
    )
    from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
      RequestSnapshot,
    )
    from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
      ScenarioSnapshot,
    )

    create_scenario = runner.invoke(scenario, ['create', 'persist-rehash-scenario'])
    assert create_scenario.exit_code == 0
    created_scenario = Scenario.last()

    record_result = runner.invoke(
      record, ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL]
    )
    assert record_result.exit_code == 0
    scenario_request = Request.last()

    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0

    scenario_snap = ScenarioSnapshot.create(created_scenario.uuid)
    body_path = None
    slug_dir = None

    def _find(member: RequestSnapshot):
      nonlocal body_path, slug_dir
      if member.uuid != scenario_request.uuid:
        return
      slug_dir = member.slug_dir
      for ref in RequestSnapshot.entry_ref_paths(member.entry or {}):
        if is_body_ref(ref):
          path = resolve_body_path(member.slug_dir, ref)
          if os.path.isfile(path):
            body_path = path

    scenario_snap.iter_request_snapshots(_find)
    assert body_path and slug_dir
    old_name = os.path.basename(body_path)

    edited = b'scenario-persist-rehash-body'
    time.sleep(0.05)
    with open(body_path, 'wb') as fp:
      fp.write(edited)

    result = runner.invoke(snapshot, ['persist', '--no-verify'])
    assert result.exit_code == 0
    assert 'Persisted 0 request(s) and 1 scenario(s).' in result.stdout

    expected = content_hash(edited)
    bodies_dir = os.path.join(slug_dir, 'bodies')
    live = [n for n in os.listdir(bodies_dir) if os.path.isfile(os.path.join(bodies_dir, n))]
    assert expected in live
    assert all(len(n) == CONTENT_HASH_HEX_LEN for n in live)
    if old_name != expected:
      assert old_name not in live

    with open(ScenarioSnapshot.create(created_scenario.uuid).metadata_path) as fp:
      meta_text = fp.read()
    body_refs = re.findall(r'/bodies/([0-9a-f]+)', meta_text)
    assert expected in body_refs
    assert all(len(h) == CONTENT_HASH_HEX_LEN for h in body_refs)
