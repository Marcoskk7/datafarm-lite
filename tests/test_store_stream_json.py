"""Portable JSON publication CPU regressions, not full-pipeline OOM proof."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest
from datafarm.kernel import store as module
from datafarm.kernel.schema import canonical_json_bytes, SchemaError


@pytest.mark.parametrize("threshold", [1, 1000000])
def test_exact_bytes_hash_unicode_and_repeat(tmp_path, monkeypatch, threshold):
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", threshold)
    value = {"z": [1, 1.0, -0.0, True, None], "unicode": "\u4e2d\u6587\U0001f600", "a": {"x": "a\n\\\""}}
    expected = canonical_json_bytes(value)
    store = module.ArtifactStore(tmp_path)
    ref = store.put_json("fixture", value)
    assert ref.sha256 == hashlib.sha256(expected).hexdigest()
    assert store._path(ref.sha256, ref.media_type).read_bytes() == expected
    assert store.put_json("fixture", value) == ref
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_threshold_and_small_byte_api(tmp_path, monkeypatch, delta):
    value = {"text": "\u4e2d" * 50}
    expected = canonical_json_bytes(value)
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", len(expected) + delta)
    calls=[]; original=module.canonical_json_bytes
    def encode(v): calls.append(v); return original(v)
    monkeypatch.setattr(module, "canonical_json_bytes", encode)
    module.ArtifactStore(tmp_path).put_json("fixture", value)
    assert len(calls) == (0 if delta < 0 else 1)


def test_large_no_whole_encoding_or_existing_read_bytes(tmp_path, monkeypatch):
    value={"vertices": [[i, -0.0, i/1000] for i in range(1000)]}
    expected=canonical_json_bytes(value)
    monkeypatch.setattr(module,"_JSON_STREAM_THRESHOLD",32)
    monkeypatch.setattr(module,"canonical_json_bytes",lambda *_:pytest.fail("whole bytes"))
    store=module.ArtifactStore(tmp_path); ref=store.put_json("fixture",value)
    monkeypatch.setattr(Path,"read_bytes",lambda *_:pytest.fail("whole existing read"))
    assert store.put_json("fixture",value)==ref
    with store._path(ref.sha256,ref.media_type).open("rb") as f: assert f.read()==expected


@pytest.mark.parametrize("threshold",[1,1000000])
@pytest.mark.parametrize("value",[{"x":float("nan")},{2:1},{"password":"x"},{"x":object()},{"a":"x"*1000,"z":"\ud800"}])
def test_invalid_no_artifact_or_temporary(tmp_path,monkeypatch,threshold,value):
    monkeypatch.setattr(module,"_JSON_STREAM_THRESHOLD",threshold)
    with pytest.raises(SchemaError): module.ArtifactStore(tmp_path).put_json("fixture",value)
    assert not list(tmp_path.rglob("*.json")) and not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("threshold",[1,1000000])
def test_collision_never_overwrites(tmp_path,monkeypatch,threshold):
    monkeypatch.setattr(module,"_JSON_STREAM_THRESHOLD",threshold)
    store=module.ArtifactStore(tmp_path); value={"x":list(range(100))}
    digest=hashlib.sha256(canonical_json_bytes(value)).hexdigest()
    path=store._path(digest,"application/json");path.parent.mkdir(parents=True);path.write_bytes(b"corrupt")
    with pytest.raises(module.ArtifactIntegrityError,match="content collision"):
        store.put_json("fixture",value)
    assert path.read_bytes()==b"corrupt" and not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("failure",["fsync","replace","encode"])
def test_failure_cleanup(tmp_path,monkeypatch,failure):
    monkeypatch.setattr(module,"_JSON_STREAM_THRESHOLD",1)
    def fail(*a,**kw):raise OSError("injected")
    if failure in ("fsync","replace"):monkeypatch.setattr(module.os,failure,fail)
    else:
        def chunks(v):yield b"large";raise OSError("injected")
        monkeypatch.setattr(module,"_json_chunks",chunks)
    with pytest.raises(OSError,match="injected"):
        module.ArtifactStore(tmp_path).put_json("fixture",{"x":list(range(100))})
    assert not list(tmp_path.glob("*.tmp")) and not list(tmp_path.rglob("*.json"))


def test_cross_process_same_content_mixed_paths(tmp_path):
    code = "from datafarm.kernel import store as m;import sys;m._JSON_STREAM_THRESHOLD=int(sys.argv[2]);s=m.ArtifactStore(sys.argv[1]);print(s.put_json('fixture',{'x':list(range(500))}).sha256)"
    procs=[subprocess.Popen([sys.executable,"-B","-c",code,str(tmp_path),str(t)],stdout=subprocess.PIPE,stderr=subprocess.PIPE) for t in (1,1000000,1)]
    results=[p.communicate(timeout=30) for p in procs]
    assert all(p.returncode==0 for p in procs),results
    assert len({out.strip() for out,err in results})==1
    assert len(list(tmp_path.rglob("*.json")))==1 and not list(tmp_path.glob("*.tmp"))


def test_concurrent_forced_digest_collision(tmp_path,monkeypatch):
    monkeypatch.setattr(module,"_JSON_STREAM_THRESHOLD",1000000)
    monkeypatch.setattr(module,"sha256_bytes",lambda *_:"a"*64)
    store=module.ArtifactStore(tmp_path)
    def write(i):
        try:return store.put_json("fixture",{"x":i})
        except module.ArtifactIntegrityError:return "collision"
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(write,[1,2]))
    assert results.count("collision")==1
    assert json.loads(store._path("a"*64,"application/json").read_text())["x"] in (1,2)


def test_streamed_document_preserves_schema_and_bytes(tmp_path, monkeypatch):
    from test_store import StoreTests
    document = StoreTests()._document()
    expected = canonical_json_bytes(document.to_dict())
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", 1)
    store = module.ArtifactStore(tmp_path)
    ref = store.put_document(document)
    assert ref.sha256 == hashlib.sha256(expected).hexdigest()
    assert store._path(ref.sha256, ref.media_type).read_bytes() == expected
    assert store.document(ref) == document


def test_stream_write_failure_cleanup(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", 1)
    original = module.os.fdopen
    class Handle:
        def __init__(self, fd, mode): self.inner = original(fd, mode)
        def write(self, data): raise OSError("injected write")
        def close(self): self.inner.close()
    monkeypatch.setattr(module.os, "fdopen", Handle)
    with pytest.raises(OSError, match="injected write"):
        module.ArtifactStore(tmp_path).put_json("fixture", {"x": "large"})
    assert not list(tmp_path.glob("*.tmp")) and not list(tmp_path.rglob("*.json"))


def test_fdopen_failure_closes_descriptor_and_removes_temp(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", 1)
    descriptors = []
    original = module.tempfile.mkstemp
    def create(*args, **kwargs):
        fd, path = original(*args, **kwargs)
        descriptors.append(fd)
        return fd, path
    def fail(*args, **kwargs):
        raise OSError("injected fdopen")
    monkeypatch.setattr(module.tempfile, "mkstemp", create)
    monkeypatch.setattr(module.os, "fdopen", fail)
    with pytest.raises(OSError, match="injected fdopen"):
        module.ArtifactStore(tmp_path).put_json("fixture", {"x": "large"})
    assert len(descriptors) == 1
    with pytest.raises(OSError):
        module.os.fstat(descriptors[0])
    assert not list(tmp_path.glob("*.tmp")) and not list(tmp_path.rglob("*.json"))


def test_small_probe_buffer_released_before_public_encoding(tmp_path, monkeypatch):
    import inspect
    original = module.canonical_json_bytes
    calls = []
    def encode(value):
        frame = inspect.currentframe().f_back
        assert frame.f_code.co_name == "_put"
        assert len(frame.f_locals["buffered"]) == 0
        calls.append(value)
        return original(value)
    monkeypatch.setattr(module, "_JSON_STREAM_THRESHOLD", 1000000)
    monkeypatch.setattr(module, "canonical_json_bytes", encode)
    module.ArtifactStore(tmp_path).put_json("fixture", {"x": "probe" * 1000})
    assert len(calls) == 1
