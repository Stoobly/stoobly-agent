import json

from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch
from urllib.parse import urlparse

import pytest
import requests

from stoobly_agent.app.proxy.mock import endpoint_cache as endpoint_cache_module
from stoobly_agent.lib.api.keys.project_key import ProjectKey


@pytest.fixture(autouse=True)
def reset_endpoint_cache_singleton():
  original = endpoint_cache_module.EndpointCache._instance
  endpoint_cache_module.EndpointCache._instance = None
  yield
  endpoint_cache_module.EndpointCache._instance = None
  endpoint_cache_module.EndpointCache._instance = original


class TestPortMatches:
  """_port_matches: empty / % / - are wildcards; otherwise compare to request port string."""

  @pytest.mark.parametrize("wildcard", ["", "%", "-"])
  @pytest.mark.parametrize("request_port", ["80", "443", "8080", "0"])
  def test_wildcard_port_matches_any_request_port(self, wildcard, request_port):
    ep = {"id": "1", "method": "GET", "host": "example.com", "port": wildcard, "match_pattern": "/x"}
    assert endpoint_cache_module._port_matches(ep, request_port) is True

  def test_specific_port_matches_equal_string(self):
    ep = {"id": "1", "method": "GET", "host": "example.com", "port": "443", "match_pattern": "/x"}
    assert endpoint_cache_module._port_matches(ep, "443") is True

  def test_specific_port_rejects_different_port(self):
    ep = {"id": "1", "method": "GET", "host": "example.com", "port": "8080", "match_pattern": "/x"}
    assert endpoint_cache_module._port_matches(ep, "443") is False


class TestPathMatches:
  """_path_matches: empty or '/' pattern matches only root path; else suffix match via %{match_pattern}."""

  @pytest.mark.parametrize("match_pattern", ["", "/"])
  @pytest.mark.parametrize("request_path", ["", "/"])
  def test_empty_or_slash_pattern_matches_only_root_paths(self, match_pattern, request_path):
    ep = {"id": "1", "method": "GET", "host": "example.com", "port": "443", "match_pattern": match_pattern}
    assert endpoint_cache_module._path_matches(ep, request_path) is True

  @pytest.mark.parametrize("match_pattern", ["", "/"])
  @pytest.mark.parametrize("request_path", ["/api", "/v1/items", "/items/extra"])
  def test_empty_or_slash_pattern_rejects_non_root_paths(self, match_pattern, request_path):
    ep = {"id": "1", "method": "GET", "host": "example.com", "port": "443", "match_pattern": match_pattern}
    assert endpoint_cache_module._path_matches(ep, request_path) is False

  def test_suffix_match_accepts_prefix_before_pattern(self):
    ep = {"id": "1", "method": "GET", "host": "example.com", "port": "443", "match_pattern": "/v2/pets"}
    assert endpoint_cache_module._path_matches(ep, "/api/v2/pets") is True

  def test_suffix_match_accepts_exact_path(self):
    ep = {"id": "1", "method": "GET", "host": "example.com", "port": "443", "match_pattern": "/v2/pets"}
    assert endpoint_cache_module._path_matches(ep, "/v2/pets") is True

  def test_suffix_match_rejects_extra_trailing_segments(self):
    ep = {"id": "1", "method": "GET", "host": "example.com", "port": "443", "match_pattern": "/v2/pets"}
    assert endpoint_cache_module._path_matches(ep, "/v2/pets/1") is False

  def test_missing_match_pattern_treated_as_empty(self):
    ep = {"id": "1", "method": "GET", "host": "example.com", "port": "443"}
    assert endpoint_cache_module._path_matches(ep, "/") is True
    assert endpoint_cache_module._path_matches(ep, "/x") is False


def _make_settings(intercept_project_key=None, remote_project_key=None):
  return SimpleNamespace(
    cli=SimpleNamespace(features=SimpleNamespace(remote=True)),
    proxy=SimpleNamespace(intercept=SimpleNamespace(project_key=intercept_project_key)),
    remote=SimpleNamespace(
      project_key=remote_project_key,
      api_url="https://example.invalid",
      api_key="secret",
    ),
  )


