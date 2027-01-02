import os
import shutil
import subprocess
import textwrap

import pytest

import stoobly_agent.app.cli.scaffold.templates as templates_pkg

MAKEFILE_PATH = os.path.join(os.path.dirname(templates_pkg.__file__), 'app', '.Makefile')

# The VPN connection is listed first, the default route connection (wlp2s0) second.
RESOLVECTL_VPN_FIRST = """\
Global:
Link 2 (tun0): 10.8.0.1
Link 3 (wlp2s0): 192.168.1.1 192.168.1.2
"""

DEFAULT_ROUTES = """\
default via 10.8.0.1 dev tun0 proto static metric 700
default via 192.168.1.1 dev wlp2s0 proto dhcp src 192.168.1.20 metric 600
"""


def _fake_command(bin_dir, name, script):
  path = bin_dir / name
  path.write_text('#!/bin/sh\n' + textwrap.dedent(script))
  path.chmod(0o755)


@pytest.mark.skipif(not shutil.which('make'), reason='make is not installed')
class TestNameserversTarget:
  def _run(self, tmp_path, resolvectl_output, routes):
    """Run the `nameservers` target with systemd-resolved's stub resolver faked.

    Args:
      tmp_path: Directory for the fake commands and the app dir.
      resolvectl_output: What the fake `resolvectl dns` prints.
      routes: What the fake `ip -4 route show default` prints.

    Returns:
      The contents of the .nameservers file the target wrote.
    """
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    (tmp_path / 'resolvectl_dns').write_text(resolvectl_output)
    (tmp_path / 'default_routes').write_text(routes)

    _fake_command(bin_dir, 'resolvectl', f'cat "{tmp_path}/resolvectl_dns"\n')
    _fake_command(bin_dir, 'ip', f'cat "{tmp_path}/default_routes"\n')
    # The target reads /etc/resolv.conf, pretend the host uses the stub resolver
    _fake_command(bin_dir, 'grep', f"""\
      case "$*" in
        */etc/resolv.conf*) echo 127.0.0.53 ;;
        *) exec "{shutil.which('grep')}" "$@" ;;
      esac
    """)

    namespace_dir = tmp_path / 'app' / '.stoobly' / 'tmp' / 'record'
    namespace_dir.mkdir(parents=True)

    env = {
      **os.environ,
      'PATH': f'{bin_dir}{os.pathsep}{os.environ["PATH"]}',
      'STOOBLY_APP_DIR': str(tmp_path / 'app'),
    }
    # -o: do not run the workflow/namespace prerequisite, it needs Docker
    subprocess.run(
      ['make', '-f', MAKEFILE_PATH, '-o', 'workflow/namespace', 'nameservers'],
      check=True, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )

    return (namespace_dir / '.nameservers').read_text().strip()

  def test_prefers_default_route_connection_over_vpn(self, tmp_path):
    nameserver = self._run(tmp_path, RESOLVECTL_VPN_FIRST, DEFAULT_ROUTES)

    assert nameserver == '192.168.1.1'

  def test_falls_back_to_first_server_without_default_route(self, tmp_path):
    nameserver = self._run(tmp_path, RESOLVECTL_VPN_FIRST, '')

    assert nameserver == '10.8.0.1'

  def test_falls_back_to_first_server_when_default_route_link_is_unknown(self, tmp_path):
    nameserver = self._run(
      tmp_path, RESOLVECTL_VPN_FIRST, 'default via 172.16.0.1 dev eth9\n'
    )

    assert nameserver == '10.8.0.1'

  def test_prefers_global_servers_over_default_route_connection(self, tmp_path):
    output = RESOLVECTL_VPN_FIRST.replace('Global:', 'Global: 172.17.0.1 192.0.2.53')

    assert self._run(tmp_path, output, DEFAULT_ROUTES) == '172.17.0.1'

  def test_skips_loopback_global_server(self, tmp_path):
    output = RESOLVECTL_VPN_FIRST.replace('Global:', 'Global: 127.0.0.1')

    assert self._run(tmp_path, output, DEFAULT_ROUTES) == '192.168.1.1'

  def test_uses_any_link_when_global_only_has_a_loopback_server(self, tmp_path):
    output = RESOLVECTL_VPN_FIRST.replace('Global:', 'Global: 127.0.0.1')

    assert self._run(tmp_path, output, '') == '10.8.0.1'

  def test_skips_ipv6_server_listed_before_ipv4(self, tmp_path):
    output = RESOLVECTL_VPN_FIRST.replace('192.168.1.1 192.168.1.2', 'fe80::1%3 192.168.1.1')

    assert self._run(tmp_path, output, DEFAULT_ROUTES) == '192.168.1.1'

  def test_uses_default_route_without_metric_first(self, tmp_path):
    routes = DEFAULT_ROUTES + 'default dev ppp0 scope link\n'
    output = RESOLVECTL_VPN_FIRST + 'Link 4 (ppp0): 172.16.0.1\n'

    assert self._run(tmp_path, output, routes) == '172.16.0.1'

  def test_writes_no_server_when_none_is_reachable(self, tmp_path):
    assert self._run(tmp_path, 'Global: 127.0.0.1\nLink 2 (eth0): fe80::1%2\n', '') == ''

  @pytest.mark.parametrize('target', ['record', 'mock', 'develop'])
  def test_runs_before_workflow_up(self, target):
    """`workflow/up` reads .nameservers to set SERVICE_DNS, so it has to exist by then."""
    result = subprocess.run(
      ['make', '-n', '-f', MAKEFILE_PATH, target],
      check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )

    assert result.stdout.index('/.nameservers') < result.stdout.index('EXEC_COMMAND=scaffold/.up')
