from typing import List

from stoobly_agent.app.models.types import OPENAPI_FORMAT

from .openapi_endpoint_adapter import OpenApiEndpointAdapter


class EndpointsSourceMixin:
  """Mixin providing OpenAPI source loading for endpoint contexts."""

  endpoints: List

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