class TestEndpointCache:
  def test_instance_prefetches_intercept_and_remote_project_keys(self):
    intercept_key = ProjectKey.encode(101, 1).decode()
    remote_key = ProjectKey.encode(202, 1).decode()
    settings = _make_settings(intercept_project_key=intercept_key, remote_project_key=remote_key)

    with patch.object(endpoint_cache_module, "remote_feature", return_value=True), patch.object(
      endpoint_cache_module.Settings, "instance", return_value=settings
    ), patch.object(endpoint_cache_module.EndpointCache, "with_project") as with_project:
      endpoint_cache_module.EndpointCache.instance()

      assert with_project.call_count == 2
      with_project.assert_any_call("101")
      with_project.assert_any_call("202")

  def test_with_project_is_idempotent_for_same_project_key(self):
    settings = _make_settings()
    project_key = ProjectKey.encode(303, 1).decode()
    remote_endpoint = [{"id": "1", "method": "GET", "host": "api.example.com", "port": "443", "match_pattern": "/project"}]

    with patch.object(endpoint_cache_module, "remote_feature", return_value=True), patch.object(
      endpoint_cache_module.Settings, "instance", return_value=settings
    ), patch.object(endpoint_cache_module.EndpointCache, "_fetch_project_endpoints", return_value=remote_endpoint) as fetch:
      cache = endpoint_cache_module.EndpointCache()

      cache.with_project(project_key)
      cache.with_project(project_key)

      assert fetch.call_count == 1
      assert cache.show("1") is not None

  def test_with_openapi_specification_is_idempotent_for_same_path(self):
    openapi_endpoint = [{"id": "100", "method": "GET", "host": "api.example.com", "port": "443", "match_pattern": "/openapi"}]

    with patch.object(
      endpoint_cache_module, "load_openapi_endpoints_from_file", return_value=openapi_endpoint
    ) as load_openapi:
      cache = endpoint_cache_module.EndpointCache()

      cache.with_openapi_specification("./tmp/../tmp/spec.yaml")
      cache.with_openapi_specification("tmp/spec.yaml")

      assert load_openapi.call_count == 1
      assert cache.show("100") is not None

  def test_search_uses_all_loaded_data_sources(self):
    settings = _make_settings()
    project_key = ProjectKey.encode(404, 1).decode()
    openapi_endpoint = [{"id": "100", "method": "GET", "host": "api.example.com", "port": "443", "match_pattern": "/openapi"}]
    remote_endpoint = [{"id": "200", "method": "GET", "host": "api.example.com", "port": "443", "match_pattern": "/project"}]

    with patch.object(endpoint_cache_module, "remote_feature", return_value=True), patch.object(
      endpoint_cache_module.Settings, "instance", return_value=settings
    ), patch.object(
      endpoint_cache_module, "load_openapi_endpoints_from_file", return_value=openapi_endpoint
    ), patch.object(endpoint_cache_module.EndpointCache, "_fetch_project_endpoints", return_value=remote_endpoint):
      cache = endpoint_cache_module.EndpointCache()
      cache.with_openapi_specification("tmp/spec.yaml")
      cache.with_project(project_key)

      assert cache.search("GET", "https://api.example.com/openapi")["id"] == "100"
      assert cache.search("GET", "https://api.example.com/project")["id"] == "200"

  def test_latest_merge_wins_when_openapi_and_project_share_endpoint_id(self):
    settings = _make_settings()
    project_key = ProjectKey.encode(505, 1).decode()
    openapi_endpoint = [{"id": "777", "method": "GET", "host": "api.example.com", "port": "443", "match_pattern": "/items"}]
    remote_endpoint = [{"id": "777", "method": "GET", "host": "api.example.com", "port": "443", "match_pattern": "/items"}]

    with patch.object(endpoint_cache_module, "remote_feature", return_value=True), patch.object(
      endpoint_cache_module.Settings, "instance", return_value=settings
    ), patch.object(
      endpoint_cache_module, "load_openapi_endpoints_from_file", return_value=openapi_endpoint
    ), patch.object(endpoint_cache_module.EndpointCache, "_fetch_project_endpoints", return_value=remote_endpoint):
      cache = endpoint_cache_module.EndpointCache()
      cache.with_openapi_specification("tmp/spec.yaml")
      cache.with_project(project_key)

      # Colliding ids overwrite in the shared endpoint-id map; latest merge is returned.
      assert cache.search("GET", "https://api.example.com/items")["id"] == "777"
      assert cache.show("777")["id"] == "777"
      assert "ignored_components" not in cache.show("777")

  def test_search_prefers_latest_merge_for_same_contract_with_different_ids(self):
    settings = _make_settings()
    project_key = ProjectKey.encode(606, 1).decode()
    openapi_endpoint = [{"id": "openapi-1", "method": "GET", "host": "api.example.com", "port": "443", "match_pattern": "/items"}]
    remote_endpoint = [{"id": "project-1", "method": "GET", "host": "api.example.com", "port": "443", "match_pattern": "/items"}]

    with patch.object(endpoint_cache_module, "remote_feature", return_value=True), patch.object(
      endpoint_cache_module.Settings, "instance", return_value=settings
    ), patch.object(
      endpoint_cache_module, "load_openapi_endpoints_from_file", return_value=openapi_endpoint
    ), patch.object(endpoint_cache_module.EndpointCache, "_fetch_project_endpoints", return_value=remote_endpoint):
      cache = endpoint_cache_module.EndpointCache()

      cache.with_openapi_specification("tmp/spec.yaml")
      cache.with_project(project_key)
      assert cache.search("GET", "https://api.example.com/items")["id"] == "project-1"

      cache.clear_cache()
      cache.with_project(project_key)
      cache.with_openapi_specification("tmp/spec.yaml")
      assert cache.search("GET", "https://api.example.com/items")["id"] == "openapi-1"


