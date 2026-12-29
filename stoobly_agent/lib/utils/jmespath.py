import json

from collections.abc import Mapping
from typing import Callable, TypedDict, Union

import jmespath
from jmespath.lexer import Lexer

from .visitor import TreeInterpreter, Visitor

# Monkey patch jmespath with replacement functionality
jmespath.parser.visitor.Vistor = Visitor
jmespath.parser.visitor.TreeInterpreter = TreeInterpreter

class Options(TypedDict):
  handle_after_replace: Callable
  handle_replace: Callable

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
  """
  literal = jmespath.compile(json.dumps(query))
  try:
    path = compile(query)
  except jmespath.exceptions.ParseError:
    return literal.search(o, options=options)

  if path.parsed == literal.parsed:
    return literal.search(o, options=options)

  # Headers and query params can't nest, so a dashed name is always a literal key.
  is_flat = isinstance(o, Mapping) and not isinstance(o, dict)
  if is_flat and _quote_dashed_keys(query) != query:
    return literal.search(o, options=options)

  has_literal_key = isinstance(o, Mapping) and query in o
  value = path.search(o, options=options)
  if has_literal_key:
    literal_value = literal.search(o, options=options)
    if value is None:
      return literal_value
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