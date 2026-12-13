"""CPU load-path regressions; not a multi-GB peak-memory benchmark."""
import hashlib
import json
from pathlib import Path

import pytest

from datafarm.kernel import store as module
from datafarm.kernel.artifacts import ArtifactRef, GateReceipt, Authority, StageName, Verdict
from datafarm.kernel.schema import SchemaError
from tests.test_store import StoreTests
from tests.helpers import NOW


def raw_artifact(store, raw, kind="fixture", media_type="application/json"):
    ref = ArtifactRef(kind, hashlib.sha256(raw).hexdigest(), media_type)
    path = store._path(ref.sha256, ref.media_type)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return ref, path


@pytest.fixture(params=[False, True], ids=["small", "large"])
def load_store(tmp_path, monkeypatch, request):
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", 1 if request.param else 1000000)
    return module.ArtifactStore(tmp_path)


def test_good_json_and_raw_bytes(load_store):
    raw = ' {"z": [1, 1.0, -0.0, true, null], "text": "中文😀"} \r\n'.encode()
    ref, _ = raw_artifact(load_store, raw)
    assert load_store.load(ref) == json.loads(raw)
    assert load_store.load_bytes(ref) == raw


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16", "utf-16-le", "utf-32", "utf-32-be"])
def test_bytes_encoding_compatibility(load_store, encoding):
    raw = '{"text":"中文😀"}'.encode(encoding)
    ref, _ = raw_artifact(load_store, raw)
    assert load_store.load(ref) == json.loads(raw)


@pytest.mark.parametrize("raw", [b'{"x":1}tail', b'{"x":1} {}', b'{"x":', b''])
def test_malformed_full_source(load_store, raw):
    ref, _ = raw_artifact(load_store, raw)
    with pytest.raises(module.ArtifactIntegrityError, match="not JSON"):
        load_store.load(ref)


@pytest.mark.parametrize("raw", [b'{"x":"\xff"}', b'{"x":"\xe4\xb8'])
def test_invalid_utf8_preserves_exception(load_store, raw):
    ref, _ = raw_artifact(load_store, raw)
    with pytest.raises(UnicodeDecodeError):
        load_store.load(ref)


@pytest.mark.parametrize("raw", [b'[]', b'null', b'1', b'"text"'])
def test_non_object(load_store, raw):
    ref, _ = raw_artifact(load_store, raw)
    with pytest.raises(module.ArtifactIntegrityError, match="not an object"):
        load_store.load(ref)


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_nonfinite_ir_rejected(load_store, number):
    document = StoreTests()._document().to_dict()
    document["payload"]["probe"] = "NUMBER"
    raw = json.dumps(document).replace('"NUMBER"', number).encode()
    ref, _ = raw_artifact(load_store, raw, "grounding-ir")
    with pytest.raises(SchemaError, match="non-finite"):
        load_store.load(ref)


@pytest.mark.parametrize("probe", [{"password": "x"}, {"x": "/absolute"}, {"filename": "x"}])
def test_portable_ir_checks(load_store, probe):
    document = StoreTests()._document().to_dict()
    document["payload"]["probe"] = probe
    ref, _ = raw_artifact(load_store, json.dumps(document).encode(), "grounding-ir")
    with pytest.raises(SchemaError):
        load_store.load(ref)


def test_valid_ir_and_receipt(load_store):
    document = StoreTests()._document()
    assert load_store.document(load_store.put_document(document)) == document
    receipt = GateReceipt(
        stage=StageName.GROUNDING, subject_sha256="a" * 64,
        verifier_id="fixture-verifier", authority=Authority.REFERENCE_AUDITOR,
        verdict=Verdict.PASS, checks={"checked": True}, evidence=(), created_at=NOW,
    )
    assert load_store.receipt(load_store.put_receipt(receipt)) == receipt


def test_invalid_envelope(load_store):
    ref, _ = raw_artifact(load_store, b'{}', "grounding-ir")
    with pytest.raises(SchemaError, match="top-level"):
        load_store.load(ref)
    ref, _ = raw_artifact(load_store, b'{}', "gate-receipt")
    with pytest.raises(SchemaError, match="receipt envelope"):
        load_store.load(ref)


