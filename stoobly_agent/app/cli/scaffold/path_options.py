"""Shared path option handling for scaffold.yml save and apply."""

import os
from typing import Dict, Mapping, MutableMapping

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


def relativize_path_value(value: object, config_dir: str) -> object:
  """Store a path relative to the config file directory.

  Resolves ~ and cwd-relative inputs to absolute paths first so values typed
  against the caller's cwd become correct when apply later expands them against
  the config file directory (typically ``.stoobly/``).
  """
  if not isinstance(value, str):
    return value

  expanded = os.path.expanduser(value)
  absolute = os.path.abspath(expanded)
  # Always use POSIX separators so Windows-written scaffold.yml stays portable
  # (Path.as_posix() alone does not rewrite backslashes on non-Windows hosts).
  return os.path.relpath(absolute, os.path.abspath(config_dir)).replace('\\', '/')


def relativize_options(options: Mapping[str, object], config_dir: str) -> Dict[str, object]:
  relativized: Dict[str, object] = {}
  for key, value in options.items():
    if key in PATH_OPTION_KEYS:
      if isinstance(value, list):
        relativized[key] = [relativize_path_value(item, config_dir) for item in value]
      else:
        relativized[key] = relativize_path_value(value, config_dir)
    else:
      relativized[key] = value
  return relativized


def relativize_absolute_path_value(value: object, config_dir: str) -> object:
  """Convert ``~`` / absolute stored paths to config-dir-relative.

  Expands ``~`` first. Relative values in scaffold.yml are already relative to
  the config file directory (unlike CLI input, which is cwd-relative), so they
  must not be re-resolved against cwd.
  """
  if not isinstance(value, str):
    return value

  expanded = os.path.expanduser(value)
  if not os.path.isabs(expanded):
    return value.replace('\\', '/')

  return os.path.relpath(os.path.abspath(expanded), os.path.abspath(config_dir)).replace(
    '\\', '/'
  )


def relativize_absolute_options(
  options: Mapping[str, object], config_dir: str
) -> Dict[str, object]:
  """Rewrite ``~`` / absolute path options; leave config-dir-relative paths alone."""
  relativized: Dict[str, object] = {}
  for key, value in options.items():
    if key in PATH_OPTION_KEYS:
      if isinstance(value, list):
        relativized[key] = [
          relativize_absolute_path_value(item, config_dir) for item in value
        ]
      else:
        relativized[key] = relativize_absolute_path_value(value, config_dir)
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
        new_item = relativize_absolute_path_value(item, config_dir)
        if new_item != item:
          value[index] = new_item
    else:
      new_value = relativize_absolute_path_value(value, config_dir)
      if new_value != value:
        options[key] = new_value
