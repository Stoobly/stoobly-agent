import os
import pdb
import threading

from http.server import HTTPServer

from stoobly_agent.lib.logger import Logger

from .application_http_request_handler import ApplicationHTTPRequestHandler

LOG_ID = 'UI'

def start_server(httpd: HTTPServer) -> None:
    """Serve requests until the server stops, then close its socket."""
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()

def run(**kwargs) -> threading.Thread:
    """Start the UI server in a background daemon thread.

    Args:
        **kwargs: Run command options; uses ui_host and ui_port.

    Returns:
        The started thread. Join it to keep the process alive for the UI.

    Raises:
        OSError: If the UI listening socket cannot be established.
    """
    # Bind in the caller's thread so startup errors reach the CLI.
    httpd = HTTPServer(
        (kwargs['ui_host'], kwargs['ui_port']), ApplicationHTTPRequestHandler
    )
    Logger.instance(LOG_ID).info(f"starting and listening at {kwargs['ui_host']}:{kwargs['ui_port']}")
    thread = threading.Thread(target=start_server, args=(httpd,), daemon=True)
    try:
        thread.start()
    except RuntimeError:
        httpd.server_close()
        raise
    return thread
