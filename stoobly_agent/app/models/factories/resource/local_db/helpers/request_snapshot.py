import glob
import os
import re
import shutil
from typing import Iterable, List, Optional, Set, Tuple, Union
from urllib.parse import urlparse

import yaml

from stoobly_agent.app.models.adapters.orm import JoinedRequestStringAdapter
from stoobly_agent.app.models.adapters.raw_joined import SnapshotEntryAdapter
from stoobly_agent.app.models.adapters.snapshot import SnapshotAdapterFactory
from stoobly_agent.app.models.adapters.snapshot.yaml_dump import dump_snapshot_yaml
from stoobly_agent.config.constants.custom_headers import BODY_REF, CHUNK_REF, HEADER_REF
from stoobly_agent.config.data_dir import DataDir
from stoobly_agent.lib.logger import Logger
from stoobly_agent.lib.orm.request import Request

from .body_ref import bodies_dir_path, is_body_ref, resolve_body_path
from .chunk_ref import chunks_dir_path, is_chunk_ref, resolve_chunk_path, write_chunks
from .header_ref import headers_dir_path, is_header_ref, resolve_header_path
from .snapshot import Snapshot
from .snapshot_format import (
  FORMAT_V1,
  FORMAT_V2,
  REQUEST_FILE_EXTENSION,
  UUID_RE,
  resolve_write_format,
)
from .snapshot_types import RequestSnapshotOptions

LOG_ID = 'RequestSnapshot'
# Single path-component slug: no separators/whitespace; dots allowed mid-slug only
SAFE_SLUG_RE = re.compile(r'[^A-Za-z0-9._-]+')


class MalformedRequestSnapshotError(ValueError):
  """Raised when a request snapshot file exists but cannot be parsed."""

  def __init__(self, path: str, reason: str):
    self.path = path
    self.reason = reason
    super().__init__(f"Malformed request snapshot ({reason}): {path}")


