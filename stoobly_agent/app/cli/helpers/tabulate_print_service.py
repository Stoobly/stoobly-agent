import pdb

from tabulate import tabulate
from typing import List

from ..types.print_options import TabulatePrintOptions

def tabulate_print(records: List[dict], **kwargs: TabulatePrintOptions):
  show_header = kwargs.get('headers')
  filter = kwargs.get('filter') or []
  format = kwargs.get('format') or 'plain'
  select = kwargs.get('select') or []
  print_handler = kwargs.get('print_handler') or print

  headers = []
  rows = []
  for record in records:
    build_header = show_header and len(headers) == 0

    row = []
    for key, val in record.items():
      # --select is an explicit include list (overrides default filter excludes).
      if len(select) > 0:
        if key not in select:
          continue
      elif key in filter:
        continue

      if build_header:
        headers.append(key)

      row.append(val)

    rows.append(row)

  print_handler(tabulate(rows, headers=headers, tablefmt=format))