#!/usr/bin/env python3
"""Fetch and verify the pinned robot-asset package.

The robot meshes are a separate release artifact, not part of the source checkout: their
provenance and licence terms differ from this repository's MIT licence. `robot-assets/`
pins the release archive and every extracted file, so a checkout plus one command
reproduces the runtime asset directory byte for byte.

    python tools/fetch_robot_assets.py --output external/robot_assets_isaaclab3_validated_20261203
    python tools/fetch_robot_assets.py --archive robot_assets.tar.gz --output external/robot_assets
    python tools/fetch_robot_assets.py --create out.tar.gz --source <pack-dir> \
        --write-manifest robot-assets/files.sha256
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PACKAGE = ROOT / "robot-assets" / "package.json"
SCHEMA = "datafarm.robot-assets/1"
CHUNK = 1 << 20
IGNORED_NAMES = {".DS_Store", "__pycache__"}


class FetchError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def _ignored(relative: PurePosixPath) -> bool:
    return any(part in IGNORED_NAMES for part in relative.parts) or relative.suffix == ".pyc"


def hash_tree(root: Path) -> dict[str, str]:
    root = Path(root)
    if not root.is_dir():
        raise FetchError(f"{root}: not a directory")
    hashes: dict[str, str] = {}
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(directory)
        for name in dirnames:
            if (base / name).is_symlink():
                raise FetchError(f"{(base / name).relative_to(root)}: symlink not allowed")
        dirnames[:] = sorted(name for name in dirnames if name not in IGNORED_NAMES)
        for name in sorted(filenames):
            path = base / name
            relative = PurePosixPath(path.relative_to(root).as_posix())
            if _ignored(relative):
                continue
            if path.is_symlink() or not path.is_file():
                raise FetchError(f"{relative}: not a regular file")
            hashes[str(relative)] = sha256_file(path)
    return hashes


def write_manifest(path: Path, hashes: dict[str, str]) -> None:
    text = "".join(f"{hashes[name]}  {name}\n" for name in sorted(hashes))
    Path(path).write_text(text, encoding="utf-8")


def read_manifest(path: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        fields = line.split(None, 1)
        if len(fields) != 2:
            raise FetchError(f"{path}:{number}: expected '<sha256>  <path>'")
        digest, name = fields
        name = name.lstrip("*")
        relative = PurePosixPath(name)
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise FetchError(f"{path}:{number}: invalid sha256")
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise FetchError(f"{path}:{number}: unsafe path {name!r}")
        if name in hashes:
            raise FetchError(f"{path}:{number}: duplicate path {name!r}")
        hashes[name] = digest
    if not hashes:
        raise FetchError(f"{path}: empty manifest")
    return hashes


def verify_tree(root: Path, expected: dict[str, str]) -> list[str]:
    try:
        actual = hash_tree(root)
    except FetchError as error:
        return [str(error)]
    problems = [f"missing: {name}" for name in sorted(expected.keys() - actual.keys())]
    problems += [f"unexpected: {name}" for name in sorted(actual.keys() - expected.keys())]
    problems += [f"sha256 mismatch: {name}" for name in sorted(expected.keys() & actual.keys())
                 if expected[name] != actual[name]]
    return problems


def create_archive(source: Path, archive: Path, manifest: Path | None = None) -> tuple[str, int]:
    source = Path(source).resolve()
    hashes = hash_tree(source)
    if manifest is not None:
        write_manifest(manifest, hashes)
    archive = Path(archive)
    archive.parent.mkdir(parents=True, exist_ok=True)
    with archive.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as tar:
                for name in sorted(hashes):
                    path = source / name
                    info = tar.gettarinfo(str(path), arcname=f"{source.name}/{name}")
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    info.mtime = 0
                    info.mode = 0o644
                    with path.open("rb") as handle:
                        tar.addfile(info, handle)
    return sha256_file(archive), archive.stat().st_size


def extract_archive(archive: Path, destination: Path, root_name: str) -> None:
    destination = Path(destination)
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        for member in members:
            relative = PurePosixPath(member.name)
            if relative.is_absolute() or ".." in relative.parts or not relative.parts:
                raise FetchError(f"{member.name!r}: unsafe archive member")
            if relative.parts[0] != root_name:
                raise FetchError(f"{member.name!r}: expected top-level {root_name!r}")
            if member.issym() or member.islnk() or member.isdev():
                raise FetchError(f"{member.name!r}: links and devices are not allowed")
            if not (member.isfile() or member.isdir()):
                raise FetchError(f"{member.name!r}: unsupported archive member")
        destination.mkdir(parents=True, exist_ok=False)
        for member in members:
            target = destination / PurePosixPath(member.name)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            source = tar.extractfile(member)
            if source is None:
                raise FetchError(f"{member.name!r}: unreadable archive member")
            with source, target.open("wb") as handle:
                shutil.copyfileobj(source, handle, CHUNK)


def load_package(path: Path) -> dict:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if document.get("schema") != SCHEMA:
        raise FetchError(f"{path}: expected schema {SCHEMA}")
    for key in ("name", "archive", "url", "sha256", "bytes", "manifest"):
        if key not in document:
            raise FetchError(f"{path}: missing {key!r}")
    if not isinstance(document["bytes"], int) or document["bytes"] <= 0:
        raise FetchError(f"{path}: 'bytes' must be a positive integer")
    return document


def verify_archive(path: Path, package: dict) -> None:
    size = Path(path).stat().st_size
    if size != package["bytes"]:
        raise FetchError(f"{path}: expected {package['bytes']} bytes, got {size}")
    digest = sha256_file(path)
    if digest != package["sha256"]:
        raise FetchError(f"{path}: sha256 mismatch (expected {package['sha256']}, got {digest})")


def download(url: str, destination: Path) -> None:
    if not url:
        raise FetchError("no archive URL: pass --archive or set 'url' in package.json")
    request = urllib.request.Request(url, headers={"User-Agent": "datafarm-robot-assets/1"})
    with urllib.request.urlopen(request, timeout=180) as response, Path(destination).open("wb") as handle:
        shutil.copyfileobj(response, handle, CHUNK)


def fetch(package_path: Path, output: Path, *, archive: Path | None = None, url: str | None = None) -> str:
    package_path = Path(package_path).resolve()
    package = load_package(package_path)
    expected = read_manifest(package_path.parent / package["manifest"])
    output = Path(output)
    if output.exists():
        problems = verify_tree(output, expected)
        if not problems:
            return f"verified existing {output}"
        raise FetchError(f"{output}: exists but failed verification; remove it to fetch again:\n"
                         + "\n".join(problems[:10]))
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=f".{package['name']}.", dir=output.parent))
    try:
        if archive is not None:
            source_archive = Path(archive)
        else:
            source_archive = temporary / package["archive"]
            download(url or package["url"], source_archive)
        verify_archive(source_archive, package)
        unpacked = temporary / "unpacked"
        extract_archive(source_archive, unpacked, package["name"])
        problems = verify_tree(unpacked / package["name"], expected)
        if problems:
            raise FetchError("extracted package failed verification:\n" + "\n".join(problems[:10]))
        os.replace(unpacked / package["name"], output)
        return f"fetched and verified {output}"
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--url")
    parser.add_argument("--create", type=Path, metavar="ARCHIVE")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--write-manifest", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.create is not None:
            if args.source is None:
                parser.error("--create requires --source")
            digest, size = create_archive(args.source, args.create, args.write_manifest)
            print(f"{args.create}: {size} bytes sha256 {digest}")
            return 0
        package = load_package(args.package)
        output = args.output or ROOT / "external" / package["name"]
        print(fetch(args.package, output, archive=args.archive, url=args.url))
        return 0
    except (FetchError, OSError, tarfile.TarError, urllib.error.URLError) as error:
        print(f"fetch_robot_assets: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
