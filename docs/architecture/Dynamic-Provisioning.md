# Dynamic provisioning and deprovisioning

The local trusted PowerShell controller uses `docker compose run --no-deps -d --name ...` to create one extra container of a selected logical service. Compose run does not publish the original container's fixed host port. Each instance advertises its own container IP on the Compose network and a process-unique instance ID. This supports per-instance routing rather than DNS round robin behind one service name. The server-side consumer and Swagger gateway are on that same network. Normal deployment remains compatible with original host ports for diagnostic tools.

```mermaid
stateDiagram-v2
    [*] --> Starting: Operator provisions instance
    Starting --> Ready: Service /ready succeeds
    Ready --> Published: Registry accepts instance
    Published --> Published: Heartbeat renews lease
    Published --> Draining: Operator sets drain flag
    Draining --> Removed: Deregister then graceful stop
    Published --> Expired: Unexpected termination / missed lease
    Expired --> Published: New ready registration
    Removed --> [*]
```

The shared client probes actual service HTTP readiness after ASGI startup (avoiding startup deadlock), confirms registration, renews leases nominally every five seconds, retries registry outages with backoff, and deregisters on graceful shutdown. With the drain flag, it stops publishing and removes its registration before the controller stops the container. Uvicorn handles accepted in-flight requests during graceful stop. Discovery excludes expired leases even if the sweeper has not run; the 15-second lease target is unchanged. A crash may remain discoverable until lease expiry. A race remains for a consumer that fetched the endpoint just before draining; safe retries mitigate this.

Only S1 is enabled by the controller. S1 uses its shared PostgreSQL data store; do not independently run multiple ingestion pollers. S7 now has a durable SQLite database; keep one replica until multi-node shared storage and concurrency have been verified. S2, S4, S5 and S6 have cache/state or ingestion considerations; S3 has writes and shared PostGIS but its concurrent deployment has not been verified. Do not enable autoscaling of these by default. Existing HPA prototypes are retained as historical configuration, not applied by the new base.

See `docs/Final-Patch-Runbook.md` for exact commands. The Docker demonstration is scripted but has not been executed in the editing environment. Cloud scaling is by an authorized operator via the Kubernetes scale subresource, not a public Docker or cluster-admin API.
