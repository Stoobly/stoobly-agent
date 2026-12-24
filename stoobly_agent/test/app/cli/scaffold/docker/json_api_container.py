import subprocess
from contextlib import contextmanager

from stoobly_agent.test import api_server

# Resolvable only on the proxy's Docker network, where a test container serves it.
REMOTE_JSON_API_HOSTNAME = 'remote-api.test'


@contextmanager
def container_json_api(hostname: str, proxy_container: str):
    """Serve the JSON API on port 80 as ``hostname`` next to ``proxy_container``.

    Joins the proxy's network and reuses its image, so nothing extra is pulled.
    """
    image, network = subprocess.run(
        [
            'docker', 'inspect', '--format',
            '{{.Image}} {{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}',
            proxy_container,
        ],
        capture_output=True, check=True, text=True, timeout=30,
    ).stdout.split()[:2]
    run = subprocess.run(
        [
            'docker', 'run', '--detach', '--rm',
            '--network', network, '--network-alias', hostname,
            '--volume', f'{api_server.__file__}:/tmp/api_server.py:ro',
            '--entrypoint', 'python', image,
            '/tmp/api_server.py', '--host', '0.0.0.0', '--port', '80',
        ],
        capture_output=True, text=True, timeout=120,
    )
    assert run.returncode == 0, f"Upstream container did not start: {run.stderr}"
    container_id = run.stdout.strip()
    try:
        yield
    finally:
        subprocess.run(['docker', 'rm', '--force', container_id], capture_output=True, timeout=60)
