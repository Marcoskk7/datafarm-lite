from __future__ import annotations

import json
import hashlib
import io
import os
import tempfile
from pathlib import Path
from typing import Any, Mapping

from datafarm.kernel.artifacts import ArtifactDocument, ArtifactRef, GateReceipt, IRKind
from datafarm.kernel.io import atomic_write_bytes, sha256_bytes
from datafarm.kernel.file_lock import exclusive_lock
from datafarm.kernel.schema import (
    SchemaError,
    canonical_json_bytes,
    validate_artifact,
    validate_gate_receipt,
)


_JSON_STREAM_THRESHOLD = 8 * 1024 * 1024
_JSON_CHUNK_CHARS = 65536


def _json_chunks(value):
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"),
                               ensure_ascii=False, allow_nan=False)
    try:
        for token in encoder.iterencode(value):
            for start in range(0, len(token), _JSON_CHUNK_CHARS):
                yield token[start:start + _JSON_CHUNK_CHARS].encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise SchemaError(f"value is not canonical JSON: {exc}") from exc


def _same_stream(left, right):
    while True:
        a, b = left.read(65536), right.read(65536)
        if a != b:
            return False
        if not a:
            return True


class ArtifactIntegrityError(RuntimeError):
    pass


class ArtifactStore:
    """不可变的内容寻址 JSON 存储。

    存储拥有位置信息。文档只包含摘要引用，绝不包含宿主文件系统路径，
    因此运行可以在不重写其证据图的情况下迁移。
    """

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def put_document(self, document: ArtifactDocument) -> ArtifactRef:
        validate_artifact(document)
        return self._put(document.kind.value, document.to_dict())

    def put_receipt(self, receipt: GateReceipt) -> ArtifactRef:
        validate_gate_receipt(receipt)
        reference = self._put("gate-receipt", receipt.to_dict())
        self._index_receipt(receipt.subject_sha256, reference.sha256)
        return reference

    def receipts_for(self, subject_sha256: str) -> list[tuple[ArtifactRef, GateReceipt]]:
        """返回主题为 ``subject_sha256`` 的所有已存 gate 回执。

        ``index/`` 下的主题索引是非权威的查找辅助：每个命中项都会
        按摘要重新加载（校验完整性与 schema），并重新比对主题。
        """

        if len(subject_sha256) != 64 or any(char not in "0123456789abcdef" for char in subject_sha256):
            raise SchemaError("subject digest must be lowercase SHA-256")
        candidates: set[str] = set()
        directory = self._subject_index_dir(subject_sha256)
        if directory.is_dir():
            candidates.update(entry.name for entry in directory.iterdir() if len(entry.name) == 64)
        found: list[tuple[ArtifactRef, GateReceipt]] = []
        for digest in sorted(candidates):
            reference = ArtifactRef(kind="gate-receipt", sha256=digest)
            receipt = self.receipt(reference)
            if receipt.subject_sha256 == subject_sha256:
                found.append((reference, receipt))
        return found

    def _subject_index_dir(self, subject_sha256: str) -> Path:
        return self.root / "index" / "receipts-by-subject" / subject_sha256[:2] / subject_sha256

    def _index_receipt(self, subject_sha256: str, receipt_sha256: str) -> None:
        directory = self._subject_index_dir(subject_sha256)
        directory.mkdir(parents=True, exist_ok=True)
        marker = directory / receipt_sha256
        if not marker.exists():
            marker.touch()

    def put_json(self, kind: str, value: Mapping[str, Any]) -> ArtifactRef:
        """在通过可移植 JSON 校验后存储非 IR 证据。"""

        return self._put(kind, dict(value))

    def put_bytes(self, kind: str, value: bytes, *, media_type: str) -> ArtifactRef:
        """存储不可变的非 JSON 证据，例如视频、HDF5 或图像。"""

        if not isinstance(value, bytes):
            raise TypeError("blob value must be bytes")
        if "/" not in media_type or media_type == "application/json":
            raise ValueError("blob media_type must be non-JSON and contain '/'")
        digest = sha256_bytes(value)
        destination = self._path(digest, media_type)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            if destination.read_bytes() != value:
                raise ArtifactIntegrityError(f"content collision at {digest}")
        else:
            atomic_write_bytes(destination, value)
        return ArtifactRef(kind=kind, sha256=digest, media_type=media_type)

    def _put(self, kind: str, value: Mapping[str, Any]) -> ArtifactRef:
        # Validate independently; transport encoding never replaces schema rules.
        from datafarm.kernel.schema import _validate_portable_value
        _validate_portable_value(value)
        temporary = None
        handle = None
        buffered = bytearray()
        hasher = hashlib.sha256()
        try:
            for chunk in _json_chunks(value):
                if handle is None and len(buffered) + len(chunk) <= _JSON_STREAM_THRESHOLD:
                    buffered.extend(chunk)
                    continue
                if handle is None:
                    descriptor, temporary = tempfile.mkstemp(prefix=".json-stream-", suffix=".tmp", dir=self.root)
                    try:
                        handle = os.fdopen(descriptor, "wb")
                    except BaseException:
                        os.close(descriptor)
                        raise
                    handle.write(buffered)
                    hasher.update(buffered)
                    buffered.clear()
                handle.write(chunk)
                hasher.update(chunk)
            if handle is None:
                # Preserve the public byte API and small-artifact spy contracts.
                buffered.clear()
                encoded = canonical_json_bytes(value)
                digest = sha256_bytes(encoded)
            else:
                handle.flush()
                os.fsync(handle.fileno())
                handle.close()
                handle = None
                digest = hasher.hexdigest()
                encoded = None
            destination = self._path(digest, "application/json")
            destination.parent.mkdir(parents=True, exist_ok=True)
            locks = self.root / ".publish-locks"
            locks.mkdir(exist_ok=True)
            # Persistent lock inode: never unlink while another publisher may wait.
            with (locks / (digest + ".lock")).open("a+b") as lock:
                if os.fstat(lock.fileno()).st_size == 0:
                    lock.write(b"0")
                    lock.flush()
                with exclusive_lock(lock):
                    if destination.exists():
                        with destination.open("rb") as existing:
                            if temporary is None:
                                with io.BytesIO(encoded) as candidate:
                                    equal = _same_stream(existing, candidate)
                            else:
                                with open(temporary, "rb") as candidate:
                                    equal = _same_stream(existing, candidate)
                        if not equal:
                            raise ArtifactIntegrityError(f"content collision at {digest}")
                    elif temporary is None:
                        atomic_write_bytes(destination, encoded)
                    else:
                        # Cooperative publishers hold the lock. Arbitrary external
                        # writers can bypass it; this is not a strong immutability boundary.
                        os.replace(temporary, destination)
            return ArtifactRef(kind=kind, sha256=digest)
        finally:
            if handle is not None:
                handle.close()
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass

    def load(self, reference: ArtifactRef) -> dict[str, Any]:
        path = self._path(reference.sha256, reference.media_type)
        try:
            encoded = path.read_bytes()
        except OSError as exc:
            raise ArtifactIntegrityError(f"missing artifact {reference.sha256}") from exc
        actual = sha256_bytes(encoded)
        if actual != reference.sha256:
            raise ArtifactIntegrityError(
                f"artifact digest mismatch: expected {reference.sha256}, got {actual}"
            )
        if reference.media_type != "application/json":
            raise ArtifactIntegrityError(
                f"artifact {reference.sha256} is {reference.media_type}; use load_bytes"
            )
        try:
            value = json.loads(encoded)
        except json.JSONDecodeError as exc:
            raise ArtifactIntegrityError(f"artifact {reference.sha256} is not JSON") from exc
        if not isinstance(value, dict):
            raise ArtifactIntegrityError(f"artifact {reference.sha256} is not an object")
        if reference.kind in {item.value for item in IRKind}:
            validate_artifact(value)
        elif reference.kind == "gate-receipt":
            validate_gate_receipt(value)
        return value

    def load_bytes(self, reference: ArtifactRef) -> bytes:
        path = self._path(reference.sha256, reference.media_type)
        try:
            encoded = path.read_bytes()
        except OSError as exc:
            raise ArtifactIntegrityError(f"missing artifact {reference.sha256}") from exc
        actual = sha256_bytes(encoded)
        if actual != reference.sha256:
            raise ArtifactIntegrityError(
                f"artifact digest mismatch: expected {reference.sha256}, got {actual}"
            )
        return encoded

    def document(self, reference: ArtifactRef) -> ArtifactDocument:
        return ArtifactDocument.from_dict(self.load(reference))

    def receipt(self, reference: ArtifactRef) -> GateReceipt:
        return GateReceipt.from_dict(self.load(reference))

    def _path(self, digest: str, media_type: str) -> Path:
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise SchemaError("artifact digest must be lowercase SHA-256")
        suffix = ".json" if media_type == "application/json" else ".blob"
        return self.root / "sha256" / digest[:2] / f"{digest}{suffix}"
