"""Inline snapshot YAML `body` helpers."""

import json
from typing import List, Optional, Tuple

from stoobly_agent.config.constants.custom_headers import BODY_REF

BODY_REF_HEADER_LOWER = BODY_REF.lower()

HeaderLines = List[bytes]


def encode_snapshot_body(body) -> Optional[bytes]:
  """
  Encode an optional YAML `body` field to raw HTTP body bytes.

  Supports str/bytes directly; dict/list via JSON (common when editors omit quotes).
  Returns None when body is absent.
  """
  if body is None:
    return None
  if isinstance(body, bytes):
    return body
  if isinstance(body, str):
    return body.encode('utf-8')
  if isinstance(body, (dict, list)):
    return json.dumps(body, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
  return str(body).encode('utf-8')


def drop_body_ref_headers(header_lines: HeaderLines) -> HeaderLines:
  """Remove X-Stoobly-Body-Ref so reconstitution cannot override an inline body."""
  return [
    line
    for line in header_lines
    if _header_name_lower(line) != BODY_REF_HEADER_LOWER
  ]


def set_or_add_content_length(header_lines: HeaderLines, length: int) -> HeaderLines:
  updated: HeaderLines = []
  found = False
  for line in header_lines:
    if _header_name_lower(line) == 'content-length':
      updated.append(f"Content-Length: {length}".encode())
      found = True
    else:
      updated.append(line)
  if not found:
    updated.append(f"Content-Length: {length}".encode())
  return updated


def apply_inline_body(header_lines: HeaderLines, body) -> Tuple[HeaderLines, bytes]:
  """
  Prefer YAML `body` over Body-Ref: strip Body-Ref, set Content-Length, return body bytes.

  Raises ValueError when body is set but cannot be encoded.
  """
  body_bytes = encode_snapshot_body(body)
  if body_bytes is None:
    raise ValueError('body is required')
  headers = drop_body_ref_headers(header_lines)
  headers = set_or_add_content_length(headers, len(body_bytes))
  return headers, body_bytes


def _header_name_lower(line: bytes) -> str:
  colon = line.find(b':')
  name = line if colon < 0 else line[:colon]
  return name.strip().decode('latin-1', errors='replace').lower()


__all__ = [
  'apply_inline_body',
  'drop_body_ref_headers',
  'encode_snapshot_body',
  'set_or_add_content_length',
]
