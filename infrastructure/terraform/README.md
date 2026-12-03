# Terraform (not active)

No Terraform deployment is implemented here. The VM and networking are managed in Google Cloud; the [CI/CD setup script](../../scripts/deployment/setup-gcp-cicd.ps1) configures deployment identity only. The Kubernetes artifacts under `../kubernetes/` are separate from the single-VM release process.
