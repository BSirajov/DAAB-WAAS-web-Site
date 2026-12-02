"""Explicit FTPS transport, public-release snapshots, live checks and rollback.

No credentials in argv, artifacts or output. There is no plaintext FTP fallback.
Only paths admitted by build.public_path may be written. Normal deployments
never delete remote files; rollback deletes only same-run newly created files
whose current checksum still matches the failed candidate.
"""
from __future__ import annotations

import argparse
import ftplib
import hashlib
import json
import os
import posixpath
import re
import socket
import ssl
import sys
import time
import uuid
import urllib.parse
import urllib.request
import urllib.error
from html.parser import HTMLParser
from pathlib import Path

from build import ROOT, digest, public_path

POLICY = json.loads((ROOT / '.ci/production-policy.json').read_text(encoding='utf-8'))
SECRET_NAMES = ('FTP_SERVER', 'FTP_USERNAME', 'FTP_PASSWORD', 'FTP_SERVER_DIR')
BUILD_RE = re.compile(r'\u00a9 DAAB-WAAS - All rights reserved\s*\|\s*Build (\d{8} - \d{4})')
JOURNAL = ROOT / 'previous/transfer-journal.json'


def sanitized(error: Exception) -> str:
    message = f'{type(error).__name__}: {error}'
    address = os.environ.get('FTP_SERVER', '')
    try:
        parsed = urllib.parse.urlsplit(address if '://' in address else '//' + address)
        if parsed.hostname:
            message = message.replace(parsed.hostname, '[redacted]')
    except ValueError:
        pass
    for name in SECRET_NAMES:
        value = os.environ.get(name, '')
        if value:
            message = message.replace(value, '[redacted]')
    return message


def endpoint(value: str, configured_port: str = '21') -> tuple[str, int]:
    """Accept Hostinger's copyable ftp:// address without weakening FTPS.

    Paths and embedded credentials belong in their separate secrets. The URL
    scheme never selects plaintext transport; all connections below use TLS.
    """
    value = value.strip()
    parsed = urllib.parse.urlsplit(value if '://' in value else '//' + value)
    if (parsed.scheme not in {'', 'ftp', 'ftps'} or not parsed.hostname
            or parsed.username or parsed.password or parsed.path not in {'', '/'}
            or parsed.query or parsed.fragment or any(c.isspace() for c in value)):
        raise ValueError('FTP_SERVER must contain only the FTP host, optionally ftp:// or ftps://; put the directory in FTP_SERVER_DIR')
    return parsed.hostname, parsed.port or int(configured_port)


def load_manifest(directory: Path, verify: bool = True) -> dict:
    data = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    seen = set()
    for row in data['files']:
        rel = row['path']
        if not public_path(rel) or rel in seen:
            raise ValueError('Unsafe or duplicate release path')
        seen.add(rel)
        path = directory / 'runtime' / rel
        if verify and (path.is_symlink() or not path.resolve().is_relative_to((directory / 'runtime').resolve()) or not path.is_file() or path.stat().st_size != row['size'] or digest(path) != row['sha256']):
            raise ValueError('Release checksum mismatch: ' + rel)
    for name in data.get('absent', []):
        if not public_path(name) or name in seen:
            raise ValueError('Unsafe rollback removal path')
    return data


