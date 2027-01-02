import pytest

from click.testing import CliRunner

from stoobly_agent.test.test_helper import reset

from stoobly_agent.app.cli.intercept_cli import intercept
from stoobly_agent.app.cli.setting_cli import setting
from stoobly_agent.app.settings import Settings
from stoobly_agent.app.settings.constants import filter_action, request_component
from stoobly_agent.config.constants import mode, record_order, record_policy, record_strategy, test_strategy


@pytest.fixture
def settings():
  return reset()


@pytest.fixture
def runner():
  return CliRunner()


def validate(runner: CliRunner) -> str:
  result = runner.invoke(setting, ['validate'])
  assert result.exit_code == 0
  return result.output


class TestValidate():

  def test_default_settings_are_valid(self, settings: Settings, runner: CliRunner):
    assert validate(runner) == ''

  @pytest.mark.parametrize('option,value', [
    ('--policy', record_policy.API),
    ('--order', record_order.OVERWRITE),
    ('--strategy', record_strategy.MINIMAL),
  ])
  def test_record_settings_written_by_cli_are_valid(
    self, settings: Settings, runner: CliRunner, option: str, value: str
  ):
    result = runner.invoke(intercept, ['configure', '--mode', mode.RECORD, option, value])
    assert result.exit_code == 0

    assert validate(runner) == ''

  def test_test_strategy_written_by_cli_is_valid(self, settings: Settings, runner: CliRunner):
    result = runner.invoke(intercept, ['configure', '--mode', mode.TEST, '--strategy', test_strategy.CONTRACT])
    assert result.exit_code == 0

    assert validate(runner) == ''

  def test_patch_rules_written_by_cli_are_valid(self, settings: Settings, runner: CliRunner):
    filter_result = runner.invoke(setting, [
      'filter', 'set', '--method', 'PATCH', '--mode', mode.RECORD, '--pattern', '.*?',
      '--action', filter_action.EXCLUDE,
    ])
    assert filter_result.exit_code == 0

    match_result = runner.invoke(setting, [
      'match', 'set', '--method', 'PATCH', '--mode', mode.MOCK, '--pattern', '.*?',
      '--component', request_component.BODY_PARAM,
    ])
    assert match_result.exit_code == 0

    assert validate(runner) == ''

  @pytest.mark.parametrize('options', [
    ['--name', 'X-Test', '--value', 'a', '--type', request_component.HEADER],
    ['--hostname', 'example.com', '--port', '8080', '--scheme', 'http', '--path', '/v1'],
    ['--hostname', 'example.com'],
  ])
  def test_rewrite_rules_written_by_cli_are_valid(
    self, settings: Settings, runner: CliRunner, options: list
  ):
    rewrite_result = runner.invoke(setting, [
      'rewrite', 'set', '--method', 'PATCH', '--mode', mode.RECORD, '--pattern', '.*?', *options,
    ])
    assert rewrite_result.exit_code == 0

    assert validate(runner) == ''

  def test_invalid_record_policy_is_reported(self, settings: Settings, runner: CliRunner):
    result = runner.invoke(intercept, ['configure', '--mode', mode.RECORD, '--policy', record_policy.ALL])
    assert result.exit_code == 0

    data = settings.read()
    project_id = list(data['proxy']['data'].keys())[0]
    data['proxy']['data'][project_id]['record_policy'] = 'bogus'
    settings.write(data)

    result = runner.invoke(setting, ['validate'])
    assert result.exit_code == 1
    assert "record_policy: 'bogus' not in" in result.output

  def test_invalid_intercept_mode_is_reported(self, settings: Settings, runner: CliRunner):
    data = settings.read()
    data['proxy']['intercept']['mode'] = 'bogus'
    settings.write(data)

    result = runner.invoke(setting, ['validate'])
    assert result.exit_code == 1
    assert "mode: 'bogus' not in" in result.output
