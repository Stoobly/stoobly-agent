import copy
import pdb

from dataclasses import dataclass
from typing import List
from urllib.parse import urlencode
from urllib.parse import urlparse

from stoobly_agent.app.models.adapters.orm import (
  OrmRequestAdapterFactory,
  OrmResponseAdapterFactory,
)
from stoobly_agent.app.models.factories.resource.local_db.request_adapter import (
  LocalDBRequestAdapter,
)
from stoobly_agent.app.proxy.replay.body_parser_service import (
  WWW_FORM_URLENCODED,
  decode_response,
  encode_response,
  is_traversable,
  normalize_header,
)
from stoobly_agent.app.proxy.test.context import TestContext
from stoobly_agent.app.proxy.test.helpers.endpoint_facade import EndpointFacade
from stoobly_agent.app.proxy.test.helpers.request_component_names_facade import (
  RequestComponentNamesFacade,
)
from stoobly_agent.app.proxy.test.matchers.contract import matches as contract_matches
from stoobly_agent.app.settings.constants import request_component
from stoobly_agent.config.constants.lifecycle_hooks import (
  ON_LENGTH_MATCH_ERROR,
  ON_PARAM_NAME_EXISTS_ERROR,
  ON_PARAM_NAME_MISSING_ERROR,
  ON_TYPE_MATCH_ERROR,
  ON_VALID_TYPE_ERROR,
)
from stoobly_agent.lib.api.interfaces.endpoints import EndpointShowResponse
from stoobly_agent.lib.api.interfaces.requests import RequestShowResponse
from stoobly_agent.lib.orm.request import Request

from .request_synchronize_handler import RequestSynchronizeHandler

@dataclass
class SynchronizeRequestService():
  local_db_request_adapter: LocalDBRequestAdapter

  def synchronize_request(self, request: Request, endpoint: EndpointShowResponse, lifecycle_hooks = {}):
    facade = EndpointFacade(-1).with_show_response(endpoint)
    mitmproxy_request = OrmRequestAdapterFactory(request).mitmproxy_request()

    # Query Params
    query_param_names_facade = facade.query_param_names
    handler = RequestSynchronizeHandler(request_component.QUERY_PARAM, lifecycle_hooks)
    query_params = mitmproxy_request.query
    result = self.synchronize_component(query_params, query_param_names_facade, handler)
    success = result[0]
    if success:
      self.__remove_bad_params(query_params)
      updated_url = self.__encode_query_params(request.url, request.path, query_params)
      params: RequestShowResponse = {}
      params['url'] = updated_url

      self.local_db_request_adapter.update(request.id, **params)

    # Body
    headers = mitmproxy_request.headers
    content_type = headers.get('content-type')
    is_form = self.__is_www_form_urlencoded(content_type)
    if is_form:
      # decode_response returns bytes keys with list values for forms, which match no param names
      # Lazy import for runtime usage
      from mitmproxy.coretypes.multidict import MultiDict
      body_params = MultiDict(mitmproxy_request.urlencoded_form.items(multi=True))
    else:
      body_params = decode_response(mitmproxy_request.content, content_type)
    endpoint_body_params = endpoint.get('body_param_names')

    if body_params or endpoint_body_params:
      body_param_names_facade = facade.body_param_names
      handler = RequestSynchronizeHandler(request_component.BODY_PARAM, lifecycle_hooks)
      result = self.synchronize_component(body_params, body_param_names_facade, handler)

      success = result[0]
      if success:
        if is_form:
          # mitmproxy decodes form values with surrogateescape; round-trip non-UTF-8 bytes the same way
          encoded_response = urlencode(self.__multi_items(body_params), encoding='utf-8', errors='surrogateescape')
        elif is_traversable(body_params):
          encoded_response = encode_response(body_params, content_type)
        else:
          # Only dict and list bodies are synchronized (see the TODO in contract.matches).
          # Keep an empty or unparseable body as recorded instead of serializing it, e.g. '' to '""'
          encoded_response = mitmproxy_request.content
        params: RequestShowResponse = {}
        params['body'] = encoded_response

        self.local_db_request_adapter.update(request.id, **params)

    # Response
    python_response = OrmResponseAdapterFactory(request.response).python_response()
    headers = python_response.headers
    response_params = decode_response(python_response.content, headers.get('content-type'))
    response_param_names_facade = facade.response_param_names
    valid = self.validate_component(response_param_names_facade, response_params)[0]

    if not valid:
      self.__synchronize_response(endpoint)

  def synchronize_component(self, component, facade: RequestComponentNamesFacade, handler: RequestSynchronizeHandler):
    lifecycle_hooks = self.__lifecycle_hooks(handler)
    context = self.__context(lifecycle_hooks)

    return contract_matches(context, facade, component, strict=True)

  def validate_component(self, facade: RequestComponentNamesFacade, component):
    context = self.__context({})

    return contract_matches(context, facade, component)

  class TestContextMock(TestContext):
    def __init__(self, lifecycle_hooks: dict):
      self.__lifecycle_hooks = lifecycle_hooks

    @property
    def lifecycle_hooks(self):
      return self.__lifecycle_hooks

    @lifecycle_hooks.setter
    def lifecycle_hooks(self, v):
      self.__lifecycle_hooks = v

  def __context(self, lifecycle_hooks) -> TestContextMock:
    return self.TestContextMock(lifecycle_hooks)

  def __lifecycle_hooks(self, handler: RequestSynchronizeHandler):
    hooks = {}

    hooks[ON_LENGTH_MATCH_ERROR] = handler.handle_length_match_error
    hooks[ON_PARAM_NAME_EXISTS_ERROR] = handler.handle_param_name_exists
    hooks[ON_PARAM_NAME_MISSING_ERROR] = handler.handle_param_name_missing
    hooks[ON_TYPE_MATCH_ERROR] = handler.handle_type_match_error
    hooks[ON_VALID_TYPE_ERROR] = handler.handle_valid_type_error

    return hooks

  def __synchronize_response(self, endpoint: EndpointShowResponse):
    # For each request / scenario, replay and overwrite
    pass

  def __encode_query_params(self, original_url: str, path: str, query_params) -> str:
    parsed_url = urlparse(original_url)
    url = parsed_url._replace(path=path, query=urlencode(self.__multi_items(query_params)))
    return url.geturl()

  def __multi_items(self, params) -> List[tuple]:
    items = []
    for key in params:
      for value in params.get_all(key):
        if not isinstance(value, list):
          items.append((key, value))
        else:
          for v in value:
            items.append((key, v))
    return items

  def __is_www_form_urlencoded(self, content_type) -> bool:
    return bool(content_type) and normalize_header(content_type) == WWW_FORM_URLENCODED

  def __remove_bad_params(self, query_params) -> None:
    query_params_clone = copy.deepcopy(query_params)
    for key in query_params_clone:
      for value in query_params_clone.get_all(key):
        if value == 'None':
          del query_params[key]

  def __find_required_params(self, endpoint: EndpointShowResponse, param_name: str) -> List:
    result = []

    params = endpoint.get(param_name)
    if not params:
      return result

    for param in params:
      if param['is_required'] == True:
        result.append(param)

    return result