def test_generic_json_keeps_existing_semantics(load_store):
    # Generic evidence had no load-time portable validator; do not silently add one.
    ref, _ = raw_artifact(load_store, b'{"password":"x", "x":NaN}')
    assert load_store.load(ref)["password"] == "x"


@pytest.mark.parametrize("media_type", ["application/json", "video/mp4"])
def test_hash_precedes_parser_and_media_checks(load_store, monkeypatch, media_type):
    ref, path = raw_artifact(load_store, b'{"x":1}', media_type=media_type)
    path.write_bytes(b'{"x":1}tail\xff')
    monkeypatch.setattr(module.json, "load", lambda *_: pytest.fail("parsed before digest"))
    monkeypatch.setattr(module.json, "loads", lambda *_: pytest.fail("parsed before digest"))
    with pytest.raises(module.ArtifactIntegrityError, match="digest mismatch"):
        load_store.load(ref)


def test_missing_and_blob(load_store):
    with pytest.raises(module.ArtifactIntegrityError, match="missing"):
        load_store.load(ArtifactRef("fixture", "a" * 64))
    ref, _ = raw_artifact(load_store, b"blob", media_type="video/mp4")
    with pytest.raises(module.ArtifactIntegrityError, match="use load_bytes"):
        load_store.load(ref)
    assert load_store.load_bytes(ref) == b"blob"


@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_small_public_path_boundary(tmp_path, monkeypatch, delta):
    store = module.ArtifactStore(tmp_path)
    raw = b'{"x":1}'
    ref, _ = raw_artifact(store, raw)
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", len(raw) + delta)
    calls = []
    original = Path.read_bytes

    def read(path):
        calls.append(path)
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", read)
    assert store.load(ref) == {"x": 1}
    assert len(calls) == (0 if delta < 0 else 1)


def test_large_bounded_raw_reads_full_hash_before_parse(tmp_path, monkeypatch):
    store = module.ArtifactStore(tmp_path)
    raw = json.dumps({"text": "中文😀" * 100000}, ensure_ascii=False).encode()
    ref, path = raw_artifact(store, raw)
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", 1)
    monkeypatch.setattr(Path, "read_bytes", lambda *_: pytest.fail("whole bytes"))
    original_open = Path.open
    original_load = json.load
    reads = []
    handles = []

    class BoundedReader:
        def __init__(self, inner):
            self.inner = inner
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.inner.close()
        def read(self, size=-1):
            assert 0 < size <= module._JSON_CHUNK_CHARS
            chunk = self.inner.read(size)
            reads.append(len(chunk))
            return chunk
        def fileno(self):
            return self.inner.fileno()
        def seek(self, *args):
            return self.inner.seek(*args)

    def open_source(p, *args, **kwargs):
        inner = original_open(p, *args, **kwargs)
        if p == path and args == ("rb",):
            handles.append(inner)
            return BoundedReader(inner)
        return inner

    def parse(stream):
        assert sum(reads) == len(raw)  # Independent full raw pass already finished.
        assert reads[-1] == 0
        return original_load(stream)

    monkeypatch.setattr(Path, "open", open_source)
    monkeypatch.setattr(module.json, "load", parse)
    assert store.load(ref) == {"text": "中文😀" * 100000}
    assert sum(reads) == len(raw)
    assert len(handles) == 1 and handles[0].closed


@pytest.mark.parametrize("fault", [MemoryError, RuntimeError, json.JSONDecodeError])
def test_large_parser_fault(tmp_path, monkeypatch, fault):
    store = module.ArtifactStore(tmp_path)
    ref, _ = raw_artifact(store, b'{"x":1}')
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", 1)
    streams = []

    def fail(stream):
        streams.append(stream.text)
        if fault is json.JSONDecodeError:
            raise fault("injected", "", 0)
        raise fault("injected")

    monkeypatch.setattr(module.json, "load", fail)
    expected = module.ArtifactIntegrityError if fault is json.JSONDecodeError else fault
    with pytest.raises(expected):
        store.load(ref)
    assert streams[0].closed


