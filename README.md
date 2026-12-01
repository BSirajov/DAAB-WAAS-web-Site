# DAAB / WAAS website

Static website for **Dünya Azərbaycanlı Alimlər Birliyi** (World Association of Azerbaijani Scientists).

## Bilingual site (Azerbaijani + English)

| Language | Address (local) | Address (live) |
|----------|-----------------|----------------|
| Azerbaijani | http://localhost:8010/az/ | https://daab-waas.com/az/ |
| English | http://localhost:8010/en/ | https://daab-waas.com/en/ |

Use **AZ | EN** in the top menu to switch language.  
Plain guide: [`documents/HOW-TO-USE-THE-BILINGUAL-SITE.md`](documents/HOW-TO-USE-THE-BILINGUAL-SITE.md)

## Open the site locally (fix for “This page isn’t working”)

**Double-click:** [`START-SITE.bat`](START-SITE.bat) in this folder.

That starts the web server and opens the site.  
Keep the black **“DAAB Server”** window open while you browse.

If you see **“This page isn’t working”**: the server is not running, or an old server is still on port 8010 — close it, then run `START-SITE.bat` again. Do not double-click HTML files (`file://`).

## Project structure

```
DAAB-WAAS web site/
├── css/                 Stylesheets (linked as css/… from HTML)
├── js/                  Client-side scripts (linked as js/… from HTML)
├── images/              Logos, photos, backgrounds
├── helpers/             Python maintenance tools (not deployed)
├── documents/           Internal documentation
├── cv/                  Individual CV HTML pages
├── *.html               Public site pages at repo root (lowercase names)
└── _pdf_extract.txt     Optional book text extract (helpers only)
```

## Conventions for new files

| File type | Place in |
|-----------|----------|
| `.css` | `css/` |
| `.js` | `js/` |
| Maintenance `.py` | `helpers/` (use `helpers/_paths.py` for `ROOT`) |
| `.html` (site pages) | `az/` and `en/` trees (lowercase filenames); gateway `index.html` at repo root |

See `css/README.md`, `js/README.md`, and `helpers/README.md` for details.

## Local preview

**Important:** If Chrome shows **“This page isn’t working”** for `http://127.0.0.1:8010`, the local server is not running.

```powershell
.\scripts\serve.ps1
# or: python -m http.server 8010
```

Then open http://127.0.0.1:8010/index.html (do not use `file://` for final testing).

In VS Code/Cursor: run task **“Start DAAB static server”** before **“Launch Chrome against localhost”**.

## Prepare and publish a release

Use one process: prepare and verify a complete runtime package, then upload that
exact package through Hostinger File Manager. Never upload the repository root.
The old FTP/rsync shortcuts are retired and stop without uploading anything.
GitHub Actions validates source and packaging safeguards; it does not publish.

Install the Python packages in `helpers/requirements-competition.txt` and make
PHP CLI available on PATH, set `DAAB_PHP`, or pass `--php <php.exe path>`.
From the repository root, run:

```powershell
python helpers/_build_deployment_folder.py
```

The command runs preflight and regression checks, creates a separate candidate,
regenerates the reviewed competition pages and media, keeps forum registration
closed, stamps one build across the candidate, checks runtime links and PHP
syntax, excludes private/authoring files, and verifies the ZIP against per-file
SHA-256 hashes. Only then does it replace `Deployment/`. The previous folder is
retained under `.deployment-backups/`; a failed replacement restores it. Source
pages/templates are not rewritten by the deployment build.

The command prints the verified ZIP under `releases/daab-<version>/`, together
with `release-manifest.json`. These stay outside the public runtime. Cache
versions contain a timestamp and content hash, including PDF and video links,
so a same-minute rebuild cannot reuse an old immutable asset URL.

1. Back up the current live runtime outside `public_html`.
2. Upload the printed `DAAB-production-runtime.zip` outside `public_html` and
   extract it into a separate folder.
3. Copy only its runtime contents into `public_html`, retaining the directory
   structure and preserving host-managed configuration/private storage.
4. Check the AZ/EN pages, build tags, hidden hero media buttons, and one intended
   form flow. Keep the backup until these checks pass.

Do not upload source updates, reports, manifests, archives, Word documents,
`.env` files, or private credentials into `public_html`. Existing archives
should be removed from the web directory after confirming their location.
No remote cache purge or automatic Hostinger upload is performed.

To verify an existing prepared package without rebuilding it:

```powershell
python helpers/_build_deployment_folder.py --verify-only --release-dir releases/daab-<version>
```

After editing competition templates, regenerate the source pages with
`python helpers/_competition_pages.py`. The release command regenerates the
matching PDFs/infographics in the candidate and checks them before packaging.

## Maintenance

```bash
python helpers/_rebuild_cv_catalog.py
```

- Tooling: `documents/DAAB-Site-Python-and-JavaScript-Files.md`
- Stability & deployment: `documents/DAAB-Site-Stability-and-Deployment-Guide.md`
