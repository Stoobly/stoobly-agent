import hashlib
import itertools
import json
import logging
import re
import yaml

from dataclasses import dataclass, field
from functools import reduce
from jsonschema_path import SchemaPath
from typing import Callable, Dict, List, Tuple, Union
from urllib.parse import unquote, urlparse

logger = logging.getLogger(__name__)

from stoobly_agent.lib.api.interfaces.endpoints import (
  Alias,
  OpenApiEndpointShowResponse,
  RequestComponentName,
)
from stoobly_agent.lib.utils.python_to_ruby_type import convert_reverse

from .schema_builder import SchemaBuilder


HTTP_METHODS = ["get", "put", "post", "delete", "options", "head", "patch", "trace"]

_DEFAULT_PORTS = {'https': '443', 'http': '80'}

# Sentinel for the schema object at the root of a body/response or an `allOf` part.
# None cannot collide with an actual property name (which is always a string).
_ANONYMOUS = None

# https://swagger.io/docs/specification/data-models/data-types/
_OPENAPI_DEFAULT_TYPES = {
  'string': str,
  'number': float,
  'integer': int,
  'boolean': bool,
  'array': list,
  'object': dict,
}

# Keywords other than `properties` that describe what a schema contains
_CONTENT_KEYWORDS = ('allOf', 'anyOf', 'items', 'oneOf', 'patternProperties')


def _md5_hex(value: str) -> str:
  return hashlib.md5(value.encode('utf-8')).hexdigest()


def _read_value(value):
  return value.read_value() if hasattr(value, 'read_value') else value


# Headers are strings and only support the simple style: arrays become 'x,y'; objects become
# 'a,1,b,2', or 'a=1,b=2' when exploded. Nested values are written as JSON.
def _serialize_header_value(value, explode: bool) -> str:
  if isinstance(value, dict):
    separator = '=' if explode else ','
    return ','.join(f'{key}{separator}{_header_part(part)}' for key, part in value.items())

  if isinstance(value, list):
    return ','.join(_header_part(part) for part in value)

  return _header_part(value)


def _header_part(value) -> str:
  if isinstance(value, (dict, list)):
    return json.dumps(value, separators=(',', ':'), default=str)

  if isinstance(value, bool):
    return 'true' if value else 'false'

  if value is None:
    return ''

  return str(value)


def _resolve_port(parsed_url) -> str:
  if parsed_url.port is None:
    return _DEFAULT_PORTS.get(parsed_url.scheme, '-')
  return str(parsed_url.port)


def _first_oauth2_scheme(file_data: Dict):
  if 'components' not in file_data:
    return None
  components = file_data['components']

  if 'securitySchemes' not in components:
    return None

  for scheme in components['securitySchemes'].values():
    if scheme.get('type') == 'oauth2':
      return scheme

  return None


def _server_variable_values(variable) -> list:
  enum_list = variable.get('enum')
  if enum_list:
    return _read_value(enum_list)

  return [_read_value(variable.get('default'))]


def _substitute_variables(split_url: List[str], values: Dict[str, str]) -> str:
  return ''.join(values.get(part, part) for part in split_url)


# OpenAPI uses ~1 to escape '/' and ~0 to escape '~' in JSON pointers (RFC 6901)
def _unescape_json_pointer_token(token: str) -> str:
  return token.replace('~1', '/').replace('~0', '~')


def _split_path_pattern(path: str) -> Tuple[str, List[str]]:
  """
  Returns the match pattern and the segment names of ``path``, e.g.
  '/pets/{id}' -> ('/pets/%', ['', 'pets', ':id'])
  """
  pattern_parts = []
  segment_names = []

  for part in path.split('/'):
    if part.startswith('{') and part.endswith('}'):
      pattern_parts.append('%')
      segment_names.append(f":{part[1:-1]}")
    else:
      pattern_parts.append(part)
      segment_names.append(part)

  return '/'.join(pattern_parts), segment_names


def compute_openapi_service_id(hostname: str, port: str) -> str:
  """MD5 hex of ``{hostname}:{port}`` (hostname lowercased). Used by tests and callers."""
  hn = (hostname or "").lower()
  return _md5_hex(f"{hn}:{port}")


