"""Tests for destructive-operation guards; no network or credentials required."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

from asset_versions import stamp_text
from build import public_path, build, digest, inventory
from hostinger import Host, endpoint, load_manifest, sanitized, upload, rollback, snapshot


class ReleaseGuards(unittest.TestCase):
    def test_copyable_ftp_url_is_normalized_without_plaintext_fallback(self):
        self.assertEqual(endpoint('ftp://example.invalid/'), ('example.invalid', 21))
        self.assertEqual(endpoint('ftps://example.invalid:2121'), ('example.invalid', 2121))
        self.assertEqual(endpoint('example.invalid'), ('example.invalid', 21))
        for value in ['ftp://user:pass@example.invalid', 'ftp://example.invalid/public_html', 'http://example.invalid']:
            with self.assertRaises(ValueError):
                endpoint(value)
    def test_private_and_traversal_paths_never_deploy(self):
        for name in ['../index.html', '/index.html', 'en/../../secret.php', 'en\\secret.php',
                     'daab-private/registrations.csv', 'mail-registrations-config.php',
                     'mail-registrations-config.example.php', '.env', '.git/config',
                     'en/scientists/CV/Html/private.html', 'uploads/data.json', 'docs/deploy.md',
                     'en/./index.html', 'en//index.html', 'en/index\n.php']:
            self.assertFalse(public_path(name), name)
        for name in ['en/index.html', 'az/scientists/list.html', '.htaccess', 'mail-feedback-send.php']:
            self.assertTrue(public_path(name), name)

    def test_working_deployment_and_existing_directories_are_not_rebuilt(self):
        with tempfile.TemporaryDirectory() as tmp:
            for target in [Path(tmp), Path(tmp) / 'Deployment']:
                with self.assertRaises(ValueError):
                    build(target, Path(tmp) / 'cache')

    def test_gallery_filename_fragment_is_not_stamped_inside_encoding(self):
        source = 'return encodeURIComponent(stem + ".jpg");'
        self.assertEqual(stamp_text(source, '20261202-1200'), source)
        self.assertIn('app.js?v=20261202-1200', stamp_text('<script src="app.js?v=1"></script>', '20261202-1200'))

    def test_error_messages_redact_all_configured_secret_values(self):
        with patch.dict(os.environ, {'FTP_SERVER': 'example.invalid', 'FTP_USERNAME': 'dummy-user',
                                    'FTP_PASSWORD': 'dummy-password', 'FTP_SERVER_DIR': '/dummy-dir'}):
            result = sanitized(ValueError('example.invalid dummy-user dummy-password /dummy-dir'))
            self.assertEqual(result, 'ValueError: [redacted] [redacted] [redacted] [redacted]')

    def test_checksum_mismatch_blocks_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'runtime/en').mkdir(parents=True)
            file = root / 'runtime/en/index.html'
            file.write_text('old')
            manifest = {'files': [{'path': 'en/index.html', 'size': 3, 'sha256': digest(file)}]}
            (root / 'manifest.json').write_text(json.dumps(manifest))
            file.write_text('new')
            with self.assertRaisesRegex(ValueError, 'checksum'):
                load_manifest(root)

    def test_remote_symlink_component_is_rejected(self):
        host = Host.__new__(Host)
        host.children = {'': {'en'}}
        host.types = {'': {'en': 'unsafe'}}
        with self.assertRaisesRegex(ValueError, 'symlink'):
            host.exists('en/index.html')

    def test_rollback_refuses_concurrent_edit_to_existing_managed_file(self):
        old = {'knownGood': True, 'files': [{'path': 'en/index.html', 'sha256': 'old'}],
               'candidateFiles': [{'path': 'en/index.html', 'sha256': 'candidate'}]}
        with tempfile.TemporaryDirectory() as tmp, patch('hostinger.load_manifest', return_value=old), patch('hostinger.Host') as host:
            host.return_value.exists.return_value = True
            host.return_value.ftp.retrbinary.side_effect = lambda cmd, callback: callback(b'host-side edit')
            with self.assertRaisesRegex(ValueError, 'subsequently changed'):
                rollback(Path(tmp))
            host.return_value.upload.assert_not_called()

    def test_reconnect_cleans_only_journaled_temporary_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal = Path(tmp) / 'journal.json'
            name = '.daab-ci-upload-' + 'a' * 32 + '.bin'
            journal.write_text(json.dumps([{'temporary': 'en/' + name}]))
            host = Host.__new__(Host)
            host.children = {'en': {name, 'unrelated.bin'}}
            host.types = {'en': {name: 'file', 'unrelated.bin': 'file'}}
            host.ftp = MagicMock()
            with patch('hostinger.JOURNAL', journal):
                host.cleanup_temps()
            host.ftp.delete.assert_called_once_with('en/' + name)

    def test_upload_requires_matching_known_good_snapshot(self):
        new = {'commit': 'new', 'files': []}
        old = {'knownGood': False, 'candidateCommit': 'new', 'files': []}
        with patch('hostinger.load_manifest', side_effect=[new, old]), patch('hostinger.Host') as host:
            with self.assertRaises(ValueError):
                upload(Path('new'), Path('old'))
            host.assert_not_called()

    def test_unchanged_files_are_not_uploaded(self):
        row = {'path': 'en/index.html', 'sha256': 'same'}
        new = {'commit': 'new', 'files': [row]}
        old = {'knownGood': True, 'candidateCommit': 'new', 'files': [row]}
        with patch('hostinger.load_manifest', side_effect=[new, old]), patch('hostinger.Host') as host:
            upload(Path('new'), Path('old'))
            host.return_value.upload.assert_not_called()

    def test_rollback_never_deletes_a_subsequently_modified_file(self):
        old = {'knownGood': True, 'files': [], 'absent': ['en/new.html'],
               'candidateFiles': [{'path': 'en/new.html', 'sha256': 'different'}]}
        with patch('hostinger.load_manifest', return_value=old), patch('hostinger.Host') as host:
            host.return_value.exists.return_value = True
            host.return_value.ftp.retrbinary.side_effect = lambda cmd, callback: callback(b'manual change')
            with self.assertRaisesRegex(ValueError, 'subsequently changed'):
                rollback(Path('old'))
            host.return_value.ftp.delete.assert_not_called()

    def test_first_release_snapshot_and_rollback_restore_only_managed_files(self):
        """Exercise first deployment without any prior Actions artifact."""
        remote = {'en/index.html': '© DAAB-WAAS - All rights reserved | Build 20261201 - 2301'.encode(),
                  'az/index.html': b'old AZ', 'images/logo.svg': b'unchanged',
                  'daab-private/registrations.csv': b'private data',
                  'mail-registrations-config.php': b'private configuration',
                  'uploads/user.txt': b'unrelated'}
        original = dict(remote)

        class FakeHost:
            def __init__(self): self.ftp = self
            def exists(self, rel): return rel in remote
            def download(self, rel, target):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(remote[rel])
            def upload(self, rel, source): remote[rel] = source.read_bytes()
            def retrbinary(self, command, callback): callback(remote[command[5:]])
            def delete(self, rel): del remote[rel]
            def close(self): pass
            def cleanup_temps(self): pass

        with tempfile.TemporaryDirectory() as tmp:
            candidate, previous = Path(tmp) / 'new', Path(tmp) / 'old'
            runtime = candidate / 'runtime'
            for rel, data in {'en/index.html': b'new EN', 'az/index.html': b'new AZ',
                              'images/logo.svg': b'unchanged', 'en/new.html': b'new page'}.items():
                path = runtime / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            (candidate / 'manifest.json').write_text(json.dumps({'commit': 'candidate', 'files': inventory(runtime)}))
            with patch('hostinger.Host', FakeHost), patch('hostinger.live'):
                snapshot(candidate, previous)
                backup = load_manifest(previous)
                self.assertTrue(backup['knownGood'])
                self.assertEqual(backup['absent'], ['en/new.html'])
                self.assertFalse((previous / 'runtime/daab-private').exists())
                upload(candidate, previous)
                self.assertEqual(remote['en/new.html'], b'new page')
                rollback(previous)
            self.assertEqual(remote, original)


if __name__ == '__main__':
    unittest.main()
