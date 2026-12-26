from types import SimpleNamespace

import pytest

from stoobly_agent.app.proxy.test import test_service
from stoobly_agent.app.proxy.test.helpers.endpoint_facade import EndpointFacade
from stoobly_agent.app.proxy.test.helpers.request_component_names_facade import (
  RequestComponentNamesFacade,
)
from stoobly_agent.config.constants import test_strategy


def build_context(header_names: list, request_headers: dict) -> SimpleNamespace:
  """Builds the context of a contract test in which only the headers can fail.

  Args:
    header_names: Header components of the endpoint, as the spec declares them.
    request_headers: Headers of the request under test.

  Returns:
    An object with the attributes of TestContext that test_service reads.
  """
  response = SimpleNamespace(status_code=200)
  endpoint = EndpointFacade(1).with_show_response({'header_names': header_names})

  return SimpleNamespace(
    decoded_response_content='',
    endpoint=endpoint,
    expected_response=response,
    flow=SimpleNamespace(request=SimpleNamespace(content=b'', query={})),
    lifecycle_hooks={},
    request_headers=request_headers,
    response=response,
    response_param_names=RequestComponentNamesFacade([]),
    rewritten_expected_response_content='',
    skipped=False,
    strategy=test_strategy.CONTRACT,
  )


class TestContractRequestHeaders:
  @pytest.mark.parametrize('spec_name', ['X-Trace', 'x-trace', 'X-TRACE'])
  @pytest.mark.parametrize('request_name', ['X-Trace', 'x-trace', 'X-TRACE'])
  def test_a_required_header_matches_in_any_case(
    self, spec_name: str, request_name: str
  ):
    header_names = [{'id': 1, 'name': spec_name, 'is_required': True}]

    passed, log = test_service.test(
      build_context(header_names, {request_name: 'abc'})
    )

    assert passed, log

  @pytest.mark.parametrize('spec_name', ['X-Trace', 'x-trace'])
  def test_a_missing_required_header_fails_with_the_name_in_the_spec(
    self, spec_name: str
  ):
    header_names = [{'id': 1, 'name': spec_name, 'is_required': True}]

    passed, log = test_service.test(
      build_context(header_names, {'X-Other': 'abc'})
    )

    assert not passed
    assert f'expected {spec_name} to exist in headers' in log

  def test_the_type_of_a_header_with_capital_letters_is_checked(self):
    header_names = [
      {'id': 1, 'name': 'X-Trace', 'is_required': True, 'inferred_type': 'Integer'}
    ]

    passed, log = test_service.test(build_context(header_names, {'X-Trace': 'abc'}))

    assert not passed
    assert "Key 'X-Trace' type did not match" in log
