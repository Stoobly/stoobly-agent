import os
import shutil
import tempfile

import pytest

from stoobly_agent.app.models.factories.resource.local_db.helpers.chunk_ref import (
  content_hash,
  full_content_hash,
  is_chunk_ref,
  normalize_chunk_ref,
  read_chunk,
  read_chunks,
  relative_chunk_ref,
  write_chunk,
  write_chunks,
)
from stoobly_agent.config.data_dir import DATA_DIR_NAME


class TestChunkRef:
  def test_relative_chunk_ref(self):
    assert relative_chunk_ref('GET-events', 'abc123') == (
      f'{DATA_DIR_NAME}/snapshots/requests/GET-events/chunks/abc123'
    )

  def test_normalize_and_is_chunk_ref(self):
    ref = relative_chunk_ref('GET-events', 'abc123')
    assert is_chunk_ref(ref)
    assert normalize_chunk_ref(ref, slug='GET-events') == ref
    with pytest.raises(ValueError):
      normalize_chunk_ref(ref, slug='other')
    with pytest.raises(ValueError):
      # Directory-style refs (no hash) are no longer valid
      normalize_chunk_ref(f'{DATA_DIR_NAME}/snapshots/requests/GET-events/chunks')

  def test_write_and_read_chunks(self):
    tmp = tempfile.mkdtemp()
    try:
      slug_dir = os.path.join(tmp, 'GET-events')
      os.makedirs(slug_dir)
      refs = write_chunks(slug_dir, [b'a', b'b', b'c'])
      assert len(refs) == 3
      assert all(is_chunk_ref(ref) for ref in refs)
      assert refs[0].endswith(f'/chunks/{content_hash(b"a")}')
      assert read_chunks(slug_dir, refs) == [(0, b'a'), (1, b'b'), (2, b'c')]
    finally:
      shutil.rmtree(tmp, ignore_errors=True)

  def test_same_slug_different_payloads_do_not_collide(self):
    tmp = tempfile.mkdtemp()
    try:
      slug_dir = os.path.join(tmp, 'GET-sse')
      os.makedirs(slug_dir)
      refs_a = write_chunks(slug_dir, [b'data: one\n\n', b'data: two\n\n'])
      refs_b = write_chunks(slug_dir, [b'data: alpha\n\n', b'data: beta\n\n'])
      assert refs_a != refs_b
      assert read_chunks(slug_dir, refs_a) == [(0, b'data: one\n\n'), (1, b'data: two\n\n')]
      assert read_chunks(slug_dir, refs_b) == [(0, b'data: alpha\n\n'), (1, b'data: beta\n\n')]
      # Four distinct content-addressed files under shared chunks/
      names = sorted(os.listdir(os.path.join(slug_dir, 'chunks')))
      assert len(names) == 4
    finally:
      shutil.rmtree(tmp, ignore_errors=True)

  def test_identical_payloads_dedupe(self):
    tmp = tempfile.mkdtemp()
    try:
      slug_dir = os.path.join(tmp, 'GET-sse')
      os.makedirs(slug_dir)
      refs_a = write_chunks(slug_dir, [b'same\n\n'])
      refs_b = write_chunks(slug_dir, [b'same\n\n'])
      assert refs_a == refs_b
      assert os.listdir(os.path.join(slug_dir, 'chunks')) == [content_hash(b'same\n\n')]
    finally:
      shutil.rmtree(tmp, ignore_errors=True)

  def test_write_chunk_reclaims_stale_short_named_blob(self):
    tmp = tempfile.mkdtemp()
    try:
      slug_dir = os.path.join(tmp, 'GET-sse')
      chunks = os.path.join(slug_dir, 'chunks')
      os.makedirs(chunks)
      payload = b'data: reclaim\n\n'
      short = content_hash(payload)
      with open(os.path.join(chunks, short), 'wb') as fp:
        fp.write(b'planted-different-bytes')
      assert content_hash(b'planted-different-bytes') != short

      hash_value = write_chunk(slug_dir, payload)
      assert hash_value == short
      assert len(hash_value) == 16
      assert read_chunk(slug_dir, relative_chunk_ref('GET-sse', hash_value)) == payload
      assert os.listdir(chunks) == [short]
    finally:
      shutil.rmtree(tmp, ignore_errors=True)

  def test_write_chunk_truncated_collision_falls_back_to_full_digest(self, monkeypatch):
    tmp = tempfile.mkdtemp()
    try:
      slug_dir = os.path.join(tmp, 'GET-sse')
      os.makedirs(slug_dir)
      payload_a = b'data: a\n\n'
      payload_b = b'data: b\n\n'
      short = content_hash(payload_a)
      assert write_chunk(slug_dir, payload_a) == short

      real_full = full_content_hash
      colliding_full = short + ('b' * 48)

      def fake_full(payload):
        if payload == payload_b:
          return colliding_full
        return real_full(payload)

      monkeypatch.setattr(
        'stoobly_agent.app.models.factories.resource.local_db.helpers.chunk_ref.full_content_hash',
        fake_full,
      )

      hash_value = write_chunk(slug_dir, payload_b)
      assert hash_value == colliding_full
      assert len(hash_value) == 64
      assert read_chunk(slug_dir, relative_chunk_ref('GET-sse', hash_value)) == payload_b
    finally:
      shutil.rmtree(tmp, ignore_errors=True)

  def test_write_chunk_replaces_planted_symlink_without_following(self):
    tmp = tempfile.mkdtemp()
    try:
      slug_dir = os.path.join(tmp, 'GET-sse')
      chunks = os.path.join(slug_dir, 'chunks')
      os.makedirs(chunks)
      outside = os.path.join(tmp, 'outside-secret')
      with open(outside, 'wb') as fp:
        fp.write(b'secret-before')

      payload = b'data: safe\n\n'
      short = content_hash(payload)
      os.symlink(outside, os.path.join(chunks, short))

      hash_value = write_chunk(slug_dir, payload)
      assert hash_value == short
      assert not os.path.islink(os.path.join(chunks, short))
      with open(os.path.join(chunks, short), 'rb') as fp:
        assert fp.read() == payload
      with open(outside, 'rb') as fp:
        assert fp.read() == b'secret-before'
    finally:
      shutil.rmtree(tmp, ignore_errors=True)
