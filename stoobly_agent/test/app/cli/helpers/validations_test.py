from unittest.mock import MagicMock, patch

import pytest

from stoobly_agent.app.cli.helpers.validations import (
  validate_is_local_matches,
  validate_request_key,
  validate_scenario_key,
)
from stoobly_agent.lib.api.keys import (
  InvalidRequestKey,
  InvalidScenarioKey,
  ProjectKey,
  RequestKey,
  ScenarioKey,
)

LOCAL_PROJECT_KEY = ProjectKey.encode(0, -1).decode()
REMOTE_PROJECT_KEY = ProjectKey.encode(42, 1).decode()
LOCAL_SCENARIO_KEY = ScenarioKey.encode('0', '00000000-0000-0000-0000-000000000001')
REMOTE_SCENARIO_KEY = ScenarioKey.encode('42', '00000000-0000-0000-0000-000000000001')
LOCAL_REQUEST_KEY = RequestKey.encode('0', '00000000-0000-0000-0000-000000000001')
REMOTE_REQUEST_KEY = RequestKey.encode('42', '00000000-0000-0000-0000-000000000001')


def _mock_settings(project_key: str) -> MagicMock:
  settings = MagicMock()
  settings.proxy.intercept.project_key = project_key
  return settings


class TestValidateIsLocalMatches:
  def test_raises_invalid_scenario_key_for_mismatched_scenario(self):
    with patch(
      'stoobly_agent.app.cli.helpers.validations.Settings.instance',
      return_value=_mock_settings(LOCAL_PROJECT_KEY),
    ):
      with pytest.raises(InvalidScenarioKey):
        validate_is_local_matches(ScenarioKey(REMOTE_SCENARIO_KEY))

  def test_raises_invalid_request_key_for_mismatched_request(self):
    with patch(
      'stoobly_agent.app.cli.helpers.validations.Settings.instance',
      return_value=_mock_settings(LOCAL_PROJECT_KEY),
    ):
      with pytest.raises(InvalidRequestKey):
        validate_is_local_matches(RequestKey(REMOTE_REQUEST_KEY))


class TestValidateScenarioKey:
  @pytest.mark.parametrize(
    'project_key,scenario_key',
    [
      (LOCAL_PROJECT_KEY, REMOTE_SCENARIO_KEY),
      (REMOTE_PROJECT_KEY, LOCAL_SCENARIO_KEY),
    ],
  )
  def test_exits_with_error_on_local_remote_mismatch(
    self, project_key: str, scenario_key: str, capsys
  ):
    with patch(
      'stoobly_agent.app.cli.helpers.validations.Settings.instance',
      return_value=_mock_settings(project_key),
    ):
      with pytest.raises(SystemExit) as exc_info:
        validate_scenario_key(scenario_key)

    assert exc_info.value.code == 1
    assert 'Error: Invalid scenario key' in capsys.readouterr().err

  def test_returns_scenario_key_when_project_matches(self):
    with patch(
      'stoobly_agent.app.cli.helpers.validations.Settings.instance',
      return_value=_mock_settings(LOCAL_PROJECT_KEY),
    ):
      result = validate_scenario_key(LOCAL_SCENARIO_KEY)

    assert isinstance(result, ScenarioKey)


class TestValidateRequestKey:
  def test_exits_with_error_on_local_remote_mismatch(self, capsys):
    with patch(
      'stoobly_agent.app.cli.helpers.validations.Settings.instance',
      return_value=_mock_settings(LOCAL_PROJECT_KEY),
    ):
      with pytest.raises(SystemExit) as exc_info:
        validate_request_key(REMOTE_REQUEST_KEY)

    assert exc_info.value.code == 1
    assert 'Error: Invalid request key' in capsys.readouterr().err

  def test_returns_request_key_when_project_matches(self):
    with patch(
      'stoobly_agent.app.cli.helpers.validations.Settings.instance',
      return_value=_mock_settings(LOCAL_PROJECT_KEY),
    ):
      result = validate_request_key(LOCAL_REQUEST_KEY)

    assert isinstance(result, RequestKey)