class RequestSnapshot(Snapshot):
  """Base request snapshot. Prefer create(), from_path(), or V1/V2 subclasses."""

  FORMAT = None

  @staticmethod
  def _header_items(headers) -> List[tuple]:
    """Yield (name, value) from a header string block or legacy dict.

    Dict values that are lists (e.g. repeated X-Stoobly-Chunk-Ref) expand to
    one (name, item) pair each so multi-value headers stay ordered.
    """
    if isinstance(headers, dict):
      items = []
      for name, value in headers.items():
        if isinstance(value, list):
          for item in value:
            items.append((name, item))
        else:
          items.append((name, value))
      return items
    if isinstance(headers, str):
      items = []
      for line in headers.splitlines():
        if ':' not in line:
          continue
        name, _, value = line.partition(':')
        items.append((name.strip(), value.strip()))
      return items
    return []

  @staticmethod
  def entry_ref_paths(entry: dict) -> List[str]:
    """Collect relative body/header refs from an entry's request/response headers."""
    refs: List[str] = []
    if not isinstance(entry, dict):
      return refs

    for headers in (entry.get('headers'), (entry.get('response') or {}).get('headers')):
      for name, value in RequestSnapshot._header_items(headers):
        lower = str(name).lower()
        if lower in (BODY_REF.lower(), HEADER_REF.lower(), CHUNK_REF.lower()) and value:
          refs.append(str(value).strip())
    return refs

  def __init__(self, uuid: str, data_dir: DataDir = None, slug: str = None):
    parsed_uuid, parsed_slug = self._parse_request_ref(uuid, slug)
    super().__init__(parsed_uuid, data_dir)

    self._requests_dir_path = self.data_dir.snapshots_requests_dir_path
    # Sanitize history/YAML/constructor slugs before any path join
    self._slug = RequestSnapshotV2.sanitize_request_slug(parsed_slug) if parsed_slug else None
    self._backup = None
    self._resolved_path = None
    self._entry = None

  @staticmethod
  def _strip_request_filename_ext(filename: str) -> str:
    for ext in (REQUEST_FILE_EXTENSION, '.yml'):
      if filename.endswith(ext):
        return filename[:-len(ext)]
    return filename

  @staticmethod
  def _parse_request_ref(uuid: str, slug: str = None):
    """Parse history-style refs: slug/<uuid> or slug/<uuid>.yaml."""
    parsed_slug = slug
    parsed_uuid = uuid
    if uuid and '/' in uuid:
      parsed_slug, rest = uuid.rsplit('/', 1)
      rest = RequestSnapshot._strip_request_filename_ext(rest)
      parsed_uuid = rest
      parsed_slug = parsed_slug or slug
    return parsed_uuid, parsed_slug

  @staticmethod
  def _v2_file_path(requests_dir: str, slug: str, uuid: str) -> str:
    """Join requests_dir/slug/uuid.yaml with a sanitized single-component slug."""
    safe_slug = RequestSnapshotV2.sanitize_request_slug(slug)
    return os.path.join(requests_dir, safe_slug, f"{uuid}{REQUEST_FILE_EXTENSION}")

  @staticmethod
  def _detect_request_format(uuid: str, data_dir: DataDir, slug: str = None) -> int:
    requests_dir = data_dir.snapshots_requests_dir_path

    if slug:
      candidate = RequestSnapshot._v2_file_path(requests_dir, slug, uuid)
      if os.path.exists(candidate):
        return FORMAT_V2

    # Reject glob metacharacters / non-UUIDs before interpolating into glob.glob
    if not uuid or not UUID_RE.match(str(uuid)):
      return resolve_write_format(data_dir)

    pattern = os.path.join(requests_dir, '*', f"{uuid}{REQUEST_FILE_EXTENSION}")
    if glob.glob(pattern):
      return FORMAT_V2

    v1_path = os.path.join(requests_dir, uuid[0:2], uuid)
    if os.path.exists(v1_path):
      return FORMAT_V1

    return resolve_write_format(data_dir)

  @classmethod
  def create(
    cls,
    uuid: str,
    data_dir: DataDir = None,
    slug: str = None,
    format: int = None,
  ) -> 'RequestSnapshot':
    data_dir = data_dir or DataDir.instance()
    parsed_uuid, parsed_slug = cls._parse_request_ref(uuid, slug)

    if format is None:
      if parsed_slug:
        format = FORMAT_V2
      else:
        format = cls._detect_request_format(parsed_uuid, data_dir, parsed_slug)

    if format == FORMAT_V2:
      return RequestSnapshotV2(parsed_uuid, data_dir, slug=parsed_slug)
    return RequestSnapshotV1(parsed_uuid, data_dir)

  @classmethod
  def from_path(
    cls,
    path: str,
    data_dir: DataDir = None,
    uuid: str = None,
  ) -> Optional['RequestSnapshot']:
    """
    Build a request snapshot from a filesystem path.

    v1: .../requests/{uuid[0:2]}/{uuid}
    v2: .../requests/{slug}/{uuid}.yaml
    """
    data_dir = data_dir or DataDir.instance()
    abs_path = os.path.abspath(path)
    requests_dir = data_dir.snapshots_requests_dir_path
    rel_path = os.path.relpath(abs_path, requests_dir)
    if rel_path.startswith('..'):
      return None

    parts = [p for p in rel_path.split(os.sep) if p]
    if len(parts) < 2:
      return None

    slug, filename = parts[0], parts[1]
    if filename.endswith(REQUEST_FILE_EXTENSION) or filename.endswith('.yml'):
      parsed_uuid = uuid or RequestSnapshot._strip_request_filename_ext(filename)
      return cls.create(parsed_uuid, data_dir=data_dir, slug=slug, format=FORMAT_V2)

    parsed_uuid = uuid or filename
    return cls.create(parsed_uuid, data_dir=data_dir, format=FORMAT_V1)

  @property
  def format(self) -> int:
    return self.FORMAT

  @property
  def backup(self):
    return self._backup

  @property
  def exists(self):
    path = self.path
    return bool(path) and os.path.exists(path)

  @property
  def slug(self) -> Optional[str]:
    return self._slug

  @property
  def relative_path(self) -> Optional[str]:
    return None

  @property
  def request(self):
    raise NotImplementedError

  @property
  def path(self):
    raise NotImplementedError

  @property
  def mitmproxy_request(self):
    from stoobly_agent.app.models.adapters.python.request.mitmproxy_adapter import MitmproxyRequestAdapter
    return MitmproxyRequestAdapter(self.python_request).adapt()

  @property
  def mitmproxy_response(self):
    from stoobly_agent.app.models.adapters.python.response.mitmproxy_adapter import MitmproxyResponseAdapter
    return MitmproxyResponseAdapter(self.python_response).adapt()

  @property
  def python_request(self):
    from stoobly_agent.app.models.adapters.raw_joined.request.python_adapter import PythonRequestAdapter
    return PythonRequestAdapter(self.request).adapt()

  @property
  def python_response(self):
    from stoobly_agent.app.models.adapters.raw_joined.response.python_adapter import PythonResponseAdapter
    return PythonResponseAdapter(self.request).adapt()

  def backup(self):
    path = self.path
    if path and os.path.exists(path):
      with open(path, 'rb') as fp:
        self._backup = fp.read()

  def copy(self, dest_dir: str):
    return self.copy_file(self.path, dest_dir)

  def find_resource(self):
    return Request.find_by(uuid=self.uuid)

  def remove(self):
    raise NotImplementedError

  def rollback(self):
    path = self.path
    if path is None or self._backup is None:
      return
    self._ensure_parent(path)
    with open(path, 'wb') as fp:
      fp.write(self._backup)

  def write(self, request: Request, **options: RequestSnapshotOptions):
    adapter = JoinedRequestStringAdapter(request)

    if options.get('decode'):
      try:
        adapter.decode_response()
      except Exception as e:
        Logger.instance(LOG_ID).warning(
          f"Failed to decode response for request {self.uuid}: {e}. Writing snapshot without decoding."
        )

    self.write_raw(adapter.adapt())

  def write_raw(self, text):
    raise NotImplementedError

  def _ensure_parent(self, path: str):
    parent = os.path.dirname(path)
    if parent and not os.path.exists(parent):
      os.makedirs(parent, exist_ok=True)