class TestSqlLike:
  """sql_like: SQLite LIKE semantics (% any sequence, _ one character, everything else literal)."""

  def test_underscore_matches_exactly_one_character(self):
    assert endpoint_cache_module.sql_like("/pets/1", "/pets/_") is True
    assert endpoint_cache_module.sql_like("/pets/12", "/pets/_") is False
    assert endpoint_cache_module.sql_like("/pets/", "/pets/_") is False

  def test_regex_characters_are_literal(self):
    assert endpoint_cache_module.sql_like("/a.b", "/a.b") is True
    assert endpoint_cache_module.sql_like("/axb", "/a.b") is False


class TestRequestPortStr:
  """_request_port_str: explicit port wins; else 443 for https, 80 for http, '0' for any other scheme."""

  @pytest.mark.parametrize(
    "url,expected",
    [
      ("https://api.example.com/x", "443"),
      ("http://api.example.com/x", "80"),
      ("https://api.example.com:8443/x", "8443"),
      ("http://api.example.com:443/x", "443"),
      ("ws://api.example.com/x", "0"),
      ("ftp://api.example.com/x", "0"),
      ("/relative/path", "0"),
      ("https://::1/path", "443"),
      ("https://::1:8443/path", "8443"),
      ("https://[::1]:8443/path", "8443"),
    ],
  )
  def test_port_for_url(self, url, expected):
    assert endpoint_cache_module._request_port_str(urlparse(url)) == expected

  def test_hostname_recovers_unbracketed_ipv6(self):
    assert endpoint_cache_module._request_hostname(urlparse("https://::1/path")) == "::1"
    assert endpoint_cache_module._request_hostname(
      urlparse("https://::1:8443/path")
    ) == "::1"
    assert endpoint_cache_module._request_hostname(
      urlparse("https://2001:db8::1/path")
    ) == "2001:db8::1"


class TestEndpointHostnameFromNetloc:
  @pytest.mark.parametrize(
    "host_field,expected",
    [
      ("petstore.swagger.io", "petstore.swagger.io"),
      ("localhost:80", "localhost"),
      ("API.Example.com:8080", "api.example.com"),
      ("https://API.example.com/v1", "api.example.com"),
      (":8080", None),
    ],
  )
  def test_hostname_for_host_field(self, host_field, expected):
    assert endpoint_cache_module._endpoint_hostname_from_netloc(host_field) == expected


