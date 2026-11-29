"""Tests for snapshot list search matching and list defaults."""

import uuid
from unittest.mock import MagicMock

import pytest

from stoobly_agent.app.cli.helpers.print_service import print_snapshots
from stoobly_agent.app.cli.helpers.snapshot_list_service import (
    _format_events,
    _resolve_scenario_uuid,
    _scenario_key_filter_matches,
    _scenario_snapshot_search_matches,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import LogEvent
from stoobly_agent.app.models.factories.resource.local_db.helpers.snapshot_types import (
    PUT_ACTION,
    SCENARIO_RESOURCE,
)
from stoobly_agent.lib.api.keys.project_key import LOCAL_PROJECT_ID
from stoobly_agent.lib.api.keys.scenario_key import ScenarioKey


@pytest.mark.parametrize(
    'name, description, pattern, expected',
    [
        ('My TEST scenario', '', 'TEST', True),
        ('', 'contains TEST here', 'TEST', True),
        ('Other', 'no match', 'TEST', False),
        ('', '', 'TEST', False),
        ('', '', '', True),
    ],
)
def test_scenario_snapshot_search_matches(name, description, pattern, expected):
    snapshot = MagicMock()
    snapshot.metadata = {'name': name, 'description': description}
    assert _scenario_snapshot_search_matches(snapshot, pattern or None) == expected


def test_resolve_scenario_uuid_from_encoded_key():
    su = str(uuid.uuid4())
    encoded = ScenarioKey.encode(LOCAL_PROJECT_ID, su)
    assert _resolve_scenario_uuid(encoded) == su


def test_resolve_scenario_uuid_rejects_plain_uuid():
    su = str(uuid.uuid4())
    assert _resolve_scenario_uuid(su) is None


def test_resolve_scenario_uuid_invalid():
    assert _resolve_scenario_uuid('not-a-valid-key') is None


def test_scenario_key_filter_matches_event():
    su = str(uuid.uuid4())
    encoded = ScenarioKey.encode(LOCAL_PROJECT_ID, su)
    line = f"00000000-0000-0000-0000-000000000001 {SCENARIO_RESOURCE} {su} {PUT_ACTION} 0"
    event = LogEvent(line)
    assert _scenario_key_filter_matches(event, encoded) is True
    assert _scenario_key_filter_matches(event, su) is False
    assert _scenario_key_filter_matches(event, str(uuid.uuid4())) is False
    assert _scenario_key_filter_matches(event, None) is True


def test_scenario_key_filter_matches_v2_name_uuid_locator():
    su = str(uuid.uuid4())
    encoded = ScenarioKey.encode(LOCAL_PROJECT_ID, su)
    # v2 field order: uuid timestamp action resource locator (locator last; name may have spaces)
    line = (
        f"00000000-0000-0000-0000-000000000001 0 {PUT_ACTION} {SCENARIO_RESOURCE} "
        f"my cool flow/{su}"
    )
    event = LogEvent.create(line)
    assert event.resource_id == su
    assert _scenario_key_filter_matches(event, encoded) is True
    assert _scenario_key_filter_matches(event, str(uuid.uuid4())) is False


def _scenario_event(name: str, created_at_ms: int, event_uuid: str = None):
    resource_uuid = str(uuid.uuid4())
    event_uuid = event_uuid or str(uuid.uuid4())
    line = f"{event_uuid} {SCENARIO_RESOURCE} {resource_uuid} {PUT_ACTION} {created_at_ms}"
    event = LogEvent(line)
    snapshot = MagicMock()
    snapshot.metadata = {'name': name, 'description': ''}
    snapshot.metadata_path = f'/tmp/scenarios/{name}.yaml'
    event.snapshot = MagicMock(return_value=snapshot)
    return event


def test_format_events_scenario_latest_first():
    older = _scenario_event('older', 1_700_000_000_000)
    newer = _scenario_event('newer', 1_700_000_100_000)
    rows = _format_events(
        [older, newer],
        resource=SCENARIO_RESOURCE,
        scenario_key=None,
        search=None,
        size=10,
    )
    assert [row['name'] for row in rows] == ['newer', 'older']
    assert 'snapshot' in rows[0]
    assert 'uuid' in rows[0]


def test_format_events_scenario_size_keeps_latest():
    older = _scenario_event('older', 1_700_000_000_000)
    newer = _scenario_event('newer', 1_700_000_100_000)
    rows = _format_events(
        [older, newer],
        resource=SCENARIO_RESOURCE,
        scenario_key=None,
        search=None,
        size=1,
    )
    assert [row['name'] for row in rows] == ['newer']


def test_print_snapshots_hides_uuid_and_snapshot_by_default(capsys):
    rows = [
        {
            'name': 'flow',
            'description': '',
            'snapshot': 'scenarios/flow.yaml',
            'uuid': 'event-uuid',
            'action': 'PUT',
            'created_at': '2024-01-01 00:00:00',
        }
    ]
    print_snapshots(rows, format=None, select=(), without_headers=False)
    out = capsys.readouterr().out
    assert 'event-uuid' not in out
    assert 'scenarios/flow.yaml' not in out
    assert 'flow' in out
    assert 'PUT' in out


def test_print_snapshots_select_can_show_uuid_and_snapshot(capsys):
    rows = [
        {
            'name': 'flow',
            'description': '',
            'snapshot': 'scenarios/flow.yaml',
            'uuid': 'event-uuid',
            'action': 'PUT',
            'created_at': '2024-01-01 00:00:00',
        }
    ]
    print_snapshots(
        rows,
        format=None,
        select=('name', 'uuid', 'snapshot'),
        without_headers=True,
    )
    out = capsys.readouterr().out
    assert 'event-uuid' in out
    assert 'scenarios/flow.yaml' in out
    assert 'flow' in out
