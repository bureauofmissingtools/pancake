"""Test the native distribution boundary without publishing anything."""
import tempfile
import unittest
from pathlib import Path

from release_updates import asset, package_sources, release_payload


class UpdateTests(unittest.TestCase):
    def test_archive_bounds(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'pancake.deb'
            path.touch()
            with self.assertRaises(ValueError):
                asset(path)
            path.write_bytes(b'abc')
            self.assertEqual(asset(path)['sha256'], 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')

    def test_no_unsigned_or_incomplete_feed(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises((ValueError, FileNotFoundError)):
                release_payload(Path(directory), '1.0.0', 'changes')

    def test_stable_deb_uses_only_pancake_key(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package_sources(root, '1.2.3')
            text = (root / 'etc/apt/sources.list.d/pancake.sources').read_text()
            self.assertIn('URIs: https://apt.pancake.penukonda.me', text)
            self.assertIn('Signed-By: /usr/share/keyrings/pancake.asc', text)
            self.assertIn('Suites: stable', text)
            self.assertNotIn('Trusted:', text)
            self.assertTrue((root / 'usr/share/keyrings/pancake.asc').is_file())
