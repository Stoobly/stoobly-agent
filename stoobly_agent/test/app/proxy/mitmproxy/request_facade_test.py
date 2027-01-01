import json
import pdb
import pytest

from mitmproxy.http import Headers, Request as MitmproxyRequest
from time import time

from stoobly_agent.app.settings.constants import intercept_mode, request_component
from stoobly_agent.app.proxy.mitmproxy.request_facade import MitmproxyRequestFacade
from stoobly_agent.app.settings.rewrite_rule import RewriteRule

@pytest.fixture
def mitmproxy_get_request():
  now = time()
  return MitmproxyRequest(
    'stoobly.com',
    443,
    b'GET',
    b'https',
    b'stoobly.com:443',
    b'/requests?project_id=1',
    b'HTTP/1.1',
    Headers(**{'access-token': b'123'}),
    b'',
    Headers(), # Trailers
    now,
    now + 1,
  )

@pytest.fixture
def mitmproxy_get_request_details():
  now = time()
  return MitmproxyRequest(
    'stoobly.com',
    443,
    b'GET',
    b'https',
    b'stoobly.com:443',
    b'/requests/1?project_id=1',
    b'HTTP/1.1',
    Headers(**{'access-token': b'123'}),
    b'',
    Headers(), # Trailers
    now,
    now + 1,
  )

@pytest.fixture
def mitmproxy_post_request():
  now = time()
  return MitmproxyRequest(
    'stoobly.com',
    443,
    b'POST',
    b'https',
    b'stoobly.com:443',
    b'/users?project_id=1',
    b'HTTP/1.1',
    Headers(**{'content-type': b'application/json'}),
    json.dumps({'name': 'Alice', 'age': 20}).encode(),
    Headers(), # Trailers
    now,
    now + 1,
  )

class TestDoesNotRewrite():

  def test_does_not_rewrite_header(self, mitmproxy_get_request_details: MitmproxyRequest):
    parameter_rule = {
      'modes': [intercept_mode.RECORD],
      'name': 'access-token',
      'type': request_component.HEADER,
      'value': '',
    }
    rewrite_rule = RewriteRule({
      'methods': ['GET'],
      'pattern': '.*?/requests',
      'parameter_rules': [parameter_rule]
    })

    facade = MitmproxyRequestFacade(mitmproxy_get_request_details)
    facade.with_parameter_rules([rewrite_rule])
    facade.rewrite()

    headers = facade.headers
    assert headers['access-token'] != ''

