# Competition publishing sources

The eight AZ/EN HTML files in this directory are the reviewed publishing
templates. Edit them when changing public competition content, then regenerate
the matching pages. The generated copies under `az/` and `en/` are not separate
editorial sources. Do not regenerate web pages from older Word drafts or JSON
extracts.

From the repository root:

```powershell
python -m pip install -r helpers/requirements-competition.txt
python helpers/_competition_pages.py
python scripts/rebuild_complex_topics_assets.py
python helpers/test_competition_generation.py
```

The four existing page-generator commands remain supported and publish their
own AZ/EN page pair. They accept `--root`, `--output`, and `--check`. `--check`
does not write. The former Word-to-web entry point `_ctce_build_from_docx.py`
now publishes the reviewed main-page templates. Its optional `--export-docx`
exports the existing English Word draft only and never changes web pages.

The media builder derives infographic format descriptions, title, stage notice,
and PDF sections from the reviewed main pages. PDFs have selectable, searchable
text and embedded fonts supporting Azerbaijani. Media generation rejects a main
page that differs from its template; regenerate the pages first. Existing MP4
videos are not rebuilt by this script.

Generators write only to the chosen source/output directory, never directly to
`Deployment/`. The normal deployment builder remains responsible for production
registration restrictions, build numbers, cache versions, and packaging. That
builder stamps footer build numbers only in the deployment candidate; reviewed
templates and source pages are not rewritten.

Run the regression check after edits. It regenerates pages and media entirely
inside temporary fixtures, checks repeatability and the interest-only/privacy
rules, confirms hidden hero links and the corrected terminology, and checks PDF
text extraction. The site-validation workflow runs this same check on GitHub.
