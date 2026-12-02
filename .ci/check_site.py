"""Strict release checks. Output never includes document text or validator excerpts."""
import argparse
from collections import Counter
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urljoin, urlsplit
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
POLICY = json.loads((HERE / 'policy.json').read_text(encoding='utf-8'))


class Document(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.nodes, self.visible, self.footer, self.title = [], [], [], []
        self.hidden = self.in_footer = self.in_title = self.copy_depth = 0
        self.copies = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.nodes.append((tag, a))
        if tag not in ('script', 'style') and not self.hidden:
            self.visible.extend(a[k] for k in ('placeholder', 'alt', 'title', 'aria-label') if a.get(k))
        if tag in ('script', 'style', 'template'): self.hidden += 1
        if tag == 'footer': self.in_footer += 1
        if tag == 'title': self.in_title += 1
        if tag == 'div':
            if self.copy_depth: self.copy_depth += 1
            elif 'footer-copy' in a.get('class', '').split():
                self.copy_depth = 1
                self.copies.append([])

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'template'): self.hidden = max(0, self.hidden - 1)
        if tag == 'footer': self.in_footer = max(0, self.in_footer - 1)
        if tag == 'title': self.in_title = max(0, self.in_title - 1)
        if tag == 'div' and self.copy_depth: self.copy_depth -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.visible.append(data)
            if self.in_footer: self.footer.append(data)
            if self.in_title: self.title.append(data)
            if self.copy_depth: self.copies[-1].append(data)


def local_target(source, raw, policy=POLICY):
    """Split query BEFORE decoding: %3Fv%3D is a filename bug, not a query."""
    url = urlsplit(urljoin(policy['origin'] + '/' + source, raw))
    if url.scheme not in ('http', 'https') or url.hostname not in policy['same_origin_hosts']:
        return None
    path = unquote(url.path).lstrip('/')
    if not path or path.endswith('/'): path += 'index.html'
    return path, unquote(url.fragment)


def placeholders(doc):
    return bool(re.search(r'\b(?:TODO|TBD|FIXME|lorem ipsum)\b', ' '.join(doc.visible), re.I))


def cache_errors(text):
    # Require scoped directives, not merely matching words in comments.
    text = re.sub(r'(?m)^\s*#.*$', '', text)
    blocks = re.findall(r'<FilesMatch\s+([^>]+)>(.*?)</FilesMatch>', text, re.I | re.S)
    html_blocks = [body for pattern, body in blocks if re.search(r'html?', pattern, re.I)]
    def html_revalidates(body):
        values = re.findall(r'Header\s+(?:always\s+)?set\s+Cache-Control\s+"([^"]*)"', body, re.I)
        return any({'no-cache', 'must-revalidate'} <= {part.strip().lower() for part in value.split(',')} for value in values) and not re.search(r'immutable|max-age=[1-9]', body, re.I)
    html = bool(html_blocks) and all(html_revalidates(body) for body in html_blocks)
    version_envs = set()
    for line in text.splitlines():
        if re.search(r'^\s*(?:SetEnvIfExpr|SetEnvIf(?:NoCase)?\s+Query_String)\s', line, re.I) and re.search('QUERY_STRING', line, re.I) and 'v=' in line:
            match = re.search(r'"\s+([A-Za-z_][A-Za-z0-9_]*)\s*$', line)
            if match: version_envs.add(match[1])
    immutable_lines = [line for line in text.splitlines() if re.search(r'^\s*Header\s.*Cache-Control.*immutable', line, re.I)]
    guarded = bool(immutable_lines)
    for line in immutable_lines:
        env = re.search(r'\benv=([A-Za-z_][A-Za-z0-9_]*)\s*$', line)
        in_asset_block = any(line in body and not re.search(r'html?|php', pattern, re.I) and re.search(r'css|js|png|jpg|woff', pattern, re.I) for pattern, body in blocks)
        guarded = guarded and bool(env and env[1] in version_envs and in_asset_block)
    return ([] if html else ['cache.html_revalidate']) + ([] if guarded else ['cache.versioned_immutable'])