def compute_openapi_endpoint_id(service_id: str, match_pattern: str, method: str) -> str:
  """
  MD5 hex of ``service_id``, ``match_pattern``, and HTTP ``method`` (concatenated).

  ``method`` is included so operations that share the same ``match_pattern`` (e.g. GET vs POST)
  do not receive the same ``id``.
  """
  return _md5_hex(f"{service_id}{match_pattern or ''}{method}")


def _default_python_value(open_api_type: str):
  # Instantiate per call so mutable defaults (list, dict) are never shared
  return _OPENAPI_DEFAULT_TYPES.get(open_api_type, dict)()


# Generates the entire query string for a property
# Ex: Pets[*].name for property 'name' of a 'Pet' element in the 'Pets' array
# Ex: message.* for an additionalProperties value under 'message'
def _build_query(prefix: str, name: str | None) -> str:
  if name is _ANONYMOUS:
    return prefix
  if name.endswith('Element'):
    return f"{prefix}[*]"
  if name.endswith('AdditionalProperty'):
    return f"{prefix}.*" if prefix else '*'
  if prefix == '':
    return name
  return f"{prefix}.{name}"


def _make_param(name: str, value_key: str, value, required: bool, query: str, param_id: int, parent_id: int) -> dict:
  return {'name': name, value_key: value, 'required': required, 'query': query, 'id': param_id, 'parent_id': parent_id}


def _normalize_additional_properties(schema):
  """
  Returns True (allow any), False (forbid extras), or a schema object to walk.
  Omitted additionalProperties is treated as True (OpenAPI / JSON Schema default).
  """
  if not hasattr(schema, 'keys') or 'additionalProperties' not in schema.keys():
    return True

  return schema.get('additionalProperties')


def _allows_only_named_properties(schema: SchemaPath | dict) -> bool:
  """
  Whether an object is closed and only ``properties`` can declare its keys.

  Arrays ignore ``additionalProperties: false``. Next to a keyword that describes the
  contents another way (e.g. ``allOf``), it must not replace those contents.

  Args:
    schema: A dereferenced schema.

  Returns:
    True if any key missing from ``properties`` can be rejected.
  """
  if _normalize_additional_properties(schema) is not False:
    return False
  if schema.get('type') == 'array':
    return False

  return not any(keyword in schema.keys() for keyword in _CONTENT_KEYWORDS)


@dataclass
class _AllOfScope:
  """Required names and emitted properties for one composed object."""

  required_names: set[str]
  properties: list[dict] = field(default_factory=list)


