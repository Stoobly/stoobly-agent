import os
import pdb
import sys

from dataclasses import dataclass
from typing import Union

SCAFFOLD_HOSTS_DELIMITTER_BEGIN = "##### STOOBLY SCAFFOLD HOSTS BEGIN #####\n"
SCAFFOLD_HOSTS_DELIMITTER_END = "##### STOOBLY SCAFFOLD HOSTS END #####\n"

class HostsFileManager():
  def __init__(self, hosts_file_path: str = '/etc/hosts'):
    # Allows callers to write scaffold-hostname entries to a non-system hosts file
    # (e.g. a file inside a container filesystem, or an alternate path mounted into runtime).
    self.hosts_file_path = hosts_file_path

  @dataclass
  class IpAddressToHostnames:
    ip_address: str
    hostnames: list[str]

  # Split IP address and hostnames. Don't include inline comments
  def __split_hosts_line(self, line: str) -> list[str]:
    ip_addr_hosts_split = line.split('#')[0].split()
    return ip_addr_hosts_split

  def __line_has_hostname(self, line: str, hostname: str) -> bool:
    """Return True when ``hostname`` is a whole hosts-file token on ``line``.

    Substring checks are wrong for aliases: ``google.com`` must not match
    ``www.google.com``.
    """
    if not hostname:
      return False

    tokens = self.__split_hosts_line(line)
    if len(tokens) < 2:
      return False

    return hostname in tokens[1:]

  def get_hosts_file_path(self) -> str:
    file_path = os.path.abspath(self.hosts_file_path or '/etc/hosts')

    # Historically we required /etc/hosts to exist; keep that invariant.
    if not os.path.exists(file_path):
      if file_path == '/etc/hosts':
        print(f"Error: File {file_path} not found.", file=sys.stderr)
        sys.exit(1)

      # For non-system destinations, try to create the file (useful for tests/containers).
      try:
        parent = os.path.dirname(file_path)
        if parent and not os.path.exists(parent):
          os.makedirs(parent, exist_ok=True)
        open(file_path, 'a').close()
      except PermissionError:
        print(f"Error: Permission denied creating hosts file at {file_path}.", file=sys.stderr)
        raise
      except OSError as e:
        print(f"Error: Could not create hosts file at {file_path}: {e}", file=sys.stderr)
        sys.exit(1)

    return file_path

  # Parses hosts file and returns a mapping of IP address to hostnames in a list.
  def get_hosts(self) -> list[IpAddressToHostnames]:
    hosts_file_path = self.get_hosts_file_path()

    if not hosts_file_path:
      return []

    with open(hosts_file_path, 'r') as f:
      hostlines = f.readlines()

    # Skip comments and empty lines
    hostlines = [line.strip() for line in hostlines
                 if not line.startswith('#') and line.strip() != '']

    hosts = []
    for line in hostlines:
      ip_addr_hosts_split = self.__split_hosts_line(line)
      ip_address = ip_addr_hosts_split[0]
      hostnames = ip_addr_hosts_split[1:]
      ipAddressToHostnames = self.IpAddressToHostnames(ip_address, hostnames)

      hosts.append(ipAddressToHostnames)

    return hosts

  def find_host(self, hostname) -> Union[IpAddressToHostnames, None]:
    hosts = self.get_hosts()

    for mapping in hosts:
      if ((mapping.ip_address == '0.0.0.0' or mapping.ip_address == '127.0.0.1') and
        hostname in mapping.hostnames):

        return mapping

    return None

  def hostname_installed(self, hostnames: list[str]) -> bool:
    """Check if all given hostnames are installed in the hosts file.
    
    Args:
      hostnames: List of hostnames to check
      
    Returns:
      bool: True if all hostnames are installed, False otherwise
    """
    if not hostnames:
      return True
    
    hosts_file_path = self.get_hosts_file_path()
    
    with open(hosts_file_path, 'r') as f:
      lines = f.readlines()
    
    # Find the scaffold section between markers
    in_section = False
    found_hostnames = set()
    
    for line in lines:
      if SCAFFOLD_HOSTS_DELIMITTER_BEGIN in line:
        in_section = True
        continue
      
      if SCAFFOLD_HOSTS_DELIMITTER_END in line:
        break
      
      if in_section:
        ip_addr_hosts_split = self.__split_hosts_line(line)
        if len(ip_addr_hosts_split) < 2:
          continue

        ip_address = ip_addr_hosts_split[0]
        if ip_address not in ('0.0.0.0', '127.0.0.1', '::1'):
          continue

        line_hostnames = set(ip_addr_hosts_split[1:])
        for hostname in hostnames:
          if hostname in line_hostnames:
            found_hostnames.add(hostname)
    
    # Return True if all hostnames were found
    return len(found_hostnames) == len(hostnames)

  def install_hostnames(self, hostnames: list[str]) -> None:
    hosts_file_path = self.get_hosts_file_path()

    self.__add_lines_between_markers(
      hosts_file_path, SCAFFOLD_HOSTS_DELIMITTER_BEGIN, SCAFFOLD_HOSTS_DELIMITTER_END, hostnames
    )

  def uninstall_hostnames(self, hostnames: list[str] = []) -> None:
    hosts_file_path = self.get_hosts_file_path()

    self.__remove_lines_between_markers(
      hosts_file_path, SCAFFOLD_HOSTS_DELIMITTER_BEGIN, SCAFFOLD_HOSTS_DELIMITTER_END, hostnames
    ) 

  def __remove_lines_between_markers(self, file_path, start_marker, end_marker, hostnames = []):
    with open(file_path, "r") as file:
      lines = file.readlines()

    filtered_lines = []
    index = 0

    # Continue until we reach start_marker
    for line in lines:
      index += 1

      if start_marker in line:
        break

      filtered_lines.append(line)

    # Continue until we reach end_marker
    found_hostnames = {}
    section = []
    for line in lines[index:]:
      index += 1

      if end_marker in line:
        break
        
      found = False
      for hostname in hostnames:
        if self.__line_has_hostname(line, hostname):
          if hostname not in found_hostnames:
            print(f"Removing hostname {hostname}")

          found_hostnames[hostname] = True
          found = True

      if not found: 
        section.append(line)

    # If there are still lines in the section
    if len(section):
      filtered_lines.append(start_marker)
      section.append(end_marker)    
      filtered_lines += section

    for line in lines[index:]:
      filtered_lines.append(line)

    with open(file_path, "w") as file:
      file.writelines(filtered_lines)

  def __add_lines_between_markers(self, file_path, start_marker, end_marker, hostnames = []):
    with open(file_path, "r") as file:
      lines = file.readlines()

    filtered_lines = []
    index = 0

    # Continue until we reach start_marker
    for line in lines:
      index += 1
      if start_marker in line:
        break

      filtered_lines.append(line)

    # If no empty line before start_marker, add one
    if len(filtered_lines):
      last_line = filtered_lines[-1]

      if last_line != "\n":
        filtered_lines.append("\n")

    filtered_lines.append(start_marker)

    # Continue until we reach end_marker
    found_hostnames = {}
    for line in lines[index:]:
      index += 1

      if end_marker in line:
        break
        
      found = False
      for hostname in hostnames:
        if self.__line_has_hostname(line, hostname):
          filtered_lines.append(line)
          found_hostnames[hostname] = True
          found = True

      if not found:
        filtered_lines.append(line)
      
    for hostname in hostnames:
      if hostname in found_hostnames:
        continue

      print(f"Installing hostname {hostname}")
      filtered_lines.append(f"127.0.0.1 {hostname}\n")
      filtered_lines.append(f"::1       {hostname}\n")

    filtered_lines.append(end_marker)    

    for line in lines[index:]:
      filtered_lines.append(line)

    with open(file_path, "w") as file:
      file.writelines(filtered_lines)
