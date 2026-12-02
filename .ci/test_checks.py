import unittest
import hashlib
import json
from pathlib import Path
import tempfile
import subprocess
from types import SimpleNamespace
from unittest.mock import patch
from check_site import Document, local_target, placeholders, cache_errors, audit, HERE


class Checks(unittest.TestCase):
    def test_gallery_query_is_not_filename(self):
        self.assertEqual(local_target('en/forum/2024/photos_gallery.html', '../../../images/a.jpg?v=2'), ('images/a.jpg', ''))
        self.assertEqual(local_target('index.html', 'images/a.jpg%3Fv%3D2'), ('images/a.jpg?v=2', ''))

    def test_same_origin_absolute_and_unicode(self):
        self.assertEqual(local_target('en/index.html', 'https://www.daab-waas.com/az/a%20b.html#foo'), ('az/a b.html', 'foo'))
        self.assertIsNone(local_target('index.html', 'https://example.com/a.jpg'))
        self.assertIsNone(local_target('index.html', 'mailto:test@example.com'))

    def test_script_not_public_placeholder(self):
        self.assertFalse(placeholders(Document('<script>const s="TODO";</script><!-- TODO --><style>/* TBD */</style><p>Done</p>')))
        self.assertTrue(placeholders(Document('<p>TODO: replace this</p>')))

    def test_footer_exact_build_scope(self):
        doc = Document('<p>20261202 - 1200</p><footer><span>20261202 - 1201</span></footer>')
        self.assertEqual(''.join(doc.footer), '20261202 - 1201')
        doc = Document('<footer><div class="footer-copy">Build <span>20261202 - 1201</span></div></footer>')
        self.assertEqual(''.join(doc.copies[0]), 'Build 20261202 - 1201')

    def test_cache_requires_scopes(self):
        self.assertEqual(len(cache_errors('# no-cache immutable v=\n')), 2)
        good = '<FilesMatch "\\.html?$">\nHeader set Cache-Control "no-cache, must-revalidate"\n</FilesMatch>\nSetEnvIfExpr "%{Query_String} =~ /v=/" VERSIONED\n<FilesMatch "\\.(css|js)$">\nHeader set Cache-Control "public, max-age=31536000, immutable" env=VERSIONED\n</FilesMatch>'
        self.assertEqual(cache_errors(good), [])
        self.assertEqual(cache_errors(good.replace('SetEnvIfExpr "%{Query_String} =~ /v=/"', 'SetEnvIf Query_String "(^|&)v=[^&]+"')), [])
        self.assertIn('cache.html_revalidate', cache_errors(good.replace('no-cache, must-revalidate', 'no-cache')))
        self.assertIn('cache.html_revalidate', cache_errors(good.replace('no-cache, must-revalidate', 'must-revalidate')))
        self.assertIn('cache.versioned_immutable', cache_errors(good.replace(' env=VERSIONED', '')))
        self.assertIn('cache.versioned_immutable', cache_errors(good.replace('env=VERSIONED', 'env=UNRELATED')))
        self.assertIn('cache.versioned_immutable', cache_errors(good.replace('(css|js)', '(html|css|js)')))

    def fixture_audit(self, contents, mutate=lambda data: None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'runtime'
            root.mkdir()
            rows = []
            for name, content in contents.items():
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                blob = content.encode('utf-8')
                file.write_bytes(blob)
                rows.append({'path': name, 'size': len(blob), 'sha256': hashlib.sha256(blob).hexdigest()})
            manifest = Path(tmp) / 'manifest.json'
            data = {'build': '20261202 - 1200', 'files': rows}
            mutate(data)
            manifest.write_text(json.dumps(data))
            with patch('check_site.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout='[]')):
                errors, _ = audit(root, manifest)
            return errors

    def test_manifest_integrity_and_inventory(self):
        def corrupt(data):
            data['files'][0]['size'] = 999
            data['files'][0]['sha256'] = '0' * 64
            data['files'].append(dict(data['files'][0]))
            data['files'].pop(1)
        codes = {e['code'] for e in self.fixture_audit({'a.txt': 'actual', 'b.txt': 'unlisted'}, corrupt)}
        self.assertTrue({'manifest.size', 'manifest.sha256', 'manifest.duplicate', 'manifest.unlisted'} <= codes)

    def test_exact_footer_not_just_date(self):
        page = '<title>T</title><footer><div class="footer-copy">Wrong copyright | Build 20261202 - 1200</div></footer>'
        errors = self.fixture_audit({'en/test.html': page})
        self.assertIn('footer.build', {e['code'] for e in errors})
        page = page.replace('Wrong copyright', '© DAAB-WAAS - All rights reserved')
        errors = self.fixture_audit({'en/test.html': page})
        self.assertNotIn('footer.build', {e['code'] for e in errors})

    def test_gallery_encoded_version_is_missing(self):
        manifest = {'generatedFrom': 'images/photos-gallery', 'categories': [{'folder':'sample', 'count':1, 'images':['photo.jpg%3Fv%3D2']}]}
        files = {'images/photos-gallery/sample/photo.jpg': 'fixture', 'js/photos-gallery-manifest.json': json.dumps(manifest)}
        errors = self.fixture_audit(files)
        self.assertTrue(any(e['code'] == 'link.missing' and e.get('target') == 'images/photos-gallery/sample/photo.jpg?v=2' for e in errors))
        manifest['categories'][0]['images'] = ['photo.jpg?v=2']
        files['js/photos-gallery-manifest.json'] = json.dumps(manifest)
        self.assertFalse(any(e['code'] == 'link.missing' for e in self.fixture_audit(files)))

    def test_internal_asset_and_parity_fail(self):
        errors = self.fixture_audit({'en/test.html': '<title>T</title><img src="https://daab-waas.com/images/missing.jpg?v=1">'})
        self.assertTrue({'link.missing', 'parity.missing'} <= {e['code'] for e in errors})

    def test_no_image_budget_auto_exception(self):
        errors = self.fixture_audit({'images/large.svg': ' ' * 1048577})
        self.assertTrue(any(e['code'] == 'image.budget' for e in errors))

    def test_validator_keeps_integrity_and_allows_checkbox_groups(self):
        script = """const {HtmlValidate}=require('html-validate');(async()=>{
        const v=new HtmlValidate(require('./policy.json').html_validate);
        const snippets=['<form><input type="checkbox" name="group" value="a"><input type="checkbox" name="group" value="b"></form>',
        '<form><input name="same"><input name="same"></form><div id="duplicate"></div><div id="duplicate" title="a" title="b"></div><span><div>invalid</div></span>'];
        const out=[];for(const html of snippets){const r=await v.validateString(html);out.push(r.results.flatMap(x=>x.messages.map(m=>m.ruleId)));}console.log(JSON.stringify(out));})().catch(()=>process.exit(2));"""
        result = subprocess.run(['node', '-e', script], cwd=HERE, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, 'Pinned validator must be installed with npm ci')
        groups, invalid = json.loads(result.stdout)
        self.assertNotIn('form-dup-name', groups)
        self.assertTrue({'form-dup-name', 'no-dup-id', 'no-dup-attr', 'element-permitted-content'} <= set(invalid))


if __name__ == '__main__': unittest.main()
