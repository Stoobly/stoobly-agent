import re
from types import SimpleNamespace

from stoobly_agent.app.proxy.utils.origin_path import (
  parse_origin_path_item,
  request_origin_from_request,
  request_origin_from_url,
  url_match_pattern,
)


class TestRequestOrigin():
  def test_brackets_ipv6_from_url(self):
    assert request_origin_from_url('https://[::1]/path') == 'https://[::1]'
    assert request_origin_from_url('https://[::1]:8443/x') == 'https://[::1]:8443'

  def test_recovers_unbracketed_ipv6_without_port(self):
    assert request_origin_from_url('https://::1/path') == 'https://[::1]'

  def test_recovers_unbracketed_ipv6_with_port(self):
    assert request_origin_from_url('https://::1:8443/path') == 'https://[::1]:8443'
    # Trailing :1 on a real IPv6 address is part of the address, not a port.
    assert request_origin_from_url('https://2001:db8::1/path') == 'https://[2001:db8::1]'

  def test_from_request_uses_host_port_scheme(self):
    request = SimpleNamespace(scheme='https', host='::1', port=443, url='https://::1/')
    assert request_origin_from_request(request) == 'https://[::1]'
    request.port = 8443
    assert request_origin_from_request(request) == 'https://[::1]:8443'


class TestUrlMatchPattern():
  def test_ipv6_matches_bracketed_and_unbracketed(self):
    pattern = url_match_pattern('https://[::1]')
    assert re.fullmatch(pattern, 'https://[::1]/')
    assert re.fullmatch(pattern, 'https://::1/path')
    assert not re.fullmatch(pattern, 'https://1')
    assert not re.fullmatch(pattern, 'https://::1:8443/path')

  def test_ipv6_with_explicit_port(self):
    pattern = url_match_pattern('https://[::1]:8443')
    assert re.fullmatch(pattern, 'https://[::1]:8443/x')
    assert re.fullmatch(pattern, 'https://::1:8443/')
    assert not re.fullmatch(pattern, 'https://::1/path')

  def test_hostname_escapes_dots(self):
    pattern = url_match_pattern('https://api.example.com')
    assert re.fullmatch(pattern, 'https://api.example.com/x')
    assert not re.fullmatch(pattern, 'https://apiXexampleXcom/x')
    assert not re.fullmatch(pattern, 'https://api.example.com:8443/x')

  def test_matches_query_without_path_slash(self):
    # MitmproxyRequestFacade strips trailing `/` before `?`, yielding host?q=.
    pattern = url_match_pattern('https://api.example.com')
    assert re.fullmatch(pattern, 'https://api.example.com?q=1')
    assert re.fullmatch(pattern, 'https://api.example.com/?q=1')
    pattern_v6 = url_match_pattern('https://[::1]')
    assert re.fullmatch(pattern_v6, 'https://::1?q=1')
    assert not re.fullmatch(pattern_v6, 'https://::1:8443?q=1')


class TestParseOriginPathItem():

    def test_parses_path_with_scheme_origin(self):
        path, origin = parse_origin_path_item("/dir/subdir:https://api.example.com")
        assert path == "/dir/subdir"
        assert origin == "https://api.example.com"

    def test_parses_path_with_scheme_and_port_origin(self):
        path, origin = parse_origin_path_item("/dir:https://api.example.com:8443")
        assert path == "/dir"
        assert origin == "https://api.example.com:8443"

    def test_parses_path_with_host_port_no_scheme(self):
        path, origin = parse_origin_path_item("folder:api.example.com:8080")
        assert path == "folder"
        assert origin == "api.example.com:8080"

    def test_parses_path_without_origin(self):
        path, origin = parse_origin_path_item("/just/a/path")
        assert path == "/just/a/path"
        assert origin is None

    def test_handles_multiple_colons_before_scheme(self):
        # Ensure we split at the last colon before the scheme delimiter
        s = "/a:b:c:https://example.com"
        path, origin = parse_origin_path_item(s)
        assert path == "/a:b:c"
        assert origin == "https://example.com"

    def test_item_is_full_url_no_explicit_path(self):
        # When the token itself looks like a URL, treat it as path with no origin
        s = "https://example.com/service"
        path, origin = parse_origin_path_item(s)
        assert path == s
        assert origin is None

    def test_empty_and_whitespace_inputs(self):
        assert parse_origin_path_item("") == (None, None)
        assert parse_origin_path_item("   ") == (None, None)
