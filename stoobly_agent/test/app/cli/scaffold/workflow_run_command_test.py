from unittest.mock import MagicMock, patch

import pytest

from stoobly_agent.app.cli.scaffold.constants import SERVICE_DNS_ENV
from stoobly_agent.app.cli.scaffold.workflow_run_command import WorkflowRunCommand


RESOLVECTL_WITH_DOMAIN = """\
Global
       Protocols: +LLMNR +mDNS -DNSOverTLS DNSSEC=no/unsupported
      DNS Servers: 10.0.0.2
       DNS Domain: example.com

Link 2 (eth0)
      DNS Servers: 192.168.1.1
"""

RESOLVECTL_MULTIPLE_SERVERS_NO_DOMAIN = """\
Global
       Protocols: +LLMNR +mDNS -DNSOverTLS DNSSEC=no/unsupported
      DNS Servers: 10.0.0.2 10.0.0.3
"""

RESOLVECTL_WRAPPED_SERVERS = """\
Global
      DNS Servers: 10.0.0.2
                   10.0.0.3
       DNS Domain: ~.
"""

RESOLVECTL_WRAPPED_IPV6_SERVERS = """\
Global
      DNS Servers: 2001:db8::1
                   fd00::1
                   10.0.0.2
"""

RESOLVECTL_NO_SERVERS = """\
Global
       Protocols: +LLMNR +mDNS -DNSOverTLS DNSSEC=no/unsupported
"""

# systemd 249 and newer print all servers on one line, older releases one per line.
RESOLVECTL_VPN_FIRST_ONE_LINE = """\
Global
       Protocols: +LLMNR +mDNS -DNSOverTLS DNSSEC=no/unsupported

Link 2 (tun0)
      DNS Servers: 10.8.0.1
       DNS Domain: ~corp.example

Link 3 (wlp2s0)
    Current Scopes: DNS
Current DNS Server: 192.168.1.1
       DNS Servers: 192.168.1.1 192.168.1.2
"""

RESOLVECTL_VPN_FIRST_PER_LINE = """\
Global
       Protocols: +LLMNR +mDNS -DNSOverTLS DNSSEC=no/unsupported

Link 2 (tun0)
      DNS Servers: 10.8.0.1

Link 3 (wlp2s0)
      DNS Servers: 192.168.1.1
                   192.168.1.2
       DNS Domain: lan
"""

# `DNS=` in resolved.conf, with a DNS server from DHCP on the default route link.
RESOLVECTL_GLOBAL_AND_DEFAULT_ROUTE_LINK = """\
Global
         Protocols: -LLMNR -mDNS -DNSOverTLS DNSSEC=no/unsupported
  resolv.conf mode: stub
       DNS Servers: 172.17.0.1 192.0.2.53

Link 2 (enp39s0)
    Current Scopes: DNS
         Protocols: +DefaultRoute -LLMNR -mDNS -DNSOverTLS DNSSEC=no/unsupported
       DNS Servers: 10.0.0.2
        DNS Domain: ec2.internal
     Default Route: yes

Link 3 (docker0)
    Current Scopes: none
         Protocols: -DefaultRoute -LLMNR -mDNS -DNSOverTLS DNSSEC=no/unsupported
     Default Route: no
"""

DEFAULT_ROUTES = """\
default via 10.8.0.1 dev tun0 proto static metric 700
default via 192.168.1.1 dev wlp2s0 proto dhcp src 192.168.1.20 metric 600
"""


