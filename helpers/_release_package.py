"""One verified runtime-package process for local/manual Hostinger publishing."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path

from bs4 import BeautifulSoup
import pymupdf

from _competition_pages import PAGES, LANGUAGES, publish_pages, validate_page
from _stamp_asset_versions import check_htaccess


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inventory(root: Path) -> list[dict]:
    return [{"path": p.relative_to(root).as_posix(), "size": p.stat().st_size, "sha256": sha256(p)}
            for p in sorted(root.rglob("*")) if p.is_file()]


def verify_inventory(root: Path, rows: list[dict]) -> None:
    names = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    if names != {row["path"] for row in rows}:
        raise ValueError("Runtime file list differs from the verified manifest")
    for row in rows:
        path = root / row["path"]
        if path.stat().st_size != row["size"] or sha256(path) != row["sha256"]:
            raise ValueError("Runtime checksum mismatch: " + row["path"])


def verify_archive(path: Path, rows: list[dict]) -> None:
    with zipfile.ZipFile(path) as archive:
        if len(archive.namelist()) != len(rows) or set(archive.namelist()) != {r["path"] for r in rows}:
            raise ValueError("Upload archive file list differs from the runtime manifest")
        for row in rows:
            digest = hashlib.sha256()
            count = 0
            with archive.open(row["path"]) as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
                    count += len(block)
            if count != row["size"] or digest.hexdigest() != row["sha256"]:
                raise ValueError("Upload archive checksum mismatch: " + row["path"])


def activate(staging: Path, target: Path) -> Path | None:
    """Rename a fully verified sibling into place, retaining the previous tree."""
    staging, target = staging.absolute(), target.absolute()
    if staging.is_symlink() or target.is_symlink():
        raise ValueError("Deployment activation cannot follow symbolic links")
    if staging.resolve().parent != target.resolve().parent or target.name != "Deployment":
        raise ValueError("Deployment activation requires a named Deployment and a sibling candidate")
    if not staging.name.startswith(".deployment-staging-") or not staging.is_dir():
        raise ValueError("Unexpected deployment candidate path")
    if target.exists() and not target.is_dir():
        raise ValueError("Deployment target is not a directory")
    backup = None
    if target.exists():
        backup = target.parent / ".deployment-backups" / ("Deployment-" + uuid.uuid4().hex)
        backup.parent.mkdir(parents=True, exist_ok=True)
        target.rename(backup)
    try:
        staging.rename(target)
    except OSError:
        if backup is not None:
            backup.rename(target)
        raise
    return backup


def verify_runtime(builder, root: Path, build: str, php: Path) -> dict:
    excludes, includes = builder.parse_deployignore(builder.DEPLOYIGNORE)
    files = [p for p in root.rglob("*") if p.is_file()]
    forbidden = [p.relative_to(root).as_posix() for p in files
                 if builder.should_exclude(p.relative_to(root).as_posix(), excludes, includes)]
    if forbidden:
        raise ValueError("Non-runtime files in package: " + ", ".join(forbidden[:12]))
    cache_errors = check_htaccess(root / ".htaccess")
    if cache_errors:
        raise ValueError("Runtime cache policy: " + "; ".join(cache_errors))
    for rel in ("index.html", "az/index.html", "en/index.html", ".htaccess", "i18n/nav.json",
                "css/daab-common.css", "js/daab-nav.js", "js/daab-mobile.js",
                "images/daab-logo.webp", "images/daab-favicon.webp", "favicon.ico",
                "Books/DAAB_DK/forum-book-2026.pdf"):
        if not (root / rel).is_file():
            raise ValueError("Missing required runtime file: " + rel)
    pages = 0
    footers = 0
    for path in root.rglob("*.html"):
        pages += 1
        soup = BeautifulSoup(path.read_bytes(), "html.parser")
        for footer in soup.select(".footer-copy"):
            footers += 1
            if "Build " + build not in footer.get_text():
                raise ValueError("Mixed footer builds: " + str(path.relative_to(root)))
    for lang in LANGUAGES:
        for page in PAGES:
            validate_page((root / lang / f"{page}.html").read_bytes(), page, lang)
        pdf = root / lang / "competition/complex_topics_clear_explanations/Complex_topic_simple_explanation.pdf"
        with pymupdf.open(pdf) as document:
            text = " ".join(" ".join(p.get_text().split()) for p in document)
            if len(text) < 8000 or (lang == "az" and "Azərbaycan" not in text):
                raise ValueError("PDF has no usable searchable text: " + lang)
        closed = root / lang / "forum/2026/register.html"
        soup = BeautifulSoup(closed.read_bytes(), "html.parser")
        if soup.select("form"):
            raise ValueError("Forum participant registration must remain closed")
    if not footers:
        raise ValueError("No footer build tags were found")
    if builder.validate_deployment_tree(root):
        raise ValueError("Runtime link validation failed")
    if not php.is_file():
        raise ValueError("PHP executable was not found; provide --php or DAAB_PHP")
    handlers = sorted(root.rglob("*.php"))
    for path in handlers:
        result = subprocess.run([str(php), "-l", str(path)], capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        if result.returncode:
            raise ValueError(result.stdout + result.stderr)
    return {"runtimeFiles": len(files), "htmlPages": pages, "matchingFooters": footers,
            "phpFilesLinted": len(handlers), "localLinks": "passed", "competitionChecks": "passed",
            "searchablePDFs": 2, "excludedAuthoringAndPrivateFiles": "passed"}


def release_location(builder, requested: Path | None, output: Path, version: str) -> Path:
    release = (requested or builder.ROOT / "releases" / ("daab-" + version)).resolve()
    if release == output or output in release.parents:
        raise ValueError("Release archive and manifest must stay outside Deployment")
    if release == builder.ROOT.resolve():
        raise ValueError("Release evidence cannot be written into the public source root")
    if builder.ROOT.resolve() in release.parents and release.relative_to(builder.ROOT.resolve()).parts[0] != "releases":
        raise ValueError("In-repository release evidence belongs under releases/")
    return release


def prepare_main(builder) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=builder.ROOT / "Deployment")
    parser.add_argument("--release-dir", type=Path)
    parser.add_argument("--php", type=Path, default=Path(os.environ.get("DAAB_PHP") or shutil.which("php") or "php-not-found"))
    parser.add_argument("--include-images", action="store_true", help="Compatibility flag; full runtime assets are always included")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--install-from", type=Path, help="Install an already verified local runtime using its release manifest")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.name != "Deployment" or output == builder.ROOT.resolve() or output in builder.ROOT.resolve().parents:
        raise ValueError("Output must be a separate directory named Deployment")
    if not args.php.is_file():
        raise ValueError("PHP is required. Set DAAB_PHP or provide --php with its executable path")
    if args.verify_only or args.install_from:
        if not args.release_dir:
            raise ValueError("Provide --release-dir containing release-manifest.json")
        release = args.release_dir.resolve()
        manifest = json.loads((release / "release-manifest.json").read_text(encoding="utf-8"))
        tree = args.install_from.resolve() if args.install_from else output
        verify_inventory(tree, manifest["files"])
        verify_runtime(builder, tree, manifest["build"], args.php)
        verify_archive(release / "DAAB-production-runtime.zip", manifest["files"])
        if args.install_from:
            for row in manifest["sourceFiles"]:
                path = builder.ROOT / row["path"]
                if not path.is_file() or sha256(path) != row["sha256"]:
                    raise ValueError("Source changed after the release was built: " + row["path"])
            candidate = output.parent / (".deployment-staging-" + uuid.uuid4().hex)
            shutil.copytree(tree, candidate)
            verify_inventory(candidate, manifest["files"])
            previous = activate(candidate, output)
            print("Deployment replaced from the verified runtime. Backup:", previous)
        print("Verified package:", output)
        return 0
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    preflight = Path(__file__).with_name("_deploy_preflight.py")
    subprocess.run([sys.executable, str(preflight)], cwd=builder.ROOT, env=env, check=True)
    source_files, _ = builder.collect_deploy_files()
    build_inputs = set(source_files)
    build_inputs.update((builder.ROOT / "templates/competition").rglob("*.html"))
    for rel in (".deployignore", "scripts/rebuild_complex_topics_assets.py",
                "helpers/_build_deployment_folder.py", "helpers/_release_package.py",
                "helpers/_competition_pages.py", "helpers/_stamp_asset_versions.py",
                "helpers/_paths.py", "helpers/_deploy_assets.py", "helpers/_deploy_preflight.py",
                "helpers/_ctce_build_from_docx.py", "helpers/_ctce_az_en_map.py",
                "helpers/_build_complex_topics_apply_pages.py", "helpers/_build_complex_topics_approach.py",
                "helpers/_build_complex_topics_informatics.py", "helpers/test_competition_generation.py",
                "helpers/test_release_package.py", "helpers/requirements-competition.txt"):
        build_inputs.add(builder.ROOT / rel)
    source_rows = [{"path": p.relative_to(builder.ROOT).as_posix(), "size": p.stat().st_size, "sha256": sha256(p)}
                   for p in sorted(build_inputs)]
    output.parent.mkdir(parents=True, exist_ok=True)
    candidate = output.parent / (".deployment-staging-" + uuid.uuid4().hex)
    candidate.mkdir()
    for source in source_files:
        dest = candidate / source.relative_to(builder.ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
    publish_pages(root=builder.ROOT, output=candidate)
    spec = importlib.util.spec_from_file_location("competition_media", builder.ROOT / "scripts/rebuild_complex_topics_assets.py")
    media = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(media)
    media.build_assets(builder.ROOT, candidate)
    builder.lock_production_forum_registration(candidate)
    build = builder.current_build_stamp()
    line = builder.footer_copyright_line(build)
    for path in candidate.rglob("*.html"):
        data = path.read_text(encoding="utf-8")
        updated = builder.FOOTER_COPY_RE.sub(lambda m: m.group(1) + line + m.group(3), data)
        if updated != data:
            path.write_text(updated, encoding="utf-8", newline="\n")
    payload = hashlib.sha256(json.dumps(inventory(candidate), sort_keys=True).encode()).hexdigest()[:12]
    version = builder.build_id_from_stamp(build) + "-" + payload
    builder.stamp_tree(candidate, version)
    checks = verify_runtime(builder, candidate, build, args.php)
    rows = inventory(candidate)
    release = release_location(builder, args.release_dir, output, version)
    release.mkdir(parents=True, exist_ok=True)
    archive = release / "DAAB-production-runtime.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as handle:
        for row in rows:
            handle.write(candidate / row["path"], row["path"])
    verify_archive(archive, rows)
    manifest = {"build": build, "assetVersion": version, "sourceRoot": str(builder.ROOT),
                "sourceFiles": source_rows, "files": rows, "checks": checks,
                "archiveSHA256": sha256(archive)}
    (release / "release-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    previous = activate(candidate, output)
    print("VERIFIED — Deployment:", output)
    print("Upload archive:", archive)
    print("Archive SHA256:", manifest["archiveSHA256"])
    print("Build:", build, "| files:", len(rows))
    if previous:
        print("Previous deployment retained:", previous)
    return 0
