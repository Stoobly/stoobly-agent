import os

import pytest

from stoobly_agent.app.models.factories.resource.local_db.helpers.request_snapshot import (
  MalformedRequestSnapshotError,
  RequestSnapshot,
  RequestSnapshotV1,
  RequestSnapshotV2,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_format import FORMAT_V1, FORMAT_V2
from stoobly_agent.app.proxy.record.joined_request import REQUEST_DELIMITTER
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.test.test_helper import reset


@pytest.fixture(autouse=True)
def settings():
  return reset()


UUID = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
UUID_B = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'


def _joined(marker: bytes = b'x', uuid: str = UUID) -> bytes:
  request = b'GET /api HTTP/1.1\r\nHost: example.com\r\n\r\n' + marker
  response = b'HTTP/1.1 200\r\nContent-Length: 0\r\n\r\n'
  return REQUEST_DELIMITTER.join([
    f'1 {uuid} 1\r\n'.encode() + request,
    f'2 {uuid} 1 1\r\n'.encode() + response,
  ])


def _write_v2_file(snapshot: RequestSnapshotV2, payload: bytes = None):
  """Write a valid v2 YAML request snapshot (or raw bytes for malformed-path tests)."""
  path = snapshot.path
  snapshot._ensure_parent(path)
  if payload is None:
    snapshot.write_raw(_joined(b'', uuid=snapshot.uuid))
    return path
  with open(path, 'wb') as fp:
    fp.write(payload)
  return path


class TestRequestSnapshotParseRef:
  def test_slug_uuid(self):
    parsed_uuid, parsed_slug = RequestSnapshot._parse_request_ref(f'GET-api/{UUID}')
    assert parsed_uuid == UUID
    assert parsed_slug == 'GET-api'

  def test_slug_uuid_with_http_suffix(self):
    parsed_uuid, parsed_slug = RequestSnapshot._parse_request_ref(f'GET-api/{UUID}.yaml')
    assert parsed_uuid == UUID
    assert parsed_slug == 'GET-api'

  def test_bare_uuid(self):
    parsed_uuid, parsed_slug = RequestSnapshot._parse_request_ref(UUID)
    assert parsed_uuid == UUID
    assert parsed_slug is None


class TestRequestSnapshotCreateAndFromPath:
  def test_create_with_slug_is_v2(self):
    snapshot = RequestSnapshot.create(UUID, slug='GET-api')
    assert isinstance(snapshot, RequestSnapshotV2)
    assert snapshot.format == FORMAT_V2
    assert snapshot.slug == 'GET-api'

  def test_create_detects_v1_shard(self):
    data_dir = DataDir.instance()
    v1 = RequestSnapshotV1(UUID, data_dir)
    v1.write_raw(b'v1-bytes')

    snapshot = RequestSnapshot.create(UUID, data_dir)
    assert isinstance(snapshot, RequestSnapshotV1)
    assert snapshot.request == b'v1-bytes'
    # apply.__apply_response_chunks uses entry/slug_dir; v1 must expose them
    assert snapshot.entry is None
    assert snapshot.slug_dir is None

  def test_create_detects_v2_http(self):
    data_dir = DataDir.instance()
    v2 = RequestSnapshotV2(UUID, data_dir, slug='GET-api')
    # Empty bodies so externalize/reconstitute is a pure round-trip
    original = _joined(b'')
    v2.write_raw(original)

    snapshot = RequestSnapshot.create(UUID, data_dir)
    assert isinstance(snapshot, RequestSnapshotV2)
    assert snapshot.format == FORMAT_V2
    assert snapshot.path.endswith(f'GET-api/{UUID}.yaml')
    assert snapshot.request == original

  def test_from_path_v2(self):
    data_dir = DataDir.instance()
    v2 = RequestSnapshotV2(UUID, data_dir, slug='GET-api')
    _write_v2_file(v2)

    snapshot = RequestSnapshot.from_path(v2.path, data_dir)
    assert isinstance(snapshot, RequestSnapshotV2)
    assert snapshot.uuid == UUID
    assert snapshot.slug == 'GET-api'

  def test_from_path_v1(self):
    data_dir = DataDir.instance()
    v1 = RequestSnapshotV1(UUID, data_dir)
    v1.write_raw(b'v1-bytes')

    snapshot = RequestSnapshot.from_path(v1.path, data_dir)
    assert isinstance(snapshot, RequestSnapshotV1)
    assert snapshot.uuid == UUID

  def test_from_path_outside_requests_dir(self):
    data_dir = DataDir.instance()
    outside = os.path.join(data_dir.path, 'outside.yaml')
    with open(outside, 'wb') as fp:
      fp.write(b'x')
    assert RequestSnapshot.from_path(outside, data_dir) is None


class TestRequestSnapshotV2PathAndWrite:
  def test_path_without_slug_is_none_until_written(self):
    snapshot = RequestSnapshotV2(UUID)
    assert snapshot.path is None

  def test_write_raw_without_path_raises(self):
    snapshot = RequestSnapshotV2(UUID)
    with pytest.raises(ValueError, match='missing path'):
      snapshot.write_raw(b'x')

  def test_backup_and_rollback(self):
    snapshot = RequestSnapshotV2(UUID, slug='GET-api')
    _write_v2_file(snapshot, b'original')
    snapshot.backup()

    _write_v2_file(snapshot, b'changed')
    with open(snapshot.path, 'rb') as fp:
      assert fp.read() == b'changed'

    snapshot.rollback()
    with open(snapshot.path, 'rb') as fp:
      assert fp.read() == b'original'

  def test_find_v2_path_with_slug_missing_does_not_glob(self):
    old = RequestSnapshotV2(UUID, slug='GET-api')
    old_path = _write_v2_file(old)

    snap = RequestSnapshotV2(UUID, slug='POST-api')
    assert snap._find_v2_path() is None
    assert snap.path.endswith(f'POST-api/{UUID}.yaml')
    assert snap.path != old_path

  def test_find_v2_path_without_slug_still_globs(self):
    old = RequestSnapshotV2(UUID, slug='GET-api')
    old_path = _write_v2_file(old)

    snap = RequestSnapshotV2(UUID)
    assert snap._find_v2_path() == old_path

  def test_write_after_slug_change_uses_new_path_and_removes_orphan(self):
    old = RequestSnapshotV2(UUID, slug='GET-api')
    old_path = _write_v2_file(old, b'old')
    old_slug_dir = os.path.dirname(old_path)

    # Simulate write(): new method/path slug, clear resolved path
    snap = RequestSnapshotV2(UUID, slug='GET-api')
    snap._slug = RequestSnapshotV2.build_request_slug('POST', '/api')
    snap._resolved_path = None
    snap.write_raw(_joined(b''))

    new_path = snap.path
    assert new_path.endswith(f'POST-api/{UUID}.yaml')
    assert os.path.exists(new_path)
    assert not os.path.exists(old_path)
    assert not os.path.isdir(old_slug_dir)


class TestRequestSnapshotV2SlugTraversal:
  def test_constructor_slug_with_dotdot_stays_under_requests(self):
    data_dir = DataDir.instance()
    requests_dir = data_dir.snapshots_requests_dir_path
    snapshot = RequestSnapshotV2(UUID, data_dir, slug='../outside')

    path = snapshot.path
    assert path is not None
    assert os.path.commonpath([requests_dir, os.path.normpath(path)]) == os.path.normpath(requests_dir)
    assert snapshot.slug == RequestSnapshotV2.sanitize_request_slug('../outside')
    assert '..' not in path.split(os.sep)

  def test_history_style_ref_with_traversal_stays_under_requests(self):
    data_dir = DataDir.instance()
    requests_dir = data_dir.snapshots_requests_dir_path
    snapshot = RequestSnapshot.create(f'../../tmp/{UUID}.yaml', data_dir)

    assert isinstance(snapshot, RequestSnapshotV2)
    path = snapshot.path
    assert os.path.commonpath([requests_dir, os.path.normpath(path)]) == os.path.normpath(requests_dir)

  def test_remove_with_traversal_slug_does_not_delete_outside(self):
    data_dir = DataDir.instance()
    requests_dir = data_dir.snapshots_requests_dir_path
    # Unsanitized join(requests, '..', uuid.yaml) would land here
    outside = os.path.normpath(os.path.join(requests_dir, '..', f'{UUID}.yaml'))
    with open(outside, 'wb') as fp:
      fp.write(b'secret')

    snapshot = RequestSnapshotV2(UUID, data_dir, slug='..')
    assert snapshot.slug == 'GET'  # sanitized away from '..'
    snapshot.remove()
    assert os.path.isfile(outside)

  def test_wildcard_uuid_does_not_glob_other_snapshots(self):
    data_dir = DataDir.instance()
    victim = RequestSnapshotV2(UUID, data_dir, slug='GET-api')
    victim_path = _write_v2_file(victim, b'keep-me')

    # Bare '*' would expand glob .../requests/*/*.yaml to the victim
    wildcard = RequestSnapshotV2('*', data_dir)
    assert wildcard._find_v2_path() is None
    assert wildcard.path is None
    wildcard.remove()
    assert os.path.isfile(victim_path)

  def test_history_style_wildcard_ref_does_not_remove_other_snapshots(self):
    data_dir = DataDir.instance()
    victim = RequestSnapshotV2(UUID, data_dir, slug='GET-api')
    victim_path = _write_v2_file(victim, b'keep-me')

    # slug/*.yaml parses to uuid='*'; must not glob-match victim
    snapshot = RequestSnapshot.create('slug/*.yaml', data_dir)
    assert isinstance(snapshot, RequestSnapshotV2)
    assert snapshot.uuid == '*'
    snapshot.remove()
    assert os.path.isfile(victim_path)

class TestRequestSnapshotV2NamingEdges:
  def test_parse_relative_path_invalid(self):
    assert RequestSnapshotV2.parse_request_relative_path('only-one-part') is None
    assert RequestSnapshotV2.parse_request_relative_path('slug/uuid.txt') is None
    assert RequestSnapshotV2.parse_request_relative_path('/uuid.yaml') is None
    assert RequestSnapshotV2.parse_request_relative_path('slug/.yaml') is None

  def test_cleanup_empty_slug_dir_after_remove(self):
    snapshot = RequestSnapshotV2(UUID, slug='GET-cleanup')
    _write_v2_file(snapshot)
    slug_dir = os.path.dirname(snapshot.path)
    assert os.path.isdir(slug_dir)

    snapshot.remove()
    assert not os.path.isdir(slug_dir)

  def test_cleanup_keeps_slug_dir_when_other_http_remains(self):
    first = RequestSnapshotV2(UUID, slug='GET-shared')
    second = RequestSnapshotV2(UUID_B, slug='GET-shared')
    _write_v2_file(first, b'one')
    _write_v2_file(second, b'two')
    slug_dir = os.path.dirname(first.path)

    first.remove()
    assert os.path.isdir(slug_dir)
    assert os.path.isfile(second.path)

  def test_embed_only_remove_keeps_shared_bodies_headers(self):
    import yaml

    from stoobly_agent.config.constants.custom_headers import BODY_REF, HEADER_REF

    data_dir = DataDir.instance()
    slug = 'GET-api-embed'
    body_hash = 'c' * 16
    header_hash = 'd' * 16
    entry_a = {
      'method': 'GET',
      'url': 'https://example.com/api/embed',
      'http_version': '1.1',
      'timestamp': 1,
      'headers': {
        BODY_REF: f'.stoobly/snapshots/requests/{slug}/bodies/{body_hash}',
        HEADER_REF: f'.stoobly/snapshots/requests/{slug}/headers/{header_hash}',
      },
      'response': {
        'status': 200,
        'latency': 0,
        'http_version': '1.1',
        'timestamp': 1,
        'headers': {},
      },
    }
    entry_b = {
      **entry_a,
      'headers': {
        BODY_REF: f'.stoobly/snapshots/requests/{slug}/bodies/{body_hash}',
      },
      'response': dict(entry_a['response']),
    }

    scenarios_dir = data_dir.snapshots_scenarios_dir_path
    os.makedirs(scenarios_dir, exist_ok=True)
    with open(os.path.join(scenarios_dir, 'shared-embed.yaml'), 'w') as fp:
      yaml.safe_dump({
        'uuid': 'cccccccc-cccc-cccc-cccc-cccccccccccc',
        'description': '',
        'requests': {UUID: entry_a, UUID_B: entry_b},
      }, fp)

    slug_dir = os.path.join(data_dir.snapshots_requests_dir_path, slug)
    bodies_dir = os.path.join(slug_dir, 'bodies')
    headers_dir = os.path.join(slug_dir, 'headers')
    os.makedirs(bodies_dir, exist_ok=True)
    os.makedirs(headers_dir, exist_ok=True)
    body_path = os.path.join(bodies_dir, body_hash)
    header_path = os.path.join(headers_dir, header_hash)
    with open(body_path, 'wb') as fp:
      fp.write(b'shared-body')
    with open(header_path, 'wb') as fp:
      fp.write(b'Host: example.com')

    # No standalone yaml — remove must not rmtree bodies/headers still used by UUID_B
    RequestSnapshotV2.from_entry(entry_a, data_dir, slug=slug, uuid=UUID).remove()

    assert os.path.isfile(body_path)
    assert os.path.isfile(header_path)
    assert os.path.isdir(slug_dir)

  def test_cleanup_keeps_bodies_when_scenario_embed_remains(self):
    import yaml

    from stoobly_agent.config.constants.custom_headers import BODY_REF

    data_dir = DataDir.instance()
    slug = 'GET-api-keep'
    body_hash = 'e' * 16
    entry = {
      'method': 'GET',
      'url': 'https://example.com/api/keep',
      'http_version': '1.1',
      'timestamp': 1,
      'headers': {
        BODY_REF: f'.stoobly/snapshots/requests/{slug}/bodies/{body_hash}',
      },
      'response': {
        'status': 200,
        'latency': 0,
        'http_version': '1.1',
        'timestamp': 1,
        'headers': {},
      },
    }

    scenarios_dir = data_dir.snapshots_scenarios_dir_path
    os.makedirs(scenarios_dir, exist_ok=True)
    with open(os.path.join(scenarios_dir, 'keep-embed.yaml'), 'w') as fp:
      yaml.safe_dump({
        'uuid': 'dddddddd-dddd-dddd-dddd-dddddddddddd',
        'description': '',
        'requests': {UUID_B: entry},
      }, fp)

    standalone = RequestSnapshotV2(UUID, data_dir, slug=slug)
    _write_v2_file(standalone)
    slug_dir = os.path.dirname(standalone.path)
    bodies_dir = os.path.join(slug_dir, 'bodies')
    os.makedirs(bodies_dir, exist_ok=True)
    body_path = os.path.join(bodies_dir, body_hash)
    with open(body_path, 'wb') as fp:
      fp.write(b'embed-body')

    # Last standalone yaml gone, but embed still references the slug dir
    standalone.remove()
    assert not os.path.isfile(standalone.path)
    assert os.path.isfile(body_path)
    assert os.path.isdir(slug_dir)

  def test_malformed_contents_raise(self):
    snapshot = RequestSnapshotV2(UUID, slug='GET-bad')
    _write_v2_file(snapshot, b'junk')

    with pytest.raises(MalformedRequestSnapshotError, match='Malformed request snapshot') as exc:
      _ = snapshot.request

    assert snapshot.path in str(exc.value)

  def test_copy_refs_skips_unsafe_refs(self, tmp_path):
    import yaml

    from stoobly_agent.config.constants.custom_headers import BODY_REF, HEADER_REF

    snapshot = RequestSnapshotV2(UUID, slug='GET-copy')
    path = snapshot.path
    snapshot._ensure_parent(path)
    slug_dir = os.path.dirname(path)
    bodies_dir = os.path.join(slug_dir, 'bodies')
    headers_dir = os.path.join(slug_dir, 'headers')
    os.makedirs(bodies_dir, exist_ok=True)
    os.makedirs(headers_dir, exist_ok=True)

    safe_body_hash = 'a' * 16
    safe_header_hash = 'b' * 16
    with open(os.path.join(bodies_dir, safe_body_hash), 'wb') as fp:
      fp.write(b'safe-body')
    with open(os.path.join(headers_dir, safe_header_hash), 'wb') as fp:
      fp.write(b'User-Agent: ua')

    entry = {
      'method': 'GET',
      'url': 'https://example.com/',
      'http_version': '1.1',
      'timestamp': 1,
      'headers': {
        HEADER_REF: f'.stoobly/snapshots/requests/GET-copy/headers/{safe_header_hash}',
        'X-Bad-Header-Ref': '../outside-header',
        BODY_REF: f'.stoobly/snapshots/requests/GET-copy/bodies/{safe_body_hash}',
      },
      'response': {
        'status': 200,
        'latency': 0,
        'http_version': '1.1',
        'timestamp': 1,
        'headers': {
          BODY_REF: '../outside-secret',
          'X-Bad-Body': '/etc/passwd',
        },
      },
    }
    # Include unsafe refs under the real BODY_REF/HEADER_REF keys as alternate entries
    entry['response']['headers'][BODY_REF] = '../outside-secret'
    with open(path, 'w') as fp:
      yaml.safe_dump(entry, fp)
    snapshot._entry = entry
    snapshot._resolved_path = path

    dest = tmp_path / 'dest'
    dest.mkdir()
    snapshot.copy(str(dest))

    # Safe refs copied; absolute/traversal refs skipped
    copied_bodies = list(dest.rglob(safe_body_hash))
    assert len(copied_bodies) == 1
    assert copied_bodies[0].read_bytes() == b'safe-body'
    copied_headers = list(dest.rglob(safe_header_hash))
    assert len(copied_headers) == 1
    assert copied_headers[0].read_bytes() == b'User-Agent: ua'
    assert not list(dest.rglob('outside-secret'))
    assert not list(dest.rglob('outside-header'))
    assert not list(dest.rglob('passwd'))


class TestRequestAndScenarioSharedBlobs:
  """Bodies/headers stay until both the request snapshot and scenario embed are gone."""

  SCENARIO_UUID = 'cccccccc-cccc-cccc-cccc-cccccccccccc'

  def _plant_shared(self, slug: str):
    import yaml

    from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
      ScenarioSnapshotV2,
    )
    from stoobly_agent.config.constants.custom_headers import BODY_REF, HEADER_REF

    data_dir = DataDir.instance()
    body_hash = 'a' * 16
    header_hash = 'b' * 16
    entry = {
      'method': 'GET',
      'url': f'https://example.com/{slug.split("-", 1)[-1]}',
      'http_version': '1.1',
      'timestamp': 1,
      'headers': {
        BODY_REF: f'.stoobly/snapshots/requests/{slug}/bodies/{body_hash}',
        HEADER_REF: f'.stoobly/snapshots/requests/{slug}/headers/{header_hash}',
      },
      'response': {
        'status': 200,
        'latency': 0,
        'http_version': '1.1',
        'timestamp': 1,
        'headers': {},
      },
    }

    scenarios_dir = data_dir.snapshots_scenarios_dir_path
    os.makedirs(scenarios_dir, exist_ok=True)
    scenario_stem = f'shared-{slug}'
    with open(os.path.join(scenarios_dir, f'{scenario_stem}.yaml'), 'w') as fp:
      yaml.safe_dump({
        'uuid': self.SCENARIO_UUID,
        'description': '',
        # Embed uses UUID_B so scenario delete does not prefer the standalone yaml
        'requests': {UUID_B: entry},
      }, fp)

    standalone = RequestSnapshotV2(UUID, data_dir, slug=slug)
    _write_v2_file(standalone)
    slug_dir = os.path.dirname(standalone.path)
    bodies_dir = os.path.join(slug_dir, 'bodies')
    headers_dir = os.path.join(slug_dir, 'headers')
    os.makedirs(bodies_dir, exist_ok=True)
    os.makedirs(headers_dir, exist_ok=True)
    body_path = os.path.join(bodies_dir, body_hash)
    header_path = os.path.join(headers_dir, header_hash)
    with open(body_path, 'wb') as fp:
      fp.write(b'shared-body')
    with open(header_path, 'wb') as fp:
      fp.write(b'Host: example.com')

    scenario = ScenarioSnapshotV2(self.SCENARIO_UUID, data_dir, name=scenario_stem)
    return standalone, scenario, body_path, header_path, slug_dir

  def test_delete_request_then_scenario_removes_blobs(self):
    standalone, scenario, body_path, header_path, slug_dir = self._plant_shared(
      'GET-api-req-first'
    )

    standalone.remove()
    assert not os.path.isfile(standalone.path)
    assert os.path.isfile(body_path)
    assert os.path.isfile(header_path)
    assert os.path.isdir(slug_dir)

    scenario.remove()
    assert not scenario.exists
    assert not os.path.isfile(body_path)
    assert not os.path.isfile(header_path)
    assert not os.path.isdir(slug_dir)

  def test_delete_scenario_then_request_removes_blobs(self):
    standalone, scenario, body_path, header_path, slug_dir = self._plant_shared(
      'GET-api-scenario-first'
    )

    scenario.remove()
    assert not scenario.exists
    assert os.path.isfile(standalone.path)
    assert os.path.isfile(body_path)
    assert os.path.isfile(header_path)
    assert os.path.isdir(slug_dir)

    standalone.remove()
    assert not os.path.isfile(standalone.path)
    assert not os.path.isfile(body_path)
    assert not os.path.isfile(header_path)
    assert not os.path.isdir(slug_dir)

  def test_request_delete_keeps_blobs_while_scenario_references_same_uuid(self):
    """CLI-style request delete: inverted index blocks remove until scenario is gone."""
    import yaml

    from stoobly_agent.app.models.factories.resource.local_db.helpers.log import Log
    from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
      ScenarioSnapshotV2,
    )
    from stoobly_agent.config.constants.custom_headers import BODY_REF, HEADER_REF

    data_dir = DataDir.instance()
    slug = 'GET-api-same-uuid'
    body_hash = 'c' * 16
    entry = {
      'method': 'GET',
      'url': 'https://example.com/api/same-uuid',
      'http_version': '1.1',
      'timestamp': 1,
      'headers': {
        BODY_REF: f'.stoobly/snapshots/requests/{slug}/bodies/{body_hash}',
        HEADER_REF: f'.stoobly/snapshots/requests/{slug}/headers/{body_hash}',
      },
      'response': {
        'status': 200,
        'latency': 0,
        'http_version': '1.1',
        'timestamp': 1,
        'headers': {},
      },
    }

    scenarios_dir = data_dir.snapshots_scenarios_dir_path
    os.makedirs(scenarios_dir, exist_ok=True)
    with open(os.path.join(scenarios_dir, 'same-uuid.yaml'), 'w') as fp:
      yaml.safe_dump({
        'uuid': self.SCENARIO_UUID,
        'description': '',
        'requests': {UUID: entry},
      }, fp)

    standalone = RequestSnapshotV2(UUID, data_dir, slug=slug)
    # Write entry yaml so refs resolve from the same shape as the embed
    standalone._ensure_parent(standalone.path)
    with open(standalone.path, 'w') as fp:
      yaml.safe_dump(entry, fp, sort_keys=False)

    slug_dir = os.path.dirname(standalone.path)
    body_path = os.path.join(slug_dir, 'bodies', body_hash)
    header_path = os.path.join(slug_dir, 'headers', body_hash)
    os.makedirs(os.path.dirname(body_path), exist_ok=True)
    os.makedirs(os.path.dirname(header_path), exist_ok=True)
    with open(body_path, 'wb') as fp:
      fp.write(b'same-uuid-body')
    with open(header_path, 'wb') as fp:
      fp.write(b'Host: example.com')

    # Request snapshot delete while scenario still references this uuid
    Log().remove_request_snapshot(
      standalone,
      scenario_inverted_index={UUID: [self.SCENARIO_UUID]},
    )
    assert os.path.isfile(standalone.path)
    assert os.path.isfile(body_path)
    assert os.path.isfile(header_path)

    scenario = ScenarioSnapshotV2(self.SCENARIO_UUID, data_dir, name='same-uuid')
    # Scenario delete removes standalone (preferred over embed) then cleans blobs
    scenario.remove(
      lambda snap: Log().remove_request_snapshot(
        snap,
        scenario_inverted_index={UUID: [self.SCENARIO_UUID]},
        ignore_scenario_ids=[self.SCENARIO_UUID],
      )
    )
    assert not scenario.exists
    assert not os.path.isfile(standalone.path)
    assert not os.path.isfile(body_path)
    assert not os.path.isfile(header_path)
    assert not os.path.isdir(slug_dir)