class TestFindNameservers:
  def _make_command(self):
    return WorkflowRunCommand.__new__(WorkflowRunCommand)

  def _resolver(self, nameservers):
    resolver = MagicMock()
    resolver.nameservers = nameservers
    return resolver

  def test_without_systemd_resolved_returns_resolver_nameservers(self):
    command = self._make_command()

    with patch('stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run') as run:
      nameservers = command._WorkflowRunCommand__find_nameservers(
        self._resolver(['10.0.0.1', '10.0.0.2'])
      )

    assert nameservers == ['10.0.0.1', '10.0.0.2']
    run.assert_not_called()

  def test_with_systemd_resolved_parses_first_server_block(self):
    command = self._make_command()

    with patch('stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run') as run:
      run.return_value = MagicMock(returncode=0, stdout=RESOLVECTL_WITH_DOMAIN)
      nameservers = command._WorkflowRunCommand__find_nameservers(
        self._resolver(['127.0.0.53'])
      )

    assert nameservers == ['10.0.0.2']

  def test_with_systemd_resolved_parses_multiple_servers_on_one_line(self):
    command = self._make_command()

    with patch('stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run') as run:
      run.return_value = MagicMock(
        returncode=0, stdout=RESOLVECTL_MULTIPLE_SERVERS_NO_DOMAIN
      )
      nameservers = command._WorkflowRunCommand__find_nameservers(
        self._resolver(['127.0.0.53'])
      )

    assert nameservers == ['10.0.0.2', '10.0.0.3']

  def test_with_systemd_resolved_parses_wrapped_servers(self):
    command = self._make_command()

    with patch('stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run') as run:
      run.return_value = MagicMock(returncode=0, stdout=RESOLVECTL_WRAPPED_SERVERS)
      nameservers = command._WorkflowRunCommand__find_nameservers(
        self._resolver(['127.0.0.53'])
      )

    assert nameservers == ['10.0.0.2', '10.0.0.3']

  def test_with_systemd_resolved_parses_wrapped_ipv6_servers(self):
    command = self._make_command()

    with patch('stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run') as run:
      run.return_value = MagicMock(
        returncode=0, stdout=RESOLVECTL_WRAPPED_IPV6_SERVERS
      )
      nameservers = command._WorkflowRunCommand__find_nameservers(
        self._resolver(['127.0.0.53'])
      )

    assert nameservers == ['2001:db8::1', 'fd00::1', '10.0.0.2']

  def _find_with_routes(self, resolvectl_output, routes):
    command = self._make_command()

    def run(args, **kwargs):
      if args[0] == 'resolvectl':
        return MagicMock(returncode=0, stdout=resolvectl_output)
      if isinstance(routes, Exception):
        raise routes
      return MagicMock(returncode=0, stdout=routes)

    with patch('stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run', side_effect=run):
      return command._WorkflowRunCommand__find_nameservers(
        self._resolver(['127.0.0.53'])
      )

  @pytest.mark.parametrize(
    'output', [RESOLVECTL_VPN_FIRST_ONE_LINE, RESOLVECTL_VPN_FIRST_PER_LINE]
  )
  def test_prefers_default_route_connection_over_vpn(self, output):
    assert self._find_with_routes(output, DEFAULT_ROUTES) == ['192.168.1.1', '192.168.1.2']

  def test_prefers_global_servers_over_default_route_connection(self):
    nameservers = self._find_with_routes(
      RESOLVECTL_GLOBAL_AND_DEFAULT_ROUTE_LINK, 'default via 10.0.0.1 dev enp39s0 proto dhcp metric 100\n'
    )

    assert nameservers == ['172.17.0.1', '192.0.2.53']

  def test_prefers_default_route_connection_when_global_has_no_ipv4_server(self):
    output = RESOLVECTL_VPN_FIRST_ONE_LINE.replace('Global\n', 'Global\n       DNS Servers: fd00::1\n')

    assert self._find_with_routes(output, DEFAULT_ROUTES) == ['192.168.1.1', '192.168.1.2']

  @pytest.mark.parametrize(
    'routes',
    [
      '',
      'default via 172.16.0.1 dev eth9\n',
      # Prefix of a listed link's name
      'default via 192.168.1.1 dev wlp2\n',
      FileNotFoundError('ip'),
    ],
  )
  def test_falls_back_to_first_block_without_default_route_link(self, routes):
    assert self._find_with_routes(RESOLVECTL_VPN_FIRST_ONE_LINE, routes) == ['10.8.0.1']

  def test_falls_back_when_default_route_connection_has_no_ipv4_server(self):
    output = RESOLVECTL_VPN_FIRST_ONE_LINE.replace('192.168.1.1 192.168.1.2', 'fd00::1')

    assert self._find_with_routes(output, DEFAULT_ROUTES) == ['10.8.0.1']

  def test_with_systemd_resolved_returns_empty_when_command_fails(self):
    command = self._make_command()

    with patch('stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run') as run:
      run.return_value = MagicMock(returncode=1, stdout='', stderr='not found')
      nameservers = command._WorkflowRunCommand__find_nameservers(
        self._resolver(['127.0.0.53'])
      )

    assert nameservers == []

  def test_with_systemd_resolved_returns_empty_without_servers(self):
    command = self._make_command()

    with patch('stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run') as run:
      run.return_value = MagicMock(returncode=0, stdout=RESOLVECTL_NO_SERVERS)
      nameservers = command._WorkflowRunCommand__find_nameservers(
        self._resolver(['127.0.0.53'])
      )

    assert nameservers == []