class TestHostMatches:
  """_host_matches: empty / % / - are wildcards; otherwise compare hostnames case-insensitively."""

  @pytest.mark.parametrize("wildcard", ["", "%", "-", None])
  def test_wildcard_host_matches_any_request_host(self, wildcard):
    ep = {"id": "1", "host": wildcard}
    assert endpoint_cache_module._host_matches(ep, "api.example.com") is True
    assert endpoint_cache_module._host_matches(ep, None) is True

  def test_specific_host_rejects_request_without_hostname(self):
    ep = {"id": "1", "host": "api.example.com"}
    assert endpoint_cache_module._host_matches(ep, None) is False

  def test_specific_host_ignores_port_and_case(self):
    ep = {"id": "1", "host": "API.example.com:8080"}
    assert endpoint_cache_module._host_matches(ep, "api.EXAMPLE.com") is True

  def test_specific_host_rejects_different_host(self):
    ep = {"id": "1", "host": "api.example.com"}
    assert endpoint_cache_module._host_matches(ep, "other.example.com") is False

  def test_host_without_hostname_matches_any_request_host(self):
    ep = {"id": "1", "host": ":8080"}
    assert endpoint_cache_module._host_matches(ep, "anything.example.com") is True


class TestFindMatchingEndpoint:
  def _endpoints(self):
    return [
      {"id": "1", "method": "GET", "host": "api.example.com", "port": "443", "match_pattern": "/pets"},
      {"id": "2", "method": "GET", "host": "other.example.com", "port": "443", "match_pattern": "/pets"},
      {"id": "3", "method": "GET", "host": "api.example.com", "port": "8080", "match_pattern": "/pets"},
      {"id": "4", "method": "POST", "host": "api.example.com", "port": "443", "match_pattern": "/pets"},
    ]

  def test_skips_endpoints_with_other_method_host_or_port(self):
    find = endpoint_cache_module._find_matching_endpoint
    assert find(self._endpoints(), "get", "https://api.example.com/pets")["id"] == "1"
    assert find(self._endpoints(), "GET", "https://other.example.com/pets")["id"] == "2"
    assert find(self._endpoints(), "GET", "http://api.example.com:8080/pets")["id"] == "3"
    assert find(self._endpoints(), "post", "https://api.example.com/pets")["id"] == "4"

  def test_trailing_slash_on_request_path_is_ignored(self):
    assert endpoint_cache_module._find_matching_endpoint(self._endpoints(), "GET", "https://api.example.com/pets/")["id"] == "1"

  def test_returns_none_when_nothing_matches(self):
    find = endpoint_cache_module._find_matching_endpoint
    assert find(self._endpoints(), "DELETE", "https://api.example.com/pets") is None
    assert find(self._endpoints(), "GET", "http://api.example.com/pets") is None
    assert find(self._endpoints(), "GET", "https://api.example.com/dogs") is None

  def test_unknown_scheme_only_matches_wildcard_port(self):
    endpoints = [
      {"id": "1", "method": "GET", "host": "api.example.com", "port": "80", "match_pattern": "/pets"},
      {"id": "2", "method": "GET", "host": "api.example.com", "port": "%", "match_pattern": "/pets"},
    ]
    assert endpoint_cache_module._find_matching_endpoint(endpoints, "GET", "ws://api.example.com/pets")["id"] == "2"


class TestBuildIgnoredComponents:
  """Ignored when not deterministic or not required; missing flags default to True."""

  def test_ignored_rows_of_each_component_type(self):
    endpoint = {
      "query_param_names": [
        {"name": "page", "query": "page", "is_required": False, "is_deterministic": True},
        {"name": "limit", "query": "limit", "is_required": True, "is_deterministic": True},
      ],
      "header_names": [
        {"name": "x-request-id", "query": "x-request-id", "is_required": True, "is_deterministic": False},
        {"name": "authorization", "query": "authorization"},
      ],
      "body_param_names": [
        {"name": "name", "query": "pet.name", "is_required": False},
        {"name": "id", "query": "pet.id", "is_required": True, "is_deterministic": True},
      ],
      "response_header_names": [
        {"name": "date", "query": "date", "is_deterministic": False},
        {"name": "content-type", "query": "content-type", "is_required": True},
      ],
    }

    assert endpoint_cache_module.build_ignored_components_from_openapi_endpoint(endpoint) == [
      {"name": "page", "query": "page", "type": 3},
      {"name": "x-request-id", "query": "x-request-id", "type": 1},
      {"name": "name", "query": "pet.name", "type": 4},
      {"name": "date", "query": "date", "type": 7},
    ]

  def test_endpoint_without_component_rows(self):
    endpoint = {"query_param_names": None}
    assert endpoint_cache_module.build_ignored_components_from_openapi_endpoint(endpoint) == []


