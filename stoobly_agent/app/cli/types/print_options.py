from typing import Callable, TypedDict, Union

class PrintOptions(TypedDict):
  filter: list
  preserve_types: bool
  print_handler: Union[Callable, None]
  select: list

class TabulatePrintOptions(PrintOptions):
  format: str
  headers: bool