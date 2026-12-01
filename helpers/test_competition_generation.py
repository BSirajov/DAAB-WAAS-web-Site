"""Regression checks for reviewed competition pages and generated media.

All writes are confined to TemporaryDirectory fixtures. No email is sent.
"""
from __future__ import annotations

import hashlib
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from bs4 import BeautifulSoup
import pymupdf

from _competition_pages import LANGUAGES, PAGES, publish_pages

ROOT = Path(__file__).resolve().parents[1]


class RegenerationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="daab-regeneration-test-")
        cls.root = Path(cls.temp.name) / "repository"
        shutil.copytree(ROOT / "templates" / "competition", cls.root / "templates" / "competition")
        cls.draft = cls.root / "documents" / "Complex_Topics_Clear_Explanations_AZ.docx"
        cls.draft.parent.mkdir(parents=True)
        cls.draft.write_bytes(b"Unapproved draft: must not be read or published")
        cls.generators = (
            "_ctce_build_from_docx.py", "_build_complex_topics_apply_pages.py",
            "_build_complex_topics_approach.py", "_build_complex_topics_informatics.py",
        )
        (cls.root / "helpers").mkdir()
        for name in (*cls.generators, "_competition_pages.py", "_ctce_az_en_map.py"):
            shutil.copy2(ROOT / "helpers" / name, cls.root / "helpers" / name)
        for name in cls.generators:
            cls.run_generator(name)
        spec = importlib.util.spec_from_file_location("competition_media", ROOT / "scripts" / "rebuild_complex_topics_assets.py")
        cls.media = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.media)
        cls.assets = cls.root.parent / "media-output"
        cls.media.build_assets(cls.root, cls.assets)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    @classmethod
    def run_generator(cls, name, *args):
        result = subprocess.run([sys.executable, str(cls.root / "helpers" / name),
                                 "--root", str(cls.root), *args], capture_output=True, text=True, encoding="utf-8")
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    def soup(self, lang, page):
        return BeautifulSoup((self.root / lang / f"{page}.html").read_bytes(), "html.parser")

    def page_hashes(self):
        return {(lang, page): hashlib.sha256((self.root / lang / f"{page}.html").read_bytes()).hexdigest()
                for lang in LANGUAGES for page in PAGES}

    def test_all_entry_points_are_repeatable_and_preserve_reviewed_content(self):
        before = self.page_hashes()
        for name in self.generators:
            self.run_generator(name)
            self.run_generator(name, "--check")
        self.assertEqual(before, self.page_hashes())
        for lang, page in before:
            self.assertEqual((self.root / lang / f"{page}.html").read_bytes(),
                             (self.root / "templates/competition" / lang / f"{page}.html").read_bytes())
        self.assertEqual(self.draft.read_bytes(), b"Unapproved draft: must not be read or published")
        self.assertFalse((self.root / "Deployment").exists())

    def test_interest_forms_keep_privacy_and_optional_work_details(self):
        for lang in LANGUAGES:
            with self.subTest(language=lang):
                soup = self.soup(lang, "complex-topics-apply")
                self.assertFalse(soup.select('[name="dob"], [name="photo_file"], #dob, #photofile'))
                self.assertEqual(soup.select_one('[name="interest_only"]')["value"], "yes")
                for name in ("submission_title", "description", "topic_id"):
                    self.assertFalse(soup.select_one(f'[name="{name}"]').has_attr("required"))
                self.assertIsNotNone(soup.select_one('[name="organisation"]'))
                self.assertIn("info@daab-waas.com", soup.main.get_text())

    def test_public_stage_and_hidden_media_survive_regeneration(self):
        for lang in LANGUAGES:
            soup = self.soup(lang, "complex-topics")
            note = soup.select_one("[data-competition-stage]").get_text(" ", strip=True)
            self.assertIn("Yekun işlərin qəbulu açılmayıb" if lang == "az" else "Final entries are not yet open", note)
            group = soup.select_one(".hero .ct-hero-resources")
            self.assertTrue(group.has_attr("hidden"))
            self.assertEqual(len(group.select("a.ct-pill")), 3)
            self.assertEqual(len(soup.select(".ct-formats .ct-topic-title")), 9)
            self.assertIn("doğum tarixi və foto toplanmır" if lang == "az"
                          else "dates of birth and photos are not collected", soup.get_text(" ", strip=True))

    def test_corrected_nondeterminism_definition_survives_regeneration(self):
        for lang in LANGUAGES:
            text = self.soup(lang, "complex-topics-informatics").find(id="uni-14").get_text(" ", strip=True)
            self.assertIn("eyni başlanğıc vəziyyəti" if lang == "az" else "same initial state", text)
            self.assertIn("səhv olması demək deyil" if lang == "az" else "does not necessarily indicate", text)
            self.assertNotIn("incorrect program may appear", text)
            self.assertNotIn("həm də: tıxac", text)

    def test_pdfs_have_real_searchable_text_and_current_status(self):
        for lang in LANGUAGES:
            path = self.assets / lang / self.media.ASSET_DIR / "Complex_topic_simple_explanation.pdf"
            with pymupdf.open(path) as document:
                text = " ".join(" ".join(page.get_text().split()) for page in document)
                self.assertGreater(len(text), 8000)
                self.assertNotIn("\ufffd", text)
                self.assertIn("Yekun işlərin qəbulu açılmayıb" if lang == "az" else "Final entries are not yet open", text)
                if lang == "az":
                    self.assertGreater(text.count("ə"), 50)
                    self.assertIn("Azərbaycan", text)
            self.assertTrue((path.parent / "ICT_Competition_Guide_Infographic.png").is_file())

    def test_unreviewed_page_cannot_regenerate_media(self):
        path = self.root / "en/complex-topics.html"
        before = path.read_bytes()
        target = self.assets / "en" / self.media.ASSET_DIR / "Complex_topic_simple_explanation.pdf"
        media_before = target.read_bytes()
        try:
            path.write_bytes(before.replace(b"Final entries are not yet open", b"Final entries are open"))
            with self.assertRaisesRegex(ValueError, "Regenerate en"):
                self.media.build_assets(self.root, self.assets)
            self.assertEqual(media_before, target.read_bytes())
        finally:
            path.write_bytes(before)

    def test_media_regeneration_preserves_text_and_infographic_pixels(self):
        from PIL import Image, ImageChops
        second = self.root.parent / "second-media-output"
        self.media.build_assets(self.root, second)
        for lang in LANGUAGES:
            base = Path(lang) / self.media.ASSET_DIR
            with pymupdf.open(self.assets / base / "Complex_topic_simple_explanation.pdf") as first_pdf:
                first_text = [page.get_text() for page in first_pdf]
            with pymupdf.open(second / base / "Complex_topic_simple_explanation.pdf") as second_pdf:
                self.assertEqual(first_text, [page.get_text() for page in second_pdf])
            with Image.open(self.assets / base / "ICT_Competition_Guide_Infographic.png") as first_png:
                with Image.open(second / base / "ICT_Competition_Guide_Infographic.png") as second_png:
                    self.assertIsNone(ImageChops.difference(first_png, second_png).getbbox())

    def test_sensitive_field_regression_fails_before_overwriting_pages(self):
        template = self.root / "templates/competition/az/complex-topics-apply.html"
        before = template.read_bytes()
        pages_before = self.page_hashes()
        try:
            template.write_bytes(before.replace(b"</form>", b'<input name="dob" required></form>'))
            with self.assertRaisesRegex(ValueError, "Dates of birth"):
                publish_pages(root=self.root)
            self.assertEqual(pages_before, self.page_hashes())
        finally:
            template.write_bytes(before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
