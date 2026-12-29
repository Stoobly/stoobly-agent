import json
import pdb
import urllib.parse

from email.message import Message
from typing import TYPE_CHECKING, Dict, Union

if TYPE_CHECKING:
    from mitmproxy.coretypes.multidict import MultiDict

from stoobly_agent.lib.utils.decode import decode

from .multipart import decode as multipart_decode, encode as multipart_encode

EVENT_STREAM = 'text/event-stream'
JSON = 'application/json'
MULTIPART_FORM = 'multipart/form-data'
PROTOBUF = 'application/protobuf'
WWW_FORM_URLENCODED = 'application/x-www-form-urlencoded'
XML = 'application/xml'

def compress(body: Union[bytes, str], content_encoding: Union[None, str]) -> Union[bytes, str]:
    if content_encoding:
      # Lazy import for runtime usage
      from mitmproxy.net import encoding
      return encoding.encode(body, content_encoding)
    else:
      return body

def decode_response(content: Union[bytes, str], content_type: Union[None, str]) -> Union[dict, list, 'MultiDict', bytes, str]:
    if not content_type:
        return content

    _content_type = normalize_header(content_type)

    decoded_response = content
    if is_json(_content_type):
        content = decode(content)
        decoded_response = parse_json(content)
    elif _content_type == WWW_FORM_URLENCODED:
        decoded_response = parse_www_form_urlencoded(content)
    elif _content_type == MULTIPART_FORM:
        decoded_response = parse_multipart_form_data(content, content_type)

    return decoded_response

def decode_params(content: Union[bytes, str], content_type: Union[None, str]) -> Union[dict, list, 'MultiDict', bytes, str]:
    """Decode content into params that can be looked up by name and rewritten.

    Same as decode_response, except a form body becomes a MultiDict of strings. decode_response
    returns bytes keys for forms; body params hashes of recorded requests depend on that,
    so it can't change without breaking mocking of existing recordings.

    Args:
        content: The body to decode.
        content_type: The body's content-type header.

    Returns:
        The decoded params, or the content as is if it can't be decoded.
    """
    if not is_www_form_urlencoded(content_type):
        return decode_response(content, content_type)

    # Clients such as curl -d label JSON as a form by default
    parsed_json = parse_json(content)
    if isinstance(parsed_json, (dict, list)):
        return parsed_json

    # A JSON body with a stray trailing '=' is still JSON. Form parsing would split on
    # '=' and '&' inside the values and decode '+' or '%XX', so try the body without
    # that '=' as JSON before falling back to form parsing.
    if content:
        trailing = b'=' if isinstance(content, bytes) else '='
        if content.endswith(trailing):
            parsed_json = parse_json(content[:-1])
            if isinstance(parsed_json, (dict, list)):
                return parsed_json

    if content and (b'=' if isinstance(content, bytes) else '=') not in content:
        return content

    params = parse_www_form_params(content)

    # A JSON body with a stray trailing '=' parses as one blank-valued
    # field whose name is the JSON text, so rewrite rules would miss it
    fields = list(params.items(multi=True))
    if len(fields) == 1 and not fields[0][1]:
        parsed_json = parse_json(fields[0][0])
        if isinstance(parsed_json, (dict, list)):
            return parsed_json

    return params

def encode_params(params, content_type: Union[bytes, None, str]) -> Union[bytes, str]:
    """Encode params returned by decode_params.

    Args:
        params: The decoded params.
        content_type: The body's content-type header.

    Returns:
        The encoded body. A dict or list with a form content type came from a JSON body, so it stays JSON.
    """
    if is_www_form_urlencoded(content_type) and isinstance(params, (dict, list)):
        return serialize_json(params)

    return encode_response(params, content_type)

def decompress(body: Union[bytes, str], content_encoding: Union[None, str]) -> Union[bytes, str]:
    if content_encoding:
      # Lazy import for runtime usage
      from mitmproxy.net import encoding
      return encoding.decode(body, content_encoding)
    else:
      return body

