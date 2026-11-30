import os

import pytest
from click.testing import CliRunner

from stoobly_agent.app.cli.scenario_cli import scenario
from stoobly_agent.app.cli.snapshot_cli import snapshot
from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  RequestSnapshot,
  RequestSnapshotV2,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_service import (
  snapshot_request,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_types import (
  PUT_ACTION,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
  ScenarioSnapshot,
  ScenarioSnapshotV2,
)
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


@pytest.fixture
def runner():
  return CliRunner()


@pytest.fixture(autouse=True)
def _reset():
  return reset('stoobly-agent-test-snapshot-status')


@pytest.fixture
def created_scenario(runner: CliRunner):
  create_result = runner.invoke(scenario, ['create', 'status-scenario'])
  assert create_result.exit_code == 0
  return Scenario.last()


@pytest.fixture
def recorded_request(runner: CliRunner):
  record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
  assert record_result.exit_code == 0
  return Request.last()


@pytest.fixture
def scenario_request(runner: CliRunner, created_scenario: Scenario):
  record_result = runner.invoke(
    record, ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL]
  )
  assert record_result.exit_code == 0
  return Request.last()


def _request_slug(request: Request) -> str:
  return RequestSnapshotV2.build_request_slug(request.method, request.path)


def _scenario_stem(scenario: Scenario) -> str:
  return ScenarioSnapshotV2.sanitize_scenario_filename(scenario.name)


def _scenario_snapshot_stem(snapshot: ScenarioSnapshot) -> str:
  path = snapshot.metadata_path
  if not path:
    return ''
  basename = os.path.basename(path)
  for ext in ('.yaml', '.yml'):
    if basename.endswith(ext):
      return basename[:-len(ext)]
  return basename


def _differ_line(kind: str, resource: str, key: str, locator: str) -> str:
  return f"\t{kind:<8} {resource:<8} {key} {locator}"


def _unsnapshotted_line(resource: str, locator: str, key: str) -> str:
  return f"\t{resource:<8} {locator} {key}"


def _member_body_blob_path(scenario_snap: ScenarioSnapshot, member_uuid: str):
  from stoobly_agent.app.models.factories.resource.local_db.helpers.body_ref import (
    is_body_ref,
    resolve_body_path,
  )

  body_path = None

  def _find(request_snapshot: RequestSnapshot):
    nonlocal body_path
    if request_snapshot.uuid != member_uuid:
      return
    entry = request_snapshot.entry
    for ref in RequestSnapshot.entry_ref_paths(entry or {}):
      if is_body_ref(ref):
        path = resolve_body_path(request_snapshot.slug_dir, ref)
        if os.path.isfile(path):
          body_path = path

  scenario_snap.iter_request_snapshots(_find)
  return body_path


class TestSnapshotStatusEmpty:
  def test_empty_when_nothing_recorded(self, runner: CliRunner):
    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    assert result.stdout.strip() == ''

  def test_empty_when_in_sync(self, runner: CliRunner, recorded_request: Request):
    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    assert result.stdout.strip() == ''


