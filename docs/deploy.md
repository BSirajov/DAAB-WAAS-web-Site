# DAAB-WAAS deployment runbook

**Site:** https://daab-waas.com · **Production branch:** `main` · **Transport:** explicit FTPS, TLS certificates verified, encrypted data channel. No plaintext fallback. Production is disabled until the introduction gates below pass.

## Credentials and introduction

In repository **Settings → Secrets and variables → Actions → Secrets**, set `FTP_SERVER` (the FTP server hostname matching its TLS certificate; copyable ftp:// addresses are accepted, but IPs may fail certificate matching), `FTP_USERNAME`, `FTP_PASSWORD`, and `FTP_SERVER_DIR` (the existing bilingual web root). Optional repository variable `FTP_PORT` defaults to `21`. Never put credentials in code, command-line arguments, issues or chat. No email-service secrets are needed: notifications use GitHub workflow/deployment status and failure issues. Enable GitHub Actions notifications for this repository if email delivery is wanted.

The setup branch `codex/hostinger-cicd` runs a read-only FTPS diagnosis on an owner-authored push; PR workflows never receive FTP credentials. After this PR is merged, **Actions → Hostinger release → Run workflow → dry-run** builds/checks an artifact and diagnoses FTPS without writing to Hostinger. Retain the setup dry-run run link in the PR.

Before enabling production: review and merge the CI/CD PR, pass all required CI checks, and merge the reviewed current site history into `main`. At setup, `main` was 34 site commits behind `e17ad070`; `.ci/production-policy.json` deliberately blocks publishing that obsolete main content. Review the separately uncommitted QA fixes too. Do not remove the ancestry guard or waive existing content errors just to obtain green checks. Finally set repository **Variable** `DAAB_DEPLOY_ENABLED=true`. With this switch enabled, qualifying merges to `main` deploy automatically. Setting it to `false` stops new deployments without disabling manual rollback.

## What runs

`DAAB CI` runs on PRs/pushes: redacted Gitleaks secret scanning; isolated packaging; strict HTML/internal-link/EN–AZ parity/metadata/content/image-budget/footer/cache checks; PHP syntax checks; and Playwright at 1400/420. Documented redirect/flyer exceptions are in `.ci/policy.json`; existing content defects fail, rather than being silently baselined. Browser tests use a local runtime root, block form submissions and isolate external services; they do not certify PHP/SMTP or real phones.

`.ci/build.py` imports existing deployment exclusions without executing the legacy builder. It copies tracked public runtime files into a fresh `release/runtime`, adds checksum-pinned public dependencies from `.ci/host-assets.json`, stamps one Asia/Baku footer build and asset version, and creates `runtime.zip` plus `manifest.json`. It never rebuilds the local `Deployment/`, regenerates CVs, or packages docs, credentials, private data or authoring files. If a host asset changes, verify it independently and update its exact hash/size in a reviewed PR; do not bypass checksum failures.

## Deploy and recover

`Hostinger release` serializes production work. It verifies the current live build, snapshots only candidate-managed public paths, and saves **rollback-RUN_ID** before uploading. It uploads only files whose checksums changed; regular deployments delete nothing. Live checks use ordinary URLs to catch stale caching, require the new build and HTML cache policy, and test home-page links/assets.

An upload/live-check failure automatically restores the verified snapshot and checks it again, then opens a GitHub issue with sanitized logs. Without a verified, persisted snapshot, upload cannot start. Private configuration, registration data and unrelated files are never mirrored or deleted. Rollback removes only files newly created by that candidate whose checksum still matches it. If rollback itself fails, use the issue/run log and Hostinger recovery; keep production disabled.

Manual rollback: **Actions → Hostinger release → Run workflow**, select `main`, operation `rollback`, and the production **run ID that holds the desired rollback snapshot**. Provenance and checksums are verified. Runtime artifacts last 30 days; rollback snapshots last 90 days—download a verified snapshot before expiry if longer retention is needed. A rollback needs no fresh build or green current-content CI.

To reproduce locally: `npm ci --prefix .ci`, `python -m unittest discover -s .ci -p 'test_*.py'`, `python .ci/build.py --output release`, `python .ci/check_site.py --root release/runtime --manifest release/manifest.json`, then install the Playwright Chromium browser and run `node .ci/smoke.cjs --root release/runtime`. Use a fresh release path for another build. Source files and the working Deployment tree remain unchanged.