class TestOptionalProjectKey:
  def test_none_and_invalid_key_return_none(self):
    assert endpoint_cache_module._optional_project_key(None) is None
    assert endpoint_cache_module._optional_project_key("123") is None

  def test_project_key_instance_is_returned_as_is(self):
    pk = ProjectKey(ProjectKey.encode(7, 1).decode())
    assert endpoint_cache_module._optional_project_key(pk) is pk

  def test_encoded_key_string_is_decoded(self):
    pk = endpoint_cache_module._optional_project_key(ProjectKey.encode(7, 1).decode())
    assert str(pk.id) == "7"


def _response(status_code=200, body=None, text=None):
  """A real requests.Response; its content is `text` when given, else `body` as JSON."""
  res = requests.Response()
  res.status_code = status_code
  res.encoding = "utf-8"
  res._content = (text if text is not None else json.dumps(body)).encode()
  return res


class TestEndpointCacheLoadOpenApi:
  def test_unparseable_spec_logs_and_yields_no_endpoints(self, tmp_path):
    spec = tmp_path / "broken.yaml"
    spec.write_text("openapi: 3.0.0\ninfo: [not, a, mapping\n")

    with patch.object(endpoint_cache_module.logger, "warning") as warning:
      assert endpoint_cache_module.load_openapi_endpoints_from_file(str(spec)) == []

    assert warning.call_count == 1
    assert warning.call_args[0][0] == "Failed to load OpenAPI spec %s: %s"

  def test_missing_spec_file_logs_and_yields_no_endpoints(self, tmp_path):
    with patch.object(endpoint_cache_module.logger, "warning") as warning:
      assert endpoint_cache_module.load_openapi_endpoints_from_file(str(tmp_path / "missing.yaml")) == []

    assert warning.call_count == 1
    assert warning.call_args[0][0] == "Failed to load OpenAPI spec %s: %s"

  def test_openapi_endpoints_without_id_are_skipped(self):
    endpoints = [
      {"method": "GET", "host": "api.example.com", "port": "443", "match_pattern": "/no-id"},
      {"id": 5, "method": "GET", "host": "api.example.com", "port": "443", "match_pattern": "/with-id"},
    ]

    with patch.object(endpoint_cache_module, "load_openapi_endpoints_from_file", return_value=endpoints):
      cache = endpoint_cache_module.EndpointCache()
      cache.with_openapi_specification("tmp/spec.yaml")

    assert [ep["match_pattern"] for ep in cache.index()] == ["/with-id"]
    assert cache.search("GET", "https://api.example.com/no-id") is None

  def test_clear_cache_drops_parsed_spec_and_merged_endpoints(self):
    endpoints = [{"id": 1, "method": "GET", "host": "", "port": "", "match_pattern": "/pets"}]

    with patch.object(endpoint_cache_module, "load_openapi_endpoints_from_file", return_value=endpoints) as load:
      cache = endpoint_cache_module.EndpointCache()
      cache.with_openapi_specification("tmp/spec.yaml")
      cache.clear_cache()
      assert cache.index() == []

      cache.with_openapi_specification("tmp/spec.yaml")

    assert load.call_count == 2
    assert cache.show(1)["match_pattern"] == "/pets"


class TestEndpointCacheShowAndSearch:
  def test_show_adds_ignored_components_for_openapi_endpoints(self):
    endpoints = [
      {
        "id": 9,
        "method": "GET",
        "host": "api.example.com",
        "port": "443",
        "match_pattern": "/pets",
        "query_param_names": [{"name": "page", "query": "page", "is_required": False}],
      }
    ]

    with patch.object(endpoint_cache_module, "load_openapi_endpoints_from_file", return_value=endpoints):
      cache = endpoint_cache_module.EndpointCache()
      cache.with_openapi_specification("tmp/spec.yaml")

    expected_ignored = [{"name": "page", "query": "page", "type": 3}]
    assert cache.show(9)["ignored_components"] == expected_ignored
    assert cache.show("9")["ignored_components"] == expected_ignored
    assert cache.search("GET", "https://api.example.com/pets")["ignored_components"] == expected_ignored
    # The stored endpoint is not mutated.
    assert "ignored_components" not in endpoints[0]

  def test_show_unknown_id_returns_none(self):
    cache = endpoint_cache_module.EndpointCache()
    assert cache.show(1) is None

  def test_search_on_empty_cache_returns_none(self):
    cache = endpoint_cache_module.EndpointCache()
    assert cache.search("GET", "https://api.example.com/pets") is None

  def test_search_without_match_returns_none(self):
    endpoints = [{"id": 1, "method": "GET", "host": "api.example.com", "port": "443", "match_pattern": "/pets"}]

    with patch.object(endpoint_cache_module, "load_openapi_endpoints_from_file", return_value=endpoints):
      cache = endpoint_cache_module.EndpointCache()
      cache.with_openapi_specification("tmp/spec.yaml")

    assert cache.search("GET", "https://api.example.com/dogs") is None


