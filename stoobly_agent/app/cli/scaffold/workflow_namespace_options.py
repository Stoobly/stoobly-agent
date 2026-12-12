"""Persist shared workflow CLI options in the workflow namespace.

Options common to ``scaffold workflow up`` and dependent commands (``down``,
``tail``, ``show``) are written to ``{workflow_namespace}/.config.yml`` on up.
Dependent commands read them as defaults when the matching CLI flags were not
provided. Explicit CLI flags still override.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, Optional

from click.core import ParameterSource

from .config import Config
from .constants import CONFIG_FILE

if TYPE_CHECKING:
  from click import Context

  from .workflow_namespace import WorkflowNamespace

OPTIONS_CONFIG_KEY = 'options'

# Options shared by ``workflow up`` and one or more of ``down`` / ``tail`` / ``show``.
# Excludes ephemeral controls (dry_run, log_level, containerized) and namespace
# (already used to locate this file).
SHARED_WORKFLOW_OPTION_KEYS = frozenset({
  'app_dir_path',
  'context_dir_path',
  'script_path',
  'service',
  'user_id',
  'verbose',
})


def _options_config(workflow_namespace: 'WorkflowNamespace') -> Config:
  return Config(workflow_namespace.path, CONFIG_FILE)


def _serialize_option_value(value: Any) -> Any:
  if isinstance(value, tuple):
    return list(value)
  return value


def _deserialize_option_value(key: str, value: Any) -> Any:
  if key == 'service' and isinstance(value, list):
    return tuple(value)
  return value


def build_shared_workflow_options(kwargs: dict) -> dict:
  """Return the shared option subset from CLI kwargs suitable for persistence."""
  options: dict = {}
  for key in SHARED_WORKFLOW_OPTION_KEYS:
    if key not in kwargs:
      continue
    value = kwargs[key]
    if value is None or value == () or value == []:
      continue
    if isinstance(value, bool) and not value:
      continue
    options[key] = _serialize_option_value(value)
  return options


def save_workflow_namespace_options(workflow_namespace: 'WorkflowNamespace', kwargs: dict) -> None:
  """Write shared workflow options into the workflow namespace ``.config.yml``."""
  options = build_shared_workflow_options(kwargs)
  config = _options_config(workflow_namespace)
  existing = config.read() or {}
  if not isinstance(existing, dict):
    existing = {}

  if not options:
    if OPTIONS_CONFIG_KEY in existing:
      existing.pop(OPTIONS_CONFIG_KEY, None)
      if existing:
        config.write(existing)
      elif os.path.exists(config.path):
        os.remove(config.path)
    return

  existing[OPTIONS_CONFIG_KEY] = options
  config.write(existing)


def read_workflow_namespace_options(workflow_namespace: 'WorkflowNamespace') -> dict:
  """Return shared options previously saved for the workflow namespace."""
  config = _options_config(workflow_namespace)
  existing = config.read() or {}
  if not isinstance(existing, dict):
    return {}

  options = existing.get(OPTIONS_CONFIG_KEY) or {}
  if not isinstance(options, dict):
    return {}

  return {
    key: _deserialize_option_value(key, value)
    for key, value in options.items()
    if key in SHARED_WORKFLOW_OPTION_KEYS
  }


def _option_uses_cli_default(ctx: Optional['Context'], key: str, value: Any) -> bool:
  if ctx is not None:
    try:
      source = ctx.get_parameter_source(key)
    except (KeyError, AttributeError, TypeError, ValueError):
      source = None
    if source is not None:
      return source in (ParameterSource.DEFAULT, ParameterSource.DEFAULT_MAP)

  # Fallback when no Click context: treat empty / unset values as defaults.
  if value is None or value == () or value == []:
    return True
  if isinstance(value, bool) and not value:
    return True
  return False


def apply_workflow_namespace_option_defaults(
  workflow_namespace: 'WorkflowNamespace',
  kwargs: dict,
  ctx: Optional['Context'] = None,
) -> dict:
  """Fill unset CLI kwargs from options saved in the workflow namespace.

  Returns the applied option mapping (may be empty). Explicit CLI values win.
  """
  saved = read_workflow_namespace_options(workflow_namespace)
  if not saved:
    return {}

  applied: dict = {}
  for key, value in saved.items():
    if key not in kwargs:
      continue
    if not _option_uses_cli_default(ctx, key, kwargs.get(key)):
      continue
    kwargs[key] = value
    applied[key] = value
  return applied