class TestSnapshotStatusUnsnapshotted:
  def test_shows_unsnapshotted_request_slug(self, runner: CliRunner, recorded_request: Request):
    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0

    output = result.stdout
    assert 'Unsnapshotted resources:' in output
    assert 'Snapshots that differ from the DB:' not in output
    assert _unsnapshotted_line(
      'request', _request_slug(recorded_request), recorded_request.key()
    ) in output

  def test_shows_unsnapshotted_scenario_stem(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0

    output = result.stdout
    assert 'Unsnapshotted resources:' in output
    assert _unsnapshotted_line(
      'scenario', _scenario_stem(created_scenario), created_scenario.key()
    ) in output
    # Scenario members are snapshotted with the scenario — not listed separately.
    assert _unsnapshotted_line(
      'request', _request_slug(scenario_request), scenario_request.key()
    ) not in output
    assert '.yaml' not in output.split('Unsnapshotted resources:')[1]

  def test_unsnapshotted_gone_after_create(self, runner: CliRunner, recorded_request: Request):
    before = runner.invoke(snapshot, ['status'])
    assert before.exit_code == 0
    assert 'Unsnapshotted resources:' in before.stdout

    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0

    after = runner.invoke(snapshot, ['status'])
    assert after.exit_code == 0
    assert after.stdout.strip() == ''


class TestSnapshotStatusDiffers:
  def test_outdated_request_after_db_mutation(self, runner: CliRunner, recorded_request: Request):
    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0

    snap = RequestSnapshot.create(recorded_request.uuid)
    assert snap.exists

    current = Request.find(recorded_request.id)
    assert current.response is not None
    current.response.raw = b'HTTP/1.1 502\r\nContent-Length: 4\r\n\r\nnope'
    current.response.save()

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0

    output = result.stdout
    assert 'Snapshots that differ from the DB:' in output
    assert 'Unsnapshotted resources:' not in output
    locator = snap.slug or _request_slug(recorded_request)
    assert _differ_line('outdated', 'request', recorded_request.key(), locator) in output
    assert 'snapshot update' in output
    assert 'snapshot persist' not in output

  def test_deleted_request_when_soft_deleted(self, runner: CliRunner, recorded_request: Request):
    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0

    snap = RequestSnapshot.create(recorded_request.uuid)
    locator = snap.slug or _request_slug(recorded_request)
    request_key = recorded_request.key()

    recorded_request.update({'is_deleted': True})

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0

    output = result.stdout
    assert 'Snapshots that differ from the DB:' in output
    assert _differ_line('deleted', 'request', request_key, locator) in output
    assert 'snapshot update' in output
    assert 'snapshot persist' not in output

  def test_outdated_scenario_after_rename(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0

    snap = ScenarioSnapshot.create(created_scenario.uuid)
    assert snap.exists
    stem = _scenario_snapshot_stem(snap)
    scenario_key = created_scenario.key()

    created_scenario.update({'name': 'status-scenario-renamed'})

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0

    output = result.stdout
    assert 'Snapshots that differ from the DB:' in output
    assert _differ_line('outdated', 'scenario', scenario_key, stem) in output
    assert _differ_line('outdated', 'scenario', scenario_key, f"{stem}.yaml") not in output
    assert 'snapshot update' in output
    assert 'snapshot persist' not in output

  def test_scenario_member_not_listed_after_create(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    assert result.stdout.strip() == ''

  def test_stale_standalone_does_not_mark_scenario_outdated_or_request_unsnapshotted(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    """Leftover standalone request yaml + REQUEST history must not create status noise."""
    from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_service import (
      snapshot_request,
      snapshot_scenario,
    )
    from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_types import (
      PUT_ACTION,
    )

    # Standalone snapshot first (pre-scenario / dual-create leftover), then scenario.
    snapshot_request(scenario_request, action=PUT_ACTION)
    current = Request.find(scenario_request.id)
    assert current.response is not None
    current.response.raw = b'HTTP/1.1 502\r\nContent-Length: 4\r\n\r\nnope'
    current.response.save()
    # Scenario write embeds current DB and removes the leftover standalone yaml.
    snapshot_scenario(created_scenario, action=PUT_ACTION)

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    output = result.stdout
    assert output.strip() == ''
    assert _differ_line(
      'outdated', 'request', scenario_request.key(), _request_slug(scenario_request)
    ) not in output
    assert _unsnapshotted_line(
      'request', _request_slug(scenario_request), scenario_request.key()
    ) not in output
    assert 'outdated' not in output

  def test_new_scenario_member_shows_scenario_outdated_only(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0

    record_result = runner.invoke(
      record, ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL]
    )
    assert record_result.exit_code == 0
    new_member = Request.last()
    assert new_member.scenario_id

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    output = result.stdout
    stem = _scenario_snapshot_stem(ScenarioSnapshot.create(created_scenario.uuid))
    assert _differ_line('outdated', 'scenario', created_scenario.key(), stem) in output
    assert _unsnapshotted_line(
      'request', _request_slug(new_member), new_member.key()
    ) not in output
    assert _differ_line(
      'outdated', 'request', new_member.key(), _request_slug(new_member)
    ) not in output
    assert 'Unsnapshotted resources:' not in output

  def test_outdated_request_after_snapshot_file_edit(self, runner: CliRunner, recorded_request: Request):
    """Editing a standalone request yaml on disk must surface as outdated."""
    import time
    import yaml

    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0
    apply = runner.invoke(snapshot, ['apply'])
    assert apply.exit_code == 0

    time.sleep(0.05)
    snap = RequestSnapshot.create(recorded_request.uuid)
    assert snap.exists and snap.path
    with open(snap.path) as fp:
      data = yaml.safe_load(fp)
    data['response']['status'] = 418
    with open(snap.path, 'w') as fp:
      yaml.safe_dump(data, fp)

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    locator = snap.slug or _request_slug(recorded_request)
    assert _differ_line('outdated', 'request', recorded_request.key(), locator) in result.stdout
    assert 'snapshot persist' in result.stdout
    assert 'snapshot apply' not in result.stdout
    assert 'snapshot update' not in result.stdout

  def test_outdated_scenario_after_body_blob_edit_tips_persist(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    """In-place bodies/<hash> edit must tip persist even if DB is newer than yaml."""
    import time

    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0

    body_path = _member_body_blob_path(
      ScenarioSnapshot.create(created_scenario.uuid), scenario_request.uuid
    )
    assert body_path

    # DB ahead of yaml (without touching bodies/) so a yaml-only recency check
    # would wrongly recommend update.
    time.sleep(0.05)
    current = Request.find(scenario_request.id)
    current.response.raw = b'HTTP/1.1 502\r\nContent-Length: 4\r\n\r\nnope'
    current.response.save()

    time.sleep(0.05)
    with open(body_path, 'ab') as fp:
      fp.write(b'-edited')

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    stem = _scenario_snapshot_stem(ScenarioSnapshot.create(created_scenario.uuid))
    assert _differ_line('outdated', 'scenario', created_scenario.key(), stem) in result.stdout
    assert 'snapshot persist' in result.stdout
    assert 'snapshot update' not in result.stdout

  def test_mixed_member_file_and_db_edits_follow_newer_side(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    """
    Same scenario, two members: file edit on one, DB edit on the other.

    Scenario recency is a single max(file) vs max(DB) comparison, so status tips
    only the newer side (not both).
    """
    import time

    # Second member with a distinct response body so body blobs are not shared.
    record_two = runner.invoke(
      record, ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL]
    )
    assert record_two.exit_code == 0
    member_file = scenario_request
    member_db = Request.last()
    assert member_db.id != member_file.id
    member_db.response.raw = b'HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nmember-db'
    member_db.response.save()

    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0
    apply = runner.invoke(snapshot, ['apply'])
    assert apply.exit_code == 0

    body_path = _member_body_blob_path(
      ScenarioSnapshot.create(created_scenario.uuid), member_file.uuid
    )
    assert body_path

    # File-side edit on member_file, then a later DB edit on member_db → update.
    time.sleep(0.05)
    with open(body_path, 'ab') as fp:
      fp.write(b'-file')
    time.sleep(0.05)
    current_db = Request.find(member_db.id)
    current_db.response.raw = b'HTTP/1.1 200 OK\r\nContent-Length: 12\r\n\r\nmember-db-v2'
    current_db.response.save()

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    stem = _scenario_snapshot_stem(ScenarioSnapshot.create(created_scenario.uuid))
    assert _differ_line('outdated', 'scenario', created_scenario.key(), stem) in result.stdout
    assert 'snapshot update' in result.stdout
    assert 'snapshot persist' not in result.stdout

    # Reverse: DB edit first, then a later file edit → persist.
    time.sleep(0.05)
    current_db = Request.find(member_db.id)
    current_db.response.raw = b'HTTP/1.1 200 OK\r\nContent-Length: 12\r\n\r\nmember-db-v3'
    current_db.response.save()
    time.sleep(0.05)
    with open(body_path, 'ab') as fp:
      fp.write(b'-again')

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    assert _differ_line('outdated', 'scenario', created_scenario.key(), stem) in result.stdout
    assert 'snapshot persist' in result.stdout
    assert 'snapshot update' not in result.stdout

  def test_outdated_scenario_after_embed_file_edit(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    """Editing scenario YAML embed content on disk must surface as outdated."""
    import time
    import yaml

    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0
    apply = runner.invoke(snapshot, ['apply'])
    assert apply.exit_code == 0

    time.sleep(0.05)
    snap = ScenarioSnapshot.create(created_scenario.uuid)
    assert snap.exists and snap.metadata_path
    with open(snap.metadata_path) as fp:
      meta = yaml.safe_load(fp)
    requests_field = meta.get('requests') or {}
    assert requests_field
    member_uuid = next(iter(requests_field))
    requests_field[member_uuid]['response']['status'] = 418
    with open(snap.metadata_path, 'w') as fp:
      yaml.safe_dump(meta, fp)

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    stem = _scenario_snapshot_stem(snap)
    assert _differ_line('outdated', 'scenario', created_scenario.key(), stem) in result.stdout
    # Scenario members stay scenario-scoped (not request differs).
    assert _differ_line(
      'outdated', 'request', scenario_request.key(), _request_slug(scenario_request)
    ) not in result.stdout
    assert 'snapshot persist' in result.stdout
    assert 'snapshot apply' not in result.stdout
    assert 'snapshot update' not in result.stdout

  def test_outdated_scenario_after_member_standalone_file_edit(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request
  ):
    """Regression (#925): on-disk member uuid.yaml edits must not be ignored."""
    import yaml

    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0

    scenario_snap = ScenarioSnapshot.create(created_scenario.uuid)
    with open(scenario_snap.metadata_path) as fp:
      meta = yaml.safe_load(fp)
    entry = meta['requests'][scenario_request.uuid]
    divergent = yaml.safe_load(yaml.safe_dump(entry))
    divergent['response']['status'] = 418

    member_snap = RequestSnapshot.create(scenario_request.uuid)
    assert member_snap.path
    os.makedirs(os.path.dirname(member_snap.path), exist_ok=True)
    with open(member_snap.path, 'w') as fp:
      yaml.safe_dump(divergent, fp)

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    stem = _scenario_snapshot_stem(scenario_snap)
    assert _differ_line('outdated', 'scenario', created_scenario.key(), stem) in result.stdout
    assert _differ_line(
      'outdated', 'request', scenario_request.key(), _request_slug(scenario_request)
    ) not in result.stdout


class TestSnapshotStatusColumnAlignment:
  def test_request_and_scenario_slugs_share_column(
    self, runner: CliRunner, recorded_request: Request, created_scenario: Scenario, scenario_request: Request
  ):
    create = runner.invoke(snapshot, ['create'])
    assert create.exit_code == 0

    current = Request.find(recorded_request.id)
    assert current.response is not None
    current.response.raw = b'HTTP/1.1 502\r\nContent-Length: 4\r\n\r\nnope'
    current.response.save()
    created_scenario.update({'name': 'status-scenario-renamed'})

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0

    request_slug = _request_slug(recorded_request)
    scenario_stem = _scenario_snapshot_stem(ScenarioSnapshot.create(created_scenario.uuid))
    slug_cols = []
    for line in result.stdout.splitlines():
      expanded = line.expandtabs(8)
      for locator in (request_slug, scenario_stem):
        idx = expanded.rfind(locator)
        if idx != -1:
          slug_cols.append(idx)

    assert len(slug_cols) >= 2
    assert len(set(slug_cols)) == 1

  def test_key_is_third_column_in_differs_and_unsnapshotted(
    self, runner: CliRunner, recorded_request: Request, created_scenario: Scenario, scenario_request: Request
  ):
    # Snapshot only the standalone request so the scenario stays unsnapshotted.
    assert snapshot_request(recorded_request, action=PUT_ACTION) is not None

    current = Request.find(recorded_request.id)
    assert current.response is not None
    current.response.raw = b'HTTP/1.1 502\r\nContent-Length: 4\r\n\r\nnope'
    current.response.save()

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0

    snap = RequestSnapshot.create(recorded_request.uuid)
    locator = snap.slug or _request_slug(recorded_request)
    differ = _differ_line('outdated', 'request', recorded_request.key(), locator)
    unsnap = _unsnapshotted_line(
      'scenario', _scenario_stem(created_scenario), created_scenario.key()
    )
    assert differ in result.stdout
    assert unsnap in result.stdout

    # Columns after the leading tab: kind/resource/key/... and resource/locator/key
    differ_cols = differ.lstrip('\t').split()
    unsnap_cols = unsnap.lstrip('\t').split()
    assert differ_cols[2] == recorded_request.key()
    assert unsnap_cols[2] == created_scenario.key()


class TestSnapshotStatusSectionOrder:
  def test_differs_section_before_unsnapshotted(
    self, runner: CliRunner, recorded_request: Request, created_scenario: Scenario, scenario_request: Request
  ):
    # Snapshot only the standalone request, leave scenario (+ its request) unsnapshotted
    assert snapshot_request(recorded_request, action=PUT_ACTION) is not None

    current = Request.find(recorded_request.id)
    assert current.response is not None
    current.response.raw = b'HTTP/1.1 502\r\nContent-Length: 4\r\n\r\nnope'
    current.response.save()

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0

    output = result.stdout
    differs_idx = output.find('Snapshots that differ from the DB:')
    unsnap_idx = output.find('Unsnapshotted resources:')
    assert differs_idx != -1
    assert unsnap_idx != -1
    assert differs_idx < unsnap_idx
    assert 'outdated' in output
    assert _unsnapshotted_line(
      'scenario', _scenario_stem(created_scenario), created_scenario.key()
    ) in output


class TestStandaloneRequestReportingGateOff:
  """Production default: standalone requests gated for create/status/diff/update/reset/copy."""

  _FAKE_REQUEST_KEY = 'p0.iBADBADBADBADBADBADBADBADBADBADB'

  def test_create_skips_standalone_requests(self, runner: CliRunner, recorded_request: Request, monkeypatch):
    monkeypatch.setattr(
      'stoobly_agent.app.cli.snapshot.gates.INCLUDE_STANDALONE_REQUESTS',
      False,
    )
    result = runner.invoke(snapshot, ['create'])
    assert result.exit_code == 0
    assert result.stdout.strip() == ''
    assert not RequestSnapshot.create(recorded_request.uuid).exists

  def test_status_omits_standalone_request_diff_and_unsnapshotted(
    self, runner: CliRunner, recorded_request: Request, monkeypatch
  ):
    monkeypatch.setattr(
      'stoobly_agent.app.cli.snapshot.gates.INCLUDE_STANDALONE_REQUESTS',
      False,
    )
    # Force a standalone snapshot despite the create gate.
    assert snapshot_request(recorded_request, action=PUT_ACTION) is not None

    current = Request.find(recorded_request.id)
    current.response.raw = b'HTTP/1.1 502\r\nContent-Length: 4\r\n\r\nnope'
    current.response.save()

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    assert result.stdout.strip() == ''
    assert 'outdated' not in result.stdout
    assert 'Unsnapshotted' not in result.stdout

  @pytest.mark.parametrize(
    'command,verb',
    [
      (['diff', '--request-key', _FAKE_REQUEST_KEY], 'Diffing'),
      (['update', '--request-key', _FAKE_REQUEST_KEY], 'Updating'),
      (['reset', '--request-key', _FAKE_REQUEST_KEY], 'Resetting'),
      (['copy', '/tmp', '--request-key', _FAKE_REQUEST_KEY], 'Copying'),
    ],
  )
  def test_request_key_rejected_when_gated_off(
    self, runner: CliRunner, monkeypatch, command, verb
  ):
    monkeypatch.setattr(
      'stoobly_agent.app.cli.snapshot.gates.INCLUDE_STANDALONE_REQUESTS',
      False,
    )
    result = runner.invoke(snapshot, command)
    assert result.exit_code == 1
    assert f'{verb} standalone requests is disabled' in result.output

  def test_status_still_shows_scenario(
    self, runner: CliRunner, created_scenario: Scenario, scenario_request: Request, monkeypatch
  ):
    monkeypatch.setattr(
      'stoobly_agent.app.cli.snapshot.gates.INCLUDE_STANDALONE_REQUESTS',
      False,
    )
    create = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert create.exit_code == 0
    created_scenario.update({'name': 'status-scenario-renamed-gated'})

    result = runner.invoke(snapshot, ['status'])
    assert result.exit_code == 0
    assert 'outdated scenario' in result.stdout
    assert 'outdated request' not in result.stdout