class TestEndpointCacheWithProject:
  def test_remote_feature_disabled_skips_fetch(self):
    with patch.object(endpoint_cache_module, "remote_feature", return_value=False), patch.object(
      endpoint_cache_module.Settings, "instance", return_value=_make_settings()
    ), patch.object(endpoint_cache_module.EndpointCache, "_fetch_project_endpoints") as fetch:
      cache = endpoint_cache_module.EndpointCache()
      assert cache.with_project("101") is cache

    assert fetch.call_count == 0

  def test_none_project_skips_fetch(self):
    with patch.object(endpoint_cache_module.EndpointCache, "_fetch_project_endpoints") as fetch:
      cache = endpoint_cache_module.EndpointCache()
      assert cache.with_project(None) is cache

    assert fetch.call_count == 0

  def test_local_project_key_skips_fetch(self):
    local_key = ProjectKey.encode(0, 1).decode()

    with patch.object(endpoint_cache_module, "remote_feature", return_value=True), patch.object(
      endpoint_cache_module.Settings, "instance", return_value=_make_settings()
    ), patch.object(endpoint_cache_module.EndpointCache, "_fetch_project_endpoints") as fetch:
      cache = endpoint_cache_module.EndpointCache()
      cache.with_project(local_key)
      cache.with_project(ProjectKey(local_key))

    assert fetch.call_count == 0

  def test_raw_project_id_and_index_params_are_passed_to_fetch(self):
    with patch.object(endpoint_cache_module, "remote_feature", return_value=True), patch.object(
      endpoint_cache_module.Settings, "instance", return_value=_make_settings()
    ), patch.object(endpoint_cache_module.EndpointCache, "_fetch_project_endpoints", return_value=[]) as fetch:
      cache = endpoint_cache_module.EndpointCache()
      cache.with_project(42, page=2)
      cache.with_project("42", page=2)
      cache.with_project("42", page=3)

    assert fetch.call_args_list == [
      call("42", ignored_components=1, page=2),
      call("42", ignored_components=1, page=3),
    ]

  def test_remote_endpoints_without_id_are_skipped(self):
    remote = [
      {"method": "GET", "host": "", "port": "", "match_pattern": "/no-id"},
      {"id": 3, "method": "GET", "host": "", "port": "", "match_pattern": "/with-id"},
    ]

    with patch.object(endpoint_cache_module, "remote_feature", return_value=True), patch.object(
      endpoint_cache_module.Settings, "instance", return_value=_make_settings()
    ), patch.object(endpoint_cache_module.EndpointCache, "_fetch_project_endpoints", return_value=remote):
      cache = endpoint_cache_module.EndpointCache()
      cache.with_project("42")

    assert cache.index() == [remote[1]]
    # Remote endpoints are returned as the API sent them (no locally built ignored_components).
    assert "ignored_components" not in cache.show(3)


class TestEndpointCachePrefetch:
  def _instance(self, settings, remote=True):
    with patch.object(endpoint_cache_module, "remote_feature", return_value=remote), patch.object(
      endpoint_cache_module.Settings, "instance", return_value=settings
    ), patch.object(endpoint_cache_module.EndpointCache, "with_project") as with_project:
      endpoint_cache_module.EndpointCache.instance()
    return with_project

  def test_remote_feature_disabled_skips_prefetch(self):
    settings = _make_settings(intercept_project_key=ProjectKey.encode(101, 1).decode())
    assert self._instance(settings, remote=False).call_count == 0

  def test_missing_local_and_invalid_keys_are_skipped(self):
    local_key = ProjectKey.encode(0, 1).decode()
    assert self._instance(_make_settings()).call_count == 0
    assert self._instance(_make_settings(local_key, local_key)).call_count == 0
    assert self._instance(_make_settings("not-a-key", "not-a-key")).call_count == 0

  def test_invalid_intercept_key_still_prefetches_remote_key(self):
    remote_key = ProjectKey.encode(202, 1).decode()
    with_project = self._instance(_make_settings("not-a-key", remote_key))
    assert with_project.call_args_list == [call("202")]


