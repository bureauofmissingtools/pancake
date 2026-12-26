"""Test the native distribution boundary without publishing anything."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from release_updates import asset, deltas, package_sources, release_payload


class UpdateTests(unittest.TestCase):
    @patch('release_updates.urlopen')
    def test_publisher_identifies_itself_and_only_accepts_missing_feed(self, fetch):
        url = 'https://apt.pancake.penukonda.me/updates/stable.json'
        fetch.side_effect = HTTPError(url, 404, 'Not Found', {}, None)
        deltas({}, None, 'stable', None)
        request = fetch.call_args.args[0]
        self.assertEqual(request.full_url, url)
        self.assertIn('Pancake-Release/', request.get_header('User-agent'))
        fetch.side_effect = HTTPError(url, 403, 'Forbidden', {}, None)
        with self.assertRaises(HTTPError):
            deltas({}, None, 'stable', None)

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

    def test_platform_deltas_overlap_and_validate_both_bases(self):
        from io import BytesIO
        from threading import Barrier
        from release_updates import TARGETS, full_name

        with tempfile.TemporaryDirectory() as tmp:
            pool = Path(tmp)
            def packages(version):
                result = {}
                for target in TARGETS:
                    path = pool / full_name(version, target)
                    path.write_bytes(b"archive")
                    result[target] = {"full": asset(path)}
                return result

            previous = {"version": "1.0.0", "packages": packages("1.0.0")}
            current = {"version": "1.1.0", "packages": packages("1.1.0")}
            rendezvous = Barrier(2, timeout=3)
            def generate(tools, base, full, delta):
                rendezvous.wait()
                self.assertEqual(base.read_bytes(), b"archive")
                delta.write_bytes(b"patch")
                return True

            def response(request, **options):
                return BytesIO(b"{}" if request.full_url.endswith(".json") else b"archive")

            with (patch("release_updates.urlopen", response), patch("release_updates.tools"),
                  patch("release_updates.verify", return_value=previous), patch("release_updates.make_delta", generate)):
                deltas(current, pool, "stable", pool)
                for target in TARGETS:
                    delta = current["packages"][target]["delta"]
                    self.assertEqual(delta["base"], previous["packages"][target]["full"])
                    self.assertEqual(delta["patch"]["size"], 5)
                previous["packages"][TARGETS[0]]["full"]["sha256"] = "wrong"
                with patch("release_updates.make_delta", return_value=True) as make:
                    # Invalidate both to avoid performing any patch work on either package.
                    previous["packages"][TARGETS[1]]["full"]["sha256"] = "wrong"
                    with self.assertRaisesRegex(ValueError, "Unverified delta base"):
                        deltas(current, pool, "stable", pool)
                    make.assert_not_called()
