from typing import Callable

from stoobly_agent.app.models.types import OPENAPI_FORMAT
from stoobly_agent.lib.api.interfaces.endpoints import EndpointShowResponse

from .openapi_endpoint_adapter import OpenApiEndpointAdapter


class EndpointsContext:
  """Base context providing endpoint list, handler, and OpenAPI source loading."""

  def __init__(self):
    self.endpoints = []
    self.endpoint_handlers = []

  def with_endpoint_handler(self, handler: Callable[[EndpointShowResponse], None]):
    self.endpoint_handlers.append(handler)
    return self

  def with_source(self, path: str, format: str):
    """Load endpoints from a source file when the format is OpenAPI.

    Args:
      path: Path to the source specification file.
      format: Specification format identifier.

    Returns:
      The context instance for method chaining.
    """
    if format == OPENAPI_FORMAT:
      endpoint_adapter = OpenApiEndpointAdapter()
      self.endpoints += endpoint_adapter.adapt_from_file(path)

    return self
