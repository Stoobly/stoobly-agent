import base64
import pdb
import pytest

from stoobly_agent.mock import Mock
from stoobly_agent.app.models.schemas.request import Request

@pytest.fixture
def request_with_body_headers_query_params_response():
  res = Mock.get('http://0.0.0.0:3002/requests/14812?project_id=67&body=True&headers=True&query_params=True&response=True')
  return res.json()

@pytest.fixture
def stoobly_request(request_with_body_headers_query_params_response):
  return Request(request_with_body_headers_query_params_response)

class TestRequest():
  
  def test_url(self, stoobly_request: Request):
    assert stoobly_request.url == 'http://www.google.com/'

  def test_path(self, stoobly_request: Request):
    assert stoobly_request.path == '/'

  def test_method(self, stoobly_request: Request):
    assert stoobly_request.method == 'GET'

  def test_query_params(self, stoobly_request: Request):
    assert len(stoobly_request.query_params) == 0

  def test_body(self, stoobly_request: Request):
    assert stoobly_request.body == ''

  def test_headers(self, stoobly_request: Request):
    assert stoobly_request.headers['content-length'] == '0'

  @pytest.mark.parametrize('body', [b'{"a": 1}', b'text', b'a=1&b='])
  def test_form_body_params_round_trip(self, body):
    request = Request({
      'body': base64.b64encode(body),
      'headers': [{'name': 'content-type', 'value': 'application/x-www-form-urlencoded'}],
    })
    request.body_params = request.body_params
    assert request.body == body

  def test_form_body_params(self):
    request = Request({
      'body': base64.b64encode(b'email=a&tag=1&tag=2&empty='),
      'headers': [{'name': 'content-type', 'value': 'application/x-www-form-urlencoded'}],
    })

    body_params = request.body_params
    body_params['email'] = 'b'
    request.body_params = body_params

    assert request.body == b'email=b&tag=1&tag=2&empty='
