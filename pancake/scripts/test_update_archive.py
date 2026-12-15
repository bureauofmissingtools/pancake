"""End-to-end signed archive tests on the Ubuntu release host."""
from pathlib import Path
import json
import os
import subprocess
import tempfile
import unittest

from release_updates import apt_index, package_sources, run, sign, verify


class ArchiveTests(unittest.TestCase):
    """Use ephemeral test keys. No installation, privileged writes or network access."""

    def test_signer_matches_embedded_key_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = Path(tmp) / 'public.hex'
            private = run('openssl', 'genpkey', '-algorithm', 'Ed25519', stdout=subprocess.PIPE).stdout
            public = run('openssl', 'pkey', '-pubout', '-outform', 'DER',
                         input=private, stdout=subprocess.PIPE).stdout
            key.write_text(public[-32:].hex())
            envelope = json.loads(sign({'version': '1.2.3'}, private.decode(), key))
            self.assertEqual(verify(envelope, key)['version'], '1.2.3')
            envelope['body'] = '{}'
            with self.assertRaises(subprocess.CalledProcessError):
                verify(envelope, key)

    def test_signed_apt_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / 'keys'
            home.mkdir(mode=0o700)
            gpg = ['gpg', '--homedir', home, '--batch']
            run(*gpg, '--passphrase', '', '--quick-gen-key', 'Pancake Test', 'ed25519', 'sign', '0')
            secret = run(*gpg, '-a', '--export-secret-keys', stdout=subprocess.PIPE).stdout
            public = root / 'public.asc'
            run(*gpg, '-o', public, '-a', '--export')
            repo = root / 'archive'
            pool = repo / 'pool'
            pool.mkdir(parents=True)
            package = root / 'package'
            (package / 'DEBIAN').mkdir(parents=True)
            control = ('Package: pancake\nVersion: 1.0.0\nArchitecture: amd64\n'
                       'Maintainer: Tests <test@example.org>\nDescription: Archive fixture\n')
            (package / 'DEBIAN/control').write_text(control)
            archive = pool / 'pancake_1.0.0_amd64.deb'
            run('dpkg-deb', '--build', package, archive)
            apt_index(repo, 'stable', secret.decode(), public)
            sources = root / 'pancake.list'
            sources.write_text(f'deb [arch=amd64 signed-by={public}] file:{repo} stable main\n')
            status = root / 'status'
            status.write_text('Status: install ok installed\n' + control.replace('1.0.0', '0.9.0'))
            package_sources(root / 'install', '1.0.0')
            preferences = root / 'install/etc/apt/preferences.d'
            lists = root / 'lists'
            (lists / 'partial').mkdir(parents=True)
            apt = ['apt-get', '-o', f'Dir::Etc::sourcelist={sources}', '-o', 'Dir::Etc::sourceparts=-',
                   '-o', f'Dir::State::lists={lists}', '-o', f'Dir::State::status={status}',
                   '-o', f'Dir::Cache={root}', '-o', f'Dir::Etc::preferencesparts={preferences}']
            run(*apt, 'update', '--error-on=any', cwd=root)
            plan = run(*apt, '-s', 'install', '--only-upgrade', 'pancake', cwd=root,
                       env={**os.environ, 'LC_ALL': 'C'}, stdout=subprocess.PIPE)
            self.assertIn(b'Inst pancake [0.9.0] (1.0.0', plan.stdout)
            run(*apt, 'download', 'pancake=1.0.0', cwd=root)
            self.assertEqual(archive.read_bytes(), (root / archive.name).read_bytes())
