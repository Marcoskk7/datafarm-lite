"""CPU fixtures for retained-byte USD inventory; never launches a simulator."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from datafarm.adapters.sim import usd_inventory as inv


class RegularFileTests(unittest.TestCase):
    def test_regular_digest_and_budget(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'a'; p.write_bytes(b'abc')
            self.assertEqual(inv.hash_regular_file(p), hashlib.sha256(b'abc').hexdigest())
            with self.assertRaises(inv.InventoryError):
                inv.read_regular_bytes(p, max_bytes=2)

    def test_fifo_and_device_rejected_before_open(self):
        if os.name != 'posix': self.skipTest('POSIX safe open contract')
        with tempfile.TemporaryDirectory() as d:
            fifo = Path(d) / 'fifo'; os.mkfifo(fifo)
            with patch.object(inv.os, 'open', side_effect=AssertionError('must not open')):
                with self.assertRaises(inv.InventoryError): inv.read_regular_bytes(fifo)
                with self.assertRaises(inv.InventoryError): inv.read_regular_bytes('/dev/zero')

    def test_symlink_rejected(self):
        if os.name != 'posix': self.skipTest('POSIX symlink fixture')
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'a'; p.write_bytes(b'abc')
            link = Path(d) / 'link'; link.symlink_to(p)
            with self.assertRaises(inv.InventoryError): inv.read_regular_bytes(link)

    def test_mutation_during_read_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'a'; p.write_bytes(b'abc'); original = os.read
            changed = False
            def mutate(fd, size):
                nonlocal changed
                raw = original(fd, size)
                if not changed:
                    changed = True; p.write_bytes(b'abcdef')
                return raw
            with patch.object(inv.os, 'read', side_effect=mutate):
                with self.assertRaises(inv.InventoryError): inv.read_regular_bytes(p)

    def test_regular_replaced_by_fifo_before_open(self):
        if os.name != 'posix': self.skipTest('POSIX safe open contract')
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'a'; p.write_bytes(b'abc'); original = os.open
            def swap(path, flags):
                self.assertTrue(flags & os.O_NONBLOCK)
                Path(path).unlink(); os.mkfifo(path)
                return original(path, flags)
            with patch.object(inv.os, 'open', side_effect=swap):
                with self.assertRaises(inv.InventoryError): inv.read_regular_bytes(p)


class USDInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try: from pxr import Sdf
        except ImportError: raise unittest.SkipTest('usd-core optional dependency unavailable')

    def fixture(self, root):
        (root / 'nested').mkdir()
        (root / 'nested/texture.png').write_bytes(b'opaque-texture-bytes')
        (root / 'nested/material.usda').write_text('#usda 1.0\ndef Shader "S" {\n asset inputs:file = @texture.png@\n}\n')
        (root / 'root.usda').write_text('#usda 1.0\n( subLayers = [@nested/material.usda@] )\n')
        return root / 'root.usda'

    def test_nested_texture_and_before_after(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d); source = self.fixture(r)
            result = inv.discover_usd_inventory([source])
            self.assertEqual(len(result['files']), 3)
            self.assertIn(str(r/'nested/texture.png'), result['files'])
            self.assertFalse(result['native_module_dependencies_closed'])
            for row in result['files'].values():
                self.assertEqual(row['sha256_before'], row['sha256_after'])

    def test_missing_nested_texture(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d); source = self.fixture(r); (r/'nested/texture.png').unlink()
            with self.assertRaises(inv.InventoryError): inv.discover_usd_inventory([source])

    def test_explicit_mdl_binding(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d); source = r/'root.usda'; mdl = r/'Module.mdl'
            source.write_text('#usda 1.0\ndef Shader "S" {\n asset info:mdl:sourceAsset = @UnresolvedExample.mdl@\n}\n')
            mdl.write_bytes(b'import native resource;')
            with self.assertRaises(inv.InventoryError): inv.discover_usd_inventory([source])
            result = inv.discover_usd_inventory([source], module_bindings={'UnresolvedExample.mdl':mdl})
            self.assertIn(str(mdl), result['files'])
            self.assertFalse(result['native_module_dependencies_closed'])

    def test_mutation_after_retention_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d); source = self.fixture(r); original = inv.read_regular_bytes
            mutated = False
            def read(path, **kw):
                nonlocal mutated
                result = original(path, **kw)
                if Path(path) == source and not mutated:
                    mutated = True; source.write_text('#usda 1.0\ndef Xform "Changed" {}\n')
                return result
            with patch.object(inv, 'read_regular_bytes', side_effect=read):
                with self.assertRaisesRegex(inv.InventoryError, 'changed'): inv.discover_usd_inventory([source])

    def test_retained_usdc_and_cycle(self):
        from pxr import Sdf
        with tempfile.TemporaryDirectory() as d:
            r = Path(d); a = r/'a.usda'; b = r/'b.usdc'
            a.write_text('#usda 1.0\n( subLayers = [@b.usdc@] )\n')
            layer = Sdf.Layer.CreateNew(str(b)); layer.subLayerPaths = ['a.usda']; layer.Save()
            result = inv.discover_usd_inventory([a])
            self.assertEqual(len(result['files']), 2)


if __name__ == '__main__': unittest.main(verbosity=2)
