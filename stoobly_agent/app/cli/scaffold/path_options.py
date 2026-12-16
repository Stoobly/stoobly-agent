"""Shared path option handling for scaffold.yml save and apply."""

import os
from typing import Dict, Mapping, MutableMapping

from stoobly_agent.config.data_dir import DATA_DIR_NAME

# Option keys treated as filesystem paths in scaffold.yml.
# Apply expands relative values against the config file directory;
# save/update relativizes absolute (or cwd-relative) values to that directory.
PATH_OPTION_KEYS = frozenset({
  'app_dir_path',
  'context_dir_path',
  'script_path',
  'ca_certs_dir_path',
  'certs_dir_path',
  'docker_socket_path',
})

# Host paths (e.g. /var/run/docker.sock) are not part of the project: stored
# relative to scaffold.yml they would only resolve at the same folder depth (#1006).
# Keep them absolute unless they are inside the project.
HOST_PATH_OPTION_KEYS = frozenset({'docker_socket_path'})


def _project_dir(config_dir: str) -> str:
  # scaffold.yml normally lives in <project>/.stoobly/
  if os.path.basename(config_dir) == DATA_DIR_NAME:
    return os.path.dirname(config_dir)
  return config_dir


def _store_path(key: str, absolute: str, config_dir: str) -> str:
  config_dir = os.path.abspath(config_dir)
  if key in HOST_PATH_OPTION_KEYS:
    project_dir = _project_dir(config_dir)
    try:
      inside = os.path.commonpath([absolute, project_dir]) == project_dir
    except ValueError: # Different drives on Windows
      inside = False
    if not inside:
      return absolute
  # Always use POSIX separators so Windows-written scaffold.yml stays portable
  # (Path.as_posix() alone does not rewrite backslashes on non-Windows hosts).
  return os.path.relpath(absolute, config_dir).replace('\\', '/')


def expand_path_value(value: object, config_dir: str) -> object:
  """Expand ~ and resolve relative paths against the config file directory."""
  if not isinstance(value, str):
    return value

  expanded = os.path.expanduser(value)
  if not os.path.isabs(expanded):
    expanded = os.path.normpath(os.path.join(config_dir, expanded))
  return expanded


def expand_options(options: Mapping[str, object], config_dir: str) -> Dict[str, object]:
  expanded: Dict[str, object] = {}
  for key, value in options.items():
    if key in PATH_OPTION_KEYS:
      if isinstance(value, list):
        expanded[key] = [expand_path_value(item, config_dir) for item in value]
      else:
        expanded[key] = expand_path_value(value, config_dir)
    else:
      expanded[key] = value
  return expanded


def relativize_path_value(value: object, config_dir: str, key: str = None) -> object:
  """Store a path relative to the config file directory.

  Resolves ~ and cwd-relative inputs to absolute paths first so values typed
  against the caller's cwd become correct when apply later expands them against
  the config file directory (typically ``.stoobly/``).
  """
  if not isinstance(value, str):
    return value

  absolute = os.path.abspath(os.path.expanduser(value))
  return _store_path(key, absolute, config_dir)


def relativize_options(options: Mapping[str, object], config_dir: str) -> Dict[str, object]:
  relativized: Dict[str, object] = {}
  for key, value in options.items():
    if key in PATH_OPTION_KEYS:
      if isinstance(value, list):
        relativized[key] = [relativize_path_value(item, config_dir, key) for item in value]
      else:
        relativized[key] = relativize_path_value(value, config_dir, key)
    else:
      relativized[key] = value
  return relativized


def relativize_absolute_path_value(value: object, config_dir: str, key: str = None) -> object:
  """Convert ``~`` / absolute stored paths to config-dir-relative.

  Expands ``~`` first. Relative values in scaffold.yml are already relative to
  the config file directory (unlike CLI input, which is cwd-relative), so they
  must not be re-resolved against cwd.
  """
  if not isinstance(value, str):
    return value

  expanded = os.path.expanduser(value)
  if key in HOST_PATH_OPTION_KEYS:
    # Older files stored host paths relative to scaffold.yml
    return _store_path(key, expand_path_value(value, config_dir), config_dir)

  if not os.path.isabs(expanded):
    return value.replace('\\', '/')

  return _store_path(key, os.path.abspath(expanded), config_dir)


def relativize_absolute_options(
  options: Mapping[str, object], config_dir: str
) -> Dict[str, object]:
  """Rewrite ``~`` / absolute path options; leave config-dir-relative paths alone."""
  relativized: Dict[str, object] = {}
  for key, value in options.items():
    if key in PATH_OPTION_KEYS:
      if isinstance(value, list):
        relativized[key] = [
          relativize_absolute_path_value(item, config_dir, key) for item in value
        ]
      else:
        relativized[key] = relativize_absolute_path_value(value, config_dir, key)
    else:
      relativized[key] = value
  return relativized


def relativize_absolute_options_inplace(
  options: MutableMapping[str, object], config_dir: str
) -> None:
  """In-place rewrite of ``~`` / absolute path options (preserves ruamel maps/lists)."""
  for key in list(options.keys()):
    if key not in PATH_OPTION_KEYS:
      continue
    value = options[key]
    if isinstance(value, list):
      for index, item in enumerate(value):
        new_item = relativize_absolute_path_value(item, config_dir, key)
        if new_item != item:
          value[index] = new_item
    else:
      new_value = relativize_absolute_path_value(value, config_dir, key)
      if new_value != value:
        options[key] = new_value