class TestLoopbackNameservers:
  def _make_command(self, nameservers_path):
    command = WorkflowRunCommand.__new__(WorkflowRunCommand)
    namespace = MagicMock()
    namespace.nameservers_path = str(nameservers_path)
    command._WorkflowRunCommand__workflow_namespace = namespace
    return command

  def _write(self, command, resolver_nameservers, resolvectl_output=''):
    def run(args, **kwargs):
      if args[0] == 'resolvectl':
        return MagicMock(returncode=0, stdout=resolvectl_output)
      return MagicMock(returncode=0, stdout='default via 10.0.0.1 dev eth0\n')

    with patch('dns.resolver.Resolver') as resolver_cls, patch(
      'stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run',
      side_effect=run,
    ):
      resolver_cls.return_value.nameservers = resolver_nameservers
      command.write_nameservers()

  def test_skips_loopback_without_systemd_resolved(self, tmp_path):
    command = self._make_command(tmp_path / '.nameservers')

    self._write(command, ['127.0.0.2', '10.0.0.2', '127.0.1.1'])

    assert command.nameservers == ['10.0.0.2']

  def test_writes_nothing_when_only_loopback(self, tmp_path):
    command = self._make_command(tmp_path / '.nameservers')

    self._write(command, ['127.0.0.1'])

    assert command.nameservers == []

  def test_loopback_global_server_does_not_hide_link_server(self, tmp_path):
    command = self._make_command(tmp_path / '.nameservers')

    self._write(command, ['127.0.0.53'], (
      'Global\n'
      '       DNS Servers: 127.0.0.1\n'
      '\n'
      'Link 2 (eth0)\n'
      '       DNS Servers: 10.0.0.2\n'
    ))

    assert command.nameservers == ['10.0.0.2']

  def test_ignores_loopback_in_file_written_by_makefile(self, tmp_path):
    nameservers_path = tmp_path / '.nameservers'
    nameservers_path.write_text('127.0.0.1\n')

    assert self._make_command(nameservers_path).nameservers == []

  def test_keeps_addresses_that_only_contain_127(self, tmp_path):
    command = self._make_command(tmp_path / '.nameservers')

    self._write(command, ['10.127.0.1', '192.168.127.1'])

    assert command.nameservers == ['10.127.0.1', '192.168.127.1']

  @pytest.mark.parametrize(
    'resolver_nameservers',
    [
      ['127.0.0.54'],
      ['127.0.0.100', '127.0.0.53'],
    ],
  )
  def test_queries_resolvectl_for_other_loopback_resolv_conf_entries(self, tmp_path, resolver_nameservers):
    command = self._make_command(tmp_path / '.nameservers')

    self._write(command, resolver_nameservers, RESOLVECTL_WITH_DOMAIN)

    assert command.nameservers == ['10.0.0.2']

  def test_falls_back_to_other_link_when_global_is_loopback_and_default_link_has_none(self, tmp_path):
    command = self._make_command(tmp_path / '.nameservers')

    self._write(command, ['127.0.0.53'], (
      'Global\n'
      '       DNS Servers: 127.0.0.1\n'
      '\n'
      'Link 2 (eth0)\n'
      '    Current Scopes: none\n'
      '\n'
      'Link 3 (wlan0)\n'
      '       DNS Servers: 10.0.0.2\n'
    ))

    assert command.nameservers == ['10.0.0.2']

  def test_returns_empty_when_resolvectl_is_missing(self, tmp_path):
    command = self._make_command(tmp_path / '.nameservers')

    with patch('dns.resolver.Resolver') as resolver_cls, patch(
      'stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run',
      side_effect=FileNotFoundError('resolvectl'),
    ):
      resolver_cls.return_value.nameservers = ['127.0.0.1']
      command.write_nameservers()

    assert command.nameservers == []


