import pdb

from typing import Callable, List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from mitmproxy.http import Headers, Response as MitmproxyResponse

from stoobly_agent.app.proxy.utils.request_transformation_entry_logger import RequestTransformationEntryLogger
from stoobly_agent.app.settings.constants import request_component
from stoobly_agent.app.settings.rewrite_rule import ParameterRule, RewriteRule
from stoobly_agent.config.constants import custom_headers
from stoobly_agent.config.constants.mode import AgentMode
from stoobly_agent.lib.utils import jmespath

from .request_facade import MitmproxyRequestFacade
from ..replay.body_parser_service import is_traversable, is_www_form_urlencoded, parse_www_form_params
from .response_body_facade import MitmproxyResponseBodyFacade
from .response import Response

class MitmproxyResponseFacade(Response):

    def __init__(self, response: 'MitmproxyResponse'):
        self.response = response

        self.__body = MitmproxyResponseBodyFacade(response)
        self.__parameter_rules: List[ParameterRule] = []
        self.__mode: Optional[AgentMode] = None
        self.__request_facade: Optional[MitmproxyRequestFacade] = None

    @property
    def code(self):
        return self.response.status_code

    @property
    def content_type(self):
        return self.headers.get('content-type')

    @property
    def headers(self):
        return self.__filter_custom_headers(self.response.headers)

    @property
    def body(self):
        return self.response.raw_content or ''

    @property
    def http_verison(self):
        return self.response.http_version

    def decode_body(self):
        # Decodes content (if Content-Encoding header is set)
        self.content = self.response.content

        # Update Content-Lenght header to decoded content length
        self.response.headers['content-length'] = str(len(self.content))

    @property
    def mode(self) -> Optional[AgentMode]:
        return self.__mode

    def with_mode(self, mode: Optional[AgentMode]):
        self.__mode = mode
        return self

    def with_parameter_rules(self, rules: List[RewriteRule], request_facade: MitmproxyRequestFacade):
        self.__request_facade = request_facade
        if type(rules) == list:
            self.__parameter_rules = request_facade.select_parameter_rules(rules)
        return self 

    def rewrite(self):
        rewrites = self.__parameter_rules

        if len(rewrites) != 0:
            self.__rewrite_headers(rewrites)
            self.__rewrite_content(rewrites)
    
    def __apply_rewrites(self, params: dict, rewrites: List[ParameterRule], handler: Callable):
        if len(rewrites) == 0:
            return

        for rewrite in rewrites:
            jmespath.search(rewrite.name, params, {
                'replacements': [handler(rewrite) if handler else rewrite.value],
            })

    def __rewrite_handler(self, rewrite: ParameterRule) -> str:
        RequestTransformationEntryLogger.log_rewrite_response_parameter(
            self.__request_facade.request if self.__request_facade else None,
            self.__mode,
            rewrite.type,
            rewrite.name,
            rewrite.value,
        )
        return rewrite.value

    def __rewrite_headers(self, rewrites: List[ParameterRule]):
        self.__apply_headers(rewrites, self.__rewrite_handler)

    def __rewrite_content(self, rewrites: List[ParameterRule]):
        self.__apply_content(rewrites, self.__rewrite_handler)

    def __apply_headers(self, rewrites: List[ParameterRule], handler: Callable):
        rewrites = list(filter(lambda rewrite: rewrite.type == request_component.RESPONSE_HEADER, rewrites))
        self.__apply_rewrites(self.response.headers, rewrites, handler)

    def __apply_content(self, rewrites: List[ParameterRule], handler: Callable):
        rewrites = list(filter(lambda rewrite: rewrite.type == request_component.RESPONSE_PARAM, rewrites))
        if len(rewrites) == 0:
            return

        content_type = self.content_type
        parsed_content = self.__body.get_params(content_type)

        if is_www_form_urlencoded(content_type):
            if not is_traversable(parsed_content):
                # Not a form, drop it since a value to rewrite can't be found by name
                parsed_content = parse_www_form_params(b'')
        elif not self.__is_iterable(parsed_content):
            return 

        self.__apply_rewrites(parsed_content, rewrites, handler)
        self.__body.set(parsed_content, content_type)

    def __filter_custom_headers(self, response_headers: 'Headers'):
        '''
        Remove custom headers
        '''
        from mitmproxy.http import Headers
        # Copy via .fields so repeated Set-Cookie values are preserved
        # (Headers(**headers) collapses them into one comma-joined value).
        _response_headers = Headers(getattr(response_headers, 'fields', None) or list(response_headers.items()))

        headers = custom_headers.__dict__
        for key in headers:
            if key[0:2] == '__' and key[-2:] == '__':
                continue

            name = headers[key]

            if name not in response_headers:
                continue

            _response_headers.pop(name)

        return _response_headers

    def __is_iterable(self, v):
        from mitmproxy.coretypes import multidict
        return isinstance(v, dict) or isinstance(v, multidict.MultiDictView) or isinstance(v, list)