class TestRequestSnapshotEntryRefPaths:
  def test_collects_body_and_header_refs(self):
    entry = {
      'headers': {'X-Stoobly-Body-Ref': 'bodies/abc'},
      'response': {'headers': {'X-Stoobly-Header-Ref': 'headers/def'}},
    }
    assert RequestSnapshot.entry_ref_paths(entry) == ['bodies/abc', 'headers/def']

  def test_collects_refs_from_request_header_string(self):
    entry = {
      'headers': (
        'Host: example.com\n'
        'X-Stoobly-Body-Ref: bodies/abc\n'
        'X-Stoobly-Header-Ref: headers/def'
      ),
      'response': {'headers': ''},
    }
    assert RequestSnapshot.entry_ref_paths(entry) == ['bodies/abc', 'headers/def']

  def test_collects_refs_from_response_header_string(self):
    entry = {
      'headers': '',
      'response': {
        'headers': (
          'Content-Type: text/plain\n'
          'X-Stoobly-Header-Ref: headers/def'
        ),
      },
    }
    assert RequestSnapshot.entry_ref_paths(entry) == ['headers/def']


def _joined_with_bodies(
  request_body: bytes,
  response_body: bytes = b'',
  uuid: str = UUID,
  path: str = '/api',
  user_agent: str = 'stoobly-test',
) -> bytes:
  """Joined request/response that externalizes body and (via User-Agent) header blobs."""
  request = (
    f'GET {path} HTTP/1.1\r\n'
    f'Host: example.com\r\n'
    f'User-Agent: {user_agent}\r\n'
    f'Content-Type: text/plain\r\n'
    f'Content-Length: {len(request_body)}\r\n'
    f'\r\n'
  ).encode() + request_body
  response = (
    f'HTTP/1.1 200 OK\r\n'
    f'Server: test\r\n'
    f'Content-Type: text/plain\r\n'
    f'Content-Length: {len(response_body)}\r\n'
    f'\r\n'
  ).encode() + response_body
  return REQUEST_DELIMITTER.join([
    f'1 {uuid} 1\r\n'.encode() + request,
    f'2 {uuid} 1 1\r\n'.encode() + response,
  ])


