import json
import time
from typing import List

from stoobly_agent.app.proxy.constants.custom_response_codes import NOT_FOUND


def _http_target(hostname: str, port: int = None) -> str:
    """Build an http URL host[:port] fragment for proxy probe requests."""
    return f'{hostname}:{port}' if port is not None else hostname


def wait_for_forward_proxy_ready(proxy_url: str, hostname: str, timeout: float = 30.0, interval: float = 0.5, port: int = None) -> bool:
    """Poll until the forward proxy is accepting and processing HTTP requests."""
    import requests
    target = _http_target(hostname, port)
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            requests.get(
                f'http://{target}/',
                proxies={'http': proxy_url, 'https': proxy_url},
                verify=False,
                timeout=5.0,
            )
            return True
        except Exception:
            pass  # proxy not ready or transient error — keep polling
        time.sleep(interval)
    return False


def wait_for_forward_proxy_intercept(
    proxy_url: str,
    hostname: str,
    timeout: float = 30.0,
    interval: float = 1.0,
    port: int = None,
    path: str = '/__intercept_ready__',
) -> bool:
    """Poll until the forward proxy returns 499 for unrecorded requests, confirming intercept mode is active.

    Default path is intentionally not the recorded fixture root (`/`), so mock workflows that
    already recorded `/` still observe 499 instead of a mocked 200.
    """
    import requests
    target = _http_target(hostname, port)
    probe_path = path if path.startswith('/') else f'/{path}'
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            resp = requests.get(
                f'http://{target}{probe_path}',
                proxies={'http': proxy_url, 'https': proxy_url},
                verify=False,
                timeout=5.0,
            )
            if resp.status_code == NOT_FOUND:
                return True
        except Exception:
            pass
        time.sleep(interval)
    return False


def find_all_log_entries(output: str, filters: dict = None) -> List[dict]:
    """Parse NDJSON output and return all entries matching optional filters (AND logic)."""
    results = []
    for line in output.strip().split('\n'):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if filters:
            if not all(entry.get(k) == v for k, v in filters.items()):
                continue
        results.append(entry)
    return results


def count_log_entries(output: str) -> int:
    return len(find_all_log_entries(output))
