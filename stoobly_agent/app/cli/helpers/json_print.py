import json
import pdb

from typing import List

from ..types.print_options import PrintOptions

def json_print(records: List[dict], **kwargs: PrintOptions):
  filter = kwargs.get('filter') or []
  print_handler = kwargs.get('print_handler') or print
  select = kwargs.get('select') or []
  # Keep native JSON types (e.g. ints) instead of stringifying every value.
  preserve_types = kwargs.get('preserve_types') or False

  rows = []
  for record in records:
    row = {}
    for key, val in record.items():
      # --select is an explicit include list (overrides default filter excludes).
      if len(select) > 0:
        if key not in select:
          continue
      elif key in filter:
        continue

      row[key] = val if preserve_types or val is None else str(val)
    
    rows.append(row)

  print_handler(json.dumps(rows, indent=2))