class _SchemaParamWalker():
  """
  Flattens an OpenAPI schema into a list of literal params (``params``), one per named property.
  Params are listed parent first and get consecutive ids in that order.

  Required names are scoped to one object, including its allOf parts.
  """

  def __init__(self, dereference: Callable):
    self.params: List[dict] = []
    self._params_by_key: Dict[tuple, dict] = {}
    self._params_by_id: Dict[int, dict] = {}
    self._dereference = dereference
    self._last_id = 0
    self._active_schemas = set()

  def __upsert_param(
    self, name, value_key, value, required, query, param_id, parent_id,
    allows_additional_properties=None,
  ) -> dict:
    key = (parent_id, query, name)
    existing = self._params_by_key.get(key)
    if existing is not None:
      existing['required'] = existing['required'] or required
      if allows_additional_properties is False:
        existing['allows_additional_properties'] = False
      if value_key == 'value':
        if 'value' not in existing:
          existing.pop('values', None)
          existing['value'] = value
        elif (
          value == []
          and existing.get('value') == {}
          and not any(p['parent_id'] == existing['id'] for p in self.params)
        ):
          existing['value'] = []
      elif value_key == 'values':
        has_children = any(p['parent_id'] == existing['id'] for p in self.params)
        if 'values' not in existing and existing.get('value') == {} and not has_children:
          existing.pop('value', None)
          existing['values'] = value
        elif existing.get('values') == [{}] and value != [{}]:
          existing['values'] = value
      return existing

    param = _make_param(name, value_key, value, required, query, param_id, parent_id)
    if allows_additional_properties is False:
      param['allows_additional_properties'] = False
    self.params.append(param)
    self._params_by_key[key] = param
    self._params_by_id[param['id']] = param
    return param

  # Ids continue after the params collected so far, e.g. when walking several query params in a row
  def walk_root(self, name: str | None, schema, override_required=False):
    self._last_id = len(self.params)
    self.walk(name, schema, override_required=override_required)

  # `name` is the name of the schema object, i.e. the name of the body_param_name or response_param_name component
  # An anonymous schema (the root of a body/response, or an allOf part) adds no param of its own
  def walk(
    self, name: str | None, schema, parent_id=None, query_prefix='',
    override_required=False, all_of_scope: _AllOfScope | None = None,
  ) -> None:
    schema = self._dereference(schema)
    schema_key = id(_read_value(schema))
    if schema_key in self._active_schemas:
      self.__visit_recursive_reference(name, parent_id, query_prefix, override_required)
      return

    self._active_schemas.add(schema_key)
    try:
      if all_of_scope is not None:
        all_of_scope.required_names.update(self.__required_names(schema))
      self.__walk(
        name, schema, parent_id, query_prefix, override_required, all_of_scope,
      )
    finally:
      self._active_schemas.discard(schema_key)

  # A schema already being walked on this path is recursive. Claim the param for
  # this property so strict contract tests still see the key, add an open wildcard
  # below it so any keys under the recursive value match, and stop descending.
  def __visit_recursive_reference(self, name, parent_id, query_prefix, override_required):
    if name is _ANONYMOUS:
      return

    query = _build_query(query_prefix, name)
    existing = self._params_by_key.get((parent_id, query, name))
    node_id = existing['id'] if existing is not None else self.__claim_id()
    self.__upsert_param(name, 'value', {}, override_required, query, node_id, parent_id)
    wildcard_query = f"{query}.*"
    wildcard_existing = self._params_by_key.get((node_id, wildcard_query, 'AdditionalProperty'))
    wildcard_id = wildcard_existing['id'] if wildcard_existing is not None else self.__claim_id()
    self.__upsert_param('AdditionalProperty', 'value', None, False, wildcard_query, wildcard_id, node_id)

  def __walk(
    self, name: str | None, schema, parent_id, query_prefix: str,
    override_required: bool, all_of_scope: _AllOfScope | None,
  ) -> None:
    anonymous = name is _ANONYMOUS
    query = _build_query(query_prefix, name)

    if anonymous:
      node_id = None
      # The anonymous schema's children belong to the closest named ancestor
      # Ex: the properties of every allOf part are children of the schema declaring the allOf
      children_parent_id = parent_id
    elif (parent_id, query, name) in self._params_by_key:
      node_id = self._params_by_key[(parent_id, query, name)]['id']
      children_parent_id = node_id
    else:
      node_id = self.__claim_id()
      children_parent_id = node_id

    additional = _normalize_additional_properties(schema)
    has_additional_schema = additional is not True and additional is not False
    explicit_type = schema.get('type')
    # Explicit scalar types win over a leftover `items` key (invalid but common when editing specs)
    scalar_types = ('string', 'number', 'integer', 'boolean')

    # A closed object is walked even without properties, to preserve its closed constraint
    closed_object = _allows_only_named_properties(schema)

    # A schema is traversable if it has nested schema objects (including additionalProperties)
    traversable = (
      schema.get('properties') or schema.get('items') or schema.get('allOf')
      or has_additional_schema or closed_object
    )

    if explicit_type in scalar_types:
      self.__visit_leaf(name, schema, node_id, parent_id, query, override_required)
    elif not traversable:
      self.__visit_leaf(name, schema, node_id, parent_id, query, override_required)
    elif 'properties' in schema.keys() or has_additional_schema or closed_object:
      self.__visit_object(
        name, schema, node_id, parent_id, query, override_required, children_parent_id,
        all_of_scope,
      )
    elif explicit_type == 'array' or ('items' in schema.keys() and 'allOf' not in schema.keys()):
      self.__visit_array(name, schema, node_id, parent_id, query, override_required)
    elif 'allOf' in schema.keys():
      self.__visit_all_of(
        name, schema, node_id, parent_id, query, override_required, children_parent_id,
        all_of_scope,
      )

  # Every named schema takes an id, even if it ends up adding no param
  def __claim_id(self) -> int:
    self._last_id += 1
    return self._last_id

  def __required_names(self, schema: SchemaPath | dict) -> set[str]:
    """Return the required property names declared directly by this schema."""
    names = _read_value(schema.get('required'))
    if not isinstance(names, list):
      return set()
    return {name for name in names if isinstance(name, str)}

  # Ex: {'name': {'type': 'string', 'description': 'Name of pet', 'Example': 'Buddy'}}
  def __visit_leaf(self, name, schema, node_id, parent_id, query, override_required):
    if name is _ANONYMOUS:
      explicit_type = schema.get('type')
      existing = self._params_by_id.get(parent_id)
      if explicit_type in ('string', 'number', 'integer', 'boolean') and existing is not None:
        has_children = any(p['parent_id'] == existing['id'] for p in self.params)
        if 'values' not in existing and existing.get('value') == {} and not has_children:
          existing.pop('value', None)
          existing['values'] = [_default_python_value(explicit_type)]
      return

    default_value = _default_python_value(schema.get('type', 'object'))
    self.__upsert_param(name, 'values', [default_value], override_required, query, node_id, parent_id)

  # Ex: {'tmp': {'type': 'object', 'required': ['name'], 'properties': {'name': {'type': 'string'}, 'tag': {'type': 'string'}}}}
  def __visit_object(
    self, name, schema, node_id, parent_id, query, override_required,
    children_parent_id, all_of_scope: _AllOfScope | None,
  ) -> None:
    required_names = (
      all_of_scope.required_names
      if all_of_scope is not None else self.__required_names(schema)
    )
    additional = _normalize_additional_properties(schema)

    if name is not _ANONYMOUS:
      self.__upsert_param(
        name, 'value', {}, override_required, query, node_id, parent_id,
        allows_additional_properties=False if additional is False else None,
      )

    properties = schema.get('properties')
    if properties:
      for property_key, property_value in properties.items():
        self.walk(
          property_key, property_value, children_parent_id, query,
          override_required=property_key in required_names,
        )
        param = self._params_by_key.get(
          (children_parent_id, _build_query(query, property_key), property_key)
        )
        if all_of_scope is not None and param is not None:
          all_of_scope.properties.append(param)

    if additional is not True and additional is not False:
      # Model additionalProperties values as a wildcard child (query suffix .*)
      self.walk('AdditionalProperty', additional, children_parent_id, query, False)

  # Ex: {'tmp': {'type': 'array', 'items': {'$ref': '#/components/schemas/NewPet'}}}
  def __visit_array(self, name, schema, node_id, parent_id, query, override_required):
    element_name = 'Element'
    if name is not _ANONYMOUS:
      self.__upsert_param(name, 'value', [], override_required, query, node_id, parent_id)
      element_name = f"{name}Element"
      parent_id = node_id
    else:
      existing = self._params_by_id.get(parent_id)
      if existing is not None:
        has_children = any(p['parent_id'] == existing['id'] for p in self.params)
        if 'values' not in existing and existing.get('value') == {} and not has_children:
          existing['value'] = []
        element_name = f"{existing['name']}Element"

    for items in self.__array_items(schema):
      self.walk(element_name, items, parent_id, query)

  def __array_items(self, schema: SchemaPath | dict) -> list:
    """Return the array's own items, or else those declared by its allOf parts."""
    schema = self._dereference(schema)
    if 'items' in schema.keys():
      return [schema['items']]
    return [
      items for part in schema.get('allOf') or []
      for items in self.__array_items(part)
    ]

  # Ex: {'Element': {'type': 'object', 'allOf': [{'$ref': '#/components/schemas/NewPet'}, {'type': 'object', 'required': ['id'], 'properties': {'id': {'type': 'integer', 'format': 'int64'}}}]}}
  def __visit_all_of(
    self, name, schema, node_id, parent_id, query, override_required,
    children_parent_id, all_of_scope: _AllOfScope | None,
  ) -> None:
    if name is not _ANONYMOUS:
      self.__upsert_param(name, 'value', {}, override_required, query, node_id, parent_id)

    owns_scope = all_of_scope is None
    if all_of_scope is None:
      all_of_scope = _AllOfScope(self.__required_names(schema))
    for part in schema.get('allOf'):
      self.walk(
        _ANONYMOUS, part, children_parent_id, query, all_of_scope=all_of_scope,
      )

    if owns_scope:
      # Later branches can require properties already emitted by earlier branches.
      for param in all_of_scope.properties:
        param['required'] = param['name'] in all_of_scope.required_names


