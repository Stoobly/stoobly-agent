import os
import re

import pytest
from click.testing import CliRunner

from stoobly_agent.app.cli.snapshot_cli import snapshot
from stoobly_agent.app.models.factories.resource.local_db.helpers.body_ref import (
  CONTENT_HASH_HEX_LEN,
  content_hash,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import DELETE_ACTION
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import RequestSnapshot
from stoobly_agent.cli import record
from stoobly_agent.lib.orm.request import Request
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
    first = runner.invoke(snapshot, ['create'])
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
    snap = runner.invoke(snapshot, ['create'])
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
    snap = runner.invoke(snapshot, ['create'])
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
    assert 'Processing Event' in result.stdout
    assert 'stoobly-agent snapshot apply' not in result.stdout
    assert request_path not in result.stdout

    log = Log()
    assert len(log.raw_events) == before + 1
    assert len(log.unprocessed_events) == 0

    result = runner.invoke(snapshot, ['diff', '--request-key', recorded_request.key(), '--full'])
    assert result.exit_code == 0
    assert '~ Response body' not in result.output

  def test_update_keeps_short_body_hashes_after_stale_blob(self, runner: CliRunner, recorded_request: Request):
    """Update must reclaim stale bodies/<hash16> and keep the short hash scheme."""
    snap = runner.invoke(snapshot, ['create'])
    assert snap.exit_code == 0

    request_snapshot = RequestSnapshot.create(recorded_request.uuid)
    bodies_dir = os.path.join(request_snapshot.slug_dir, 'bodies')
    assert os.path.isdir(bodies_dir)
    for name in os.listdir(bodies_dir):
      assert len(name) == CONTENT_HASH_HEX_LEN

    new_body = b'updated-short-hash-body'
    short = content_hash(new_body)
    # Simulate in-place edit / corrupt blob at the short name update will need.
    with open(os.path.join(bodies_dir, short), 'wb') as fp:
      fp.write(b'stale-bytes-not-matching-hash')

    current = Request.find(recorded_request.id)
    assert current.response is not None
    current.response.raw = (
      b'HTTP/1.1 200\r\nContent-Type: text/plain\r\nContent-Length: '
      + str(len(new_body)).encode()
      + b'\r\n\r\n'
      + new_body
    )
    current.response.save()

    result = runner.invoke(snapshot, ['update', '--request-key', recorded_request.key()])
    assert result.exit_code == 0
    assert 'Updated 1 request(s)' in result.stdout

    request_snapshot = RequestSnapshot.create(recorded_request.uuid)
    bodies_dir = os.path.join(request_snapshot.slug_dir, 'bodies')
    live = [n for n in os.listdir(bodies_dir) if os.path.isfile(os.path.join(bodies_dir, n))]
    assert short in live
    assert all(len(n) == CONTENT_HASH_HEX_LEN for n in live)
    with open(os.path.join(bodies_dir, short), 'rb') as fp:
      assert fp.read() == new_body

    with open(request_snapshot.path) as fp:
      yaml_text = fp.read()
    body_refs = re.findall(r'/bodies/([0-9a-f]+)', yaml_text)
    assert body_refs
    assert all(len(h) == CONTENT_HASH_HEX_LEN for h in body_refs)
    assert short in body_refs

  def test_update_emits_delete_when_resource_is_deleted(self, runner: CliRunner, recorded_request: Request):
    snap = runner.invoke(snapshot, ['create'])
    assert snap.exit_code == 0
    request_path = RequestSnapshot.create(recorded_request.uuid).path

    recorded_request.update({'is_deleted': True})

    log = Log()
    before = len(log.raw_events)

    result = runner.invoke(snapshot, ['update', '--request-key', recorded_request.key()])
    assert result.exit_code == 0
    assert 'Updated 1 request(s) and 0 scenario(s).' in result.stdout
    assert 'stoobly-agent snapshot apply' not in result.stdout
    assert request_path not in result.stdout

    log = Log()
    assert len(log.raw_events) == before + 1
    assert log.events[-1].action == DELETE_ACTION
    assert len(log.unprocessed_events) == 0

  def test_update_skips_when_snapshot_file_is_newer(self, runner: CliRunner, recorded_request: Request):
    import yaml

    snap = runner.invoke(snapshot, ['create'])
    assert snap.exit_code == 0

    request_snapshot = RequestSnapshot.create(recorded_request.uuid)
    with open(request_snapshot.path) as fp:
      data = yaml.safe_load(fp)
    data['response']['status'] = 418
    with open(request_snapshot.path, 'w') as fp:
      yaml.safe_dump(data, fp)

    log = Log()
    before = len(log.raw_events)

    result = runner.invoke(snapshot, ['update', '--request-key', recorded_request.key()])
    assert result.exit_code == 0
    assert result.stdout.strip() == 'No snapshots to update.'

    log = Log()
    assert len(log.raw_events) == before
    with open(request_snapshot.path) as fp:
      assert yaml.safe_load(fp)['response']['status'] == 418
