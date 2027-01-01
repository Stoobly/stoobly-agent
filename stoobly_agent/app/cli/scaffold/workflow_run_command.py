import os
import pdb
import subprocess
import re

from typing import TYPE_CHECKING, Optional

from dotenv import dotenv_values

from stoobly_agent.app.cli.scaffold.docker.constants import APP_DIR_MOUNT_PATH, CONTEXT_DIR_MOUNT_PATH

from .app import App
from .constants import (
  APP_DIR_ENV, APP_DIR_MOUNT_ENV, APP_NETWORK_ENV, APP_PROXY_HOSTNAME_ENV, CA_CERTS_DIR_ENV, CERTS_DIR_ENV, CONTEXT_DIR_ENV, CONTEXT_DIR_MOUNT_ENV, DOTENV_FILE, PROXY_MODE_FORWARD, RUNTIME_APP_DIR_ENV,
  SERVICE_DNS_ENV, SERVICE_EXTRA_HOSTS_ENV, SERVICE_ID, SERVICE_ID_ENV, SERVICE_NAME_ENV, SERVICE_SCRIPTS_DIR,  SERVICE_SCRIPTS_ENV, USER_ID_ENV, WORKFLOW_ACCESS_COUNT_ENV,
  WORKFLOW_NAME_ENV, WORKFLOW_NAMESPACE_ENV, WORKFLOW_SCRIPTS_DIR, WORKFLOW_SCRIPTS_ENV, WORKFLOW_TEMPLATE_ENV
)

from .context_lock import ContextLock
from .workflow_command import WorkflowCommand
from .workflow_env import WorkflowEnv
from .workflow_namespace import WorkflowNamespace
from ..types.workflow_run_command import ComposeOptions

if TYPE_CHECKING:
  import dns.resolver

LOG_ID = 'WorkflowRunCommand'
IPV4_PATTERN = re.compile(r'^((25[0-5]|2[0-4][0-9]|1?[0-9][0-9]?)\.){3}(25[0-5]|2[0-4][0-9]|1?[0-9][0-9]?)$')

