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
  try:
    parsed = compile(query)
  except jmespath.exceptions.LexerError:
    # Keep the fallback for literal keys containing other special characters.
    parsed = jmespath.compile(f'"{query}"')
  return parsed.search(o, options=options)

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