def _body_hashes_on_disk(slug_dir: str):
  bodies_dir = os.path.join(slug_dir, 'bodies')
  if not os.path.isdir(bodies_dir):
    return set()
  return {n for n in os.listdir(bodies_dir) if os.path.isfile(os.path.join(bodies_dir, n))}


def _header_hashes_on_disk(slug_dir: str):
  headers_dir = os.path.join(slug_dir, 'headers')
  if not os.path.isdir(headers_dir):
    return set()
  return {n for n in os.listdir(headers_dir) if os.path.isfile(os.path.join(headers_dir, n))}


class TestRequestSnapshotGcUnreferencedRefs:
  def test_write_raw_deletes_orphaned_body_and_header_blobs(self):
    from stoobly_agent.app.models.factories.resource.local_db.helpers.body_ref import content_hash
    from stoobly_agent.app.models.factories.resource.local_db.helpers.header_ref import content_hash as header_content_hash

    snap = RequestSnapshotV2(UUID, slug='GET-api-gc')
    snap.write_raw(_joined_with_bodies(b'body-v1', b'resp-v1', user_agent='agent-v1'))
    slug_dir = snap.slug_dir
    old_bodies = _body_hashes_on_disk(slug_dir)
    assert old_bodies
    assert _header_hashes_on_disk(slug_dir)

    # Request Header-Ref payload includes User-Agent; response Header-Ref is
    # identical across v1/v2 (Server + Content-Type) so that hash is shared.
    v1_request_headers = b'User-Agent: agent-v1\r\nContent-Type: text/plain'
    v2_request_headers = b'User-Agent: agent-v2\r\nContent-Type: text/plain'
    v1_req_hash = header_content_hash(v1_request_headers)
    v2_req_hash = header_content_hash(v2_request_headers)
    assert v1_req_hash in _header_hashes_on_disk(slug_dir)

    snap.write_raw(_joined_with_bodies(b'body-v2', b'resp-v2', user_agent='agent-v2'))
    new_bodies = _body_hashes_on_disk(slug_dir)
    new_headers = _header_hashes_on_disk(slug_dir)

    assert content_hash(b'body-v1') not in new_bodies
    assert content_hash(b'resp-v1') not in new_bodies
    assert content_hash(b'body-v2') in new_bodies
    assert content_hash(b'resp-v2') in new_bodies
    assert old_bodies.isdisjoint(new_bodies)
    assert v1_req_hash not in new_headers
    assert v2_req_hash in new_headers
    assert new_headers

  def test_keeps_shared_body_referenced_by_sibling_standalone(self):
    from stoobly_agent.app.models.factories.resource.local_db.helpers.body_ref import content_hash

    shared = b'shared-sibling-body'
    first = RequestSnapshotV2(UUID, slug='GET-api-shared-gc')
    second = RequestSnapshotV2(UUID_B, slug='GET-api-shared-gc')
    first.write_raw(_joined_with_bodies(shared, uuid=UUID))
    second.write_raw(_joined_with_bodies(shared, uuid=UUID_B))
    slug_dir = first.slug_dir
    shared_hash = content_hash(shared)
    assert shared_hash in _body_hashes_on_disk(slug_dir)

    first.write_raw(_joined_with_bodies(b'first-only', uuid=UUID))
    bodies = _body_hashes_on_disk(slug_dir)
    assert shared_hash in bodies
    assert content_hash(b'first-only') in bodies

  def test_keeps_body_while_scenario_embed_still_references(self):
    import yaml

    from stoobly_agent.app.models.factories.resource.local_db.helpers.body_ref import content_hash

    slug = 'GET-api-embed-gc'
    shared_body = b'embed-shared-body'
    snap = RequestSnapshotV2(UUID, slug=slug)
    snap.write_raw(_joined_with_bodies(shared_body, uuid=UUID, path='/api/embed-gc'))
    slug_dir = snap.slug_dir
    shared_hash = content_hash(shared_body)
    header_hashes = _header_hashes_on_disk(slug_dir)
    assert shared_hash in _body_hashes_on_disk(slug_dir)
    assert header_hashes

    # Plant a scenario embed that still points at the original body/header hashes.
    entry = dict(snap.entry)
    data_dir = DataDir.instance()
    scenarios_dir = data_dir.snapshots_scenarios_dir_path
    os.makedirs(scenarios_dir, exist_ok=True)
    with open(os.path.join(scenarios_dir, 'embed-gc.yaml'), 'w') as fp:
      yaml.safe_dump({
        'uuid': 'dddddddd-dddd-dddd-dddd-dddddddddddd',
        'description': '',
        'requests': {UUID_B: entry},
      }, fp)

    snap.write_raw(_joined_with_bodies(b'standalone-new', uuid=UUID, path='/api/embed-gc'))
    bodies = _body_hashes_on_disk(slug_dir)
    assert shared_hash in bodies
    assert content_hash(b'standalone-new') in bodies
    # Original header blob(s) still referenced by the embed entry
    for h in header_hashes:
      assert h in _header_hashes_on_disk(slug_dir)

  def test_gc_removes_stray_unreferenced_blob(self):
    snap = RequestSnapshotV2(UUID, slug='GET-api-stray-gc')
    snap.write_raw(_joined_with_bodies(b'live-body'))
    slug_dir = snap.slug_dir
    stray = os.path.join(slug_dir, 'bodies', 'f' * 16)
    with open(stray, 'wb') as fp:
      fp.write(b'stray')

    deleted = snap.gc_unreferenced_refs(slug_dir)
    assert deleted >= 1
    assert not os.path.isfile(stray)
    assert _body_hashes_on_disk(slug_dir)

  def test_gc_aborts_when_standalone_yaml_unreadable(self):
    snap = RequestSnapshotV2(UUID, slug='GET-api-gc-abort')
    snap.write_raw(_joined_with_bodies(b'keep-me'))
    slug_dir = snap.slug_dir
    live_bodies = _body_hashes_on_disk(slug_dir)
    assert live_bodies

    stray = os.path.join(slug_dir, 'bodies', 'e' * 16)
    with open(stray, 'wb') as fp:
      fp.write(b'stray')

    # Sibling unreadable YAML must abort GC — do not treat its refs as dead.
    bad_path = os.path.join(slug_dir, f'{UUID_B}.yaml')
    with open(bad_path, 'wb') as fp:
      fp.write(b'\x00\x01not-yaml{{{')

    deleted = snap.gc_unreferenced_refs(slug_dir)
    assert deleted == 0
    assert os.path.isfile(stray)
    assert live_bodies <= _body_hashes_on_disk(slug_dir)

  def test_cleanup_empty_slug_dir_aborts_when_scenario_yaml_unreadable(self):
    """Unreadable scenario YAML must not look like 'no embeds' and rmtree blobs."""
    data_dir = DataDir.instance()
    slug = 'GET-api-cleanup-abort'
    body_hash = 'd' * 16

    scenarios_dir = data_dir.snapshots_scenarios_dir_path
    os.makedirs(scenarios_dir, exist_ok=True)
    # Only an unreadable scenario file — soft skip would treat that as "no embeds"
    # and rmtree; strict abort must leave blobs in place.
    with open(os.path.join(scenarios_dir, 'cleanup-abort-bad.yaml'), 'wb') as fp:
      fp.write(b'\x00\x01not-yaml{{{')

    standalone = RequestSnapshotV2(UUID, data_dir, slug=slug)
    _write_v2_file(standalone)
    slug_dir = os.path.dirname(standalone.path)
    body_path = os.path.join(slug_dir, 'bodies', body_hash)
    os.makedirs(os.path.dirname(body_path), exist_ok=True)
    with open(body_path, 'wb') as fp:
      fp.write(b'keep-across-cleanup')

    standalone.remove()
    assert os.path.isfile(body_path)
    assert os.path.isdir(slug_dir)

  def test_update_request_entries_gcs_orphaned_embed_blobs(self):
    import yaml

    from stoobly_agent.app.models.factories.resource.local_db.helpers.body_ref import (
      content_hash,
      relative_body_ref,
      write_body,
    )
    from stoobly_agent.app.models.factories.resource.local_db.helpers.scenario_snapshot import (
      ScenarioSnapshotV2,
    )
    from stoobly_agent.config.constants.custom_headers import BODY_REF

    data_dir = DataDir.instance()
    slug = 'GET-api-embed-update-gc'
    slug_dir = os.path.join(data_dir.snapshots_requests_dir_path, slug)
    os.makedirs(os.path.join(slug_dir, 'bodies'), exist_ok=True)

    old_hash = write_body(slug_dir, b'embed-old')
    new_hash = write_body(slug_dir, b'embed-new')
    assert old_hash != new_hash

    def _entry(body_hash: str):
      return {
        'method': 'GET',
        'url': 'https://example.com/api/embed-update-gc',
        'http_version': '1.1',
        'timestamp': 1,
        'headers': {
          BODY_REF: relative_body_ref(slug, body_hash),
        },
        'response': {
          'status': 200,
          'latency': 0,
          'http_version': '1.1',
          'timestamp': 1,
          'headers': {},
        },
      }

    scenarios_dir = data_dir.snapshots_scenarios_dir_path
    os.makedirs(scenarios_dir, exist_ok=True)
    scenario_stem = 'embed-update-gc'
    with open(os.path.join(scenarios_dir, f'{scenario_stem}.yaml'), 'w') as fp:
      yaml.safe_dump({
        'uuid': 'eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee',
        'description': '',
        'requests': {UUID: _entry(old_hash)},
      }, fp)

    scenario = ScenarioSnapshotV2(
      'eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee',
      data_dir,
      name=scenario_stem,
    )
    scenario.update_request_entries({UUID: _entry(new_hash)})

    bodies = _body_hashes_on_disk(slug_dir)
    assert old_hash not in bodies
    assert new_hash in bodies
    assert content_hash(b'embed-new') == new_hash
