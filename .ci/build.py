"""Build a new public runtime without touching source or working Deployment/.

Reuse the repository's deployment exclusions, but only copy tracked runtime files.
Pinned public host assets fill gitignored Books/video dependencies. Any mismatch
fails closed; credentials and server-side registration data never enter a package.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'helpers'))
from asset_versions import stamp_tree

ROOT_FILES = {'.htaccess', '.nojekyll', '_redirects', 'robots.txt', 'sitemap.xml', 'favicon.ico'}
PUBLIC_DIRS = {'az', 'en', 'css', 'js', 'i18n', 'images', 'fonts', 'Books'}
EXTENSIONS = {'.html', '.css', '.js', '.mjs', '.json', '.php', '.png', '.jpg', '.jpeg', '.webp',
              '.gif', '.svg', '.ico', '.woff', '.woff2', '.ttf', '.otf', '.eot', '.pdf',
              '.mp4', '.webm', '.mp3', '.ogg', '.wav', '.map', '.xml', '.txt'}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def public_path(name: str) -> bool:
    p = PurePosixPath(name)
    if (not name or '\\' in name or p.is_absolute() or '..' in p.parts or ':' in name
            or str(p) != name or any(ord(c) < 32 or ord(c) == 127 for c in name)):
        return False
    if any(x.startswith('.') for x in p.parts) and name not in {'.htaccess', '.nojekyll'}:
        return False
    if any(x.lower() in {'cv', 'daab-private', 'node_modules', 'uploads'} for x in p.parts):
        return False
    if 'registrations-config' in name or '.example.' in name or p.suffix.lower() in {'.key', '.pem', '.csv'}:
        return False
    if len(p.parts) == 1:
        return name in ROOT_FILES or p.suffix in {'.html', '.php'}
    return p.parts[0] in PUBLIC_DIRS and p.suffix.lower() in EXTENSIONS


def inventory(root: Path) -> list[dict]:
    return [{'path': p.relative_to(root).as_posix(), 'size': p.stat().st_size, 'sha256': digest(p)}
            for p in sorted(root.rglob('*')) if p.is_file()]


def hydrate(runtime: Path, cache: Path) -> None:
    pinned = json.loads((ROOT / '.ci/host-assets.json').read_text(encoding='utf-8'))
    assert pinned['origin'] == 'https://daab-waas.com'
    cache.mkdir(parents=True, exist_ok=True)
    for row in pinned['files']:
        rel = row['path']
        if not public_path(rel):
            raise ValueError('Unsafe public asset path')
        target = runtime / rel
        if target.exists():
            continue  # A tracked source asset is authoritative for this commit.
        cached = cache / row['sha256']
        if not cached.is_file() or digest(cached) != row['sha256']:
            url = pinned['origin'] + '/' + urllib.parse.quote(rel, safe='/')
            # A query bypasses stale edge copies; the checksum is the authority.
            req = urllib.request.Request(url + '?ci_sha=' + row['sha256'], headers={'User-Agent': 'DAAB-release-check'})
            with urllib.request.urlopen(req, timeout=120) as response, cached.open('wb') as out:
                if urllib.parse.urlsplit(response.url).hostname not in {'daab-waas.com', 'www.daab-waas.com'}:
                    raise ValueError('Unexpected host asset redirect')
                copied = 0
                while chunk := response.read(1024 * 1024):
                    copied += len(chunk)
                    if copied > row['size']:
                        raise ValueError('Host asset exceeds pinned size: ' + rel)
                    out.write(chunk)
        if cached.stat().st_size != row['size'] or digest(cached) != row['sha256']:
            raise ValueError('Public host asset checksum mismatch: ' + rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cached, target)


def build(output: Path, cache: Path) -> dict:
    output = output.resolve()
    # A fresh output is mandatory: never clear a directory or replace Deployment.
    if output.exists() or output.name == 'Deployment' or output == ROOT or output in ROOT.parents:
        raise ValueError('Use a fresh isolated release directory, never Deployment or the source root')
    spec = importlib.util.spec_from_file_location('daab_existing_builder', ROOT / 'helpers/_build_deployment_folder.py')
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)  # Import exclusion rules; NEVER call its main/build entry point.
    excludes, includes = builder.parse_deployignore(ROOT / '.deployignore')
    files = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode('utf-8').split('\0')
    runtime = output / 'runtime'
    runtime.mkdir(parents=True)
    for name in files:
        if not public_path(name) or builder.should_exclude(name, excludes, includes):
            continue
        source = ROOT / name
        if source.is_symlink():
            raise ValueError('Runtime symlink is not permitted: ' + name)
        target = runtime / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    hydrate(runtime, cache)
    build_tag = datetime.now(ZoneInfo('Asia/Baku')).strftime('%Y%m%d - %H%M')
    sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    footer = '© DAAB-WAAS - All rights reserved | Build ' + build_tag
    footer_pattern = re.compile(r'(<div\b[^>]*\bclass=["\'][^"\']*\bfooter-copy\b[^"\']*["\'][^>]*>).*?(</div>)', re.S)
    count = 0
    for page in runtime.rglob('*.html'):
        text = page.read_text(encoding='utf-8')
        updated, n = footer_pattern.subn(lambda m: m[1] + footer + m[2], text)
        count += n
        if n:
            page.write_text(updated, encoding='utf-8', newline='\n')
    if not count:
        raise ValueError('No shared footer found')
    # Reuse the source's existing cache policy unchanged. Validation will block
    # a release from an older branch that predates the required cache rules.
    version = build_tag.replace(' - ', '-') + '-' + sha[:12]
    stamp_tree(runtime, version)
    rows = inventory(runtime)
    manifest = {'build': build_tag, 'commit': sha, 'assetVersion': version, 'files': rows,
                'matchingFooters': count, 'origin': 'https://daab-waas.com'}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    with zipfile.ZipFile(output / 'runtime.zip', 'w', zipfile.ZIP_DEFLATED) as archive:
        for row in rows:
            archive.write(runtime / row['path'], row['path'])
    print(f'Built isolated runtime: {len(rows)} files, {count} footers, Build {build_tag}')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'release')
    parser.add_argument('--cache', type=Path, default=ROOT / '.ci/.asset-cache')
    args = parser.parse_args()
    build(args.output, args.cache)
