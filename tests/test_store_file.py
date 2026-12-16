import hashlib
from pathlib import Path

import pytest

from datafarm.kernel.store import ArtifactIntegrityError, ArtifactStore


def test_file_publish_is_exact_and_retains_source(tmp_path, monkeypatch):
    source = tmp_path / "source.bin"
    data = bytes(range(256)) * 8193
    source.write_bytes(data)
    store = ArtifactStore(tmp_path / "store")
    # A file publisher must not materialize the whole source or destination.
    monkeypatch.setattr(Path, "read_bytes", lambda self: (_ for _ in ()).throw(AssertionError("unbounded read")))
    ref = store.put_file("test-array", source, media_type="application/octet-stream")
    assert ref.sha256 == hashlib.sha256(data).hexdigest()
    assert store.put_file("test-array", source, media_type="application/octet-stream") == ref
    with store._path(ref.sha256, ref.media_type).open("rb") as handle:
        assert handle.read() == data
    assert source.exists()
    assert not list(store.root.glob(".blob-stream-*"))


def test_file_publish_rejects_collision(tmp_path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"original")
    store = ArtifactStore(tmp_path / "store")
    ref = store.put_file("test", source, media_type="image/png")
    store._path(ref.sha256, ref.media_type).write_bytes(b"corrupt")
    with pytest.raises(ArtifactIntegrityError, match="collision"):
        store.put_file("test", source, media_type="image/png")
    assert not list(store.root.glob(".blob-stream-*"))


def test_file_publish_missing_source_cleans_snapshot(tmp_path):
    store = ArtifactStore(tmp_path / "store")
    with pytest.raises(FileNotFoundError):
        store.put_file("test", tmp_path / "missing", media_type="image/png")
    assert not list(store.root.glob(".blob-stream-*"))


@pytest.mark.parametrize("media_type", ["application/json", "png"])
def test_file_publish_requires_binary_media(tmp_path, media_type):
    store = ArtifactStore(tmp_path / "store")
    with pytest.raises(ValueError):
        store.put_file("test", tmp_path / "missing", media_type=media_type)


def test_verified_file_snapshot_rejects_corruption_and_is_closed(tmp_path):
    source = tmp_path / "source.bin"
    source.write_bytes(b"evidence")
    store = ArtifactStore(tmp_path / "store")
    ref = store.put_file("test", source, media_type="application/octet-stream")
    with store.open_verified_file(ref) as handle:
        assert handle.read() == b"evidence"
        store._path(ref.sha256, ref.media_type).write_bytes(b"changed")
        handle.seek(0)
        assert handle.read() == b"evidence"
    assert handle.closed
    with pytest.raises(ArtifactIntegrityError, match="digest mismatch"):
        with store.open_verified_file(ref):
            pytest.fail("corrupted bytes yielded")


def test_incremental_json_hash_preserves_canonical_digest(monkeypatch):
    from datafarm.kernel import io
    value = {"unicode": "盘子", "float": -0.0, "rows": [[1, 2.5, True, None]] * 100}
    expected = hashlib.sha256(io.canonical_json_bytes(value)).hexdigest()
    monkeypatch.setattr(io, "canonical_json_bytes", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("whole JSON buffer")))
    assert io.sha256_json(value) == expected


@pytest.mark.parametrize("budget", [0, -1, True, 1.5])
def test_verified_file_rejects_invalid_budget_before_snapshot(tmp_path, budget):
    store = ArtifactStore(tmp_path / "store")
    ref = store.put_bytes("test", b"evidence", media_type="image/png")
    with pytest.raises(ValueError, match="positive integer"):
        with store.open_verified_file(ref, max_bytes=budget):
            pytest.fail("invalid budget yielded")


def test_verified_file_refuses_oversized_source_before_payload_read(tmp_path, monkeypatch):
    store = ArtifactStore(tmp_path / "store")
    ref = store.put_bytes("test", b"large artifact", media_type="image/png")
    original_open = Path.open
    target = store._path(ref.sha256, ref.media_type)
    class Guard:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): return self
        def __exit__(self, *args): self.stream.close()
        def fileno(self): return self.stream.fileno()
        def read(self, *args): pytest.fail("oversized payload read before rejection")
    def open_guard(path, *args, **kwargs):
        handle = original_open(path, *args, **kwargs)
        return Guard(handle) if path == target and args == ("rb",) else handle
    monkeypatch.setattr(Path, "open", open_guard)
    with pytest.raises(ArtifactIntegrityError, match="observed_bytes=14 max_bytes=4"):
        with store.open_verified_file(ref, max_bytes=4):
            pytest.fail("oversized snapshot yielded")


def test_verified_file_exact_budget_preserves_hash_and_bytes(tmp_path):
    store = ArtifactStore(tmp_path / "store")
    ref = store.put_bytes("test", b"evidence", media_type="image/png")
    with store.open_verified_file(ref, max_bytes=8) as handle:
        assert handle.read() == b"evidence"
