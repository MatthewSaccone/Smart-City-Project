# CI/CD: GitHub Actions → Compute Engine

## What runs

Every pull request and push to `main` runs isolated Python test suites for S1–S7, shared code, API docs, registry (including a disposable PostgreSQL database), scaling policy tests, frontend Node tests, Next.js production build and TypeScript checks. Each test job runs on a GitHub-hosted Linux runner without production secrets. Existing integration tests that need other infrastructure may still skip; inspect `-ra` output.

Only a successful `main` push or manual `workflow_dispatch` from `main` can deploy, and only when repository Actions variable `DEPLOY_ENABLED=true`. Production environment is restricted to main. Workload Identity Federation issues short-lived GCP credentials restricted to the immutable repository and owner IDs, main ref, exact workflow, and push/manual events. No JSON service-account key is used. The deployment identity has project Compute Viewer and VM-specific metadata write permissions, which can grant SSH/root-equivalent access to this VM. Treat trusted main changes as privileged. No untrusted PR job receives this identity. Review changes to workflows and deployment scripts; protect main with required checks and review.

## One-time preparation

1. Verify the cloud site, login and all seven readiness endpoints. If the custom authentication patch was applied only on the VM, sync its source changes into Git first. The repository includes the source-only authentication changes (no cloud credentials). Do not deploy until the cloud configuration and source agree.
2. In the VM run `sudo apt-get install -y rsync jq` and confirm `sudo -n docker info >/dev/null`. Run `sudo cat /etc/ssh/ssh_host_ed25519_key.pub` and copy **only** the `ssh-ed25519` and base64 key fields. Never copy the private host key. Save as GitHub Actions variable `GCE_SSH_HOST_KEY`.
3. Obtain numeric GitHub repository and owner IDs (e.g. `gh api repos/OWNER/REPO --jq '.id'` and `gh api repos/OWNER/REPO --jq '.owner.id'` after `gh auth login`). Run `scripts/deployment/setup-gcp-cicd.ps1 -Repository OWNER/REPO -RepositoryId NUMERIC_ID -OwnerId NUMERIC_ID` from Windows as a project administrator. This is a one-time, safely rerunnable setup; existing resources are verified before reuse. If it detects incompatible settings, inspect them manually rather than granting broader roles. It assumes existing metadata-based SSH and a VM with no attached service account. It does not change OS Login or project SSH settings.
4. In Google Cloud Console → Identity-Aware Proxy → SSH and TCP Resources, select only `smart-city-vm`, grant `scms-github-deploy@smart-city-demo-515718.iam.gserviceaccount.com` the IAP-secured Tunnel User role, with condition `destination.port == 22`. Do not grant access to the existing GKE node. No firewall changes are needed.
5. In GitHub repository Settings → Secrets and variables → Actions → Variables create the four variables printed by setup plus `GCE_SSH_HOST_KEY`. Initially leave `DEPLOY_ENABLED=false`. In Settings → Environments, create `production`, restrict deployment branches to main, and do not require manual approval if automatic deployment is intended. Protect main with pull-request review and required CI checks. No production `.env`, database backup, SSH private key or data-provider key belongs in GitHub.
6. Commit source and workflow. Verify all tests in Actions. Set `DEPLOY_ENABLED=true`, then run Smart City CI/CD → Run workflow on main. The deploy job uploads only the tested Git archive and checksum through IAP. It checks main head to avoid releasing an outdated run. The VM retains its stable project name and server-only configuration.

## Deployment safety

The deploy script takes a lock, checks the uploaded checksum, saves the previous source and tags existing image IDs, builds all app images and starts Compose using the real-data and cloud overrides. It verifies S1–S7 readiness, registry readiness and catalogue membership, HTTPS frontend and canonical OAuth issuer. These are smoke checks, not a complete authenticated browser or live API test. It does not run paid provider requests, create more VMs or restore databases.

`.env` and local `.env.*` files (except `.env.example`), `data/`, `Caddyfile`, `docker-compose.cloud.yml`, Docker named volumes and Git metadata are preserved. The script rejects modifications to base/real-data Compose or HAProxy config; changes to database schema, dependency migrations, Authentik and cloud settings require manual migration review and backups. This is intentionally application-only automatic delivery. For reviewed infrastructure changes apply manually to the VM first and then retry. Avoid manual edits during deployment. A failed deployment attempts to restore the prior code and image tags and rechecks readiness. It does not roll back database content or irreversible schema migrations; take backups before schema changes. Single VM deployments may cause short downtime. Keep an eye on image build cache/disk utilization (no automatic global prune).

## Troubleshooting

- Tests fail: inspect the corresponding job, fix the code and push a new commit. No deploy occurs.
- Federation denied: confirm immutable GitHub IDs and workflow/ref condition, IAM roles and wait for IAM propagation; do not create broad keys.
- IAP denied: check instance-specific tunnel role and port 22 condition; existing `smart-city-ssh` firewall is already configured.
- SSH denied: verify metadata-based SSH, instance-scoped role and existing `Matth` sudo access. Do not disable OS Login or override organization policy. Host-key mismatch: verify VM identity through your existing trusted connection; never disable host verification.
- Build/readiness failed: review Actions and `docker compose ... ps`/logs on VM. Snapshot remains at `~/scms-deploy/cicd-state/backup.*`. Automatic rollback is best effort; verify manually. Do not use `down -v`.
- Main change touches Compose/HAProxy: deployment intentionally stops for manual review. Keep the VM copy and committed versions identical after review.
- Disable automatic deployment immediately by setting `DEPLOY_ENABLED=false` (does not cancel a currently running job). Revert an application commit and push to main to redeploy after tests. GitHub-hosted job minutes may count against plan quota; VM stays billable independently. Configure Actions budget/overage restrictions as desired.