def encode_response(content, content_type: Union[bytes, None, str]) -> Union[bytes, str]:
    if not content_type:
        #raise ValueError('Missing content_type value')
        return content

    _content_type = normalize_header(content_type)

    encoded_response = content
    if is_json(_content_type):
        encoded_response = serialize_json(content)
    elif _content_type == WWW_FORM_URLENCODED:
        encoded_response = serialize_www_form_urlencoded(content)
    elif _content_type == MULTIPART_FORM:
        encoded_response = serialize_multipart_form_data(content, content_type)

    return encoded_response   

def parse_json(content):
    try:
        return json.loads(content)
    except:
        return content

def parse_multipart_form_data(content, content_type) -> Dict[bytes, bytes]:
    try:
        # Lazy import for runtime usage
        from mitmproxy.coretypes.multidict import MultiDict
        headers = {'content-type': content_type}
        decoded_multipart = multipart_decode(headers, content)

        if not decoded_multipart:
            return content
    
        return MultiDict(decoded_multipart)
    except:
        return content

def parse_www_form_urlencoded(content):
    try:
        return urllib.parse.parse_qs(content)
    except:
        return content

def parse_www_form_params(content: Union[bytes, None, str]) -> 'MultiDict':
    """Parse a form body, keeping field order, repeated fields and blank values."""
    # Lazy import for runtime usage
    from mitmproxy.coretypes.multidict import MultiDict

    if isinstance(content, bytes):
        # surrogateescape round-trips bytes that aren't valid UTF-8
        content = content.decode('utf-8', 'surrogateescape')

    return MultiDict(urllib.parse.parse_qsl(content or '', keep_blank_values=True, errors='surrogateescape'))

def serialize_json(o):
    return json.dumps(o)

def serialize_multipart_form_data(o: 'MultiDict', content_type: Union[bytes, str]) -> bytes:
    # Lazy import for runtime usage
    from mitmproxy.coretypes.multidict import MultiDict
    _o = MultiDict()
    for k, v in o.items():
        if isinstance(k, str):
            k = k.encode()

        if not isinstance(v, str) and not isinstance(v, bytes):
            v = str(v)

        if isinstance(v, str):
            v = v.encode()
        
        _o.add(k, v)

    headers = {'content-type': content_type}
    return multipart_encode(headers, _o.items())

def serialize_www_form_urlencoded(o):
    # Lazy import for runtime isinstance check
    from mitmproxy.coretypes.multidict import MultiDict

    fields = []
    for key, value in (o.items(multi=True) if isinstance(o, MultiDict) else o.items()):
        values = value if isinstance(value, (list, tuple)) else [value]
        fields.extend((key, v) for v in values)

    return urllib.parse.urlencode(fields, errors='surrogateescape')

def normalize_header(header):
    if isinstance(header, bytes):
        header = header.decode('utf-8')
    return __parse_separated_header(header).lower()

def is_traversable(content):
    # Lazy import for runtime isinstance check
    from mitmproxy.coretypes.multidict import MultiDict
    return isinstance(content, list) or isinstance(content, dict) or isinstance(content, MultiDict)

def is_json(content_type: str):
    if not content_type:
        return False

    _content_type = content_type.lower().split(';')[0]
    # e.g. custom json content-type: application/x-amz-json
    return _content_type == JSON or (_content_type.startswith('application/') and _content_type.endswith('json'))

def is_www_form_urlencoded(content_type: Union[bytes, None, str]) -> bool:
    return bool(content_type) and normalize_header(content_type) == WWW_FORM_URLENCODED

def is_event_stream(content_type: str):
    if not content_type:
        return False

    _content_type = content_type.lower().split(';')[0]
    return _content_type == EVENT_STREAM

def is_protobuf(content_type: str):
    if not content_type:
        return False

    _content_type = content_type.lower().split(';')[0]
    # e.g. application/x-protobuf, application/vnd.google.protobuf
    return _content_type == PROTOBUF or (_content_type.startswith('application/') and _content_type.endswith('protobuf'))

def is_xml(content_type: str):
    if not content_type:
        return False

    _content_type = content_type.lower().split(';')[0]
    # e.g. custom xml content-type: application/atom+xml
    return _content_type == XML or (_content_type.startswith('application/') and _content_type.endswith('xml'))

def __parse_separated_header(header: str):
    # Adapted from https://peps.python.org/pep-0594/#cgi
    message = Message()
    message['content-type'] = header 
    return message.get_content_type()
