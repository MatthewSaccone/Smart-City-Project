# Development and operations scripts

Run from the repository root unless a service guide specifies otherwise. Commands that operate on Docker or Google Cloud require the appropriate authenticated environment. Review `--help` and do not pass credentials on the command line.

| Path | Purpose |
|---|---|
| `prepare_city_data.py` | Import OSM catalogues and published TTC GTFS; [setup](../docs/REAL-DATA-SETUP.md) |
| `convert_osm_extract.py` | Convert a local OSM extract into supported catalogues |
| `auth/verify_deployment.py` | Authenticated API smoke tests; [auth guide](../docs/Authentik-Migration.md) |
| `deployment/setup-gcp-cicd.ps1` | One-time, safely rerunnable GCP workload identity/IAM setup |
| `deployment/deploy-vm.sh` | Linux release synchronization, build, smoke checks and best-effort rollback |
| `scaling/` | Registry discovery, provisioning, failover and policy tests; [guide](scaling/README.md) |

Deployment scripts are used by [GitHub Actions](../docs/CI-CD.md). The deployment script expects the existing VM and persistent Compose project; do not run it on a developer workstation. Do not use real production credentials during unit tests.