class WorkflowRunCommand(WorkflowCommand):
  def __init__(self, app: App, **kwargs):
    super().__init__(app, **kwargs)

    self.__current_working_dir = os.getcwd()
    self.__context_lock = ContextLock(app)
    self.__dry_run = kwargs.get('dry_run', False)
    self.__namespace = kwargs.get('namespace') or self.workflow_name
    self.__workflow_namespace = kwargs.get('workflow_namespace') or WorkflowNamespace(app, self.__namespace)

    if not kwargs.get('workflow_namespace'):
      self.__workflow_namespace.copy_dotenv()

  @property
  def app_dir_path(self):
    return self.app.host_app_dir_path

  @property
  def app_proxy_hostname(self):
    return self.app_config.proxy_hostname

  @property
  def ca_certs_dir_path(self):
    return self.app.host_ca_certs_dir_path

  @property
  def certs_dir_path(self):
    return self.app.host_certs_dir_path

  @property
  def context_dir_path(self):
    return self.app.host_context_dir_path

  @property
  def context_lock(self):
    return self.__context_lock

  @property
  def current_working_dir(self):
    return self.__current_working_dir

  @current_working_dir.setter
  def current_working_dir(self, v):
    self.__current_working_dir = v

  @property
  def dotenv_path(self):
    return self.__workflow_namespace.dotenv_path

  @property
  def dry_run(self):
    return self.__dry_run

  @property
  def nameservers(self):
    path = self.nameservers_path
    if not os.path.exists(path):
      return []

    with open(path, 'r') as fp:
      nameservers = fp.read()
      # The file can also be written by the `nameservers` Makefile target
      return [nameserver for nameserver in nameservers.split("\n") if nameserver and not nameserver.startswith('127.')]

  @property
  def nameservers_path(self):
    return self.__workflow_namespace.nameservers_path

  @property
  def namespace(self):
    return self.__namespace

  @property
  def network(self):
    return f"{self.__namespace}.{self.app.network}"

  @property
  def runtime_app_dir_path(self):
    return self.app.host_runtime_app_dir_path

  @property
  def workflow_namespace(self):
    return self.__workflow_namespace

  def merge_dotenv(self, dotenv_path: str = None, env: dict = None, override: bool = False):
    """Merge dotenv into env. By default existing env wins; with override=True, dotenv wins.
    Skips keys whose dotenv value is None (unset / no value)."""
    result = dict(env) if env is not None else dict(os.environ)
    if dotenv_path and os.path.exists(dotenv_path):
      for key, value in dotenv_values(dotenv_path).items():
        if value is None:
          continue
        if override or key not in result:
          result[key] = value
    return result

  def merged_app_env(self):
    """Process env merged with services/.env (shell env wins on conflict)."""
    return self.merge_dotenv(self.app.dotenv_path)

  def write_nameservers(self):
    import dns.resolver

    # If hostname is set then the service is external and we will need to configure the container's DNS.
    # If we don't configure the container's DNS, then Docker's embedded DNS will potentially
    # use configuration from the host's /etc/hosts file. The user may have configured their
    # /etc/hosts file to resolve requests to localhost
    #
    # See: 
    # https://forums.docker.com/t/docker-127-0-0-11-resolver-should-use-host-etc-hosts-file/55157
    # https://docs.docker.com/network/#dns-services
    # 
    # TODO: ideally we want to know if the service is built locally, if so, then no need to set DNS
    # since Docker's embedded DNS will resolve to it
    dns_resolver = dns.resolver.Resolver()

    with open(self.nameservers_path, 'w') as fp:
      nameservers = self.__find_nameservers(dns_resolver)
      nameservers = [ip for ip in nameservers if self.__is_reachable_ipv4(ip)]
      if nameservers:
        fp.write("\n".join(nameservers))

  def write_env(self, **options: ComposeOptions):
    namespace = options.get('namespace')
    user_id = options.get('user_id')

    _config = {}
    _config[APP_DIR_ENV] = self.app_dir_path

    # Only set the proxy hostname for forward proxy mode
    if self.app_config.proxy_mode == PROXY_MODE_FORWARD:
      _config[APP_PROXY_HOSTNAME_ENV] = self.app_proxy_hostname

    if self.app_config.runtime_docker:
      _config[APP_DIR_MOUNT_ENV] = APP_DIR_MOUNT_PATH
      _config[CONTEXT_DIR_MOUNT_ENV] = CONTEXT_DIR_MOUNT_PATH

    _config[CA_CERTS_DIR_ENV] = self.ca_certs_dir_path
    _config[CERTS_DIR_ENV] = self.certs_dir_path
    _config[CONTEXT_DIR_ENV] = self.context_dir_path
    _config[RUNTIME_APP_DIR_ENV] = self.runtime_app_dir_path
    _config[SERVICE_ID_ENV] = self.service_id
    _config[SERVICE_NAME_ENV] = self.service_name
    _config[SERVICE_SCRIPTS_ENV] = SERVICE_SCRIPTS_DIR
    _config[USER_ID_ENV] = user_id or os.getuid()
    _config[WORKFLOW_ACCESS_COUNT_ENV] = self.context_lock.access_count()
    _config[WORKFLOW_NAME_ENV] = self.workflow_name
    _config[WORKFLOW_SCRIPTS_ENV] = WORKFLOW_SCRIPTS_DIR
    _config[WORKFLOW_TEMPLATE_ENV] = self.workflow_name
    # Default to the workflow name if a namespace isn't given
    _config[WORKFLOW_NAMESPACE_ENV] = namespace if namespace else _config[WORKFLOW_NAME_ENV]

    if self.network:
      _config[APP_NETWORK_ENV] = self.network

    # Specified DNS should prioritized, otherwise defaults to internal DNS
    nameservers = self.nameservers
    if nameservers:
      _config[SERVICE_DNS_ENV] = nameservers[0]
    else:
      _config[SERVICE_DNS_ENV] = '8.8.8.8'

    env_vars = self.config(_config)

    # .env is sourced by bash (.init); serialize list extra-hosts as
    # comma-separated host[:port] (no spaces) so reverse HTTPS init can mkcert
    # each hostname.
    extra_hosts = env_vars.get(SERVICE_EXTRA_HOSTS_ENV)
    if isinstance(extra_hosts, list):
      env_vars[SERVICE_EXTRA_HOSTS_ENV] = ','.join(str(host) for host in extra_hosts)

    # Merge services/.env from app create --env (overrides generated config; namespace .env still wins)
    app_dotenv_path = os.path.join(
      self.app.runtime_app_data_dir.path,
      self.scaffold_namespace,
      DOTENV_FILE,
    )
    env_vars = self.merge_dotenv(app_dotenv_path, env_vars, override=True)

    WorkflowEnv(self.workflow_path).write(env_vars, self.dotenv_path)
    return env_vars

  def __find_nameservers(self, dns_resolver: 'dns.resolver.Resolver'):
    nameservers = dns_resolver.nameservers

    # If resolv.conf already has a reachable IPv4 server, use it directly.
    if any(self.__is_reachable_ipv4(ip) for ip in nameservers):
      return nameservers

    # Run the `resolvectl status` command and capture its output
    try:
      result = subprocess.run(['resolvectl', 'status'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    except OSError:
      return []

    # Check if the command ran successfully
    if result.returncode != 0:
      return []

    # Servers in the Global block are set for the whole host, so they come first.
    # A link's servers may not be: a VPN connection can be listed first with a DNS
    # server that only resolves the VPN's own hostnames, so prefer the default
    # route connection's servers over other links.
    headers = ['Global']
    interface = self.__default_route_interface()
    if interface:
      headers.append(rf'Link \d+ \({re.escape(interface)}\)')

    for header in headers:
      # A section ends at the next link, not at the next unindented line:
      # resolvectl right-aligns keys, so `Current DNS Server:` has no indent.
      section = re.search(
        rf'^{header}[ \t]*$(.*?)(?=^Link \d+ \(|\Z)',
        result.stdout,
        re.MULTILINE | re.DOTALL,
      )
      if section:
        dns_servers = self.__parse_dns_servers(section.group(1))
        if any(self.__is_reachable_ipv4(ip) for ip in dns_servers):
          return dns_servers

    for section in re.finditer(
      r'^Link \d+ \([^\n]+\)[ \t]*$(.*?)(?=^Link \d+ \(|\Z)',
      result.stdout,
      re.MULTILINE | re.DOTALL,
    ):
      dns_servers = self.__parse_dns_servers(section.group(1))
      if any(self.__is_reachable_ipv4(ip) for ip in dns_servers):
        return dns_servers

    return []

  def __is_reachable_ipv4(self, ip: str) -> bool:
    """Check whether a container can be given this DNS server.

    Args:
      ip: DNS server address.

    Returns:
      True for an IPv4 address outside 127.0.0.0/8, which in a container is
      the container itself.
    """
    return bool(IPV4_PATTERN.match(ip)) and not ip.startswith('127.')

  def __default_route_interface(self) -> Optional[str]:
    """Return the interface of the IPv4 default route with the lowest metric.

    Returns:
      The interface name, or None if it cannot be determined.
    """
    try:
      result = subprocess.run(['ip', '-4', 'route', 'show', 'default'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    except OSError:
      return None

    if result.returncode != 0:
      return None

    routes = []
    for line in result.stdout.splitlines():
      interface = re.search(r'^default\b.*?\sdev\s+(\S+)', line)
      if interface:
        metric = re.search(r'\smetric\s+(\d+)', line)
        routes.append((int(metric.group(1)) if metric else 0, interface.group(1)))

    return min(routes, key=lambda route: route[0])[1] if routes else None

  def __parse_dns_servers(self, output: str) -> list:
    """Extract DNS servers from the first `DNS Servers:` block.

    resolvectl prints servers space separated on one line and the `DNS Domain`
    line is optional, so parse the block directly instead of relying on the
    next field.

    Args:
      output: `resolvectl status` output, or one section of it.

    Returns:
      The servers of the first block.
    """
    dns_servers = []
    collecting = False
    for line in output.splitlines():
      match = re.match(r'^\s*DNS Servers:(.*)$', line)
      if match:
        dns_servers.extend(match.group(1).replace(',', ' ').split())
        collecting = True
        continue

      if collecting:
        # A wrapped list continues on indented lines until the next field.
        is_field = re.match(r'^\s*[A-Za-z][A-Za-z0-9 _-]*:(\s|$)', line)
        if re.match(r'^\s+\S', line) and not is_field:
          dns_servers.extend(line.replace(',', ' ').split())
          continue
        break

    return dns_servers