class _CircularReferenceError(ValueError):
  """A local reference chain loops without reaching a concrete definition."""


def _local_reference_error(spec: Dict, reference: str) -> ValueError | None:
  """Return an error naming the first invalid segment of a local pointer."""
  current = spec
  # The loader decodes the whole fragment before splitting it.
  for token in unquote(reference[2:]).split('/'):
    key = _unescape_json_pointer_token(token)
    try:
      if isinstance(current, dict):
        current = current[key]
      elif isinstance(current, list):
        current = current[int(key)]
      else:
        raise TypeError
    except (KeyError, IndexError, TypeError, ValueError):
      return ValueError(f'Could not resolve reference path "{reference}" at "{key}"')
  return None


def _find_invalid_local_reference(spec: Dict) -> Union[ValueError, None]:
  """
  Find an invalid non-component local reference in a spec that failed to load.

  Args:
    spec: The parsed OpenAPI specification.

  Returns:
    An error describing the invalid reference, or None if no such reference is found.
  """
  pending = [spec]
  seen = set()
  checked = set()
  while pending:
    node = pending.pop()
    if not isinstance(node, (dict, list)) or id(node) in seen:
      continue
    seen.add(id(node))

    if isinstance(node, list):
      pending.extend(reversed(node))
      continue

    reference = node.get('$ref')
    if (isinstance(reference, str) and reference.startswith('#/')
        and not reference.startswith('#/components') and reference not in checked):
      checked.add(reference)
      error = _local_reference_error(spec, reference)
      if error is not None:
        return error

    pending.extend(reversed(list(node.values())))
  return None