class TestEndpointCacheFetchProjectEndpoints:
  """_fetch_project_endpoints: one EndpointsResource.index call per (project, params); failures yield []."""

  @contextmanager
  def _remote_index(self, *responses):
    """Patch EndpointsResource so successive index() calls return (or raise) responses in order."""
    resource = MagicMock()
    resource.index.side_effect = list(responses)
    with patch.object(endpoint_cache_module, "remote_feature", return_value=True), patch.object(
      endpoint_cache_module.Settings, "instance", return_value=_make_settings()
    ), patch.object(endpoint_cache_module, "EndpointsResource", return_value=resource) as resource_class:
      yield resource_class, resource

  def test_successful_fetch_is_cached_per_project_and_params(self):
    remote = [{"id": 1, "method": "GET", "host": "", "port": "", "match_pattern": "/pets"}]
    with self._remote_index(_response(body=remote), _response(body=[])) as (resource_class, resource):
      cache = endpoint_cache_module.EndpointCache()
      assert cache._fetch_project_endpoints("42", ignored_components=1) == remote
      assert cache._fetch_project_endpoints("42", ignored_components=1) == remote
      assert cache._fetch_project_endpoints("42", ignored_components=1, page=2) == []

    resource_class.assert_called_with("https://example.invalid", "secret")
    assert resource.index.call_args_list == [
      call(project_id="42", ignored_components=1),
      call(project_id="42", ignored_components=1, page=2),
    ]

  def test_non_200_response_logs_and_yields_no_endpoints(self):
    with self._remote_index(_response(status_code=500, text="boom")), patch.object(
      endpoint_cache_module.logger, "warning"
    ) as warning:
      cache = endpoint_cache_module.EndpointCache()
      cache.with_project("42")

      assert cache.index() == []

    warning.assert_called_once_with("Endpoints index failed for project %s: %s %s", "42", 500, "boom")

  @pytest.mark.xfail(strict=True, reason="#970: a non-200 response is cached as [], so the project is never refetched")
  def test_project_is_refetched_after_non_200_response(self):
    remote = [{"id": 1, "method": "GET", "host": "", "port": "", "match_pattern": "/pets"}]

    with self._remote_index(_response(status_code=500, text="boom"), _response(body=remote)) as (
      _resource_class,
      resource,
    ), patch.object(endpoint_cache_module.logger, "warning"):
      cache = endpoint_cache_module.EndpointCache()
      cache.with_project("42")
      cache.with_project("42")

      assert resource.index.call_count == 2
      assert cache.index() == remote

  def test_non_list_json_is_treated_as_empty(self):
    with self._remote_index(_response(body={"error": "unexpected"})):
      cache = endpoint_cache_module.EndpointCache()
      cache.with_project("42")

    assert cache.index() == []

  def test_request_exception_propagates(self):
    failure = requests.exceptions.ConnectionError("unreachable")

    with self._remote_index(failure):
      cache = endpoint_cache_module.EndpointCache()
      # EndpointsResource does not catch network errors, so they reach the caller.
      with pytest.raises(requests.exceptions.ConnectionError):
        cache.with_project("42")

  @pytest.mark.xfail(strict=True, reason="#969: the merge key is recorded before the fetch, so a failed project is never refetched")
  def test_project_is_refetched_after_request_exception(self):
    remote = [{"id": 1, "method": "GET", "host": "", "port": "", "match_pattern": "/pets"}]
    failure = requests.exceptions.ConnectionError("unreachable")

    with self._remote_index(failure, _response(body=remote)) as (_resource_class, resource):
      cache = endpoint_cache_module.EndpointCache()
      with pytest.raises(requests.exceptions.ConnectionError):
        cache.with_project("42")

      cache.with_project("42")

      assert resource.index.call_count == 2
      assert cache.index() == remote

