#!/usr/bin/env python3
"""Dry-run the board's XNU patch chain on a sparse checkout of the kernel source (offline CI substitute).

The kernel step of CI applies the series named in board.toml [kernel] patch_series to XNU with
plain `git apply`, one failure per 25-minute run. This tool does the same on the Mac with only the
files the chain touches: a blob-less partial clone of apple-oss-distributions/xnu at the profile's
xnu_revision, a sparse checkout of those files, then every patch of the series in order.

    python3 scripts/check-xnu-patches.py [--work DIR] [--xnu-rev REV] [--stop-after N]

Needs the sibling checkouts UniXNU/ and UniXNU-sm8550-common/ next to this repository and the
GitHub network for the one-time fetch. Exit status 0 when every patch applies.
"""
import argparse
import pathlib
import re
import subprocess
import sys
import time

DEVICE = pathlib.Path(__file__).resolve().parents[1]
ROOT = DEVICE.parent
CORE = ROOT / 'UniXNU'
SOC = ROOT / 'UniXNU-sm8550-common'
XNU_GIT = 'https://github.com/apple-oss-distributions/xnu.git'


def git(cwd, *args, check=True, retries=1):
    for attempt in range(retries):
        result = subprocess.run(['git', '-C', str(cwd), *args], capture_output=True, text=True)
        if result.returncode == 0:
            return result.stdout
        if attempt + 1 < retries:
            time.sleep(15)   # GitHub is reachable only intermittently from some networks
            continue
        if check:
            raise SystemExit(f'git {" ".join(args)} failed:\n{result.stderr[-2000:]}')
        return result.stdout


def series_patches(board):
    import tomllib
    config = tomllib.loads(board.read_text())
    os_profile = config['board']['os_profile']
    roots = {'arch': CORE / 'profiles/arch/arm64e', 'soc': SOC, 'os': CORE / 'profiles/os' / os_profile, 'device': DEVICE}
    profile = tomllib.loads((roots['os'] / 'profile.toml').read_text())
    patches = []
    for reference in config['kernel']['patch_series']:
        kind, _, rest = reference.partition(':')
        series = roots[kind] / rest
        for number, line in enumerate(series.read_text().splitlines(), 1):
            entry = line.strip()
            if not entry or entry.startswith('#'):
                continue
            prefix, _, tail = entry.partition(':')
            path = (roots[prefix] / tail) if prefix in roots else (series.parent / entry)
            path = path.resolve()
            if not path.is_file():
                raise SystemExit(f'{series}:{number}: patch missing: {path}')
            patches.append(path)
    return profile['os']['xnu_revision'], patches


def sparse_tree(work, revision, files):
    tree = work / 'tree'
    tree.mkdir(parents=True, exist_ok=True)
    if not (tree / '.git').exists():
        git(tree, 'init', '-q')
    git(tree, 'config', 'core.sparseCheckout', 'true')
    git(tree, 'config', 'core.sparseCheckoutCone', 'false')
    git(tree, 'config', 'remote.origin.promisor', 'true')
    git(tree, 'config', 'remote.origin.partialclonefilter', 'blob:none')
    git(tree, 'config', 'extensions.partialClone', 'origin', check=False)
    git(tree, 'config', 'http.lowSpeedLimit', '1000')
    git(tree, 'config', 'http.lowSpeedTime', '40')
    # `git remote` lists a promisor-only "origin" (set above) without a URL, so `remote add`
    # would be skipped; write the URL itself when none is configured (git 2.53 reproduces this).
    if not git(tree, 'config', 'remote.origin.url', check=False).strip():
        git(tree, 'config', 'remote.origin.url', XNU_GIT)
    head = git(tree, 'rev-parse', 'HEAD', check=False).strip()
    if not head.startswith(revision[:12]):
        git(tree, 'fetch', '-q', '--depth', '1', '--filter=blob:none', 'origin', revision, retries=12)
        patterns = ['/*', '!/*/'] + [f'/{name}' for name in files]
        (tree / '.git/info/sparse-checkout').write_text('\n'.join(patterns) + '\n')
        git(tree, 'checkout', '-q', 'FETCH_HEAD', retries=12)
        head = git(tree, 'rev-parse', 'HEAD').strip()
    present = sum(1 for _ in tree.rglob('*') if _.is_file() and '.git' not in _.parts)
    return tree, head, present


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--work', default='/tmp/m2468-xnu-sparse', help='directory for the sparse tree (kept between runs)')
    parser.add_argument('--xnu-rev', help='override the profile\'s xnu_revision')
    parser.add_argument('--stop-after', type=int, help='apply only the first N patches')
    args = parser.parse_args()
    revision, patches = series_patches(DEVICE / 'board.toml')
    revision = args.xnu_rev or revision
    if args.stop_after:
        patches = patches[:args.stop_after]
    files = set()
    for patch in patches:
        files.update(re.findall(r'^\+\+\+ b/(\S+)', patch.read_text(errors='replace'), re.M))
    print(f'{len(patches)} patches touch {len(files)} files; xnu {revision[:12]}')
    tree, head, present = sparse_tree(pathlib.Path(args.work), revision, sorted(files))
    print(f'sparse tree {tree}: {head[:12]}, {present} files present')
    git(tree, 'checkout', '-q', '--', '.', check=False)
    git(tree, 'clean', '-fdq', check=False)
    failures = 0
    for number, patch in enumerate(patches, 1):
        result = subprocess.run(['git', '-C', str(tree), 'apply', '--whitespace=nowarn', str(patch)], capture_output=True, text=True)
        if result.returncode:
            failures += 1
            print(f'FAIL {number:3d} {patch.name}: {result.stderr.strip().splitlines()[:3]}')
        git(tree, 'add', '-A', check=False)
        git(tree, '-c', 'user.email=check@invalid', '-c', 'user.name=check-xnu-patches', 'commit', '-qm', f'{number:3d} {patch.name}', check=False)
    print('PASS: every patch applies' if not failures else f'{failures} patch(es) do not apply')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
