from stoobly_agent.app.cli.helpers.snapshot_iter_service import (
  iter_request_snapshots,
  iter_request_snapshots_then_scenario_metadata,
  iter_scenario_snapshots,
)
from stoobly_agent.app.models.factories.resource.local_db.helpers.log_event import (
  PUT_ACTION,
  REQUEST_RESOURCE,
  SCENARIO_RESOURCE,
)


class _FakeSnapshot:
  def __init__(self, uuid, exists=True):
    self.uuid = uuid
    self.exists = exists


class _FakeEvent:
  def __init__(self, resource, resource_id, snapshot, action=PUT_ACTION):
    self.resource = resource
    self.resource_id = resource_id
    self.action = action
    self._snapshot = snapshot

  def snapshot(self):
    return self._snapshot


class _FakeLog:
  def __init__(self, events):
    self.target_events = events


def test_iterates_requests_then_scenarios():
  req_a = _FakeSnapshot('req-a')
  req_b = _FakeSnapshot('req-b')
  scen_a = _FakeSnapshot('scen-a')

  log = _FakeLog([
    _FakeEvent(SCENARIO_RESOURCE, 'scen-a', scen_a),
    _FakeEvent(REQUEST_RESOURCE, 'req-a', req_a),
    _FakeEvent(REQUEST_RESOURCE, 'req-b', req_b),
  ])

  order = []

  iter_request_snapshots_then_scenario_metadata(
    lambda snapshot, event: order.append(('request', snapshot.uuid)),
    lambda snapshot, event: order.append(('scenario', event.resource_id)),
    log=log,
  )

  assert order == [
    ('request', 'req-a'),
    ('request', 'req-b'),
    ('scenario', 'scen-a'),
  ]


def test_dedupes_and_skips_missing():
  req_a = _FakeSnapshot('req-a')
  req_missing = _FakeSnapshot('req-missing', exists=False)
  scen_a = _FakeSnapshot('scen-a')
  scen_missing = _FakeSnapshot('scen-missing', exists=False)

  log = _FakeLog([
    _FakeEvent(REQUEST_RESOURCE, 'req-a', req_a),
    _FakeEvent(REQUEST_RESOURCE, 'req-a', req_a),
    _FakeEvent(REQUEST_RESOURCE, 'req-missing', req_missing),
    _FakeEvent(SCENARIO_RESOURCE, 'scen-a', scen_a),
    _FakeEvent(SCENARIO_RESOURCE, 'scen-a', scen_a),
    _FakeEvent(SCENARIO_RESOURCE, 'scen-missing', scen_missing),
  ])

  order = []

  iter_request_snapshots_then_scenario_metadata(
    lambda snapshot, event: order.append(('request', snapshot.uuid)),
    lambda snapshot, event: order.append(('scenario', event.resource_id)),
    log=log,
  )

  assert order == [
    ('request', 'req-a'),
    ('scenario', 'scen-a'),
  ]


def test_iter_request_snapshots_filters_resource_ids():
  req_a = _FakeSnapshot('req-a')
  req_b = _FakeSnapshot('req-b')
  log = _FakeLog([
    _FakeEvent(REQUEST_RESOURCE, 'req-a', req_a),
    _FakeEvent(REQUEST_RESOURCE, 'req-b', req_b),
  ])

  order = []
  found = iter_request_snapshots(
    lambda snapshot, event: order.append(snapshot.uuid),
    log=log,
    resource_ids=['req-b'],
  )

  assert order == ['req-b']
  assert found == {'req-b'}


def test_iter_scenario_snapshots_filters_resource_ids():
  scen_a = _FakeSnapshot('scen-a')
  scen_b = _FakeSnapshot('scen-b')
  log = _FakeLog([
    _FakeEvent(SCENARIO_RESOURCE, 'scen-a', scen_a),
    _FakeEvent(SCENARIO_RESOURCE, 'scen-b', scen_b),
  ])

  order = []
  found = iter_scenario_snapshots(
    lambda snapshot, event: order.append(event.resource_id),
    log=log,
    resource_ids=['scen-a'],
  )

  assert order == ['scen-a']
  assert found == {'scen-a'}
