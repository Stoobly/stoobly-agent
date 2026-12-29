import pytest

from mitmproxy.http import Request as MitmproxyRequest, Response as MitmproxyResponse

from stoobly_agent.app.proxy.mitmproxy.request_facade import MitmproxyRequestFacade
from stoobly_agent.app.proxy.mitmproxy.response_facade import MitmproxyResponseFacade
from stoobly_agent.app.settings.constants import intercept_mode, request_component
from stoobly_agent.app.settings.rewrite_rule import RewriteRule

class TestRewriteParams():

  @pytest.mark.parametrize('body, expected', [
    (b'access_token=abc&scope=a&scope=b&hint=', b'access_token=REDACTED&scope=a&scope=b&hint='),
    (b'{"access_token": "abc", "o": 1}', b'{"access_token": "REDACTED", "o": 1}'),
    (b'access_token: abc', b'access_token=REDACTED'),
  ])
  def test_rewrites_only_named_form_field(self, body: bytes, expected: bytes):
    request = MitmproxyRequest.make('POST', 'https://stoobly.com/token')
    response = MitmproxyResponse.make(
      200,
      body,
      {'content-type': 'application/x-www-form-urlencoded'},
    )
    rewrite_rule = RewriteRule({
      'methods': ['POST'],
      'pattern': '.*',
      'parameter_rules': [{
        'modes': [intercept_mode.RECORD],
        'name': 'access_token',
        'type': request_component.RESPONSE_PARAM,
        'value': 'REDACTED',
      }]
    })

    facade = MitmproxyResponseFacade(response)
    facade.with_parameter_rules([rewrite_rule], MitmproxyRequestFacade(request))
    facade.rewrite()

    assert response.content == expected
