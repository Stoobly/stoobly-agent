import base64
import pdb

from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlparse

if TYPE_CHECKING:
    from requests import Request

class StooblyRequestAdapter():

  def __init__(self, request: 'Request'):
    self.__request = request

  def adapt(self):
    parsed_url = urlparse(self.__request.url)

    return {
      'body': self.adapt_body(),
      'headers': self.adapt_headers(),
      'method': self.__request.method,
      'path': parsed_url.path,
      'query_params': self.adapt_query_params(parsed_url.query),
      'url': self.__request.url,
    }

  # The stoobly request schema stores the body base64 encoded, so encode it here.
  # Otherwise a body that happens to be valid base64 (Ex: -d 'abcd') is decoded when it is read.
  def adapt_body(self):
    data = self.__request.data
    if not data:
      return data

    if isinstance(data, str):
      data = data.encode()

    if isinstance(data, bytes):
      return base64.b64encode(data)

    return data

  def adapt_query_params(self, query = None):
    if not query:
      parsed_url = urlparse(self.__request.url)
      query = parsed_url.query

    _query_params = parse_qs(query)

    query_params = []
    for k, v in _query_params.items():
      for param in v:
        query_params.append({
          'name': k,
          'value': param,
        })

    return query_params

  def adapt_headers(self):
    headers = []

    for k, v in self.__request.headers.items():
      headers.append({
        'name': k,
        'value': v
      })

    return headers