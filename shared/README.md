# Shared API contracts

`api-contracts/` contains the versioned OpenAPI YAML specifications for S1–S7. Human-readable contracts are in [docs/api/contracts](../docs/api/contracts/). Some task-era specifications predate provider-backed operations; inspect the executable service OpenAPI for current endpoints. The gateway aggregates the discovered service specifications at runtime.

This directory is not the runtime Python package: reusable authentication, provider and registry modules live in [`services/shared/`](../services/shared/). Keep business logic and service-specific request/response models in their owning service.
