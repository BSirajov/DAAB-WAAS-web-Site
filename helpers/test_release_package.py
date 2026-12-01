"""Check package integrity and replacement/rollback without contacting a server."""
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import _build_deployment_folder as builder
import _release_package as release
from _stamp_asset_versions import stamp_tree


class ReleasePackageTests(unittest.TestCase):
    def test_authoring_release_and_private_paths_are_excluded(self):
        excludes, includes = builder.parse_deployignore(builder.DEPLOYIGNORE)
        for name in ("releases/release-manifest.json", ".deployment-backups/Deployment/az/index.html",
                     ".deployment-staging-old/index.html", "tmp/report.html", "helpers/test.py",
                     "templates/competition/en/complex-topics.html", ".env", ".htpasswd",
                     "mail-registrations-config.php", "mail-registrations-config.example.php", "notes.docx"):
            self.assertTrue(builder.should_exclude(name, excludes, includes), name)
        for name in (".htaccess", "az/index.html", "images/photo.webp", "mail-complex-topics-send.php"):
            self.assertFalse(builder.should_exclude(name, excludes, includes), name)

    def test_inventory_detects_changed_and_extra_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            file = root / "index.html"
            file.write_bytes(b"one")
            rows = release.inventory(root)
            release.verify_inventory(root, rows)
            file.write_bytes(b"two")
            with self.assertRaisesRegex(ValueError, "checksum"):
                release.verify_inventory(root, rows)
            file.write_bytes(b"one")
            (root / "unexpected.txt").write_text("extra")
            with self.assertRaisesRegex(ValueError, "file list"):
                release.verify_inventory(root, rows)

    def test_archive_must_match_the_exact_verified_file_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "tree"
            root.mkdir()
            (root / "index.html").write_bytes(b"hello")
            rows = release.inventory(root)
            archive = root.parent / "runtime.zip"
            with zipfile.ZipFile(archive, "w") as stream:
                stream.write(root / "index.html", "index.html")
            release.verify_archive(archive, rows)
            with zipfile.ZipFile(archive, "a") as stream:
                stream.writestr("source.docx", "must not ship")
            with self.assertRaisesRegex(ValueError, "file list"):
                release.verify_archive(archive, rows)

    def test_activation_keeps_the_old_package_as_a_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "Deployment"
            staging = Path(tmp) / ".deployment-staging-new"
            target.mkdir()
            staging.mkdir()
            (target / "old.txt").write_text("old")
            (staging / "new.txt").write_text("new")
            backup = release.activate(staging, target)
            self.assertEqual((backup / "old.txt").read_text(), "old")
            self.assertEqual((target / "new.txt").read_text(), "new")
            self.assertFalse((target / "old.txt").exists())

    def test_failed_activation_restores_the_previous_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "Deployment"
            staging = Path(tmp) / ".deployment-staging-new"
            target.mkdir()
            staging.mkdir()
            (target / "keep.txt").write_text("keep")
            native_rename = Path.rename
            def rename(path, destination):
                if path == staging:
                    raise OSError("Simulated Windows directory lock")
                return native_rename(path, destination)
            with patch.object(Path, "rename", new=rename):
                with self.assertRaises(OSError):
                    release.activate(staging, target)
            self.assertEqual((target / "keep.txt").read_text(), "keep")
            self.assertTrue(staging.exists())

    def test_activation_rejects_an_unexpected_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp) / ".deployment-staging-new"
            staging.mkdir()
            with self.assertRaises(ValueError):
                release.activate(staging, Path(tmp) / "source")
            self.assertTrue(staging.exists())

    def test_release_evidence_stays_outside_the_public_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stub = SimpleNamespace(ROOT=root)
            for requested in (root, root / "Deployment/archive", root / "az/release"):
                with self.assertRaises(ValueError):
                    release.release_location(stub, requested, root / "Deployment", "build")
            self.assertEqual(release.release_location(stub, None, root / "Deployment", "build"),
                             root / "releases/daab-build")

    def test_pdfs_and_videos_get_fresh_cache_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            file = root / "index.html"
            file.write_text('<a href="a.pdf?v=old">PDF</a><a href="b.mp4">Video</a>', encoding="utf-8")
            stamp_tree(root, "20261201-1200-contenthash")
            text = file.read_text(encoding="utf-8")
            self.assertIn('a.pdf?v=20261201-1200-contenthash', text)
            self.assertIn('b.mp4?v=20261201-1200-contenthash', text)

    def test_runtime_validation_restores_source_globals(self):
        import _paths
        import _validate_site
        before = (_paths.ROOT, _validate_site.ROOT, _validate_site.BILINGUAL_PAGES)
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(_validate_site, "main", return_value=0):
                self.assertEqual(builder.validate_deployment_tree(Path(tmp)), 0)
        self.assertEqual(before, (_paths.ROOT, _validate_site.ROOT, _validate_site.BILINGUAL_PAGES))


if __name__ == "__main__":
    unittest.main(verbosity=2)
