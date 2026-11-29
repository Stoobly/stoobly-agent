import pytest
from click.testing import CliRunner

from stoobly_agent.app.cli.snapshot_cli import snapshot
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import DELETE_ACTION
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import RequestSnapshot
from stoobly_agent.cli import record
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.test.test_helper import DETERMINISTIC_GET_REQUEST_URL, reset


@pytest.fixture
def runner():
  return CliRunner()


@pytest.fixture(autouse=True)
def _reset():
  return reset('stoobly-agent-test-request-snapshot-create-update')


@pytest.fixture
def recorded_request(runner: CliRunner):
  record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
  assert record_result.exit_code == 0
  return Request.last()


class TestRequestSnapshotCreateWithoutKey:
  def test_create_without_key_snapshots_unsnapshotted(self, runner: CliRunner, recorded_request: Request):
    assert not RequestSnapshot.create(recorded_request.uuid).exists

    result = runner.invoke(snapshot, ['create'])
    assert result.exit_code == 0

    request_snapshot = RequestSnapshot.create(recorded_request.uuid)
    assert request_snapshot.exists
    assert request_snapshot.path in result.stdout

  def test_create_without_key_skips_already_snapshotted(self, runner: CliRunner, recorded_request: Request):
    first = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
    assert first.exit_code == 0

    log = Log()
    before = len(log.raw_events)

    result = runner.invoke(snapshot, ['create'])
    assert result.exit_code == 0
    assert result.stdout.strip() == ''

    log = Log()
    assert len(log.raw_events) == before


class TestRequestSnapshotUpdate:
  def test_update_without_diff_is_noop(self, runner: CliRunner, recorded_request: Request):
    snap = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
    assert snap.exit_code == 0

    log = Log()
    before = len(log.raw_events)

    result = runner.invoke(snapshot, ['update'])
    assert result.exit_code == 0
    assert result.stdout.strip() == 'No snapshots to update.'
    assert RequestSnapshot.create(recorded_request.uuid).path not in result.stdout

    log = Log()
    assert len(log.raw_events) == before

  def test_update_with_diff_rewrites_snapshot(self, runner: CliRunner, recorded_request: Request):
    snap = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
    assert snap.exit_code == 0
    request_path = RequestSnapshot.create(recorded_request.uuid).path

    current = Request.find(recorded_request.id)
    assert current.response is not None
    current.response.raw = b'HTTP/1.1 502\r\nContent-Length: 4\r\n\r\nnope'
    current.response.save()

    log = Log()
    before = len(log.raw_events)

    result = runner.invoke(snapshot, ['update', '--request-key', recorded_request.key()])
    assert result.exit_code == 0
    assert 'Updated 1 request(s) and 0 scenario(s).' in result.stdout
    assert 'stoobly-agent snapshot apply' in result.stdout
    assert request_path not in result.stdout

    log = Log()
    assert len(log.raw_events) == before + 1

    result = runner.invoke(snapshot, ['diff', '--request-key', recorded_request.key(), '--full'])
    assert result.exit_code == 0
    assert '~ Response body' not in result.output

  def test_update_emits_delete_when_resource_is_deleted(self, runner: CliRunner, recorded_request: Request):
    snap = runner.invoke(snapshot, ['create', '--request-key', recorded_request.key()])
    assert snap.exit_code == 0
    request_path = RequestSnapshot.create(recorded_request.uuid).path

    recorded_request.update({'is_deleted': True})

    log = Log()
    before = len(log.raw_events)

    result = runner.invoke(snapshot, ['update', '--request-key', recorded_request.key()])
    assert result.exit_code == 0
    assert 'Updated 1 request(s) and 0 scenario(s).' in result.stdout
    assert 'stoobly-agent snapshot apply' in result.stdout
    assert request_path not in result.stdout

    log = Log()
    assert len(log.raw_events) == before + 1
    assert log.events[-1].action == DELETE_ACTION