class TestEndpointCacheIndex:
  def _cache_with_openapi(self, endpoints):
    with patch.object(endpoint_cache_module, "load_openapi_endpoints_from_file", return_value=endpoints):
      cache = endpoint_cache_module.EndpointCache()
      cache.with_openapi_specification("tmp/spec.yaml")
    return cache

  def test_empty_cache_without_params_returns_empty_list_without_remote_call(self):
    with patch.object(endpoint_cache_module, "EndpointsResource") as resource_class:
      cache = endpoint_cache_module.EndpointCache()
      assert cache.index() == []

    assert resource_class.call_count == 0

  @pytest.mark.xfail(strict=True, reason="#971: index() returns [] for an empty cache before checking params, so the API is skipped")
  def test_empty_cache_with_params_queries_remote(self):
    remote = [{"id": 77, "method": "GET", "match_pattern": "/remote"}]
    resource = MagicMock()
    resource.index.return_value = _response(body=remote)

    with patch.object(endpoint_cache_module.Settings, "instance", return_value=_make_settings()), patch.object(
      endpoint_cache_module, "EndpointsResource", return_value=resource
    ):
      cache = endpoint_cache_module.EndpointCache()
      assert cache.index(project_id="42") == remote

    resource.index.assert_called_once_with(project_id="42")

  @pytest.mark.xfail(strict=True, reason='#968: ids are sorted as strings, so "10" comes before "2"')
  def test_without_params_returns_cached_endpoints_sorted_by_id(self):
    endpoints = [
      {"id": 10, "method": "GET", "match_pattern": "/b"},
      {"id": 2, "method": "GET", "match_pattern": "/a"},
      {"id": 1, "method": "GET", "match_pattern": "/c"},
    ]
    cache = self._cache_with_openapi(endpoints)

    assert [ep["id"] for ep in cache.index()] == [1, 2, 10]

  def test_with_params_queries_remote_instead_of_cache(self):
    remote = [{"id": 77, "method": "GET", "match_pattern": "/remote"}]
    cache = self._cache_with_openapi([{"id": 1, "method": "GET", "match_pattern": "/local"}])
    resource = MagicMock()
    resource.index.return_value = _response(body=remote)

    with patch.object(endpoint_cache_module.Settings, "instance", return_value=_make_settings()), patch.object(
      endpoint_cache_module, "EndpointsResource", return_value=resource
    ) as resource_class:
      assert cache.index(page=2) == remote

    resource_class.assert_called_once_with("https://example.invalid", "secret")
    resource.index.assert_called_once_with(page=2)

  def test_with_params_defaults_project_id_to_last_merged_project(self):
    resource = MagicMock()
    resource.index.return_value = _response(body=[])

    with patch.object(endpoint_cache_module, "remote_feature", return_value=True), patch.object(
      endpoint_cache_module.Settings, "instance", return_value=_make_settings()
    ), patch.object(
      endpoint_cache_module.EndpointCache,
      "_fetch_project_endpoints",
      return_value=[{"id": 1, "method": "GET", "match_pattern": "/pets"}],
    ), patch.object(endpoint_cache_module, "EndpointsResource", return_value=resource):
      cache = endpoint_cache_module.EndpointCache()
      cache.with_project("42")
      cache.index(page=2)
      cache.index(page=2, project_id="99")

    assert resource.index.call_args_list == [
      call(page=2, project_id="42"),
      call(page=2, project_id="99"),
    ]

  def test_with_params_non_200_logs_and_returns_empty_list(self):
    cache = self._cache_with_openapi([{"id": 1, "method": "GET", "match_pattern": "/local"}])
    resource = MagicMock()
    resource.index.return_value = _response(status_code=401, text="unauthorized")

    with patch.object(endpoint_cache_module.Settings, "instance", return_value=_make_settings()), patch.object(
      endpoint_cache_module, "EndpointsResource", return_value=resource
    ), patch.object(endpoint_cache_module.logger, "warning") as warning:
      assert cache.index(page=2) == []

    warning.assert_called_once_with("Endpoints index failed: %s %s", 401, "unauthorized")

  def test_with_params_non_list_json_returns_empty_list(self):
    cache = self._cache_with_openapi([{"id": 1, "method": "GET", "match_pattern": "/local"}])
    resource = MagicMock()
    resource.index.return_value = _response(body={"data": []})

    with patch.object(endpoint_cache_module.Settings, "instance", return_value=_make_settings()), patch.object(
      endpoint_cache_module, "EndpointsResource", return_value=resource
    ):
      assert cache.index(page=2) == []
