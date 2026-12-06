"""Source-bound local USD asset inventory (layers, textures and explicit modules).

This inventories authored asset paths, not native MDL imports, rendering readiness,
or a simulation acceptance certificate. USD is optional and imported only on discovery.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat
import tempfile
from typing import Mapping, Iterable


class InventoryError(RuntimeError):
    """Missing, changed, unsupported or unbound source dependency."""


def _identity(info: os.stat_result) -> tuple[int, ...]:
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def read_regular_bytes(path: str | Path, *, max_bytes: int = 128 * 1024 * 1024) -> dict:
    """Retain exactly declared bytes plus a one-byte EOF probe; never read devices.

    Direct symlinks are rejected. Callers may separately resolve *trusted* aliases
    before this API, but must retain their alias provenance themselves. O_NONBLOCK
    avoids a raced FIFO open; this is not a wall-clock timeout for filesystem I/O.
    POSIX safe-open flags are mandatory (unsupported platforms fail closed).
    """
    path = Path(os.path.abspath(path))
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise InventoryError(f"Not a regular nonsymlink source: {path}")
    if max_bytes < 0 or before.st_size > max_bytes:
        raise InventoryError(f"Source exceeds byte budget ({max_bytes}): {path}")
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_NONBLOCK"):
        raise InventoryError("Safe nofollow/nonblocking source open unavailable")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode) or _identity(opened) != _identity(before):
            raise InventoryError(f"Source substituted before read: {path}")
        chunks = []
        remaining = opened.st_size
        while remaining:
            position = os.lseek(fd, 0, os.SEEK_CUR)
            chunk = os.read(fd, min(remaining, 1024 * 1024))
            if not chunk:
                raise InventoryError(f"Early EOF: {path}")
            if os.lseek(fd, 0, os.SEEK_CUR) - position != len(chunk):
                raise InventoryError(f"Nonadvancing source read: {path}")
            chunks.append(chunk)
            remaining -= len(chunk)
        if os.read(fd, 1):
            raise InventoryError(f"Bytes beyond declared size: {path}")
        after = os.fstat(fd)
        if _identity(after) != _identity(before):
            raise InventoryError(f"Source changed during read: {path}")
    finally:
        os.close(fd)
    if _identity(path.lstat()) != _identity(before):
        raise InventoryError(f"Source path changed during read: {path}")
    raw = b"".join(chunks)
    digest = hashlib.sha256(raw).hexdigest()
    return {"path": str(path), "bytes": raw, "size_bytes": len(raw),
            "sha256_before": digest, "sha256_after": digest,
            "identity_before": list(_identity(before)),
            "identity_after": list(_identity(after)),
            "read_policy": "retained bytes; fstat/lstat unchanged; size-bounded EOF probe"}


def hash_regular_file(path: str | Path, *, max_bytes: int = 128 * 1024 * 1024) -> str:
    """Bounded verified ordinary-file SHA256; no until-EOF iteration."""
    return read_regular_bytes(path, max_bytes=max_bytes)["sha256_after"]


def discover_usd_inventory(
    roots: Iterable[str | Path], *, module_bindings: Mapping[str, str | Path] | None = None,
    max_file_bytes: int = 128 * 1024 * 1024, max_total_bytes: int = 512 * 1024 * 1024,
    max_files: int = 10000,
) -> dict:
    """Return JSON-serializable file pins and authored-reference edges.

    Parse each USD from a private copy of retained bytes, not a composed Stage.
    Resolve asset paths against the original layer anchor; recursively inspect USD
    layers and pin non-USD assets. Explicit bindings apply ONLY to unresolved .mdl
    module names. Unresolved, remote, packaged and UDIM references fail closed.
    Rehash all sources at completion. Original source files are never written.
    """
    from pxr import Ar, Sdf, UsdUtils

    bindings = {str(k): str(v) for k, v in (module_bindings or {}).items()}
    resolver = Ar.GetResolver()
    files: dict[str, dict] = {}
    edges = []
    total = 0
    roots = [str(Path(os.path.abspath(p))) for p in roots]
    if not roots:
        raise InventoryError("At least one USD source root required")

    def visit(source: str) -> None:
        nonlocal total
        source = str(Path(os.path.abspath(source)))  # deliberately not resolve symlinks
        if source in files:
            return
        if len(files) >= max_files:
            raise InventoryError("Asset inventory file budget exceeded")
        retained = read_regular_bytes(source, max_bytes=max_file_bytes)
        total += retained["size_bytes"]
        if total > max_total_bytes:
            raise InventoryError("Asset inventory total byte budget exceeded")
        suffix = Path(source).suffix.lower()
        if suffix == ".usdz":
            raise InventoryError("Packaged USD requires explicit package inventory")
        is_layer = suffix in (".usd", ".usda", ".usdc")
        files[source] = {k: v for k, v in retained.items() if k != "bytes"}
        files[source]["kind"] = "usd_layer" if is_layer else "asset_file"
        if not is_layer:
            return
        # Binary USDC and text USDA both supported without rereading original bytes.
        with tempfile.TemporaryDirectory(prefix="datafarm-usd-inventory-") as directory:
            copy = Path(directory) / ("retained" + suffix)
            copy.write_bytes(retained["bytes"])
            layer = Sdf.Layer.OpenAsAnonymous(str(copy))
            if layer is None:
                raise InventoryError(f"Unable to parse retained USD: {source}")
            references = []

            def observe(ref: str) -> str:
                if ref:
                    references.append(ref)
                return ref

            UsdUtils.ModifyAssetPaths(layer, observe)
            for ref in sorted(set(references)):
                if "://" in ref or "<UDIM>" in ref or "[" in ref:
                    raise InventoryError(f"Unsupported/unbound asset reference: {ref}")
                identifier = resolver.CreateIdentifier(ref, Ar.ResolvedPath(source))
                resolved = str(resolver.Resolve(identifier))
                explicit = None
                if not resolved and ref in bindings:
                    if Path(ref).suffix.lower() != ".mdl" or Path(ref).name != ref:
                        raise InventoryError(f"Only native MDL module names may be explicitly bound: {ref}")
                    resolved = bindings[ref]
                    explicit = {"module_name": ref, "local_path": str(Path(os.path.abspath(resolved)))}
                if not resolved:
                    raise InventoryError(f"Unresolved dependency: {source} -> {ref}")
                target = str(Path(os.path.abspath(resolved)))
                edges.append({"source_layer": source, "authored_asset": ref,
                              "resolved_path": target, "explicit_module_binding": explicit})
                visit(target)

    for root in roots:
        visit(root)
    # Fresh bytes, not stat-only reuse: fail if any source changed since retention.
    for path, row in files.items():
        digest = hash_regular_file(path, max_bytes=max_file_bytes)
        if digest != row["sha256_before"]:
            raise InventoryError(f"Source bytes changed during inventory: {path}")
        row["sha256_after"] = digest
    return {"schema": "datafarm.usd-asset-inventory/1", "roots": roots,
            "files": files, "edges": edges, "total_size_bytes": total,
            "scope": "authored local USD asset references and explicit module pins",
            "native_module_dependencies_closed": False,
            "source_bytes_verified_unchanged": True}