class TestWriteNameservers:
  def _make_command(self, nameservers_path):
    command = WorkflowRunCommand.__new__(WorkflowRunCommand)
    namespace = MagicMock()
    namespace.nameservers_path = str(nameservers_path)
    command._WorkflowRunCommand__workflow_namespace = namespace
    return command

  def test_writes_ipv4_nameservers_found_from_resolvectl(self, tmp_path):
    nameservers_path = tmp_path / '.nameservers'
    command = self._make_command(nameservers_path)

    with patch('dns.resolver.Resolver') as resolver_cls, patch(
      'stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run'
    ) as run:
      resolver_cls.return_value.nameservers = ['127.0.0.53']
      run.return_value = MagicMock(
        returncode=0, stdout=RESOLVECTL_MULTIPLE_SERVERS_NO_DOMAIN
      )
      command.write_nameservers()

    assert nameservers_path.read_text() == '10.0.0.2\n10.0.0.3'
    assert command.nameservers == ['10.0.0.2', '10.0.0.3']

  def test_writes_ipv4_after_wrapped_ipv6_servers(self, tmp_path):
    nameservers_path = tmp_path / '.nameservers'
    command = self._make_command(nameservers_path)

    with patch('dns.resolver.Resolver') as resolver_cls, patch(
      'stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run'
    ) as run:
      resolver_cls.return_value.nameservers = ['127.0.0.53']
      run.return_value = MagicMock(
        returncode=0, stdout=RESOLVECTL_WRAPPED_IPV6_SERVERS
      )
      command.write_nameservers()

    assert nameservers_path.read_text() == '10.0.0.2'
    assert command.nameservers == ['10.0.0.2']

  def test_ignores_non_ipv4_values(self, tmp_path):
    nameservers_path = tmp_path / '.nameservers'
    command = self._make_command(nameservers_path)

    with patch('dns.resolver.Resolver') as resolver_cls, patch(
      'stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run'
    ) as run:
      resolver_cls.return_value.nameservers = ['127.0.0.53']
      run.return_value = MagicMock(
        returncode=0, stdout='Global\n      DNS Servers: 10.0.0.2 bad-host\n'
      )
      command.write_nameservers()

    assert nameservers_path.read_text() == '10.0.0.2'

  def test_leaves_nameservers_empty_when_none_found(self, tmp_path):
    nameservers_path = tmp_path / '.nameservers'
    command = self._make_command(nameservers_path)

    with patch('dns.resolver.Resolver') as resolver_cls, patch(
      'stoobly_agent.app.cli.scaffold.workflow_run_command.subprocess.run'
    ) as run:
      resolver_cls.return_value.nameservers = ['127.0.0.53']
      run.return_value = MagicMock(returncode=1, stdout='', stderr='not found')
      command.write_nameservers()

    assert nameservers_path.read_text() == ''
    assert command.nameservers == []


class TestWriteEnvDns:
  def _make_command(self, tmp_path, nameservers):
    command = MagicMock(spec=WorkflowRunCommand)
    command.app_dir_path = str(tmp_path / 'app')
    command.app_proxy_hostname = 'proxy.local'
    command.app_config.proxy_mode = 'reverse'
    command.app_config.runtime_docker = False
    command.ca_certs_dir_path = str(tmp_path / 'ca')
    command.certs_dir_path = str(tmp_path / 'certs')
    command.context_dir_path = str(tmp_path / 'context')
    command.runtime_app_dir_path = str(tmp_path / 'runtime')
    command.service_id = 'service-id'
    command.service_name = 'service'
    command.context_lock.access_count.return_value = 1
    command.workflow_name = 'test'
    command.network = ''
    command.nameservers = nameservers
    command.config.side_effect = lambda config: dict(config)
    command.app.runtime_app_data_dir.path = str(tmp_path)
    command.scaffold_namespace = 'test'
    command.merge_dotenv.side_effect = lambda _path, env, override=False: env
    command.dotenv_path = str(tmp_path / '.env')
    command.workflow_path = str(tmp_path / 'workflow')
    return command

  def test_uses_detected_nameserver(self, tmp_path):
    command = self._make_command(tmp_path, ['10.0.0.2', '10.0.0.3'])

    with patch(
      'stoobly_agent.app.cli.scaffold.workflow_run_command.WorkflowEnv'
    ) as env_cls:
      env_vars = WorkflowRunCommand.write_env(command, user_id=1000)

    assert env_vars[SERVICE_DNS_ENV] == '10.0.0.2'
    env_cls.assert_called_once_with(command.workflow_path)

  def test_falls_back_to_public_dns_when_no_nameserver_found(self, tmp_path):
    command = self._make_command(tmp_path, [])

    with patch(
      'stoobly_agent.app.cli.scaffold.workflow_run_command.WorkflowEnv'
    ):
      env_vars = WorkflowRunCommand.write_env(command, user_id=1000)

    assert env_vars[SERVICE_DNS_ENV] == '8.8.8.8'
