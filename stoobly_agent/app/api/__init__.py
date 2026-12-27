import os
import pdb
import threading

from http.server import HTTPServer

from stoobly_agent.lib.logger import Logger

from .application_http_request_handler import ApplicationHTTPRequestHandler

LOG_ID = 'UI'

def start_server(host, port):
    httpd = HTTPServer((host, port), ApplicationHTTPRequestHandler)
    httpd.serve_forever()

def run(**kwargs) -> threading.Thread:
    """Start the UI server in a background daemon thread.

    Args:
        **kwargs: Run command options; uses ui_host and ui_port.

    Returns:
        The started thread. Join it to keep the process alive for the UI.
    """
    Logger.instance(LOG_ID).info(f"starting and listening at {kwargs['ui_host']}:{kwargs['ui_port']}")
    thread = threading.Thread(target=start_server, args=(kwargs['ui_host'], kwargs['ui_port']), daemon=True)
    thread.start()
    return thread