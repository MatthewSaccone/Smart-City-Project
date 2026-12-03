# Service Registry

FastAPI control-plane service for logical service discovery. Instances register their own reachable endpoint, send heartbeats, expire when their lease elapses and deregister on shutdown. Clients discover healthy instances and subscribe to lifecycle events. See [design](../docs/architecture/Service-Registry.md) and [publish/find/subscribe](../docs/architecture/Publish-Find-Subscribe.md).

## Run and test

Use the root Compose configuration for two registry replicas (`registry-1`, `registry-2`), shared PostgreSQL and HAProxy (`service-registry`). The registry is reachable locally at http://127.0.0.1:8090; containers use `http://service-registry:8080`. The management API requires `X-Registry-API-Key`, while discovery and health are reachable on the trusted private network. Do not expose the registry directly on the public internet.

For isolated tests in PowerShell from the repository root:

```powershell
Push-Location service-registry
python -m pip install -r requirements.txt
python -m pytest -q -ra tests
Pop-Location
```

`TEST_REGISTRY_DATABASE_URL` enables PostgreSQL integration tests against a disposable test database; never point it to production. The fallback SQLite repository is for single-process local operation only; deployed replicas use `REGISTRY_DATABASE_URL` with shared PostgreSQL. See [root README](../README.md) and [CI/CD](../docs/CI-CD.md).

| Module | Responsibility |
|---|---|
| `app/main.py` | API, lease sweep and event subscription |
| `app/models.py` | Registration/discovery validation |
| `app/repository.py` | SQLite repository |
| `app/postgres_repository.py` | Shared PostgreSQL repository |
| `tests/` | Lifecycle, discovery, subscription and persistence tests |

Health/readiness: `/health`, `/ready`. Logical catalogue: `/v1/services`; look up one service using `/v1/services/{service_id}`. Use [scaling tools](../scripts/scaling/README.md) to provision instances and verify failover; test one replica outage at a time. Do not delete registry volumes to deploy changes.
