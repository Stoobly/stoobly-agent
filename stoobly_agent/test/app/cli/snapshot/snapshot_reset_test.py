import pytest

from click.testing import CliRunner

from stoobly_agent.app.cli.scenario_cli import scenario
from stoobly_agent.app.cli.snapshot_cli import snapshot
from stoobly_agent.cli import record
from stoobly_agent.lib.orm.request import Request
from stoobly_agent.lib.orm.scenario import Scenario
from stoobly_agent.test.test_helper import DETERMINISTIC_GET_REQUEST_URL, NON_DETERMINISTIC_GET_REQUEST_URL, reset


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

@pytest.fixture(scope='class', autouse=True)
def settings():
  return reset()

class TestSnapshotResetConfirmation():
  @pytest.fixture(scope='class')
  @classmethod
  def created_scenario(cls, runner: CliRunner):
    create_result = runner.invoke(scenario, ['create', 'test'])
    assert create_result.exit_code == 0
    return Scenario.last()

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def recorded_requests(cls, runner: CliRunner, created_scenario: Scenario):
    record_result = runner.invoke(record, ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL])
    assert record_result.exit_code == 0
    record_result = runner.invoke(record, ['--scenario-key', created_scenario.key(), NON_DETERMINISTIC_GET_REQUEST_URL])
    assert record_result.exit_code == 0
    return created_scenario.requests

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def snapshot_result(cls, runner: CliRunner, created_scenario: Scenario):
    snapshot_result = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert snapshot_result.exit_code == 0
    return snapshot_result

  def test_it_aborts_without_confirmation(self, runner: CliRunner, created_scenario: Scenario):
    # Delete one request to observe change if reset proceeds
    requests = created_scenario.requests
    assert len(requests) == 2
    deleted_request_uuid = requests[1].uuid
    requests[1].delete()
    assert Request.find_by(uuid=deleted_request_uuid) is None

    # Decline confirmation
    result = runner.invoke(snapshot, ['reset'], input='n\n')
    assert result.exit_code == 0
    # No changes: request remains deleted
    assert Request.find_by(uuid=deleted_request_uuid) is None

    # Accept confirmation
    result = runner.invoke(snapshot, ['reset'], input='y\n')
    assert result.exit_code == 0
    # Request restored from snapshot
    assert Request.find_by(uuid=deleted_request_uuid) is not None

class TestSnapshotResetYesFlag():
  @pytest.fixture(scope='class')
  @classmethod
  def created_scenario(cls, runner: CliRunner):
    create_result = runner.invoke(scenario, ['create', 'test-yes'])
    assert create_result.exit_code == 0
    return Scenario.last()

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def recorded_requests(cls, runner: CliRunner, created_scenario: Scenario):
    record_result = runner.invoke(record, ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL])
    assert record_result.exit_code == 0
    record_result = runner.invoke(record, ['--scenario-key', created_scenario.key(), NON_DETERMINISTIC_GET_REQUEST_URL])
    assert record_result.exit_code == 0
    return created_scenario.requests

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def snapshot_result(cls, runner: CliRunner, created_scenario: Scenario):
    snapshot_result = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert snapshot_result.exit_code == 0
    return snapshot_result

  def test_it_resets_without_prompt(self, runner: CliRunner, created_scenario: Scenario):
    # Change then reset
    requests = created_scenario.requests
    assert len(requests) == 2
    deleted_request_uuid = requests[0].uuid
    requests[0].delete()
    assert Request.find_by(uuid=deleted_request_uuid) is None

    result = runner.invoke(snapshot, ['reset', '--yes'])
    assert result.exit_code == 0
    assert Request.find_by(uuid=deleted_request_uuid) is not None

class TestSnapshotResetHard():
  @pytest.fixture(scope='class')
  @classmethod
  def primary_scenario(cls, runner: CliRunner):
    create_result = runner.invoke(scenario, ['create', 'primary'])
    assert create_result.exit_code == 0
    return Scenario.last()

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def primary_requests(cls, runner: CliRunner, primary_scenario: Scenario):
    record_result = runner.invoke(record, ['--scenario-key', primary_scenario.key(), DETERMINISTIC_GET_REQUEST_URL])
    assert record_result.exit_code == 0
    record_result = runner.invoke(record, ['--scenario-key', primary_scenario.key(), NON_DETERMINISTIC_GET_REQUEST_URL])
    assert record_result.exit_code == 0
    return primary_scenario.requests

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def primary_snapshot(cls, runner: CliRunner, primary_scenario: Scenario):
    snapshot_result = runner.invoke(snapshot, ['create', '--scenario-key', primary_scenario.key()])
    assert snapshot_result.exit_code == 0
    return snapshot_result

  @pytest.fixture(scope='class')
  @classmethod
  def extra_scenario(cls, runner: CliRunner):
    create_result = runner.invoke(scenario, ['create', 'extra'])
    assert create_result.exit_code == 0
    return Scenario.last()

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def extra_request(cls, runner: CliRunner):
    record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
    assert record_result.exit_code == 0
    return Request.last()

  def test_it_deletes_non_snapshot_resources_then_restores_snapshots(self, runner: CliRunner, primary_scenario: Scenario, extra_scenario: Scenario, extra_request: Request):
    # Sanity: resources exist
    assert Scenario.find(primary_scenario.id) is not None
    assert Scenario.find(extra_scenario.id) is not None
    extra_request_uuid = extra_request.uuid
    assert Request.find_by(uuid=extra_request_uuid) is not None

    # Hard reset
    result = runner.invoke(snapshot, ['reset', '--hard', '--yes'])
    assert result.exit_code == 0

    # Extra (non-snapshotted) scenario/request are removed
    assert Scenario.find(extra_scenario.id) is None
    assert Request.find_by(uuid=extra_request_uuid) is None

    # Primary scenario restored from snapshot
    restored = Scenario.find_by(uuid=primary_scenario.uuid)
    assert restored is not None
    assert len(restored.requests) == 2



