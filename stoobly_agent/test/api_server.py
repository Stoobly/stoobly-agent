"""
Local JSON API upstream for non-deterministic record/mock E2E tests.

Serves ``application/json`` so responses are recorded under ``--policy api``.
The dedicated ``/non-deterministic`` endpoint includes a fresh UUID each time.

Usage:
  python -m stoobly_agent.test.api_server [--port 8766]
  curl http://127.0.0.1:8766/non-deterministic
"""

from __future__ import annotations

import argparse
import json
import ssl
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional, Sequence
from urllib.parse import urlparse

DEFAULT_PATH = '/non-deterministic'
DEFAULT_CONTENT_TYPE = 'application/json'


class _JsonApiHTTPRequestHandler(BaseHTTPRequestHandler):
  protocol_version = 'HTTP/1.1'

  def _send_json(self, status: int, payload: dict) -> None:
    body = json.dumps(payload, separators=(',', ':')).encode()
    self.send_response(status)
    self.send_header('Content-Type', self.server.api_content_type)
    self.send_header('Content-Length', str(len(body)))
    self.send_header('Cache-Control', 'no-store')
    self.send_header('Connection', 'close')
    self.end_headers()
    self.wfile.write(body)

  def do_GET(self):
    path = urlparse(self.path).path
    if path != self.server.api_path:
      # JSON 404 so --policy api still records the response (HTML send_error would skip).
      self._send_json(404, {'ok': False, 'error': 'Not Found', 'path': path})
      return

    self._send_json(
      200,
      {
        'ok': True,
        'id': str(uuid.uuid4()),
        'path': path,
      },
    )

  def do_OPTIONS(self):
    path = urlparse(self.path).path
    if path != self.server.api_path:
      self._send_json(404, {'ok': False, 'error': 'Not Found', 'path': path})
      return

    self.send_response(204)
    self.send_header('Access-Control-Allow-Origin', '*')
    self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
    self.send_header('Access-Control-Allow-Headers', '*')
    self.send_header('Content-Length', '0')
    self.send_header('Connection', 'close')
    self.end_headers()

  def log_message(self, format, *args):
    # Quiet in tests; CLI prints bind address instead.
    pass


class JsonApiServer:
  """Threading HTTP server with a dedicated non-deterministic JSON endpoint."""

  def __init__(
    self,
    path: str = DEFAULT_PATH,
    host: str = '127.0.0.1',
    port: int = 0,
    content_type: str = DEFAULT_CONTENT_TYPE,
    certfile: Optional[str] = None,
  ):
    self._path = path
    self._host = host
    self._port = port
    self._content_type = content_type
    self._certfile = certfile
    self._httpd: Optional[ThreadingHTTPServer] = None
    self._thread: Optional[threading.Thread] = None

  @property
  def path(self) -> str:
    return self._path

  @property
  def host(self) -> str:
    return self._host

  @property
  def content_type(self) -> str:
    return self._content_type

  @property
  def port(self) -> int:
    if not self._httpd:
      raise RuntimeError('JSON API server is not running')
    return self._httpd.server_address[1]

  @property
  def base_url(self) -> str:
    if not self._httpd:
      raise RuntimeError('JSON API server is not running')
    host, port = self._httpd.server_address[:2]
    scheme = 'https' if self._certfile else 'http'
    return f'{scheme}://{host}:{port}'

  @property
  def url(self) -> str:
    return f'{self.base_url}{self._path}'

  @property
  def host_port(self) -> str:
    """Hostname:port suitable for wait helpers that build ``http://{hostname}/``."""
    return f'{self.host}:{self.port}'

  def start(self) -> 'JsonApiServer':
    if self._httpd:
      return self

    httpd = ThreadingHTTPServer((self._host, self._port), _JsonApiHTTPRequestHandler)
    httpd.api_path = self._path
    httpd.api_content_type = self._content_type
    if self._certfile:
      context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
      context.minimum_version = ssl.TLSVersion.TLSv1_2
      context.load_cert_chain(self._certfile)
      # Handshake in the request's thread, so an idle connection does not block accept()
      httpd.socket = context.wrap_socket(httpd.socket, server_side=True, do_handshake_on_connect=False)
    self._httpd = httpd
    self._thread = threading.Thread(target=httpd.serve_forever, name='json-api-server', daemon=True)
    self._thread.start()
    return self

  def stop(self) -> None:
    if self._httpd:
      self._httpd.shutdown()
      self._httpd.server_close()
      self._httpd = None
    if self._thread:
      self._thread.join(timeout=2.0)
      self._thread = None

  def __enter__(self) -> 'JsonApiServer':
    return self.start()

  def __exit__(self, exc_type, exc, tb) -> None:
    self.stop()


def main(argv: Optional[Sequence[str]] = None) -> None:
  parser = argparse.ArgumentParser(description='Serve a non-deterministic JSON API for tests')
  parser.add_argument('--host', default='127.0.0.1')
  parser.add_argument('--port', type=int, default=8766)
  parser.add_argument('--path', default=DEFAULT_PATH)
  parser.add_argument('--certfile', help='PEM file with a certificate and its key, serves HTTPS')
  args = parser.parse_args(argv)

  server = JsonApiServer(host=args.host, port=args.port, path=args.path, certfile=args.certfile)
  server.start()
  print(f'JSON API server listening at {server.url}')
  try:
    while True:
      time.sleep(3600)
  except KeyboardInterrupt:
    print('\nShutting down')
  finally:
    server.stop()


if __name__ == '__main__':
  main()