class OpenApiEndpointAdapter():
  def __init__(self, strict_refs=False):
    """
    Initialize the OpenAPI Endpoint Adapter.
    
    Args:
      strict_refs: If True, raise errors for unsupported references.
                   If False, log warnings and return placeholder objects.
    """
    self.spec = None
    self.components = None
    self.strict_refs = strict_refs

  def adapt_from_file(self, file_path) -> List[OpenApiEndpointShowResponse]:
    """
    Convert an OpenAPI specification file into endpoints.

    Args:
      file_path: Path to the YAML or JSON specification.

    Returns:
      The endpoints described by the specification.

    Raises:
      ValueError: If a local reference cannot be resolved. The error names the
        reference and the path segment at which resolution failed.
    """
    from openapi_core import OpenAPI
    from referencing.exceptions import PointerToNowhere

    with open(file_path, "r") as stream:
      file_data: Dict = yaml.safe_load(stream)

      if not file_data:
        return []

      if 'info' not in file_data:
        self.__add_info(file_data)

      self.__ensure_oauth2_scopes(file_data)

    try:
      try:
        spec = OpenAPI.from_dict(file_data).spec
      except (KeyError, IndexError, TypeError, ValueError) as error:
        # Some invalid array indices and scalar traversals lack pointer metadata.
        reference_error = _find_invalid_local_reference(file_data)
        if reference_error is not None:
          raise reference_error from error
        raise

      return self.adapt(spec)
    except RecursionError:
      self.__check_reference_cycles(file_data)
      raise
    except PointerToNowhere as error:
      # Request body schemas can be resolved lazily during adaptation.
      if error.resource.contents is file_data and error.ref.startswith('/'):
        reference_error = _local_reference_error(file_data, '#' + error.ref)
        if reference_error is not None:
          raise reference_error from None
      raise

  def adapt(self, spec: SchemaPath) -> List[OpenApiEndpointShowResponse]:
    self.spec = spec  # Store spec for use in __dereference
    self.components = spec.get("components", {})
    paths = spec['paths']
    endpoints = []

    for server in self.__evaluate_servers(spec.get("servers")):
      parsed_url = urlparse(server["url"])

      for path_name, path in paths.items():
        for http_method in HTTP_METHODS:
          if http_method not in path:
            continue

          endpoints.append(self.__build_endpoint(parsed_url, path_name, http_method, path[http_method], path))

    return endpoints

  def __build_endpoint(self, parsed_url, path_name: str, http_method: str, operation, path_item) -> OpenApiEndpointShowResponse:
    endpoint: OpenApiEndpointShowResponse = {}
    endpoint['method'] = http_method.upper()

    self.__apply_location(endpoint, parsed_url, path_name)
    self.__apply_parameters(endpoint, self.__merge_parameters(path_item.get("parameters", []), operation.get("parameters", [])))

    # TODO: nested servers

    self.__apply_request_body(endpoint, operation)

    # Responses -> construct lists of response header and response param name resources
    self.__parse_responses(endpoint, operation.get('responses', {}))

    return endpoint

  # Sets everything derived from the server url and path: host, port, path, ids
  def __apply_location(self, endpoint: OpenApiEndpointShowResponse, parsed_url, path_name: str):
    endpoint['host'] = '-' if parsed_url.netloc == '' else parsed_url.netloc

    joined_path = self.__urljoin(parsed_url.path, path_name)
    match_pattern, segment_names = _split_path_pattern(joined_path)
    endpoint['match_pattern'] = match_pattern
    endpoint['path'] = joined_path

    endpoint['path_segment_names'] = [
      {'name': name, 'type': 'alias' if name.startswith(':') else 'static'}
      for name in segment_names if name != ''
    ]

    endpoint['port'] = _resolve_port(parsed_url)
    endpoint['service_id'] = compute_openapi_service_id(parsed_url.hostname, endpoint['port'])
    endpoint['id'] = compute_openapi_endpoint_id(endpoint['service_id'], endpoint['match_pattern'], endpoint['method'])

  # Parameters declared on the path item apply to all of its operations,
  # unless the operation declares a parameter with the same name and location
  def __merge_parameters(self, path_item_parameters, operation_parameters) -> list:
    operation_parameters = self.__dedupe_parameters(operation_parameters)
    overridden = {self.__parameter_key(parameter) for parameter in operation_parameters}
    inherited = [
      parameter
      for parameter in self.__dedupe_parameters(path_item_parameters)
      if self.__parameter_key(parameter) not in overridden
    ]

    return inherited + operation_parameters

  # A plain-dict spec can declare the same name and location twice; keep the first
  def __dedupe_parameters(self, parameters) -> list:
    deduped = []
    seen = set()

    for parameter in parameters:
      key = self.__parameter_key(parameter)
      if key in seen:
        continue
      seen.add(key)
      deduped.append(parameter)

    return deduped

  def __parameter_key(self, parameter: Union[Dict, SchemaPath]) -> Tuple[str, str]:
    """Compare header names case-insensitively without changing their spelling."""
    parameter = self.__deref(parameter)
    name, location = parameter['name'], parameter['in']
    if location == 'header':
      name = name.lower()
    return (name, location)

  def __apply_parameters(self, endpoint: OpenApiEndpointShowResponse, parameters):
    query_parameters = []

    for parameter in parameters:
      parameter = self.__deref(parameter)

      if parameter['in'] == 'query':
        query_parameters.append(parameter)
      elif parameter['in'] == 'header':
        self.__add_header_param(endpoint, parameter)
      elif parameter['in'] == 'path':
        self.__add_path_alias(endpoint, parameter)

    self.__add_query_params(endpoint, query_parameters)

  # All query params of an endpoint are extracted together so their IDs are consecutive.
  def __add_query_params(self, endpoint: OpenApiEndpointShowResponse, parameters: list):
    if not parameters:
      return

    walker = _SchemaParamWalker(self.__deref)
    endpoint['query_param_names'] = []

    for parameter in parameters:
      walker.walk_root(parameter['name'], parameter.get('schema', {}), bool(parameter.get('required')))

    self.__convert_literal_component_param(endpoint, walker.params, 'query_param_name')

  def __add_header_param(self, endpoint: OpenApiEndpointShowResponse, parameter):
    header_names = endpoint.setdefault('header_names', [])

    header: RequestComponentName = {}
    header['name'] = parameter['name']
    header['values'] = self.__extract_examples(parameter)
    header['is_required'] = bool(parameter.get('required'))
    header['is_deterministic'] = True
    header['id'] = len(header_names) + 1

    header_names.append(header)

  def __add_path_alias(self, endpoint: OpenApiEndpointShowResponse, parameter):
    aliases = endpoint.setdefault('aliases', [])

    if any('{' + parameter['name'] + '}' == alias['name'] for alias in aliases):
      return

    alias: Alias = {}
    alias['id'] = len(aliases) + 1
    alias['name'] = '{' + parameter['name'] + '}'

    aliases.append(alias)

  def __apply_request_body(self, endpoint: OpenApiEndpointShowResponse, operation):
    request_body = operation.get("requestBody", {})
    literal_params = self.__extract_content_params(request_body.get("content", {}))
    self.__convert_literal_component_param(endpoint, literal_params, 'body_param_name')

  # Returns the literal params of the first media type's schema
  def __extract_content_params(self, content) -> list:
    walker = _SchemaParamWalker(self.__deref)

    # Only support first media type
    for _, media_type in content.items():
      schema = media_type.get('schema')
      if schema:
        walker.walk_root(_ANONYMOUS, schema)
      break

    return walker.params

  def __add_info(self, file_data: Dict):
    file_data['info'] = {
      'version': '0.0.1',
      'title': ''
    }

  # The clientCredentials flow requires scopes, so default them to empty when missing
  def __ensure_oauth2_scopes(self, file_data: Dict):
    oauth2_scheme = _first_oauth2_scheme(file_data)
    if not oauth2_scheme:
      return

    flows = oauth2_scheme.get('flows')
    client_credentials = flows.get('clientCredentials') if flows else None

    if client_credentials and client_credentials.get('scopes') is None:
      client_credentials['scopes'] = {}

  # Returns the node's referenced schema, if it is a $ref
  def __deref(self, node):
    if '$ref' in node.keys():
      return self.__dereference(self.components, node.get('$ref'), self.spec)

    return node

  def __check_reference_cycles(self, spec: dict) -> None:
    """Diagnose local reference cycles after file validation overflows."""
    pending = [spec]
    visited = set()
    while pending:
      node = pending.pop()
      if not isinstance(node, (dict, list)) or id(node) in visited:
        continue
      visited.add(id(node))
      if isinstance(node, list):
        pending.extend(node)
        continue
      pending.extend(node.values())
      ref = node.get('$ref')
      if isinstance(ref, str) and ref.startswith('#/'):
        try:
          self.__dereference(spec.get('components', {}), ref, spec)
        except _CircularReferenceError as error:
          raise error from None
        except (ValueError, IndexError, TypeError, AttributeError):
          # A malformed pointer does not explain a recursion error.
          continue

  def __dereference(self, components: SchemaPath, reference: str, spec: SchemaPath = None):
    # Track only this chain: recursive schemas can revisit a concrete object.
    seen = {}
    while reference.startswith('#'):
      if reference in seen:
        cycle = list(seen)[seen[reference]:] + [reference]
        raise _CircularReferenceError('Circular reference: ' + ' -> '.join(cycle))
      seen[reference] = len(seen)
      if reference.startswith('#/components'):
        target = self.__resolve_component(components, reference, spec)
      else:
        target = self.__resolve_json_pointer(reference, spec)
      if not isinstance(target, (dict, SchemaPath)) or '$ref' not in target.keys():
        return target
      reference = target.get('$ref')

    return self.__resolve_external(reference)

  # External reference (e.g., 'external-file.yaml#/components/schemas/Pet')
  def __resolve_external(self, reference: str):
    if self.strict_refs:
      raise ValueError(f'External references are not supported yet: {reference}')

    # Log warning and return a placeholder object
    logger.warning(f'External reference "{reference}" cannot be resolved. Using placeholder object.')
    # Return a generic object schema as fallback
    return {
      'type': 'object',
      'description': f'External reference: {reference}',
      'x-external-ref': reference
    }

  # Component reference: #/components/schemas/Pet
  def __resolve_component(self, components: SchemaPath, reference: str, spec: SchemaPath = None):
    ref_split = reference.split('#/components/')
    component_data = unquote(ref_split[1]).split('/')
    component_type = component_data[0]
    component_name = component_data[1]
    component = components.get(component_type, {})

    # Example: {'type': 'object', 'required': ['name'], 'properties': {'name': {'type': 'string'}, 'tag': {'type': 'string'}}}
    body_spec = component.get(component_name)
    if body_spec is None:
      raise ValueError(f'Component "{component_name}" not found in "{component_type}"')

    if len(component_data) > 2:
      return self.__resolve_json_pointer(reference, spec)

    return body_spec

  # Non-component reference: #/paths/~1users/get/parameters/0
  def __resolve_json_pointer(self, reference: str, spec: SchemaPath = None):
    if spec is None:
      raise ValueError(f'Non-component reference requires spec parameter: {reference}')

    # The fragment is percent-encoded before JSON Pointer unescaping (RFC 6901)
    path_parts = unquote(reference[1:]).split('/')[1:]  # Skip empty string from leading '/'

    current = spec
    for i, part in enumerate(path_parts):
      unescaped_part = _unescape_json_pointer_token(part)

      # JSON pointers address objects and arrays, not characters in a string.
      if isinstance(current, (str, bytes)):
        raise ValueError(f'Could not resolve reference path "{reference}" at "{unescaped_part}"')

      # Try to navigate
      if hasattr(current, 'get'):
        # SchemaPath objects use .get() method
        current = current.get(unescaped_part)
      elif hasattr(current, '__getitem__'):
        try:
          # Try as integer index for arrays
          if unescaped_part.isdigit():
            current = current[int(unescaped_part)]
          else:
            current = current[unescaped_part]
        except (KeyError, IndexError, TypeError, ValueError):
          raise ValueError(f'Could not resolve reference path "{reference}" at "{unescaped_part}"')
      else:
        raise ValueError(f'Could not navigate reference "{reference}" at "{unescaped_part}"')
      
      # Check if resolution failed
      if current is None:
        # Provide better error message
        resolved_path = '/'.join(path_parts[:i+1])
        raise ValueError(f'Could not resolve reference path "{reference}" - path "{resolved_path}" not found')
    
    return current

  def __convert_literal_component_param(self, endpoint: OpenApiEndpointShowResponse,
      literal_component_params: Union[dict, list], component_name: str) -> None:

    if not literal_component_params:
      return

    builder = SchemaBuilder(endpoint['id'], component_name)
    built_params = builder.build(literal_component_params)

    built_params_list = list(built_params)
    for param in built_params_list:
      if param.get('is_required', False):
        inferred_type = param['inferred_type']
        default_python_type = convert_reverse(inferred_type)

        if not param.get('values'):
          param['values'] = []
        param['values'].append(default_python_type)
      else:
        param['is_required'] = False

    if not endpoint.get(component_name + 's'):
      endpoint[component_name + 's'] = built_params_list
    else:
      endpoint[component_name + 's'].extend(built_params_list)

  # urllib.parse.urljoin() doesn't work for some of our edge cases
  # and results in missing path components so use the custom __urljoin
  # https://stackoverflow.com/a/58037371
  def __join_slash(self, a: str, b: str):
    return a.rstrip('/') + '/' + b.lstrip('/')

  def __urljoin(self, *args: str):
    return reduce(self.__join_slash, args) if args else ''

  def __evaluate_servers(self, servers: SchemaPath) -> List[dict]:
    if not servers:
      return [{'url': '/'}]

    result = []

    for server in servers:
      original_url = server["url"]

      variables = server.get("variables", {})
      if not variables:
        result.append({'url': original_url})
        continue

      # Splitting on the braces leaves the variable names at the odd positions
      split_url = re.split('{|}', original_url)
      var_to_possible_vals = {
        part: _server_variable_values(variables[part]) for part in split_url if part in variables.keys()
      }

      # One url per combination of the variables' possible values
      for permutation in itertools.product(*var_to_possible_vals.values()):
        values = dict(zip(var_to_possible_vals.keys(), permutation))
        result.append({'url': _substitute_variables(split_url, values)})
    
    return result

  def __parse_responses(self, endpoint: OpenApiEndpointShowResponse, responses: SchemaPath):
    for response_code, response_definition in responses.items():
      # Only support status code 200 for now
      if response_code != '200':
        continue

      # Construct response param name components
      literal_params = self.__extract_content_params(response_definition.get('content', {}))
      self.__convert_literal_component_param(endpoint, literal_params, 'response_param_name')

      # Construct response header name components
      response_headers = response_definition.get('headers', {})
      for header_name, header_definition in response_headers.items():
        endpoint.setdefault('response_header_names', []).append(
          self.__build_response_header(header_name, header_definition)
        )

  def __build_response_header(self, header_name: str, header_definition) -> RequestComponentName:
    response_header_name: RequestComponentName = {}
    response_header_name['name'] = header_name

    header_definition = self.__deref(header_definition)

    response_header_name['is_required'] = bool(header_definition.get('required'))
    response_header_name['is_deterministic'] = True
    response_header_name['values'] = self.__extract_examples(header_definition)

    return response_header_name

  def __extract_examples(self, definition: dict):
    values = []
    explode = bool(_read_value(definition.get('explode', False)))

    if 'example' in definition:
      values = [_read_value(definition['example'])]

    examples = definition.get('examples', {})
    if examples:
      # Spec files load as SchemaPath, which has items() but no values()
      for _, example in examples.items():
        example = self.__deref(example)
        if 'value' in example:
          values.append(_read_value(example['value']))

    return [_serialize_header_value(value, explode) for value in values]