class Host:
    def __init__(self):
        missing = [name for name in SECRET_NAMES if not os.environ.get(name)]
        if missing:
            raise ValueError('Missing Actions secrets: ' + ', '.join(missing))
        host, port = endpoint(os.environ['FTP_SERVER'], os.environ.get('FTP_PORT', '21'))
        # Separate TCP reachability from TLS/authentication in the diagnostic log.
        with socket.create_connection((host, port), timeout=20):
            print('FTP endpoint TCP connection: passed')
        self.ftp = ftplib.FTP_TLS(context=ssl.create_default_context(), timeout=90)
        self.ftp.connect(host, port)
        self.ftp.login(os.environ['FTP_USERNAME'], os.environ['FTP_PASSWORD'])
        self.ftp.prot_p()
        self.ftp.set_pasv(True)
        self.ftp.cwd(os.environ['FTP_SERVER_DIR'])
        self.root = self.ftp.pwd()
        self.children: dict[str, set[str]] = {}
        self.types: dict[str, dict[str, str]] = {}
        self.journal_enabled = True
        print('Verified TLS, encrypted data channel, login and configured directory: passed')

    def close(self):
        self.ftp.close()

    def listing(self, parent: str) -> set[str]:
        if parent not in self.children:
            # An unreadable existing folder is an error, never "missing".
            self.ftp.cwd(posixpath.join(self.root, parent))
            facts = {name: fact.get('type', '') for name, fact in self.ftp.mlsd()
                     if name not in {'.', '..'} and fact.get('type') not in {'cdir', 'pdir'}}
            # Some FTP servers follow symlinks in MLSD facts. Independently inspect
            # Unix LIST modes; fail closed if the server cannot expose file types.
            lines = []
            self.ftp.retrlines('LIST -la', lines.append)
            modes = {}
            for line in lines:
                if line.startswith('total '):
                    continue
                fields = line.split(None, 8)
                if len(fields) != 9 or fields[0][0] not in '-dl':
                    raise ValueError('Server directory format cannot safely identify symbolic links')
                modes[fields[8].split(' -> ', 1)[0]] = fields[0][0]
            self.types[parent] = {name: kind if modes.get(name) == ('d' if kind == 'dir' else '-')
                                  and kind in {'dir', 'file'} else 'unsafe' for name, kind in facts.items()}
            self.children[parent] = set(facts)
            self.ftp.cwd(self.root)
        return self.children[parent]

    def exists(self, name: str) -> bool:
        if not public_path(name):
            raise ValueError('Unsafe remote path')
        parent = ''
        for part in name.split('/'):
            if part not in self.listing(parent):
                return False
            if self.types[parent].get(part) not in {'file', 'dir'}:
                raise ValueError('Managed remote path is a symlink or has an unverifiable type')
            parent = posixpath.join(parent, part)
        return True

    def download(self, name: str, target: Path):
        if not public_path(name) or not self.exists(name):
            raise ValueError('Unsafe download path')
        target.parent.mkdir(parents=True, exist_ok=True)
        size = 0
        with target.open('wb') as stream:
            def write(chunk):
                nonlocal size
                size += len(chunk)
                if size > 512 * 1024 * 1024:
                    raise ValueError('Remote public file exceeds snapshot limit')
                stream.write(chunk)
            self.ftp.retrbinary('RETR ' + name, write)

    def upload(self, name: str, source: Path):
        if not public_path(name):
            raise ValueError('Unsafe upload path')
        self.exists(name)  # Check all existing path components for symlinks.
        parent = ''
        for part in name.split('/')[:-1]:
            if part not in self.listing(parent):
                self.ftp.mkd(posixpath.join(parent, part))
                self.children[parent].add(part)
                self.types[parent][part] = 'dir'
                self.children[posixpath.join(parent, part)] = set()
                self.types[posixpath.join(parent, part)] = {}
            parent = posixpath.join(parent, part)
        # Keep PHP as PHP, avoiding a temporary plaintext source download.
        suffix = '.php' if name.endswith('.php') else '.bin'
        temp = posixpath.join(parent, '.daab-ci-upload-' + uuid.uuid4().hex + suffix)
        if posixpath.basename(temp) in self.listing(parent):
            raise ValueError('An upload temporary file already exists; refusing to overwrite it')
        if self.journal_enabled:
            entries = json.loads(JOURNAL.read_text(encoding='utf-8')) if JOURNAL.exists() else []
            entries.append({'path': name, 'temporary': temp, 'sha256': digest(source)})
            JOURNAL.parent.mkdir(parents=True, exist_ok=True)
            JOURNAL.write_text(json.dumps(entries, indent=2), encoding='utf-8')
        renamed = False
        try:
            with source.open('rb') as stream:
                self.ftp.storbinary('STOR ' + temp, stream)
            self.ftp.rename(temp, name)
            renamed = True
        finally:
            if not renamed:
                # Only this invocation's unique temporary path is eligible.
                try:
                    self.ftp.delete(temp)
                except ftplib.all_errors:
                    pass  # A disconnected host is handled by the rollback step.
        self.children[parent].add(posixpath.basename(name))
        self.types[parent][posixpath.basename(name)] = 'file'

    def cleanup_temps(self):
        if not JOURNAL.exists():
            return
        for entry in json.loads(JOURNAL.read_text(encoding='utf-8')):
            temp = entry['temporary']
            parent, basename = posixpath.split(temp)
            if not re.fullmatch(r'\.daab-ci-upload-[0-9a-f]{32}\.(?:php|bin)', basename) or not public_path(posixpath.join(parent, 'check.html')):
                raise ValueError('Unsafe upload journal path')
            # A fresh rollback connection sees leftovers from a broken session.
            if basename in self.listing(parent):
                if self.types[parent].get(basename) != 'file':
                    raise ValueError('Temporary upload changed type; refusing cleanup')
                self.ftp.delete(temp)
                self.children[parent].discard(basename)


