import socket

def is_port_available(port: int, host: str = '0.0.0.0') -> bool:
  """Return True if a TCP server could bind to host:port right now."""
  with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
    # Match the servers we start (mitmproxy, HTTPServer), which set SO_REUSEADDR,
    # so a port in TIME_WAIT is not reported as taken.
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
      sock.bind((host, port))
      return True
    except OSError:
      return False

def is_port_listening(port: int, host: str = '127.0.0.1', timeout: float = 0.5) -> bool:
  """Return True if something accepts TCP connections on host:port."""
  try:
    with socket.create_connection((host, port), timeout=timeout):
      return True
  except OSError:
    return False
