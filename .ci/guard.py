"""Fail-closed release provenance, extraction and notification helpers."""
from __future__ import annotations

import argparse
import json
import os
import stat
import subprocess
import zipfile
from pathlib import Path

from build import ROOT, public_path
from hostinger import POLICY, load_manifest


def extract(directory: Path):
    manifest = load_manifest(directory, verify=False)
    expected = {row['path']: row for row in manifest['files']}
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    if manifest['commit'] != head:
        raise ValueError('Runtime artifact is not from this checked-out commit')
    runtime = directory / 'runtime'
    if runtime.exists():
        raise ValueError('Extract only to a fresh runtime directory')
    with zipfile.ZipFile(directory / 'runtime.zip') as archive:
        names = archive.namelist()
        if len(names) != len(expected) or set(names) != set(expected):
            raise ValueError('Archive paths differ from manifest')
        for info in archive.infolist():
            if not public_path(info.filename) or stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError('Unsafe archive entry')
            if info.file_size != expected[info.filename]['size']:
                raise ValueError('Archive size differs from manifest')
        archive.extractall(runtime)
    load_manifest(directory)
    print('Artifact paths, source commit, sizes and checksums: verified')


def production():
    if os.environ.get('GITHUB_REF') != 'refs/heads/main':
        raise ValueError('Production is restricted to main')
    required = POLICY['requiredAncestor']
    if subprocess.run(['git', 'merge-base', '--is-ancestor', required, 'HEAD'], cwd=ROOT).returncode:
        raise ValueError('main predates the current approved site. Merge the reviewed content history before enabling production.')
    print('Production ancestry guard: passed')


def rollback_run():
    run = os.environ.get('ROLLBACK_RUN_ID', '')
    repo = os.environ.get('GITHUB_REPOSITORY', '')
    if not run.isdigit() or not repo:
        raise ValueError('A numeric production workflow run ID is required')
    data = json.loads(subprocess.check_output(['gh', 'api', f'repos/{repo}/actions/runs/{run}'], text=True))
    if data['head_branch'] != 'main' or data['path'] != '.github/workflows/deploy.yml' or data['event'] not in {'push', 'workflow_dispatch'}:
        raise ValueError('Rollback artifact must originate from the main production workflow')
    previous = ROOT / 'previous'
    previous.mkdir(exist_ok=True)
    (previous / 'expected-run.json').write_text(json.dumps({'sourceRun': run, 'candidateCommit': data['head_sha']}), encoding='utf-8')
    print('Rollback workflow provenance: verified')


def notice():
    repo, run = os.environ['GITHUB_REPOSITORY'], os.environ['GITHUB_RUN_ID']
    rollback = os.environ.get('ROLLBACK_RESULT') or 'not available / no upload started'
    body = (f'Hostinger release verification failed.\n\n'
            f'Workflow and sanitized error logs: https://github.com/{repo}/actions/runs/{run}\n\n'
            f'Rollback result: {rollback}.\n\n'
            'Inspect the failed step and retained runtime/rollback artifacts. '
            'No secret values are included in this issue. If rollback failed, keep deployments disabled until the live site is recovered.\n')
    (ROOT / 'failure-notice.md').write_text(body, encoding='utf-8')
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as stream:
            stream.write(body)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['extract', 'production', 'rollback-run', 'notice'])
    parser.add_argument('--directory', type=Path, default=ROOT / 'release')
    args = parser.parse_args()
    {'extract': lambda: extract(args.directory), 'production': production,
     'rollback-run': rollback_run, 'notice': notice}[args.command]()