def get_url(path: str) -> tuple[bytes, dict]:
    url = POLICY['origin'] + '/' + urllib.parse.quote(path, safe='/?=&%')
    request = urllib.request.Request(url, headers={'User-Agent': 'DAAB-release-verification'})
    with urllib.request.urlopen(request, timeout=40) as response:
        if urllib.parse.urlsplit(response.url).hostname not in {'daab-waas.com', 'www.daab-waas.com'}:
            raise ValueError('Unexpected live-site redirect')
        if response.status != 200:
            raise ValueError('Live request did not return 200: ' + path)
        return response.read(), {key.lower(): value for key, value in response.headers.items()}


class HomeLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        value = a.get('href') if tag in {'a', 'link'} else a.get('src') if tag in {'script', 'img', 'source'} else None
        if value:
            self.links.add(value)


def live(build_tag: str, links: bool = True):
    for path in POLICY['paths']:
        body, headers = get_url(path)  # Check ordinary cacheable URL, not just a cache buster.
        found = BUILD_RE.search(body.decode('utf-8'))
        if not found or found[1] != build_tag:
            raise ValueError('Stale/missing build tag: ' + path)
        cache = headers.get('cache-control', '')
        if 'no-cache' not in cache or 'must-revalidate' not in cache or 'immutable' in cache:
            raise ValueError('HTML cache policy mismatch: ' + path)
        if links and path in {'en/index.html', 'az/index.html'}:
            parser = HomeLinks()
            parser.feed(body.decode('utf-8'))
            for ref in sorted(parser.links):
                url = urllib.parse.urlsplit(urllib.parse.urljoin(POLICY['origin'] + '/' + path, ref))
                if url.scheme == 'https' and url.hostname in {'daab-waas.com', 'www.daab-waas.com'}:
                    get_url(url.path.lstrip('/') + ('?' + url.query if url.query else ''))
    for lang in ('en', 'az'):
        with urllib.request.urlopen(POLICY['origin'] + '/' + lang + '/membership.html', timeout=40) as response:
            if urllib.parse.urlsplit(response.url).path != '/' + lang + '/membership_value.html':
                raise ValueError('Legacy membership redirect is missing: ' + lang)
    try:
        urllib.request.urlopen(POLICY['origin'] + '/ci-not-found-' + uuid.uuid4().hex + '.html', timeout=40)
    except urllib.error.HTTPError as error:
        body = error.read().decode('utf-8', errors='replace').lower()
        if error.code != 404 or '404' not in body or 'daab' not in body:
            raise ValueError('Custom 404 response is missing') from None
    else:
        raise ValueError('Missing URL incorrectly returned success')
    _, plain = get_url('css/daab-common.css')
    _, versioned = get_url('css/daab-common.css?v=' + build_tag.replace(' - ', '-'))
    if 'immutable' in plain.get('cache-control', '') or 'immutable' not in versioned.get('cache-control', ''):
        raise ValueError('Only versioned assets may receive immutable caching')
    print('Live statuses, build tags, cache policy, redirects, custom 404 and home links: passed')


