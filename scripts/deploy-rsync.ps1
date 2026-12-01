# Retired: repository-root uploads bypassed the verified Deployment package.
Write-Error @"
This upload shortcut is retired.
Prepare the verified runtime with:
  python helpers/_build_deployment_folder.py
Then upload DAAB-production-runtime.zip through Hostinger File Manager.
"@
exit 1
