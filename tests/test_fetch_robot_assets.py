"""Pin, fetch and verify the robot-asset release artifact."""
from __future__ import annotations

import importlib.util
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
REPO = TOOLS.parent


def load_tool():
    spec = importlib.util.spec_from_file_location("fetch_robot_assets", TOOLS / "fetch_robot_assets.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FetchRobotAssetsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.tool = load_tool()

    def tearDown(self):
        self._tmp.cleanup()

    def source(self) -> Path:
        pack = self.root / "pack"
        (pack / "sub").mkdir(parents=True)
        (pack / "README.md").write_text("robot\n", encoding="utf-8")
        (pack / "sub" / "mesh.STL").write_bytes(b"solid\n")
        (pack / ".DS_Store").write_bytes(b"ignored")
        return pack

    def package(self, pack: Path, archive: Path, manifest: Path, **overrides) -> Path:
        document = {
            "schema": self.tool.SCHEMA,
            "name": pack.name,
            "archive": archive.name,
            "url": "",
            "sha256": self.tool.sha256_file(archive),
            "bytes": archive.stat().st_size,
            "manifest": manifest.name,
        }
        document.update(overrides)
        path = self.root / "package.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_create_fetch_verify_and_reverify(self):
        pack = self.source()
        archive = self.root / "pack.tar.gz"
        manifest = self.root / "files.sha256"
        digest, size = self.tool.create_archive(pack, archive, manifest)
        self.assertEqual((digest, size), (self.tool.sha256_file(archive), archive.stat().st_size))
        package = self.package(pack, archive, manifest)
        output = self.root / "out" / "pack"

        self.assertEqual(self.tool.main(["--package", str(package), "--archive", str(archive),
                                         "--output", str(output)]), 0)
        self.assertEqual(sorted(path.relative_to(output).as_posix()
                                for path in output.rglob("*") if path.is_file()),
                         ["README.md", "sub/mesh.STL"])
        self.assertEqual(self.tool.verify_tree(output, self.tool.read_manifest(manifest)), [])

        marker = output / "sub" / "mesh.STL"
        marker.write_bytes(b"tampered")
        self.assertEqual(self.tool.main(["--package", str(package), "--archive", str(archive),
                                         "--output", str(output)]), 1)
        self.assertEqual(marker.read_bytes(), b"tampered")

    def test_archive_is_deterministic(self):
        pack = self.source()
        first = self.root / "first.tar.gz"
        second = self.root / "second.tar.gz"
        self.tool.create_archive(pack, first)
        self.tool.create_archive(pack, second)
        self.assertEqual(self.tool.sha256_file(first), self.tool.sha256_file(second))

    def test_verify_reports_missing_extra_and_mismatch(self):
        pack = self.source()
        manifest = self.root / "files.sha256"
        self.tool.create_archive(pack, self.root / "pack.tar.gz", manifest)
        expected = self.tool.read_manifest(manifest)
        (pack / "README.md").write_text("changed\n", encoding="utf-8")
        (pack / "extra.txt").write_text("x\n", encoding="utf-8")
        (pack / "sub" / "mesh.STL").unlink()
        problems = self.tool.verify_tree(pack, expected)
        self.assertIn("sha256 mismatch: README.md", problems)
        self.assertIn("unexpected: extra.txt", problems)
        self.assertIn("missing: sub/mesh.STL", problems)

    def test_archive_digest_mismatch_is_rejected(self):
        pack = self.source()
        archive = self.root / "pack.tar.gz"
        manifest = self.root / "files.sha256"
        self.tool.create_archive(pack, archive, manifest)
        package = self.package(pack, archive, manifest, sha256="0" * 64)
        output = self.root / "out" / "pack"
        self.assertEqual(self.tool.main(["--package", str(package), "--archive", str(archive),
                                         "--output", str(output)]), 1)
        self.assertFalse(output.exists())

    def test_extract_rejects_traversal_and_links(self):
        archive = self.root / "evil.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            traversal = tarfile.TarInfo("pack/../evil")
            traversal.size = 1
            tar.addfile(traversal, io.BytesIO(b"x"))
        with self.assertRaises(self.tool.FetchError):
            self.tool.extract_archive(archive, self.root / "unpacked", "pack")
        self.assertFalse((self.root / "evil").exists())

        link_archive = self.root / "link.tar.gz"
        with tarfile.open(link_archive, "w:gz") as tar:
            link = tarfile.TarInfo("pack/link")
            link.type = tarfile.SYMTYPE
            link.linkname = "/etc/passwd"
            tar.addfile(link)
        with self.assertRaises(self.tool.FetchError):
            self.tool.extract_archive(link_archive, self.root / "unpacked-link", "pack")

    def test_existing_unverified_output_is_not_overwritten(self):
        pack = self.source()
        archive = self.root / "pack.tar.gz"
        manifest = self.root / "files.sha256"
        self.tool.create_archive(pack, archive, manifest)
        package = self.package(pack, archive, manifest)
        output = self.root / "out" / "pack"
        output.mkdir(parents=True)
        (output / "stale.txt").write_text("keep\n", encoding="utf-8")
        self.assertEqual(self.tool.main(["--package", str(package), "--archive", str(archive),
                                         "--output", str(output)]), 1)
        self.assertEqual((output / "stale.txt").read_text(encoding="utf-8"), "keep\n")

    def test_committed_manifests_match_files_manifest(self):
        hashes = self.tool.read_manifest(REPO / "robot-assets" / "files.sha256")
        for name in ("delivery_manifest.json", "assets_manifest.json"):
            self.assertEqual(self.tool.sha256_file(REPO / "robot-assets" / name), hashes[name])

    def test_read_manifest_rejects_unsafe_paths(self):
        manifest = self.root / "bad.sha256"
        manifest.write_text("0" * 64 + "  ../escape\n", encoding="utf-8")
        with self.assertRaises(self.tool.FetchError):
            self.tool.read_manifest(manifest)


if __name__ == "__main__":
    unittest.main()
