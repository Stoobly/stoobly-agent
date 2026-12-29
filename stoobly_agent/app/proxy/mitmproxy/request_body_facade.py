import pdb

from typing import TYPE_CHECKING, Union

if TYPE_CHECKING:
    from mitmproxy.http import Request as MitmproxyRequest

from ..replay.body_parser_service import decode_params, decode_response, encode_response

class MitmproxyRequestBodyFacade:
    def __init__(self, request: 'MitmproxyRequest'):
        self.__request = request

    def get(self, content_type: Union[bytes, str]):
        return decode_response(self.__request.content, content_type)

    def get_params(self, content_type: Union[bytes, str]):
        """
        Unlike get, params of a form body can be looked up by name
        """
        return decode_params(self.__request.content, content_type)

    def set(self, content, content_type: Union[bytes, str]):
        """
        Adjusting Content-Length header should be done by MitmproxyRequest
        """
        self.__request.content = encode_response(content, content_type).encode()