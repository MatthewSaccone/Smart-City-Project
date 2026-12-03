# Documentation index

Use the current operational guides for setup; dated task and patch reports are historical evidence and may describe superseded behavior. Source code, Compose files and current tests take precedence for runtime behavior.

## Run and operate

- [Root README](../README.md) — architecture, local startup and testing.
- [Real-data configuration](REAL-DATA-SETUP.md) — providers, import, regional coverage and quota limits.
- [Authentik configuration](Authentik-Migration.md) and [custom authentication](architecture/Custom-Authentication.md).
- [CI/CD](CI-CD.md) — GitHub Actions, IAP, keyless deployment, rollback.
- [Final patch runbook](Final-Patch-Runbook.md) and [follow-up runbook](Remaining-Implementation-Runbook.md) — additional historical procedures.

## Architecture and requirements

- [Requirements and ASRs](requirements/Requirements-and-ASRs.md)
- [System architecture](architecture/System-Architecture.md), [deployment](architecture/Deployment-Architecture.md), [data ownership](architecture/Service-Data-Ownership.md), [external dependencies](architecture/External-Data-Dependencies.md)
- [Registry](architecture/Service-Registry.md), [publish/find/subscribe](architecture/Publish-Find-Subscribe.md), [provisioning](architecture/Dynamic-Provisioning.md), [scaling](architecture/Scaling-and-Routing-T009.md)
- [API standards](api/API-Standards.md) and [service interfaces](api/Service-Interface.md); [individual contracts](api/contracts/) and [machine-readable OpenAPI](../shared/api-contracts/)
- [S3 implementation](architecture/services/S3-Construction-Incidents-Implementation.md) and [result presentation](frontend/Service-Result-Presentation.md)

## Testing and historical evidence

- [Testing overview](Testing-and-Validation.md)
- [T009/T039/T041](Testing-T009-T039-T041.md), [T011–T020](Testing-T011-T020.md), [T028–T038](Testing-T028-T038.md), [T089–T104](Testing-T089-T104.md)
- [Final patch implementation](Final-Patch-Implementation-Report.md), [follow-up implementation](Remaining-Implementation-Report.md), [S1 acceptance](evidence/S1-acceptance-results.md), [S4/S6 review](reviews/s4-s6-pr-readiness.md)
- `test-results/` and service-specific verification JSON files are retained for coursework traceability; do not confuse them with fresh CI results.
