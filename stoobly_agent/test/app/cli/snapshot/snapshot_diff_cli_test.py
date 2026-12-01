import pytest
from click.testing import CliRunner

from stoobly_agent.app.cli.snapshot_cli import snapshot
from stoobly_agent.test.test_helper import reset


@pytest.fixture(scope='module')
def runner():
  return CliRunner()


@pytest.fixture(autouse=True, scope='module')
def settings():
  return reset('stoobly-agent-test-snapshot-diff')


class TestSnapshotDiffCli:
  def test_it_defaults_to_all_when_keys_not_set(self, runner: CliRunner):
    res = runner.invoke(snapshot, ['diff'])
    assert res.exit_code == 0

  def test_it_rejects_request_key_when_standalone_reporting_is_gated_off(self, runner: CliRunner):
    res = runner.invoke(snapshot, ['diff', '--request-key', 'p0.iBADBADBADBADBADBADBADBADBADBADB'])
    assert res.exit_code == 1
    assert 'Diffing standalone requests is disabled' in res.output
    assert 'INCLUDE_STANDALONE_REQUESTS' in res.output

  def test_it_gracefully_errors_on_bad_request_key_when_gate_on(
    self, runner: CliRunner, monkeypatch
  ):
    monkeypatch.setattr(
      'stoobly_agent.app.cli.snapshot.gates.INCLUDE_STANDALONE_REQUESTS',
      True,
    )
    res = runner.invoke(snapshot, ['diff', '--request-key', 'p0.iBADBADBADBADBADBADBADBADBADBADB'])
    assert res.exit_code == 1
    assert 'Error: Invalid request key' in res.output

  def test_it_gracefully_errors_on_bad_scenario_key(self, runner: CliRunner):
    res = runner.invoke(snapshot, ['diff', '--scenario-key', 'p0.sBADBADBADBADBADBADBADBADBADBADB'])
    assert res.exit_code == 1
    assert 'Error: Invalid scenario key' in res.output
