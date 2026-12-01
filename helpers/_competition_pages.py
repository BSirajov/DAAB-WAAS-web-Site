"""Publish reviewed competition templates; draft Word files are not web sources."""
from __future__ import annotations

import argparse
import os
import stat
import tempfile
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = ("az", "en")
PAGES = (
    "complex-topics", "complex-topics-apply",
    "complex-topics-approach", "complex-topics-informatics",
)


def validate_page(data: bytes, page_id: str, lang: str) -> None:
    soup = BeautifulSoup(data, "html.parser")
    if not soup.html or soup.html.get("lang") != lang:
        raise ValueError(f"Wrong language: {lang}/{page_id}")
    if not soup.title or not soup.h1 or not soup.main:
        raise ValueError(f"Incomplete page: {lang}/{page_id}")
    if page_id == "complex-topics-apply":
        if soup.select('[name="dob"], [name="date_of_birth"], [name="photo_file"], #dob, #photofile'):
            raise ValueError("Dates of birth and photos must not be collected at this stage")
        flag = soup.select_one('[name="interest_only"]')
        if not flag or flag.get("value") != "yes" or flag.get("type") != "hidden":
            raise ValueError("The form must remain an expression of interest")
        for name in ("submission_title", "description", "topic_id"):
            field = soup.select_one(f'[name="{name}"]')
            if not field or field.has_attr("required"):
                raise ValueError(f"Work details must remain optional: {name}")
        if not soup.select_one('[name="organisation"]'):
            raise ValueError("Organisation field is missing")
    elif page_id == "complex-topics":
        stage = soup.select_one('[data-competition-stage]')
        if not stage:
            raise ValueError("The public competition-stage notice is missing")
        group = soup.select_one(".hero .ct-hero-resources")
        if not group or not group.has_attr("hidden") or len(group.select("a.ct-pill")) != 3:
            raise ValueError("The three hero media links must remain hidden")
        if len(soup.select(".ct-formats .ct-topic-title")) != 9:
            raise ValueError("Expected nine submission formats")
    elif page_id == "complex-topics-informatics":
        section = soup.find(id="uni-14")
        text = section.get_text(" ", strip=True) if section else ""
        expected = ("eyni başlanğıc vəziyyəti" if lang == "az" else "same initial state")
        if expected not in text:
            raise ValueError("The corrected nondeterminism definition is missing")


def render_page(page_id: str, lang: str, root: Path = ROOT) -> bytes:
    if page_id not in PAGES or lang not in LANGUAGES:
        raise ValueError("Unknown competition page or language")
    data = (root / "templates" / "competition" / lang / f"{page_id}.html").read_bytes()
    validate_page(data, page_id, lang)
    return data


def atomic_write(path: Path, data: bytes) -> None:
    """Replace one generated file only after its complete contents are ready."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == data:
        return
    handle, name = tempfile.mkstemp(prefix=".competition-", suffix=path.suffix, dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.chmod(name, stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def publish_pages(page_ids=PAGES, root: Path = ROOT, output: Path | None = None,
                  check: bool = False) -> None:
    output = output or root
    # Read and validate the whole batch before changing any generated page.
    pending = [(output / lang / f"{pid}.html", render_page(pid, lang, root))
               for pid in page_ids for lang in LANGUAGES]
    if check:
        stale = [str(path) for path, data in pending if not path.exists() or path.read_bytes() != data]
        if stale:
            raise ValueError("Generated pages differ from reviewed templates:\n" + "\n".join(stale))
    else:
        for path, data in pending:
            atomic_write(path, data)
    for path, _ in pending:
        print(("checked " if check else "generated ") + str(path))


def cli(page_ids=PAGES) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository containing reviewed templates")
    parser.add_argument("--output", type=Path, help="Output root; defaults to the repository")
    parser.add_argument("--check", action="store_true", help="Check output without writing")
    args = parser.parse_args()
    publish_pages(page_ids, args.root.resolve(), args.output.resolve() if args.output else None, args.check)


if __name__ == "__main__":
    cli()