def audit(root, manifest, source_audit=False):
    errors = []
    def fail(code, path='', **extra): errors.append(dict(code=code, path=path, **extra))
    if not root.is_dir():
        return [{'code': 'runtime.missing', 'path': 'release/runtime'}], 0
    files = {p.relative_to(root).as_posix(): p for p in root.rglob('*') if p.is_file() and (not source_audit or not any(x in p.relative_to(root).parts for x in ('.git', '.ci', 'node_modules', 'Deployment', 'templates', 'helpers', 'tmp', 'release')))}
    build = None
    if not source_audit:
        try:
            data = json.loads(manifest.read_text(encoding='utf-8'))
            build = data['build']
            if not re.fullmatch(r'\d{8} - \d{4}', build): fail('manifest.build')
            entries = data['files']
            seen = set()
            for entry in entries:
                name = entry['path']
                if name in seen: fail('manifest.duplicate', name)
                seen.add(name)
                if name not in files: fail('manifest.missing_file', name); continue
                blob = files[name].read_bytes()
                if entry['size'] != len(blob): fail('manifest.size', name)
                if entry['sha256'] != hashlib.sha256(blob).hexdigest(): fail('manifest.sha256', name)
            for name in sorted(files.keys() - seen): fail('manifest.unlisted', name)
        except (OSError, ValueError, KeyError, TypeError): fail('manifest.invalid_or_missing')
    docs = {n: Document(p.read_text(encoding='utf-8-sig')) for n, p in files.items() if n.endswith('.html')}
    # Profile IDs are generated from photos by scientists-profiles-render.js.
    # Resolve the actual manifest data instead of waiving all dynamic fragments.
    profile_ids = set()
    try:
        profile_manifest = json.loads(files['i18n/scientists-profiles/manifest.json'].read_text(encoding='utf-8-sig'))
        for chunk in profile_manifest['chunks']:
            chunk_data = json.loads(files['i18n/scientists-profiles/' + chunk].read_text(encoding='utf-8-sig'))
            profile_ids.update(Path(p['photo']).stem.lower() for p in chunk_data['profiles'] if p.get('photo'))
    except (KeyError, ValueError, TypeError): fail('profiles.manifest_invalid')
    def check_link(source, raw):
        target = local_target(source, raw)
        if target is None: return
        name, anchor = target
        if name not in files: fail('link.missing', source, target=name); return
        if anchor and name in docs:
            ids = {a.get('id') for _, a in docs[name].nodes} | {a.get('name') for t, a in docs[name].nodes if t == 'a'}
            if name in ('en/scientists/profiles.html', 'az/scientists/profiles.html'): ids |= profile_ids
            if anchor not in ids: fail('link.anchor_missing', source, target=name)  # no personal anchor values
    for name, doc in docs.items():
        nodes = doc.nodes
        if not ''.join(doc.title).strip(): fail('seo.title', name)
        if name not in POLICY['redirects'] and not any(t == 'meta' and a.get('name', '').lower() == 'description' and a.get('content', '').strip() for t, a in nodes): fail('seo.description', name)
        canon = [a.get('href') for t, a in nodes if t == 'link' and a.get('rel') == 'canonical']
        expected = POLICY['origin'] + '/' + POLICY['redirects'].get(name, name)
        if name not in POLICY['canonical_exceptions'] and canon != [expected]: fail('seo.canonical', name)
        if name not in POLICY['standalone'] or doc.copies:
            if not doc.footer: fail('footer.missing', name)
            tags = re.findall(r'\d{8} - \d{4}', ' '.join(doc.footer))
            copies = [' '.join(''.join(c).split()) for c in doc.copies]
            if not build or tags != [build] or copies != ['© DAAB-WAAS - All rights reserved | Build ' + str(build)]: fail('footer.build', name)
        if name.startswith(('en/', 'az/')):
            counterpart = ('az/' if name.startswith('en/') else 'en/') + name.split('/', 1)[1]
            if counterpart not in docs and name not in POLICY['parity_exceptions']: fail('parity.missing', name)
        if placeholders(doc): fail('public.placeholder', name)
        for tag, attrs in nodes:
            for key in ('href', 'src', 'poster', 'action', 'data-src'):
                if attrs.get(key): check_link(name, attrs[key])
            if attrs.get('srcset') and not attrs['srcset'].startswith('data:'):
                for item in attrs['srcset'].split(','):
                    if item.strip(): check_link(name, item.strip().split()[0])
    for name, path in files.items():
        if path.suffix.lower() in POLICY['image_budgets']:
            limit = POLICY['image_budgets'][path.suffix.lower()]
            exception = POLICY['image_exceptions'].get(name)
            if exception:
                if not all(exception.get(k) for k in ('reviewer', 'reason', 'max_bytes')): fail('policy.image_exception', name)
                else: limit = exception['max_bytes']
            if path.stat().st_size > limit: fail('image.budget', name, bytes=path.stat().st_size, limit=limit)
        if name.endswith('.css'):
            for raw in re.findall(r'url\(\s*[\"\']?([^\)\"\']+)', path.read_text(encoding='utf-8-sig')): check_link(name, raw.strip())
    for name in ('js/photos-gallery-manifest.json', 'js/photos-gallery-thumbs.json', 'js/video-gallery-data.json'):
        # The video data file is an authoring input on old main; deployed video
        # pages embed their image URLs, which are checked above. It is not fetched.
        if name == 'js/video-gallery-data.json' and name not in files: continue
        try:
            data = json.loads(files[name].read_text(encoding='utf-8-sig'))
            if 'manifest' in name:
                for cat in data['categories']:
                    if cat['count'] != len(cat['images']): fail('gallery.count', name)
                    for img in cat['images']: check_link('index.html', data['generatedFrom'] + '/' + cat['folder'] + '/' + img)
            elif 'thumbs' in name:
                for folder in data['folders'].values():
                    for entry in folder.values(): check_link('index.html', 'images/photos-gallery/' + entry['thumb'])
            else:
                for entry in data: check_link('index.html', entry['image'])
        except (KeyError, ValueError, TypeError): fail('gallery.manifest_invalid', name)
    if 'sitemap.xml' in files:
        try:
            for element in ET.parse(files['sitemap.xml']).iter():
                if element.tag.endswith('}loc') or element.tag == 'loc': check_link('index.html', element.text or '')
        except ET.ParseError: fail('sitemap.invalid', 'sitemap.xml')
    else: fail('sitemap.missing')
    for code in cache_errors(files['.htaccess'].read_text() if '.htaccess' in files else ''): fail(code, '.htaccess')
    # Run the pinned validator via its API; emit only rule IDs and coordinates.
    js = """const {HtmlValidate}=require('html-validate');const fs=require('fs');(async()=>{const v=new HtmlValidate(require('./policy.json').html_validate);const out=[];for(const p of JSON.parse(fs.readFileSync(0,'utf8'))){const r=await v.validateFile(p);for(const x of r.results)for(const m of x.messages)out.push({path:p,rule:m.ruleId,line:m.line,column:m.column});}process.stdout.write(JSON.stringify(out));})().catch(()=>process.exit(2));"""
    try:
        result = subprocess.run(['node', '-e', js], cwd=HERE, input=json.dumps([str(files[n]) for n in docs]), capture_output=True, text=True, timeout=240)
        if result.returncode: fail('html.validator_unavailable')
        else:
            for item in json.loads(result.stdout):
                fail('html.invalid', Path(item.pop('path')).relative_to(root).as_posix(), **item)
    except (OSError, ValueError, subprocess.TimeoutExpired): fail('html.validator_unavailable')
    return errors, len(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=HERE.parent / 'release/runtime')
    parser.add_argument('--manifest', type=Path, default=HERE.parent / 'release/manifest.json')
    parser.add_argument('--source-audit', action='store_true')
    args = parser.parse_args()
    errors, count = audit(args.root.resolve(), args.manifest, args.source_audit)
    result = {'ok': not errors, 'mode': 'source-audit' if args.source_audit else 'release', 'files': count, 'failure_count': len(errors), 'counts': dict(Counter(e['code'] for e in errors)), 'rules': dict(Counter(e['rule'] for e in errors if 'rule' in e))}
    artifact = Path(os.environ.get('CI_ARTIFACTS', str(Path(tempfile.gettempdir()) / 'daab-site-checks')))
    artifact.mkdir(parents=True, exist_ok=True)
    (artifact / 'site-checks.json').write_text(json.dumps(dict(result, failures=errors), separators=(',', ':')), encoding='utf-8')
    print(json.dumps(dict(result, top20=errors[:20], artifact='site-checks.json'), separators=(',', ':')))
    return bool(errors)


if __name__ == '__main__': sys.exit(main())
