#!/usr/bin/env bash
# Retired: repository-root uploads bypassed the verified Deployment package.
set -euo pipefail
printf '%s\n' 'This upload shortcut is retired.' 'Prepare the verified runtime with:' '  python helpers/_build_deployment_folder.py' 'Then upload DAAB-production-runtime.zip through Hostinger File Manager.' >&2
exit 1
