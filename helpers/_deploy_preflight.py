#!/usr/bin/env python3
"""Run all automated pre-deploy checks. Exit 1 if any fail."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from _paths import ROOT, HELPERS

CHECKS = [
    ("Asset version stamping", [sys.executable, str(HELPERS / "_stamp_asset_versions.py"), "--self-check"]),
    ("Reviewed competition pages", [sys.executable, str(HELPERS / "_competition_pages.py"), "--check"]),
    ("Competition regeneration", [sys.executable, str(HELPERS / "test_competition_generation.py")]),
    ("Release packaging safeguards", [sys.executable, str(HELPERS / "test_release_package.py")]),
    ("Site links and assets", [sys.executable, str(HELPERS / "_validate_site.py")]),
    ("Bilingual routes and sitemap", [sys.executable, str(HELPERS / "_validate_bilingual.py")]),
    ("Scientists list catalog wiring", [sys.executable, str(HELPERS / "_validate_scientists_list.py")]),
    ("Scientist CV cards", [sys.executable, str(HELPERS / "_validate_cv_cards.py")]),
    ("Scientist name order", [sys.executable, str(HELPERS / "_check_name_order.py")]),
    ("Forum content CSS selectors", [sys.executable, str(HELPERS / "_fix_forum_content_css_selectors.py"), "--audit-only"]),
    ("Artifact consistency (nav/i18n)", [sys.executable, str(HELPERS / "_artifact_audit_temp.py")]),
    ("Page shell scripts", [sys.executable, str(HELPERS / "_audit_page_shell.py")]),
    ("Page hero subtitles", [sys.executable, str(HELPERS / "_audit_page_subtitles.py"), "--fail-on-findings"]),
]


def main() -> int:
    print("DAAB deploy preflight\n")
    failed = False
    for label, cmd in CHECKS:
        print(f"→ {label}")
        result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        out = (result.stdout or "") + (result.stderr or "")
        for line in out.strip().splitlines():
            print(f"  {line}")
        if result.returncode != 0:
            failed = True
            print(f"  FAILED (exit {result.returncode})")
        print()
    if failed:
        print("Preflight FAILED — fix errors before deploy.")
        return 1
    print("Preflight OK — ready for manual smoke test and upload.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