class TestRewriteParams():

  def test_rewrites_header(self, mitmproxy_get_request: MitmproxyRequest):
    parameter_rule = {
      'modes': [intercept_mode.RECORD],
      'name': 'access-token',
      'type': request_component.HEADER,
      'value': '',
    }
    rewrite_rule = RewriteRule({
      'methods': ['GET'],
      'pattern': r'.*?/requests(?:\?.*)?',
      'parameter_rules': [parameter_rule]
    })

    facade = MitmproxyRequestFacade(mitmproxy_get_request)
    facade.with_parameter_rules([rewrite_rule])
    facade.rewrite()

    headers = facade.headers
    assert headers['access-token'] == ''

  def test_rewrites_query_param(self, mitmproxy_get_request: MitmproxyRequest):
    parameter_rule = {
      'modes': [intercept_mode.RECORD],
      'name': 'project_id',
      'type': request_component.QUERY_PARAM,
      'value': '',
    }
    rewrite_rule = RewriteRule({
      'methods': ['GET'],
      'pattern': r'.*?/requests(?:\?.*)?',
      'parameter_rules': [parameter_rule]
    })

    facade = MitmproxyRequestFacade(mitmproxy_get_request)
    facade.with_parameter_rules([rewrite_rule])
    facade.rewrite()

    query_params = facade.query
    assert query_params['project_id'] == ''

  @pytest.mark.parametrize('present', [True, False])
  def test_rewrites_header_that_looks_like_a_path(
    self, mitmproxy_get_request: MitmproxyRequest, present: bool
  ):
    if present:
      mitmproxy_get_request.headers['user.api-key'] = 'secret'

    rewrite_rule = RewriteRule({
      'methods': ['GET'],
      'pattern': r'.*?/requests(?:\?.*)?',
      'parameter_rules': [{
        'modes': [intercept_mode.RECORD],
        'name': 'user.api-key',
        'type': request_component.HEADER,
        'value': 'REDACTED',
      }]
    })

    facade = MitmproxyRequestFacade(mitmproxy_get_request)
    facade.with_parameter_rules([rewrite_rule])
    facade.rewrite()

    assert facade.headers['user.api-key'] == 'REDACTED'
    assert facade.headers['access-token'] == '123'

  @pytest.mark.parametrize('name', [
    'user.api-key', 'card-numbers[]', 'user-data[token]',
  ])
  @pytest.mark.parametrize('present', [True, False])
  def test_rewrites_query_param_that_looks_like_a_path(
    self, mitmproxy_get_request: MitmproxyRequest, name: str, present: bool
  ):
    if present:
      mitmproxy_get_request.query[name] = 'secret'

    rewrite_rule = RewriteRule({
      'methods': ['GET'],
      'pattern': r'.*?/requests(?:\?.*)?',
      'parameter_rules': [{
        'modes': [intercept_mode.RECORD],
        'name': name,
        'type': request_component.QUERY_PARAM,
        'value': 'REDACTED',
      }]
    })

    facade = MitmproxyRequestFacade(mitmproxy_get_request)
    facade.with_parameter_rules([rewrite_rule])
    facade.rewrite()

    assert dict(facade.query) == {'project_id': '1', name: 'REDACTED'}

  def test_rewrites_body_param(self, mitmproxy_post_request: MitmproxyRequest):
    parameter_rule = {
      'modes': [intercept_mode.RECORD],
      'name': 'age',
      'type': request_component.BODY_PARAM,
      'value': '',
    }
    rewrite_rule = RewriteRule({
      'methods': ['POST'],
      'pattern': r'.*?/users(?:\?.*)?',
      'parameter_rules': [parameter_rule]
    })

    facade = MitmproxyRequestFacade(mitmproxy_post_request)
    facade.with_parameter_rules([rewrite_rule])
    facade.rewrite()

    body = facade.body
    body_params = json.loads(body)
    assert body_params['age'] == '' 

  class TestWhenFormBody():

    @staticmethod
    def rewrite(body: bytes, *names, content_type='application/x-www-form-urlencoded') -> bytes:
      request = MitmproxyRequest.make(
        'POST', 'https://stoobly.com/users', body, {'content-type': content_type}
      )
      rewrite_rule = RewriteRule({
        'methods': ['POST'],
        'pattern': '.*',
        'parameter_rules': [{
          'modes': [intercept_mode.RECORD],
          'name': name,
          'type': request_component.BODY_PARAM,
          'value': 'REDACTED',
        } for name in names]
      })

      facade = MitmproxyRequestFacade(request)
      facade.with_parameter_rules([rewrite_rule])
      facade.rewrite()

      assert request.headers['content-type'] == content_type
      assert request.headers['content-length'] == str(len(request.raw_content))
      return request.content

    def test_replaces_only_named_field(self):
      assert self.rewrite(b'token=abc&other=1', 'token') == b'token=REDACTED&other=1'

    def test_replaces_when_content_type_has_charset(self):
      content_type = 'application/x-www-form-urlencoded; charset=utf-8'
      body = self.rewrite(b'a=1&x-token=abc', 'x-token', content_type=content_type)
      assert body == b'a=1&x-token=REDACTED'

    def test_applies_multiple_rules(self):
      assert self.rewrite(b'token=abc&a=1&key=def', 'token', 'key') == b'token=REDACTED&a=1&key=REDACTED'

    def test_keeps_other_repeated_and_blank_fields(self):
      body = self.rewrite(b'tag=a&token=abc&tag=b&empty=&q=a+b%26c', 'token')
      assert body == b'tag=a&token=REDACTED&tag=b&empty=&q=a+b%26c'

    def test_leaves_no_original_value_when_named_field_repeats(self):
      # Same as a repeated query param
      assert self.rewrite(b'token=abc&a=1&token=def', 'token') == b'token=REDACTED&a=1'

    def test_keeps_other_fields_when_named_field_is_missing(self):
      # Same as query params and JSON bodies, the field is added
      assert self.rewrite(b'a=1&a=2', 'token') == b'a=1&a=2&token=REDACTED'

    def test_replaces_only_named_field_in_json_body(self):
      # curl -d sends JSON with a form content type by default
      body = self.rewrite(b'{"token": "a=b", "other": [1]}', 'token')
      assert body == b'{"token": "REDACTED", "other": [1]}'

    def test_replaces_only_named_field_in_json_body_with_trailing_equals(self):
      body = self.rewrite(b'{"token":"abc"}=', 'token')
      assert body == b'{"token": "REDACTED"}'

    def test_replaces_only_named_field_in_percent_encoded_json_body_with_trailing_equals(self):
      body = self.rewrite(b'%7B%22token%22%3A%22abc%22%7D=', 'token')
      assert body == b'{"token": "REDACTED"}'

    def test_replaces_named_field_in_json_body_with_trailing_equals_and_special_chars(self):
      # Form parsing would split on '=' and '&' inside the JSON strings and decode '+'
      assert self.rewrite(b'{"token":"a=b"}=', 'token') == b'{"token": "REDACTED"}'
      assert self.rewrite(b'{"token":"abc","q":"a&b"}=', 'token') == b'{"token": "REDACTED", "q": "a&b"}'
      assert self.rewrite(b'{"phone":"+1555","token":"abc"}=', 'token') == b'{"phone": "+1555", "token": "REDACTED"}'
      assert self.rewrite(b'{"token":"abc","q":"%41"}=', 'token') == b'{"token": "REDACTED", "q": "%41"}'

    def test_keeps_blank_form_fields_that_are_not_json(self):
      assert self.rewrite(b'a=', 'token') == b'a=&token=REDACTED'
      assert self.rewrite(b'a=1&b=', 'token') == b'a=1&b=&token=REDACTED'

    def test_drops_body_that_is_not_a_form(self):
      assert self.rewrite(b'token: abc', 'token') == b'token=REDACTED'

    def test_keeps_non_utf8_values(self):
      assert self.rewrite(b'name=%E9&token=abc', 'token') == b'name=%E9&token=REDACTED'

