"""Persist shared workflow CLI options in the workflow namespace.

Options common to ``scaffold workflow up`` and dependent commands (``down``,
``tail``, ``show``) are written to ``{workflow_namespace}/options.yml`` on up.
Dependent commands read them as defaults when the matching CLI flags were not
provided. Explicit CLI flags still override.

Path conventions in ``options.yml``:
- ``app_dir_path`` is absolute
- ``context_dir_path`` is relative to ``app_dir_path`` when the context lives
  under the app; otherwise absolute
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from click.core import ParameterSource

from stoobly_agent.lib.logger import Logger

from .config import Config
from .constants import OPTIONS_FILE

if TYPE_CHECKING:
  from click import Context

  from .app import App
  from .workflow_namespace import WorkflowNamespace

LOG_ID = 'WorkflowNamespaceOptions'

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
  return Config(workflow_namespace.path, OPTIONS_FILE)


def _serialize_option_value(value: Any) -> Any:
  if isinstance(value, tuple):
    return list(value)
  return value


def _deserialize_option_value(key: str, value: Any) -> Any:
  if key == 'service' and isinstance(value, list):
    return tuple(value)
  return value


def context_dir_path_for_options(app_dir_path: str, context_dir_path: str) -> str:
  """Return context path for options.yml: relative to app when under app, else absolute."""
  # Resolve symlinks only to decide whether the context is under the app. An outside
  # context keeps the path as given, matching how an in-app context comes back via app_dir_path.
  app_path = Path(app_dir_path).resolve()
  context_path = Path(context_dir_path).resolve()
  try:
    return context_path.relative_to(app_path).as_posix()
  except ValueError:
    return os.path.abspath(context_dir_path)


def resolve_context_dir_path(app_dir_path: Optional[str], context_dir_path: Optional[str]) -> Optional[str]:
  """Resolve a saved context path against app_dir when it is relative."""
  if not context_dir_path:
    return context_dir_path
  if os.path.isabs(context_dir_path):
    return os.path.abspath(context_dir_path)
  if not app_dir_path:
    return os.path.abspath(context_dir_path)
  return os.path.abspath(os.path.join(app_dir_path, context_dir_path))


def prepare_workflow_namespace_options_for_save(app: 'App', kwargs: dict) -> dict:
  """Build persistable kwargs using the App's host paths for app/context dirs.

  Host paths, not operational ones: when containerized (e.g. Makefile runs), the
  operational paths are the container's STOOBLY_HOME_DIR, while the flags passed in
  and what ``workflow show`` reports are host paths. The context is made relative to
  the same app dir that is saved, so resolving it later gives back the same path.
  """
  save_kwargs = dict(kwargs)
  app_dir_path = app.host_app_dir_path
  save_kwargs['app_dir_path'] = app_dir_path
  save_kwargs['context_dir_path'] = context_dir_path_for_options(
    app_dir_path,
    app.host_context_dir_path,
  )
  return save_kwargs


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
  """Write shared workflow options into the workflow namespace ``options.yml``."""
  options = build_shared_workflow_options(kwargs)
  config = _options_config(workflow_namespace)

  if not options:
    if os.path.exists(config.path):
      os.remove(config.path)
    return

  config.write(options)


def read_workflow_namespace_options(workflow_namespace: 'WorkflowNamespace') -> dict:
  """Return shared options previously saved for the workflow namespace."""
  config = _options_config(workflow_namespace)
  try:
    existing = config.read() or {}
  except Exception as e:
    # A malformed file only loses the saved defaults; it must not break down/tail/show.
    Logger.instance(LOG_ID).warning(f"Ignoring unreadable {config.path}: {e}")
    return {}
  if not isinstance(existing, dict):
    return {}

  return {
    key: _deserialize_option_value(key, value)
    for key, value in existing.items()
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
  Relative ``context_dir_path`` values are resolved against ``app_dir_path``.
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

  # Resolve saved relative context paths against the (saved or CLI) app dir.
  if 'context_dir_path' in applied:
    resolved_context = resolve_context_dir_path(
      kwargs.get('app_dir_path'),
      kwargs.get('context_dir_path'),
    )
    kwargs['context_dir_path'] = resolved_context
    applied['context_dir_path'] = resolved_context

  return applied
