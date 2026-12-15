"""Apply the actual native package to a disposable earlier installation on the build host."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
from zipfile import ZipFile

from release_support import smoke_stack, SOURCE
from release_updates import full_name, run


def smoke(payload, dist, version):
    """No system installation, user workspace, live channel, or signing secret is needed."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        cache = root / 'packages'
        cache.mkdir()
        if sys.platform == 'darwin':
            archive = dist / full_name(version, 'macos-arm64')
            install = root / 'Pancake Stacker.app'
            shutil.copytree(payload, install)
            app = install / 'Contents/MacOS'
            helper = app / 'UpdateMac'
            cli = app / 'pancake-cli'
            metadata = install / 'Contents/Resources/sq.version'
        elif sys.platform == 'win32':
            archive = dist / full_name(version, 'windows-x64')
            install = root / 'Pancake'
            app = install / 'current'
            shutil.copytree(payload, app)
            helper = install / 'Update.exe'
            cli = app / 'pancake-cli.exe'
            metadata = app / 'sq.version'
            with ZipFile(archive) as bundle:
                helper.write_bytes(bundle.read(next(n for n in bundle.namelist() if n.endswith('/Squirrel.exe'))))
                metadata.write_bytes(bundle.read(next(n for n in bundle.namelist() if n.endswith('.nuspec'))))
        else:
            raise ValueError('Expected a Velopack platform')
        original = metadata.read_bytes()
        current = f'<version>{version}</version>'.encode()
        if current not in original:
            raise ValueError('Installed version does not match the candidate')
        metadata.write_bytes(original.replace(current, b'<version>0.0.1</version>'))
        marker = app / 'old-installation'
        marker.touch()
        if sys.platform == 'darwin':
            marker.unlink()
            marker = install / 'Contents/Resources/old-installation'
            marker.touch()
            run('codesign', '--force', '--sign', '-', '--timestamp=none', install)
        run(helper, 'apply', '--silent', '--norestart', '--package', archive, '--root', install,
            '--packageDir', cache, timeout=240)
        if marker.exists() or metadata.read_bytes() != original:
            raise ValueError('Native helper did not replace the earlier installation')
        if sys.platform == 'darwin':
            run('codesign', '--verify', '--strict', '--deep', install)
        smoke_stack(cli, SOURCE.parent / 'assets/quickstart')


if __name__ == '__main__':
    smoke(Path(sys.argv[1]), Path(os.environ['RUNNER_TEMP']) / 'pancake-dist', os.environ['RELEASE_VERSION'])