class TestRewriteUrl():

  def test_rewrites_hostname(self, mitmproxy_get_request: MitmproxyRequest):
    hostname = 'test'
    url_rule = {
      'modes': [intercept_mode.RECORD],
      'hostname': hostname,
    }
    rewrite_rule = RewriteRule({
      'methods': ['GET'],
      'pattern': r'.*?/requests(?:\?.*)?',
      'url_rules': [url_rule]
    })

    facade = MitmproxyRequestFacade(mitmproxy_get_request)
    facade.with_url_rules([rewrite_rule])

    assert facade.host != hostname

    facade.rewrite()

    assert facade.host == hostname

  def test_rewrites_port(self, mitmproxy_get_request: MitmproxyRequest):
    port = '8000'
    url_rule = {
      'modes': [intercept_mode.RECORD],
      'port': port,
    }
    rewrite_rule = RewriteRule({
      'methods': ['GET'],
      'pattern': r'.*?/requests(?:\?.*)?',
      'url_rules': [url_rule]
    })

    facade = MitmproxyRequestFacade(mitmproxy_get_request)
    facade.with_url_rules([rewrite_rule])

    assert facade.port != int(port)

    url_before = facade.url
    facade.rewrite()

    assert facade.port == int(port)
    assert url_before != facade.url

  def test_rewrites_scheme(self, mitmproxy_get_request: MitmproxyRequest):
    scheme = 'http'
    url_rule = {
      'modes': [intercept_mode.RECORD],
      'scheme': scheme,
    }
    rewrite_rule = RewriteRule({
      'methods': ['GET'],
      'pattern': r'.*?/requests(?:\?.*)?',
      'url_rules': [url_rule]
    })

    facade = MitmproxyRequestFacade(mitmproxy_get_request)
    facade.with_url_rules([rewrite_rule])

    assert facade.scheme != scheme

    url_before = facade.url
    facade.rewrite()

    assert facade.scheme == scheme
    assert url_before != facade.url

  def test_rewrites_path(self, mitmproxy_get_request: MitmproxyRequest):
    path = '/index.html'
    url_rule = {
      'modes': [intercept_mode.RECORD],
      'path': path
    }
    rewrite_rule = RewriteRule({
      'methods': ['GET'],
      'pattern': r'.*?/requests(?:\?.*)?',
      'url_rules': [url_rule]
    })

    facade = MitmproxyRequestFacade(mitmproxy_get_request)
    facade.with_url_rules([rewrite_rule])

    assert facade.path != path

    url_before = facade.url
    facade.rewrite()

    assert facade.path == path
    assert url_before != facade.url

  class TestWhenMultipleRules():

    def test_rewrites_hostname(self, mitmproxy_get_request: MitmproxyRequest):
      hostname1 = 'test1'
      url_rule1 = {
        'modes': [intercept_mode.RECORD],
        'hostname': hostname1,
      }
      hostname2 = 'test2'
      url_rule2 = {
        'modes': [intercept_mode.RECORD],
        'hostname': hostname2,
      }
      rewrite_rule = RewriteRule({
        'methods': ['GET'],
        'pattern': r'.*?/requests(?:\?.*)?',
        'url_rules': [url_rule1, url_rule2]
      })

      facade = MitmproxyRequestFacade(mitmproxy_get_request)
      facade.with_url_rules([rewrite_rule])
      facade.rewrite()

      assert facade.host == hostname2