class RequestSnapshotV1(RequestSnapshot):
  FORMAT = FORMAT_V1

  def __init__(self, uuid: str, data_dir: DataDir = None, slug: str = None):
    super().__init__(uuid, data_dir, slug=None)

  @property
  def request(self):
    request_file_path = self.path
    if not request_file_path or not os.path.exists(request_file_path):
      return

    with open(request_file_path, 'rb') as fp:
      return fp.read()

  @property
  def path(self):
    if self._resolved_path and os.path.exists(self._resolved_path):
      return self._resolved_path

    self._resolved_path = self._v1_path(create_dir=True)
    return self._resolved_path

  def remove(self):
    request_file_path = self.path
    if request_file_path and os.path.exists(request_file_path):
      os.remove(request_file_path)

  def write_raw(self, text):
    path = self.path
    if path is None:
      raise ValueError(f"Cannot write request snapshot {self.uuid}: missing path")

    self._ensure_parent(path)
    with open(path, 'wb') as fp:
      fp.write(text)

  def _v1_path(self, create_dir: bool = True):
    dir_path = os.path.join(self._requests_dir_path, self.uuid[0:2])

    if create_dir and not os.path.exists(dir_path):
      os.mkdir(dir_path)

    return os.path.join(dir_path, self.uuid)


