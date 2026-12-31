import json

from collections.abc import Mapping
from typing import Callable, TypedDict, Union

import jmespath
from jmespath.lexer import Lexer

from stoobly_agent.lib.logger import Logger

from .visitor import TreeInterpreter, Visitor

LOG_ID = 'JmesPath'

# Monkey patch jmespath with replacement functionality
jmespath.parser.visitor.Vistor = Visitor
jmespath.parser.visitor.TreeInterpreter = TreeInterpreter

class Options(TypedDict):
  handle_after_replace: Callable
  handle_replace: Callable
  replacement_number: int

def search(query: str, o: Union[dict, list], options: Options = {}):
  """Search or replace the values that a query matches.

  A query such as `user.api-key` can be a path or the exact name of a key. Both
  readings are applied, so replacements never skip a key named exactly like the query.

  Args:
    query: JMESPath expression or literal key.
    o: Object to search. Replacements modify it in place.
    options: Replacement options.

  Returns:
    The value at the path, otherwise the value of the literal key.

  Raises:
    JMESPathError: When reading, if the query is not a valid path and there is no
      key with that name. Replacements log a warning instead.
  """
  literal = jmespath.compile(json.dumps(query))
  has_literal_key = isinstance(o, Mapping) and query in o
  is_replace = bool(options)

  try:
    path = compile(query)
  except jmespath.exceptions.LexerError:
    # Not readable as a path at all, so it can only be a literal key.
    return literal.search(o, options=options)
  except jmespath.exceptions.ParseError as e:
    path, error = None, e
  else:
    error = None
    if path.parsed == literal.parsed:
      return literal.search(o, options=options)

  # Headers and query params can't nest, so a dashed name is always a literal key.
  is_flat = isinstance(o, Mapping) and not isinstance(o, dict)
  if is_flat and _quote_dashed_keys(query) != query:
    return literal.search(o, options=options)

  value = None
  replaced = 0

  def handle_after_replace(name, current_value, i):
    nonlocal replaced
    replaced += 1
    if options.get('handle_after_replace'):
      options['handle_after_replace'](name, current_value, i)

  if path:
    try:
      # Read first, so a path that fails halfway leaves the object unchanged.
      value = path.search(o)
    except (jmespath.exceptions.JMESPathError, TypeError, ValueError) as e:
      # Names such as `price(usd-cents)` parse, but fail when evaluated.
      error = e
    else:
      if is_replace:
        # Outside the try, so errors raised by the handlers are not hidden.
        path_options = {**options, 'handle_after_replace': handle_after_replace}
        value = path.search(o, options=path_options)

  if has_literal_key:
    if is_replace:
      # Continue the count, handlers use it to look up earlier replacements.
      options = {**options, 'replacement_number': replaced}
    literal_value = literal.search(o, options=options)
    return literal_value if value is None else value

  if error:
    if not is_replace:
      raise error
    Logger.instance(LOG_ID).warning(
      f"{query} can't be used for rewriting and no key has that name, skipping"
    )
  return value

def compile(expression: str):
  if '-' in expression:
    expression = _quote_dashed_keys(expression)
  return jmespath.compile(expression)

def _quote_dashed_keys(expression: str) -> str:
  """Quote dashed identifiers without changing literals or negative indices."""
  lexer = Lexer()
  # Extend only this lexer, leaving the library's parser unchanged.
  lexer.VALID_IDENTIFIER = lexer.VALID_IDENTIFIER | {'-'}
  parts = []
  start = 0
  for token in lexer.tokenize(expression):
    if token['type'] == 'unquoted_identifier' and '-' in token['value']:
      parts.append(expression[start:token['start']])
      parts.append(f'"{token["value"]}"')
      start = token['end']
  parts.append(expression[start:])
  return ''.join(parts)

def flatten(value, query: str) -> list:
  array_count = query.count('[*]')

  if array_count == 0 or not isinstance(value, list):
    return [value]
  else:
    return __flatten(value, array_count)

def __flatten(ar, depth, cur_depth = 0):
  if cur_depth == depth:
    return ar

  next_ar = []
  for el in ar:
    if cur_depth == depth - 1:
      next_ar.append(el)
    else:
      if isinstance(el, list):
        next_ar.append(el)
  
  return __flatten(next_ar, depth, cur_depth + 1)