import os
import pdb
import socket
import time

from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from stoobly_agent.app.cli.scaffold.constants import (
  PROXY_MODE_FORWARD,
  PROXY_MODE_REVERSE,
  PUBLIC_FOLDER_NAME,
  SERVICES_NAMESPACE,
  STOOBLY_DATA_DIR,
  WORKFLOW_DEVELOP_TYPE,
  WORKFLOW_RECORD_TYPE,
  WORKFLOW_TEST_TYPE,
)
from stoobly_agent.app.cli.scaffold.docker.constants import APP_INGRESS_NETWORK_TEMPLATE
from stoobly_agent.app.cli.scaffold.hosts_file_manager import HostsFileManager
from stoobly_agent.app.cli.scaffold.service_command import ServiceCommand
from stoobly_agent.app.cli.scaffold.service_docker_compose import ServiceDockerCompose
from stoobly_agent.app.cli.scaffold.validate_command import ValidateCommand
from stoobly_agent.app.cli.scaffold.validate_exceptions import ScaffoldValidateException
from stoobly_agent.config.data_dir import DATA_DIR_NAME
from stoobly_agent.lib.logger import bcolors

from .app import App

if TYPE_CHECKING:
  from docker.models.containers import Container


class ServiceWorkflowValidateCommand(ServiceCommand, ValidateCommand):
  def __init__(self, app: App, **kwargs):
    ServiceCommand.__init__(self, app, **kwargs)

    # Only require Docker for non-local runtime (consistent with WorkflowValidateCommand)
    require_docker = not self.service_config.app_config.runtime_local
    ValidateCommand.__init__(self, require_docker=require_docker)

    self.workflow_name = kwargs['workflow_name']
    self.__namespace = kwargs.get('namespace') or self.workflow_name
    self.__hosts_file_path = kwargs.get('hosts_file_path')
    self.hostname = self.service_config.hostname
    self.service_docker_compose = ServiceDockerCompose(
      app_dir_path=app.dir_path, namespace=self.__namespace, workflow_name=self.workflow_name, service_name=self.service_name, hostname=self.hostname
    )

  @property
  def public_dir_path(self):
    return os.path.join(self.workflow_path, PUBLIC_FOLDER_NAME)
  
  @property
  def workflow_path(self):
    return os.path.join(
      self.data_dir_path,
      self.workflow_relative_path
    )
  @property
  def workflow_relative_path(self):
    return os.path.join(
      self.service_relative_path,
      self.workflow_name
    )

  def is_user_defined_docker_service(self):
    docker_compose_path = self.service_docker_compose.docker_compose_path
    if not os.path.exists(docker_compose_path):
      return False

    with open(docker_compose_path, 'rb') as f:
      docker_compose_file_content = yaml.safe_load(f)
      if docker_compose_file_content and docker_compose_file_content.get('services'):
        return True

      # We can potentially check the port too someday

    return False

  def is_external_docker_service(self):
    return not self.is_user_defined_docker_service()

  def hostname_reachable(self, hostname: str, port: int) -> bool:
    print(f"Validating connection to hostname: {hostname}, port: {port}")
    timeout = 1
    retries = 15
    delay = 0.100

    # In forward proxy mode, connections must go through the proxy
    if self.service_config.app_config.proxy_mode == PROXY_MODE_FORWARD:
      proxy_host = 'localhost'
      proxy_port = self.service_config.app_config.proxy_port
      
      for attempt in range(retries):
        proxy_socket = None
        try:
          # Use HTTP CONNECT method through the proxy
          proxy_socket = socket.create_connection((proxy_host, proxy_port), timeout=timeout)
          
          # Send CONNECT request
          connect_request = f"CONNECT {hostname}:{port} HTTP/1.1\r\nHost: {hostname}:{port}\r\n\r\n"
          proxy_socket.sendall(connect_request.encode())
          
          # Read response
          response = proxy_socket.recv(4096).decode('utf-8', errors='ignore')
          
          # Check if connection was established (HTTP 200)
          if '200' in response or 'Connection established' in response:
            if proxy_socket:
              proxy_socket.close()
            return True
          
          if proxy_socket:
            proxy_socket.close()
        except (socket.timeout, socket.error, Exception) as e:
          if proxy_socket:
            try:
              proxy_socket.close()
            except Exception:
              pass
          if attempt < retries - 1:
            time.sleep(delay)
          else:
            hostname_not_reachable_message = f"{bcolors.FAIL}Connection failed to hostname: {hostname}, port: {port} through proxy {proxy_host}:{proxy_port}, num_retries: {retries}{bcolors.ENDC}"
            suggestion_message = f"{bcolors.BOLD}Try confirming that {hostname} is reachable through the proxy at {proxy_host}:{proxy_port}.{bcolors.ENDC}"
            error_message = f"{hostname_not_reachable_message}\n\n{suggestion_message}"
            raise ScaffoldValidateException(error_message)
    else:
      # Direct connection (reverse proxy mode or regular mode)
      for attempt in range(retries):
        try:
          with socket.create_connection((hostname, port), timeout=timeout):
            return True
        except (socket.timeout, socket.error):
          if attempt < retries - 1:
            time.sleep(delay)

      hostname_not_reachable_message = f"{bcolors.FAIL}Connection failed to hostname: {hostname}, port: {port}, num_retries: {retries}{bcolors.ENDC}"
      suggestion_message = f"{bcolors.BOLD}Try confirming that {hostname} is reachable from your machine or environment.{bcolors.ENDC}"
      error_message = f"{hostname_not_reachable_message}\n\n{suggestion_message}"
      raise ScaffoldValidateException(error_message)

  # Check if hostname is defined in hosts file
  def hostname_exists(self, hostname: str) -> bool:
    print(f"Validating hostname exists in hosts file for hostname: {hostname}")

    hosts_file_manager = HostsFileManager(hosts_file_path=self.__hosts_file_path)
    host_mapping = hosts_file_manager.find_host(hostname)
    if host_mapping:
      print(f"Correct hosts mapping found for {hostname}")
      return True

    hosts_file_path = hosts_file_manager.get_hosts_file_path()

    missing_host_message = f"{bcolors.FAIL}Missing hosts mapping for {hostname}{bcolors.ENDC}"
    suggestion_message = f"{bcolors.BOLD}Confirm hostname '{hostname}' is in your hosts file at '{hosts_file_path}'. If not there, please add it{bcolors.ENDC}"
    error_message = f"{missing_host_message}\n\n{suggestion_message}"
    raise ScaffoldValidateException(error_message)
 
  def validate_hostname(self, hostname: str, port: int) -> None:
    print(f"Validating hostname: {hostname}")

    # Hosts file mappings are only installed for reverse proxy mode (see
    # __hostname_install_with_prompt). In forward mode, clients reach services
    # through the proxy, so /etc/hosts entries are neither installed nor required.
    if self.service_config.app_config.proxy_mode == PROXY_MODE_REVERSE:
      self.hostname_exists(hostname)

    self.hostname_reachable(hostname, port)

    # TODO: check logs of proxy. lifecycle hook for custom logging? Does mitmproxy support json logging?

  def validate_internal_hostname(self, url: str) -> None:
    from docker import errors as docker_errors

    print(f"Validating hostname inside Docker network, url: {url}")
    
    # See WorkflowRunCommand for how 'network' is generated
    # Debug command=f"curl -k --max-time {timeout_seconds} {url} --verbose",
    base_network_name = f"{self.__namespace}.{self.app.network}" 
    network = APP_INGRESS_NETWORK_TEMPLATE.format(network=base_network_name)
    timeout_seconds = 1
    http_code_format = '"%{http_code}"'
    command = f"curl -k -s -o /dev/null -w {http_code_format} --max-time {timeout_seconds} {url}"

    try:
      output = self.docker_client.containers.run(
        image='curlimages/curl:8.18.0',
        command=command,
        network=network,
        stderr=True,
        remove=True,
      )
    except docker_errors.ContainerError as err:
      stderr_info = ""
      if err.stderr:
        stderr_decoded = err.stderr.decode('utf-8', errors='ignore').strip() if isinstance(err.stderr, bytes) else str(err.stderr).strip()
        if stderr_decoded:
          stderr_info = f"\nStderr: {stderr_decoded}"

      error_message = f"{bcolors.FAIL}Failed to reach {url} from inside Docker network (curl exit code {err.exit_status}){bcolors.ENDC}{stderr_info}"
      suggestion_message = f"{bcolors.BOLD}Verify the service is running and accessible on network '{network}'.{bcolors.ENDC}"
      raise ScaffoldValidateException(f"{error_message}\n\n{suggestion_message}")

    # Note: 499 error could also mean success because it shows the proxy
    # connection is working, but we haven't recorded anything yet
    logs = output.decode('ascii')
    if logs != '200' and  logs != '499':
      raise ScaffoldValidateException(f"Error reaching {url} from inside Docker network with logs: \n{logs}")

  # Check public folder exists in container
  def validate_public_folder(self, container: 'Container'):
    
    if self.workflow_name in (WORKFLOW_DEVELOP_TYPE, WORKFLOW_RECORD_TYPE):
      print(f"Skipping validating public folder in workflow: {self.workflow_name}, container: {container.name}")
      return

    print(f"Validating public folder in container: {container.name}")

    data_dir_mounted = False
    volume_mounts = container.attrs['Mounts']

    for volume_mount in volume_mounts:
      if volume_mount['Destination'] == STOOBLY_DATA_DIR:
        data_dir_mounted = True
        break
    if not data_dir_mounted:
      raise ScaffoldValidateException(f"Data directory is not mounted for: {container.name}")

    # Only the running proxy containers will be checkable
    if container.status == 'exited':
      print(f"Skipping validating public folder contents because container is exited: {container.name}")
      return

    # Check contents of public folder to confirm it's shared
    public_folder_path = f"{PUBLIC_FOLDER_NAME}"
    exec_result = container.exec_run(f"ls -A {public_folder_path}")
    output = exec_result.output

    public_folder_contents_container = output.decode('ascii').split('\n')
    if public_folder_contents_container[-1] == '':
      public_folder_contents_container.pop()
    public_folder_contents_scaffold = os.listdir(self.public_dir_path)

    if Counter(public_folder_contents_container) != Counter(public_folder_contents_scaffold):
      raise ScaffoldValidateException(f"public folder was not mounted properly, expected {self.public_dir_path} to exist in container path {public_folder_path}")

  def validate_proxy_container(self, service_proxy_container: 'Container'):
    print(f"Validating proxy container: {service_proxy_container.name}")

    if service_proxy_container.status == 'exited' or service_proxy_container.attrs['State']['ExitCode'] != 0:
      raise ScaffoldValidateException(f"Proxy container is exited: {service_proxy_container.name}")
    if service_proxy_container.status != 'running':
      raise ScaffoldValidateException(f"Proxy container is not running: {service_proxy_container.name}")
    if not service_proxy_container.attrs:
      raise ScaffoldValidateException(f"Container attributes are missing for: {service_proxy_container.name}")

    if not self.service_config.detached:
      self.validate_public_folder(service_proxy_container)

  def validate_service_container(self):
    pass
  
  def validate(self) -> bool:
    from docker import errors as docker_errors

    print(f"Validating service: {self.service_name}")

    url = self.service_config.url

    if self.service_config.hostname and (self.workflow_name not in [WORKFLOW_TEST_TYPE]) \
      and self.service_config.app_config.runtime_docker and self.service_config.app_config.proxy_mode == PROXY_MODE_FORWARD:
      self.validate_hostname(self.hostname, self.service_config.port)
    
    # Test workflow won't expose services that are detached and have a hostname to the host such as assets.
    # Need to test connection from inside the Docker network
    if self.service_config.app_config.runtime_docker and self.service_config.app_config.proxy_mode == PROXY_MODE_REVERSE \
        and self.service_config.hostname and self.workflow_name == WORKFLOW_TEST_TYPE:
      try:
        self.validate_internal_hostname(url)
      except ScaffoldValidateException:
        time.sleep(1)
        # Retry once
        self.validate_internal_hostname(url)

    # Only validate init Docker containers for Docker runtime
    # Local workflows execute init scripts directly, not via Docker containers
    if self.service_config.app_config.runtime_docker:
      self.validate_init_containers(self.service_docker_compose.init_container_name)

      # Service init containers have a mounted dist folder unlike the core init container
      init_container = self.docker_client.containers.get(self.service_docker_compose.init_container_name)
      self.validate_public_folder(init_container)

    # Proxy containers are only created in reverse proxy mode
    # In forward mode, the gateway runs as a forward proxy and no proxy containers are started
    if self.service_config.app_config.runtime_docker and self.service_config.hostname \
        and self.service_config.app_config.proxy_mode == PROXY_MODE_REVERSE:
      proxy_names = [self.service_docker_compose.proxy_container_name]
      proxy_names.extend(self.service_docker_compose.alias_proxy_container_names())
      for proxy_container_name in proxy_names:
        try:
          service_proxy_container = self.docker_client.containers.get(proxy_container_name)
        except docker_errors.NotFound:
          error_message = self._ValidateCommand__generate_container_not_found_error(
            proxy_container_name
          )
          raise ScaffoldValidateException(error_message)

        self.validate_proxy_container(service_proxy_container)

    # External services won't have a container to check
    if self.service_config.app_config.runtime_docker \
        and (self.is_user_defined_docker_service() or self.service_config.detached):
      container_name = self.service_docker_compose.container_name
      try:
        service_container = self.docker_client.containers.get(container_name)
      except docker_errors.NotFound:
        error_message = self._ValidateCommand__generate_container_not_found_error(container_name)
        raise ScaffoldValidateException(error_message)
      if service_container.status == 'exited' or service_container.attrs['State']['ExitCode'] != 0:
        raise ScaffoldValidateException(f"Custom container is exited: {service_container.name}")
      if service_container.status != 'running':
        raise ScaffoldValidateException(f"Custom container is not running: {service_container.name}")
    
    if self.service_config.app_config.runtime_docker and self.is_user_defined_docker_service():
      print(f"Validating local user defined service: {self.service_name}")
      # Validate docker-compose path exists
      docker_compose_path = f"{self.app_dir_path}/{DATA_DIR_NAME}/{SERVICES_NAMESPACE}/{self.service_docker_compose.service_name}/{self.workflow_name}/docker-compose.yml"
      destination_path = Path(docker_compose_path)

      if not destination_path.exists():
        message = f"{bcolors.FAIL}Docker Compose file does not exist: {destination_path}{bcolors.ENDC}"
        suggestion_message = f"{bcolors.BOLD}A missing Docker Compose file often means it got deleted by accident. Please restore from backup or rerun the scaffold service create command.{bcolors.ENDC}"
        error_message = f"{message}\n\n{suggestion_message}"
        raise ScaffoldValidateException(error_message)
      if not destination_path.is_file():
        raise ScaffoldValidateException(f"Docker compose path is not a file: {destination_path}")

      # Validate docker-compose.yml file has the service defined
      with open(destination_path) as f:
        if self.service_name not in f.read():
          message = f"{bcolors.FAIL}Custom container service is not defined in Docker Compose file: {destination_path}{bcolors.ENDC}"
          suggestion_message = f"{bcolors.BOLD}Please add your service definition. See https://docs.docker.com/reference/compose-file/services {bcolors.ENDC}"
          error_message = f"{message}\n\n{suggestion_message}"
          raise ScaffoldValidateException(error_message)

    if self.service_config.app_config.runtime_docker and self.service_config.detached:
      self.validate_detached(service_container)

    print(f"{bcolors.OKGREEN}✔ Done validating service: {self.service_name}, success!{bcolors.ENDC}\n")

    return True