def snapshot(candidate: Path, previous: Path):
    manifest = load_manifest(candidate)
    if previous.exists():
        raise ValueError('Snapshot destination must be fresh')
    previous.mkdir(parents=True)
    host = Host()
    rows, absent = [], []
    try:
        if not host.exists('en/index.html') or not host.exists('az/index.html'):
            raise ValueError('Configured FTP directory is not the existing bilingual site')
        for row in manifest['files']:
            rel = row['path']
            if not host.exists(rel):
                absent.append(rel)
                continue
            path = previous / 'runtime' / rel
            host.download(rel, path)
            rows.append({'path': rel, 'size': path.stat().st_size, 'sha256': digest(path)})
        found = BUILD_RE.search((previous / 'runtime/en/index.html').read_text(encoding='utf-8'))
        if not found:
            raise ValueError('Cannot identify the current release for verified rollback')
        live(found[1])  # Only a passing live baseline is labelled known-good.
        backup = {'build': found[1], 'files': rows, 'absent': absent,
                  'candidateFiles': manifest['files'], 'candidateCommit': manifest['commit'],
                  'sourceRun': os.environ.get('GITHUB_RUN_ID'), 'knownGood': True}
        (previous / 'manifest.json').write_text(json.dumps(backup, indent=2), encoding='utf-8')
        print(f'Known-good public snapshot verified: {len(rows)} files; no private paths read')
    finally:
        host.close()


def upload(candidate: Path, previous: Path):
    new, old = load_manifest(candidate), load_manifest(previous)
    if not old.get('knownGood') or old.get('candidateCommit') != new['commit']:
        raise ValueError('A matching verified rollback snapshot is required before uploading')
    existing = {r['path']: r['sha256'] for r in old['files']}
    changed = [r for r in new['files'] if existing.get(r['path']) != r['sha256']]
    # Assets first, HTML next, Apache configuration last.
    changed.sort(key=lambda r: (2 if r['path'] == '.htaccess' else 1 if r['path'].endswith('.html') else 0, r['path']))
    host = Host()
    try:
        for row in changed:
            host.upload(row['path'], candidate / 'runtime' / row['path'])
        print(f'Uploaded {len(changed)} changed files; no existing files deleted')
    finally:
        host.close()


def rollback(previous: Path):
    old = load_manifest(previous)
    if not old.get('knownGood'):
        raise ValueError('Refusing rollback from an unverified artifact')
    provenance = previous / 'expected-run.json'
    if provenance.exists():
        expected = json.loads(provenance.read_text(encoding='utf-8'))
        if any(str(old.get(key)) != str(value) for key, value in expected.items()):
            raise ValueError('Rollback snapshot does not match the selected production run')
    host = Host()
    try:
        host.journal_enabled = False
        host.cleanup_temps()
        candidates = {r['path']: r['sha256'] for r in old.get('candidateFiles', [])}
        for row in sorted(old['files'], key=lambda r: r['path'].endswith('.html')):
            name = row['path']
            if not host.exists(name):
                raise ValueError('A previously existing remote file disappeared; refusing to overwrite concurrent changes')
            h = hashlib.sha256()
            host.ftp.retrbinary('RETR ' + name, h.update)
            current = h.hexdigest()
            if current == row['sha256']:
                continue
            if current != candidates.get(name):
                raise ValueError('Rollback refuses to overwrite a subsequently changed file: ' + name)
            host.upload(name, previous / 'runtime' / name)
        for name in old.get('absent', []):
            if name not in candidates or not host.exists(name):
                continue
            h = hashlib.sha256()
            host.ftp.retrbinary('RETR ' + name, h.update)
            if h.hexdigest() != candidates[name]:
                raise ValueError('Rollback refuses to remove a subsequently changed file: ' + name)
            host.ftp.delete(name)
        print('Restored verified public snapshot; protected and unrelated files untouched')
    finally:
        host.close()
    live(old['build'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['diagnose', 'snapshot', 'upload', 'verify', 'rollback'])
    parser.add_argument('--candidate', type=Path, default=ROOT / 'release')
    parser.add_argument('--previous', type=Path, default=ROOT / 'previous')
    args = parser.parse_args()
    try:
        if args.command == 'diagnose':
            host = Host()
            try:
                if not host.exists('en/index.html') or not host.exists('az/index.html'):
                    raise ValueError('Configured directory does not contain both language home pages')
                print('Read-only Hostinger readiness check: passed; no upload performed')
            finally:
                host.close()
        elif args.command == 'snapshot':
            snapshot(args.candidate, args.previous)
        elif args.command == 'upload':
            upload(args.candidate, args.previous)
        elif args.command == 'rollback':
            rollback(args.previous)
        else:
            error = None
            for attempt in range(3):
                try:
                    live(load_manifest(args.candidate)['build'])
                    return 0
                except Exception as exc:
                    error = exc
                    if attempt < 2:
                        time.sleep(5)
            raise error
    except Exception as error:
        print(sanitized(error), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