@pytest.mark.parametrize("mutation", ["rewrite", "append", "replace", "delete", "restore"])
def test_large_source_changes_during_parse(tmp_path, monkeypatch, mutation):
    store = module.ArtifactStore(tmp_path)
    raw = b'{"x":1}'
    ref, path = raw_artifact(store, raw)
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", 1)
    original_load = json.load

    def parse(stream):
        value = original_load(stream)
        if mutation == "append":
            with path.open("ab") as writer:
                writer.write(b"tail")
        elif mutation == "replace":
            replacement = tmp_path / "replacement"
            replacement.write_bytes(raw)
            replacement.replace(path)
        elif mutation == "delete":
            path.unlink()
        else:
            path.write_bytes(b'{"x":2}')
            if mutation == "restore":
                path.write_bytes(raw)
            # Ensure metadata detection is deterministic on coarse filesystems.
            stat = path.stat()
            module.os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1000000000))
        return value

    monkeypatch.setattr(module.json, "load", parse)
    with pytest.raises(module.ArtifactIntegrityError):
        store.load(ref)


def test_large_snapshot_binds_parse_even_if_source_restored(tmp_path, monkeypatch):
    store = module.ArtifactStore(tmp_path)
    ref, path = raw_artifact(store, b'{"x":1}')
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", 1)
    # Even without metadata evidence, original mutations cannot affect parse input.
    monkeypatch.setattr(module, "_source_signature", lambda *_: ())
    original_load = json.load

    def parse(stream):
        path.write_bytes(b'{"x":2}tail')
        try:
            return original_load(stream)
        finally:
            path.write_bytes(b'{"x":1}')

    monkeypatch.setattr(module.json, "load", parse)
    assert store.load(ref) == {"x": 1}


def test_text_decoder_never_uses_unbounded_read():
    class Text:
        def __init__(self):
            self.calls = []
        def read(self, size):
            assert size == module._JSON_CHUNK_CHARS
            self.calls.append(size)
            return '{"x":1}' if len(self.calls) == 1 else ""

    text = Text()
    assert json.load(module._ChunkedJSONTextStream(text)) == {"x": 1}
    assert len(text.calls) == 2


@pytest.mark.parametrize("fault", ["create", "write"])
def test_snapshot_io_failure_closes_source(tmp_path, monkeypatch, fault):
    store = module.ArtifactStore(tmp_path)
    ref, path = raw_artifact(store, b'{"x":1}')
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", 1)
    original_open = Path.open
    handles = []

    def open_source(p, *args, **kwargs):
        handle = original_open(p, *args, **kwargs)
        if p == path and args == ("rb",):
            handles.append(handle)
        return handle

    class BrokenSnapshot:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def write(self, chunk):
            raise OSError("snapshot full")

    def snapshot(*args, **kwargs):
        if fault == "create":
            raise OSError("snapshot unavailable")
        return BrokenSnapshot()

    monkeypatch.setattr(Path, "open", open_source)
    monkeypatch.setattr(module.tempfile, "TemporaryFile", snapshot)
    with pytest.raises(module.ArtifactIntegrityError, match="unreadable"):
        store.load(ref)
    assert handles[0].closed


def test_source_change_after_full_copy_before_parse(tmp_path, monkeypatch):
    store = module.ArtifactStore(tmp_path)
    ref, path = raw_artifact(store, b'{"x":1}')
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", 1)
    original_open = Path.open

    class Reader:
        def __init__(self, handle):
            self.handle = handle
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.handle.close()
        def fileno(self):
            return self.handle.fileno()
        def read(self, size):
            chunk = self.handle.read(size)
            if not chunk:
                path.write_bytes(b'{"x":2}')
                stat = path.stat()
                module.os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1000000000))
            return chunk

    def open_source(p, *args, **kwargs):
        handle = original_open(p, *args, **kwargs)
        return Reader(handle) if p == path and args == ("rb",) else handle

    monkeypatch.setattr(Path, "open", open_source)
    monkeypatch.setattr(module.json, "load", lambda *_: pytest.fail("parse after change"))
    with pytest.raises(module.ArtifactIntegrityError, match="source changed"):
        store.load(ref)
