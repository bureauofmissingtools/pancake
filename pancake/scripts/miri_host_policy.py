#!/usr/bin/env python3
"""Bind cross-host Miri qualification to reviewed OS-neutral production source."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import re
import sys
import tomllib


# Track platform selection, including multiline attributes and native API imports.
# Repeated uses matter even when a file already has a host-specific branch.
PLATFORM = re.compile(
    r'\b(?:cfg|cfg_attr)\s*!?\s*\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)'
    r'|\b(?:std|core)\s*::\s*(?:os|arch)\b(?:\s*::\s*\w+)*'
    r'|\bCARGO_CFG_\w+\b'
)


def boundary(root):
    """Describe host selection and the locked graph independent of release numbering."""
    manifests = [root / 'Cargo.toml', *sorted(root.glob('crates/*/Cargo.toml'))]
    graph = {}
    versioned = {'pancake', 'pancake-cli', 'pancake-gui', 'pancake-web'}
    branches = {}
    crates = {}
    for manifest in manifests:
        crate = manifest.parent
        name = crate.relative_to(root).as_posix()
        config = tomllib.loads(manifest.read_text())
        package = config['package']
        crates[name] = package.get('name', name)
        # Only the version fields changed by release_plan are interchangeable.
        if crates[name] in versioned:
            package.pop('version', None)
        for scope in (config, *config.get('target', {}).values()):
            dep = scope.get('dependencies', {}).get('pancake')
            if isinstance(dep, dict) and dep.get('path') == '../..':
                dep.pop('version', None)
        graph[name] = config
        sources = list((crate / 'src').rglob('*.rs'))
        if (crate / 'build.rs').exists():
            sources.append(crate / 'build.rs')
        for path in sorted(sources):
            selectors = Counter()
            for match in PLATFORM.finditer(path.read_text()):
                item = re.sub(r'\s+', '', match.group())
                if re.search(r'target_|unix|windows|miri|::os|::arch|CARGO_CFG_', item):
                    selectors[item] += 1
            if selectors or path.name == 'build.rs':
                branches[path.relative_to(root).as_posix()] = dict(sorted(selectors.items()))
    lock = tomllib.loads((root / 'Cargo.lock').read_text())
    for package in lock.get('package', []):
        if 'source' not in package and package['name'] in versioned:
            package.pop('version', None)
    data = json.dumps([graph, lock], sort_keys=True).encode()
    return {'crates': crates, 'dependency_graph': hashlib.sha256(data).hexdigest(),
            'host_selectors': branches}


def validate(root):
    """Report every changed boundary before starting an expensive build."""
    policy = json.loads((root / 'assurance-platforms.json').read_text())
    errors = []
    if (policy['schema_version'] != 2 or policy['canonical_miri_host'] != 'Darwin'
            or policy['required_ci_job'] != 'nightly'):
        errors.append('Miri platform contract changed; review the canonical lane')
    pins = (root / 'scripts/tool-versions.sh').read_text().splitlines()
    if [line.partition('=')[2] for line in pins if line.startswith('PANCAKE_NIGHTLY=')] != [policy['nightly']]:
        errors.append('nightly tool pin changed')
    actual = boundary(root)
    if actual['dependency_graph'] != policy['dependency_graph']:
        errors.append('dependency graph or manifest changed')
    for field in ('crates', 'host_selectors'):
        for name in sorted(actual[field].keys() | policy[field].keys()):
            if actual[field].get(name) != policy[field].get(name):
                errors.append(f'{field} changed in {name}: {actual[field].get(name)}')
    if errors:
        raise ValueError('; '.join(errors) + '; review cross-host Miri boundary in assurance-platforms.json')
    return policy


def main():
    """Print local gates or fail if local execution would misstate Miri coverage."""
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    parser.add_argument('mode', choices=['describe', 'validate', 'all-plan', 'miri'])
    parser.add_argument('--host', default=platform.system(), help='Testable host classification; actual Miri is never simulated')
    args = parser.parse_args()
    try:
        if args.mode == 'describe':
            print(json.dumps(boundary(args.root.resolve()), indent=2))
            return 0
        policy = validate(args.root.resolve())
        if args.host not in ('Darwin', 'Linux'):
            raise ValueError(f'unclassified assurance host: {args.host}')
        if args.mode == 'miri':
            if args.host != policy['canonical_miri_host']:
                raise ValueError('Miri requires canonical Darwin host; Linux layout/branch checks and required macOS CI remain mandatory')
            print('Miri: executing required macOS pure-host tests; no Linux Miri pass is claimed.')
        elif args.mode == 'all-plan':
            if args.host == 'Darwin':
                gates = ['fast', 'test-full', 'coverage', 'deps', 'mutants', 'nightly', 'branches', 'guardrails']
                print('Miri: required local macOS execution in nightly gate.', file=sys.stderr)
            else:
                gates = ['fast', 'test-full', 'coverage', 'deps', 'mutants', 'layouts', 'branches', 'guardrails']
                print('Miri NOT RUN on Linux; required macOS CI job: nightly. Local all does not qualify the complete platform matrix.', file=sys.stderr)
            print('\n'.join(gates))
        else:
            print('Miri platform contract: host selectors and locked dependency graph match.')
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f'Miri platform contract: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
