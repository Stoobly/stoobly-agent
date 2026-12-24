import socket

import requests

from stoobly_agent.test.api_server import DEFAULT_PATH, JsonApiServer
from stoobly_agent.test.app.cli.scaffold.docker.json_api_container import write_self_signed_cert


class TestJsonApiServer:
  def test_default_path_is_non_deterministic_endpoint(self):
    assert DEFAULT_PATH == '/non-deterministic'
    with JsonApiServer() as server:
      assert server.path == '/non-deterministic'
      assert server.url.endswith('/non-deterministic')

  def test_serves_json_with_unique_ids(self):
    with JsonApiServer() as server:
      first = requests.get(server.url, timeout=5)
      second = requests.get(server.url, timeout=5)

    assert first.status_code == 200
    assert 'application/json' in first.headers['Content-Type']
    first_body = first.json()
    second_body = second.json()
    assert first_body['ok'] is True
    assert second_body['ok'] is True
    assert first_body['path'] == '/non-deterministic'
    assert first_body['id'] != second_body['id']

  def test_root_path_returns_json_404(self):
    with JsonApiServer() as server:
      res = requests.get(f'{server.base_url}/', timeout=5)
    assert res.status_code == 404
    assert 'application/json' in res.headers['Content-Type']
    assert res.json()['path'] == '/'

  def test_unknown_path_returns_json_404(self):
    with JsonApiServer() as server:
      res = requests.get(f'{server.base_url}/unknown-endpoint', timeout=5)
    assert res.status_code == 404
    assert 'application/json' in res.headers['Content-Type']
    body = res.json()
    assert body['ok'] is False
    assert body['path'] == '/unknown-endpoint'

  def test_options_returns_no_content(self):
    with JsonApiServer() as server:
      res = requests.options(server.url, timeout=5)
    assert res.status_code == 204
    assert res.content == b''

  def test_serves_https_while_another_connection_is_idle(self, tmp_path):
    certfile = str(tmp_path / 'server.pem')
    write_self_signed_cert(certfile, 'localhost')

    with JsonApiServer(certfile=certfile) as server:
      assert server.base_url.startswith('https://')
      # Connects but never starts the TLS handshake
      with socket.create_connection(('127.0.0.1', server.port), timeout=5):
        res = requests.get(server.url, verify=False, timeout=5)

    assert res.status_code == 200