class RequestSnapshotV2(RequestSnapshot):
  FORMAT = FORMAT_V2
  FILE_EXTENSION = REQUEST_FILE_EXTENSION

  def __init__(self, uuid: str, data_dir: DataDir = None, slug: str = None, entry: dict = None):
    super().__init__(uuid, data_dir, slug=slug)
    self._entry = entry

  @classmethod
  def from_entry(
    cls,
    entry: dict,
    data_dir: DataDir = None,
    slug: str = None,
    uuid: str = None,
  ) -> 'RequestSnapshotV2':
    """Build a v2 snapshot backed by an embedded scenario entry (no standalone file required)."""
    if not isinstance(entry, dict):
      raise ValueError('entry must be a dict')
    entry_uuid = str(uuid or '')
    if not entry_uuid or not UUID_RE.match(entry_uuid):
      raise ValueError(f"entry missing uuid: {entry_uuid!r}")

    if not slug:
      method = entry.get('method') or 'GET'
      url = entry.get('url') or '/'
      path = urlparse(url).path or '/'
      slug = cls.build_request_slug(method, path)

    snapshot = cls(entry_uuid, data_dir, slug=slug, entry=entry)
    return snapshot

  @staticmethod
  def sanitize_request_slug(slug: str) -> str:
    """
    Ensure slug is a single safe directory name under requests/.

    Rejects path separators and '.'/'..' (after cleanup) so os.path.join
    cannot escape the snapshots tree. Also strips whitespace / other
    unsafe characters so history space-delimited locators stay parsable.
    """
    slug = (slug or '').replace('\\', '/').replace('/', '-')
    slug = SAFE_SLUG_RE.sub('-', slug).strip('-._')
    return slug or 'GET'

  @staticmethod
  def build_request_slug(method: str, path: str) -> str:
    """
    Build v2 request directory slug: {METHOD}-{path-slug}.

    path-slug is path with leading/trailing slashes stripped and '/' replaced by '-'.
    Root path '/' yields method only. Result is always a single path component.
    """
    method = (method or 'GET').upper()
    path = path or '/'
    path_slug = path.strip('/')
    if not path_slug:
      slug = method
    else:
      slug = f"{method}-{path_slug.replace('/', '-')}"
    return RequestSnapshotV2.sanitize_request_slug(slug)

  @staticmethod
  def request_relative_path(slug: str, uuid: str) -> str:
    return f"{slug}/{uuid}{RequestSnapshotV2.FILE_EXTENSION}"

  @staticmethod
  def parse_request_relative_path(relative_path: str) -> Union[tuple, None]:
    """Parse `slug/<uuid>.yaml` into (slug, uuid)."""
    if not relative_path:
      return None

    parts = relative_path.replace('\\', '/').split('/')
    if len(parts) != 2:
      return None

    slug, filename = parts
    uuid = RequestSnapshot._strip_request_filename_ext(filename)
    if uuid == filename:
      return None
    if not slug or not uuid:
      return None

    return slug, uuid

  @property
  def slug(self) -> Optional[str]:
    if self._slug:
      return self._slug
    path = self._find_v2_path()
    if path:
      self._slug = os.path.basename(os.path.dirname(path))
    elif self._entry is None:
      self._hydrate_from_scenario_embed()
    return self._slug

  @property
  def relative_path(self) -> Optional[str]:
    slug = self.slug
    if not slug:
      return None
    return self.request_relative_path(slug, self.uuid)

  @property
  def slug_dir(self) -> Optional[str]:
    slug = self.slug
    if not slug:
      return None
    return os.path.join(self._requests_dir_path, slug)

  @property
  def exists(self):
    path = self.path
    if path and os.path.exists(path):
      return True
    # Scenario-embedded requests have no standalone file
    if self._entry is not None:
      return True
    return self._hydrate_from_scenario_embed()

  @property
  def entry(self) -> Optional[dict]:
    if self._entry is not None:
      return self._entry
    path = self.path
    if path and os.path.exists(path) and path.endswith(('.yaml', '.yml')):
      try:
        with open(path, 'r') as fp:
          data = yaml.safe_load(fp) or {}
        if isinstance(data, dict):
          self._entry = data
          return data
      except Exception:
        return None
    self._hydrate_from_scenario_embed()
    return self._entry

  @property
  def request(self):
    if self._entry is None and not self.exists:
      self._hydrate_from_scenario_embed()

    if self._entry is not None:
      slug_dir = self.slug_dir
      if not slug_dir:
        return
      try:
        return SnapshotAdapterFactory(self._entry, uuid=self.uuid).joined_request(slug_dir)
      except Exception as e:
        raise MalformedRequestSnapshotError(
          self.path or self.uuid,
          str(e) or e.__class__.__name__,
        ) from e

    request_file_path = self.path
    if not request_file_path or not os.path.exists(request_file_path):
      return

    slug_dir = os.path.dirname(request_file_path)
    try:
      with open(request_file_path, 'r') as fp:
        data = yaml.safe_load(fp) or {}
      if not isinstance(data, dict):
        raise ValueError('invalid yaml')
      self._entry = data
      return SnapshotAdapterFactory(data, uuid=self.uuid).joined_request(slug_dir)
    except Exception as e:
      raise MalformedRequestSnapshotError(
        request_file_path,
        str(e) or e.__class__.__name__,
      ) from e

  @property
  def path(self):
    if self._resolved_path and os.path.exists(self._resolved_path):
      return self._resolved_path

    v2_path = self._find_v2_path()
    if v2_path:
      self._resolved_path = v2_path
      return v2_path

    slug = self._slug
    if not slug:
      return None

    # Do not mkdir here — path is also used for exists/remove checks
    self._resolved_path = self._v2_file_path(self._requests_dir_path, slug, self.uuid)
    return self._resolved_path

  def copy(self, dest_dir: str):
    request_file_path = self.path
    copied = None
    if request_file_path and os.path.exists(request_file_path):
      copied = self.copy_file(request_file_path, dest_dir)
    self._copy_refs(dest_dir)
    return copied

  def remove(self):
    request_file_path = self.path
    if request_file_path and os.path.exists(request_file_path):
      os.remove(request_file_path)
      self._cleanup_empty_slug_dir(os.path.dirname(request_file_path))
      return

    # Embedded-only: no standalone yaml. Do not wipe bodies/headers — scenario
    # embeds (including other requests sharing this method+path slug) still
    # reference them. Same invariant as migrate's _remove_scenario_only_request_files.
    return

  def build_entry(self, request: Request, **options: RequestSnapshotOptions) -> dict:
    """Externalize under the request slug dir and return a structured entry (no file write)."""
    self._slug = self.build_request_slug(request.method, request.path)
    self._resolved_path = None

    adapter = JoinedRequestStringAdapter(request)
    if options.get('decode'):
      try:
        adapter.decode_response()
      except Exception as e:
        Logger.instance(LOG_ID).warning(
          f"Failed to decode response for request {self.uuid}: {e}. Building entry without decoding."
        )

    slug_dir = self.slug_dir
    if not slug_dir:
      raise ValueError(f"Cannot build request entry {self.uuid}: missing slug")
    os.makedirs(slug_dir, exist_ok=True)
    entry = SnapshotEntryAdapter.from_joined(adapter.adapt(), slug_dir).adapt()
    self._externalize_response_chunks(request, entry, slug_dir)
    self._entry = entry
    return entry

  def write_raw(self, text):
    path = self.path
    if path is None:
      raise ValueError(f"Cannot write request snapshot {self.uuid}: missing path/slug")

    self._ensure_parent(path)
    entry = SnapshotEntryAdapter.from_joined(text, os.path.dirname(path)).adapt()
    # Chunks are attached when writing from an ORM request via write()/build_entry.
    self._entry = entry
    with open(path, 'w') as fp:
      dump_snapshot_yaml(entry, fp)
    self._remove_uuid_orphans(path)
    self.gc_unreferenced_refs(os.path.dirname(path))

  def write(self, request: Request, **options: RequestSnapshotOptions):
    # Cannot reuse super().write: that path ends in write_raw(joined bytes),
    # which has no ORM request and cannot call _externalize_response_chunks.
    self._slug = self.build_request_slug(request.method, request.path)
    self._resolved_path = None
    entry = self.build_entry(request, **options)
    path = self.path
    if path is None:
      raise ValueError(f"Cannot write request snapshot {self.uuid}: missing path/slug")
    self._ensure_parent(path)
    with open(path, 'w') as fp:
      dump_snapshot_yaml(entry, fp)
    self._remove_uuid_orphans(path)
    self.gc_unreferenced_refs(os.path.dirname(path))

  def _externalize_response_chunks(self, request: Request, entry: dict, slug_dir: str):
    response = request.response
    if not response:
      return
    from stoobly_agent.lib.orm.response_chunk import ResponseChunk
    chunks = ResponseChunk.where('response_id', response.id).order_by('sequence', 'asc').get()
    if len(chunks) == 0:
      return

    payloads = [chunk.payload or b'' for chunk in chunks]
    refs = write_chunks(slug_dir, payloads)
    if not refs:
      return

    response_entry = entry.get('response')
    if not isinstance(response_entry, dict):
      return

    headers = response_entry.get('headers')
    chunk_lines = [f"{CHUNK_REF}: {ref}" for ref in refs]
    if isinstance(headers, str):
      headers = headers.rstrip('\n')
      block = '\n'.join(chunk_lines)
      response_entry['headers'] = f"{headers}\n{block}\n" if headers else f"{block}\n"
    elif isinstance(headers, dict):
      # List preserves repeated Chunk-Ref order; dict keys cannot.
      headers[CHUNK_REF] = refs[0] if len(refs) == 1 else refs
    else:
      response_entry['headers'] = '\n'.join(chunk_lines) + '\n'

  def _find_v2_path(self) -> Optional[str]:
    if self._slug:
      candidate = self._v2_file_path(self._requests_dir_path, self._slug, self.uuid)
      # When slug is set (e.g. after method/path change), do not fall through to
      # glob — that would return the old */{uuid}.yaml and write() would overwrite
      # it while history/YAML record the new slug.
      if os.path.exists(candidate):
        return candidate
      return None

    # Reject glob metacharacters / non-UUIDs before interpolating into glob.glob
    if not self.uuid or not UUID_RE.match(str(self.uuid)):
      return None

    pattern = os.path.join(self._requests_dir_path, '*', f"{self.uuid}{self.FILE_EXTENSION}")
    matches = glob.glob(pattern)
    if matches:
      return matches[0]

    # Scenario-only snapshots embed the request; hydrate entry + slug from YAML
    if self._entry is None:
      self._hydrate_from_scenario_embed()
    return None

  def _hydrate_from_scenario_embed(self) -> bool:
    """Load slug/entry from a scenario YAML embed when no standalone file exists."""
    # Lazy import: scenario_snapshot imports RequestSnapshot.
    from .scenario_snapshot import ScenarioSnapshot

    scenarios_dir = self.data_dir.snapshots_scenarios_dir_path
    if not self.uuid or not UUID_RE.match(str(self.uuid)) or not os.path.isdir(scenarios_dir):
      return False

    for name in os.listdir(scenarios_dir):
      if not (name.endswith('.yaml') or name.endswith('.yml')):
        continue
      path = os.path.join(scenarios_dir, name)
      if not os.path.isfile(path):
        continue
      try:
        with open(path, 'r') as fp:
          data = yaml.safe_load(fp) or {}
      except Exception:
        continue
      if not isinstance(data, dict):
        continue
      for request_uuid, entry in ScenarioSnapshot.iter_request_entries(data.get('requests')):
        if request_uuid != str(self.uuid):
          continue
        self._entry = entry
        if not self._slug:
          method = entry.get('method') or 'GET'
          url = entry.get('url') or '/'
          path_part = urlparse(url).path or '/'
          self._slug = self.build_request_slug(method, path_part)
        return True
    return False

  def _remove_uuid_orphans(self, keep_path: str):
    """Remove other */{uuid}.yaml copies left after a slug change write."""
    if not self.uuid or not UUID_RE.match(str(self.uuid)):
      return

    keep = os.path.abspath(keep_path)
    pattern = os.path.join(self._requests_dir_path, '*', f"{self.uuid}{self.FILE_EXTENSION}")
    for match in glob.glob(pattern):
      if os.path.abspath(match) == keep:
        continue
      try:
        os.remove(match)
      except OSError:
        continue
      self._cleanup_empty_slug_dir(os.path.dirname(match))

  def _copy_refs(self, dest_dir: str):
    slug_dir = self.slug_dir
    if not slug_dir:
      return

    entry = self.entry
    if entry is None:
      return

    for ref in self.entry_ref_paths(entry):
      try:
        if is_body_ref(ref):
          src = resolve_body_path(slug_dir, ref)
          if os.path.exists(src):
            self.copy_file(src, dest_dir)
        elif is_header_ref(ref):
          src = resolve_header_path(slug_dir, ref)
          if os.path.exists(src):
            self.copy_file(src, dest_dir)
        elif is_chunk_ref(ref):
          src = resolve_chunk_path(slug_dir, ref)
          if os.path.exists(src):
            self.copy_file(src, dest_dir)
        else:
          continue
      except ValueError:
        continue

  def _slug_has_scenario_embeds(self, slug: str) -> bool:
    """True if any scenario YAML embed still targets this request slug dir."""
    for _ in self._iter_scenario_embeds_for_slug(slug):
      return True
    return False

  def _iter_scenario_embeds_for_slug(self, slug: str) -> Iterable[dict]:
    """Yield structured scenario embed entries that target this request slug."""
    # Lazy import: scenario_snapshot imports RequestSnapshot.
    from .scenario_snapshot import ScenarioSnapshot

    scenarios_dir = self.data_dir.snapshots_scenarios_dir_path
    if not slug or not os.path.isdir(scenarios_dir):
      return

    for name in os.listdir(scenarios_dir):
      if not (name.endswith('.yaml') or name.endswith('.yml')):
        continue
      path = os.path.join(scenarios_dir, name)
      if not os.path.isfile(path):
        continue
      try:
        with open(path, 'r') as fp:
          data = yaml.safe_load(fp) or {}
      except Exception:
        continue
      if not isinstance(data, dict):
        continue

      requests_field = data.get('requests')
      for _request_uuid, entry in ScenarioSnapshot.iter_request_entries(requests_field):
        method = entry.get('method') or 'GET'
        url = entry.get('url') or '/'
        path_part = urlparse(url).path or '/'
        if self.build_request_slug(method, path_part) == slug:
          yield entry

      # Legacy v2: list of relative path strings slug/<uuid>.yaml — no entry
      # payloads, but still counts as a live slug reference for cleanup checks.
      if isinstance(requests_field, list):
        for item in requests_field:
          if not isinstance(item, str):
            continue
          parsed = self.parse_request_relative_path(item)
          if parsed and parsed[0] == slug:
            # Yield empty dict so _slug_has_scenario_embeds stays True; GC
            # collects no hashes from it (standalone yaml still holds refs).
            yield {}

  @staticmethod
  def _classify_ref_hash(ref: str) -> Optional[Tuple[str, str]]:
    """Return (kind, hash) for a Body/Header/Chunk-Ref, or None if invalid."""
    value = str(ref or '').strip()
    if not value:
      return None
    if is_body_ref(value):
      return 'bodies', value.replace('\\', '/').rsplit('/', 1)[-1]
    if is_header_ref(value):
      return 'headers', value.replace('\\', '/').rsplit('/', 1)[-1]
    if is_chunk_ref(value):
      return 'chunks', value.replace('\\', '/').rsplit('/', 1)[-1]
    return None

  def _collect_scenario_embeds_for_slug_strict(self, slug: str) -> Optional[List[dict]]:
    """
    Return scenario embed entries for slug, or None if any scenario YAML
    under snapshots/scenarios cannot be opened/parsed (GC must abort).
    """
    # Lazy import: scenario_snapshot imports RequestSnapshot.
    from .scenario_snapshot import ScenarioSnapshot

    scenarios_dir = self.data_dir.snapshots_scenarios_dir_path
    if not slug or not os.path.isdir(scenarios_dir):
      return []

    entries: List[dict] = []
    for name in os.listdir(scenarios_dir):
      if not (name.endswith('.yaml') or name.endswith('.yml')):
        continue
      path = os.path.join(scenarios_dir, name)
      if not os.path.isfile(path):
        continue
      try:
        with open(path, 'r') as fp:
          data = yaml.safe_load(fp) or {}
      except Exception:
        return None
      if not isinstance(data, dict):
        return None

      requests_field = data.get('requests')
      for _request_uuid, entry in ScenarioSnapshot.iter_request_entries(requests_field):
        method = entry.get('method') or 'GET'
        url = entry.get('url') or '/'
        path_part = urlparse(url).path or '/'
        if self.build_request_slug(method, path_part) == slug:
          entries.append(entry)

      if isinstance(requests_field, list):
        for item in requests_field:
          if not isinstance(item, str):
            continue
          parsed = self.parse_request_relative_path(item)
          if parsed and parsed[0] == slug:
            entries.append({})

    return entries

  def _live_ref_hashes(self, slug_dir: str) -> Optional[Tuple[Set[str], Set[str], Set[str]]]:
    """
    Collect content-hash filenames still referenced under this slug.

    Sources: every standalone *.yaml in slug_dir, plus scenario embeds whose
    method+path slug matches basename(slug_dir).

    Returns None when any referencing YAML cannot be loaded — callers must
    abort GC rather than treat unread refs as dead.
    """
    bodies: Set[str] = set()
    headers: Set[str] = set()
    chunks: Set[str] = set()

    def _add_from_entry(entry: dict):
      for ref in self.entry_ref_paths(entry):
        classified = self._classify_ref_hash(ref)
        if not classified:
          continue
        kind, hash_value = classified
        if kind == 'bodies':
          bodies.add(hash_value)
        elif kind == 'headers':
          headers.add(hash_value)
        else:
          chunks.add(hash_value)

    if os.path.isdir(slug_dir):
      for name in os.listdir(slug_dir):
        if not (name.endswith('.yaml') or name.endswith('.yml')):
          continue
        path = os.path.join(slug_dir, name)
        if not os.path.isfile(path):
          continue
        try:
          with open(path, 'r') as fp:
            data = yaml.safe_load(fp) or {}
        except Exception:
          return None
        if not isinstance(data, dict):
          return None
        _add_from_entry(data)

    slug = os.path.basename(os.path.normpath(slug_dir))
    embeds = self._collect_scenario_embeds_for_slug_strict(slug)
    if embeds is None:
      return None
    for entry in embeds:
      if isinstance(entry, dict) and entry:
        _add_from_entry(entry)

    return bodies, headers, chunks

  @staticmethod
  def _delete_unreferenced_files(kind_dir: str, live_hashes: Set[str]) -> int:
    """Delete regular files in kind_dir whose names are not in live_hashes."""
    if not os.path.isdir(kind_dir):
      return 0

    deleted = 0
    real_kind = os.path.realpath(kind_dir)
    for name in os.listdir(kind_dir):
      if name in live_hashes or '/' in name or '\\' in name or name in ('.', '..'):
        continue
      path = os.path.join(kind_dir, name)
      try:
        if not os.path.isfile(path) and not os.path.islink(path):
          continue
        real_path = os.path.realpath(path)
        # Refuse to delete outside kind_dir (e.g. planted symlink escape).
        if real_path != real_kind and not real_path.startswith(real_kind + os.sep):
          continue
        if os.path.isdir(real_path):
          continue
        os.remove(path)
        deleted += 1
      except OSError:
        continue
    return deleted

  def gc_unreferenced_refs(self, slug_dir: str = None) -> int:
    """
    Delete bodies/headers/chunks blobs under slug_dir that no standalone YAML
    or matching scenario embed still references.

    Call after Body-Ref / Header-Ref / Chunk-Ref updates (write, write_raw,
    scenario write_requests / update_request_entries). Shared content-addressed
    hashes referenced by another UUID or embed are kept.

    If any standalone or scenario YAML that might reference this slug cannot be
    loaded, aborts without deleting (returns 0).

    Returns the number of files deleted.
    """
    target = slug_dir or self.slug_dir
    if not target or not os.path.isdir(target):
      return 0

    live = self._live_ref_hashes(target)
    if live is None:
      return 0

    live_bodies, live_headers, live_chunks = live
    deleted = 0
    deleted += self._delete_unreferenced_files(bodies_dir_path(target), live_bodies)
    deleted += self._delete_unreferenced_files(headers_dir_path(target), live_headers)
    deleted += self._delete_unreferenced_files(chunks_dir_path(target), live_chunks)
    return deleted

  def _cleanup_empty_slug_dir(self, slug_dir: str):
    if not os.path.isdir(slug_dir):
      return

    remaining = [
      n for n in os.listdir(slug_dir)
      if n.endswith(self.FILE_EXTENSION)
    ]
    if remaining:
      return

    # No standalone yaml left, but scenario embeds may still reference
    # bodies/headers under this shared method+path slug.
    slug = os.path.basename(slug_dir)
    if self._slug_has_scenario_embeds(slug):
      # Embeds remain: drop only per-hash orphans, not the whole blob dirs.
      self.gc_unreferenced_refs(slug_dir)
      return

    bodies_dir = os.path.join(slug_dir, 'bodies')
    if os.path.isdir(bodies_dir):
      shutil.rmtree(bodies_dir, ignore_errors=True)

    headers_dir = os.path.join(slug_dir, 'headers')
    if os.path.isdir(headers_dir):
      shutil.rmtree(headers_dir, ignore_errors=True)

    chunks_dir = os.path.join(slug_dir, 'chunks')
    if os.path.isdir(chunks_dir):
      shutil.rmtree(chunks_dir, ignore_errors=True)

    try:
      if not os.listdir(slug_dir):
        os.rmdir(slug_dir)
    except OSError:
      pass
