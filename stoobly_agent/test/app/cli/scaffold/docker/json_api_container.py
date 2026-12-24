import datetime
import os
import subprocess
import tempfile
from contextlib import contextmanager

from stoobly_agent.test import api_server

# Resolvable only on the proxy's Docker network, where a test container serves it.
REMOTE_JSON_API_HOSTNAME = 'remote-api.test'


def _write_self_signed_cert(path: str, hostname: str):
    """Write a key and a certificate for ``hostname`` that no CA has signed."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hostname)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(hostname)]), critical=False)
        .sign(key, hashes.SHA256())
    )
    with open(path, 'wb') as f:
        f.write(key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ))
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    # The container may run as a different user
    os.chmod(path, 0o644)


@contextmanager
def container_json_api(hostname: str, proxy_container: str, https: bool = False):
    """Serve the JSON API as ``hostname`` next to ``proxy_container``.

    Listens on port 80, or on port 443 with a self-signed certificate if ``https``.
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
    with tempfile.TemporaryDirectory() as cert_dir:
        volumes = ['--volume', f'{api_server.__file__}:/tmp/api_server.py:ro']
        server_args = ['--host', '0.0.0.0', '--port', '443' if https else '80']
        if https:
            cert_path = os.path.join(cert_dir, 'upstream.pem')
            _write_self_signed_cert(cert_path, hostname)
            volumes += ['--volume', f'{cert_path}:/tmp/upstream.pem:ro']
            server_args += ['--certfile', '/tmp/upstream.pem']
        run = subprocess.run(
            [
                'docker', 'run', '--detach', '--rm',
                '--network', network, '--network-alias', hostname,
                *volumes,
                '--entrypoint', 'python', image,
                '/tmp/api_server.py', *server_args,
            ],
            capture_output=True, text=True, timeout=120,
        )
        assert run.returncode == 0, f"Upstream container did not start: {run.stderr}"
        container_id = run.stdout.strip()
        try:
            yield
        finally:
            subprocess.run(['docker', 'rm', '--force', container_id], capture_output=True, timeout=60)