class TestSnapshotResetHardWithStandaloneGateOff():
  """--hard must restore standalone request snapshots even when the gate is off."""

  @pytest.fixture(autouse=True)
  def _isolate(self):
    return reset()

  def test_it_restores_standalone_request_snapshots_when_gate_off(self, runner: CliRunner):
    import stoobly_agent.app.cli.snapshot.gates as snapshot_gates

    previous = snapshot_gates.INCLUDE_STANDALONE_REQUESTS
    try:
      # Create a standalone request snapshot while the gate is on.
      snapshot_gates.INCLUDE_STANDALONE_REQUESTS = True
      record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
      assert record_result.exit_code == 0
      snapshotted_request = Request.last()
      snapshotted_uuid = snapshotted_request.uuid
      create_result = runner.invoke(snapshot, ['create'])
      assert create_result.exit_code == 0

      # Local-only request that should be wiped by --hard.
      local_result = runner.invoke(record, [NON_DETERMINISTIC_GET_REQUEST_URL])
      assert local_result.exit_code == 0
      local_uuid = Request.last().uuid
      assert local_uuid != snapshotted_uuid

      # Production default: gate off. Soft reset omits standalone requests, but
      # --hard still restores them after wiping the DB.
      snapshot_gates.INCLUDE_STANDALONE_REQUESTS = False
      result = runner.invoke(snapshot, ['reset', '--hard', '--yes'])
      assert result.exit_code == 0, result.output

      assert Request.find_by(uuid=local_uuid) is None
      restored = Request.find_by(uuid=snapshotted_uuid)
      assert restored is not None
    finally:
      snapshot_gates.INCLUDE_STANDALONE_REQUESTS = previous

class TestSnapshotResetRequestKey():
  @pytest.fixture(scope='class')
  @classmethod
  def recorded_request(cls, runner: CliRunner):
    record_result = runner.invoke(record, [DETERMINISTIC_GET_REQUEST_URL])
    assert record_result.exit_code == 0
    return Request.last()

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def snapshot_result(cls, runner: CliRunner, recorded_request: Request):
    snapshot_result = runner.invoke(snapshot, ['create'])
    assert snapshot_result.exit_code == 0
    return snapshot_result

  def test_it_resets(self, runner: CliRunner, recorded_request: Request):
    original_path = recorded_request.path
    recorded_request.update(path='/test')

    result = runner.invoke(snapshot, ['reset', '--request-key', recorded_request.key()])
    assert result.exit_code == 0

    _request = Request.find(recorded_request.id)
    assert _request.path == original_path

class TestSnapshotResetScenarioKey():
  @pytest.fixture(scope='class')
  @classmethod
  def created_scenario(cls, runner: CliRunner):
    create_result = runner.invoke(scenario, ['create', 'test-keyed'])
    assert create_result.exit_code == 0
    return Scenario.last()

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def recorded_requests(cls, runner: CliRunner, created_scenario: Scenario):
    record_result = runner.invoke(record, ['--scenario-key', created_scenario.key(), DETERMINISTIC_GET_REQUEST_URL])
    assert record_result.exit_code == 0
    record_result = runner.invoke(record, ['--scenario-key', created_scenario.key(), NON_DETERMINISTIC_GET_REQUEST_URL])
    assert record_result.exit_code == 0
    return created_scenario.requests

  @pytest.fixture(scope='class', autouse=True)
  @classmethod
  def snapshot_result(cls, runner: CliRunner, created_scenario: Scenario):
    snapshot_result = runner.invoke(snapshot, ['create', '--scenario-key', created_scenario.key()])
    assert snapshot_result.exit_code == 0
    return snapshot_result

  def test_it_resets(self, runner: CliRunner, created_scenario: Scenario):
    requests = created_scenario.requests
    assert len(requests) == 2

    requests[1].delete()

    result = runner.invoke(snapshot, ['reset', '--scenario-key', created_scenario.key()])
    assert result.exit_code == 0

    requests = Scenario.find(created_scenario.id).requests
    assert len(requests) == 2

