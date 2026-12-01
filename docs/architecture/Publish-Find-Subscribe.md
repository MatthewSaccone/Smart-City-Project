# Publish, Find, Subscribe — final implementation patch

This describes the patched design, not verified Docker/GKE deployment. Existing PR2 diagrams remain unchanged until checked against a running deployment. The professor's Publish/Find/Subscribe feedback is addressed by separating service registration, registry lookup, and invocation through a returned URL. SSE adds a separate asynchronous subscription for registry lifecycle notifications; it is not a replacement for service invocation or domain data pub/sub.

## Runtime structure

```mermaid
flowchart LR
    U[Browser / service search] --> C[Next.js server-side consumer]
    U --> A[Authentik]
    C -->|Find / catalogue / events| H[Registry entry point]
    H --> R1[Registry API replica 1]
    H --> R2[Registry API replica 2]
    R1 --> DB[(Shared PostgreSQL registry and event log)]
    R2 --> DB
    P[Independent service instances S1-S7] -->|Publish / renew / deregister| H
    C -->|Invoke returned instance URL with bearer token| P
    H -->|Lifecycle events via SSE| C
    C -->|Availability updates via SSE| U
    O[Trusted runtime operator] -->|Start / drain / stop| P
```

HAProxy is the local entry point; a readiness-filtered Kubernetes ClusterIP Service is the proposed GKE entry point. The unified Swagger API also acts as a registry-aware consumer. The client-facing route returned in the catalogue (`/services/{service_id}`) is stable; private pod/container URLs are only used inside server-side consumers. The registry is not a proxy for domain requests. Domain services enforce existing Authentik JWT scope/permission checks.

## Publish sequence

```mermaid
sequenceDiagram
    participant S as Service instance
    participant R as Registry API
    participant D as Registry database
    S->>S: Startup dependencies and HTTP /ready
    S->>R: POST /v1/instances/register (API key)
    R->>D: Upsert instance and event atomically
    D-->>R: Commit
    R-->>S: 201 plus lease
    loop While ready, nominal five seconds
        S->>R: POST /v1/instances/{id}/heartbeat
        R-->>S: Renew lease or 404 (re-register)
    end
    S->>R: DELETE /v1/instances/{id} on drain/shutdown
```

## Find and bind sequence

```mermaid
sequenceDiagram
    participant B as Browser
    participant C as Server-side consumer
    participant R as Registry
    participant S as Discovered instance
    B->>C: Search catalogue by name
    C->>R: GET /v1/services?q=...
    R-->>C: Metadata, healthy instance URLs, stable UI route
    C-->>B: Clickable service result (no private URL)
    B->>C: Select service and submit authenticated request
    C->>R: GET /v1/services/{id}
    R-->>C: Eligible instance records
    C->>S: Domain HTTP request at selected URL + bearer token
    S-->>C: Domain response
    C-->>B: Response and selected instance ID
```

A per-process round-robin cursor selects an instance. GET/HEAD may retry one alternate on network failure or 502/503/504. POST and other non-idempotent operations are not retried. No fixed domain host URL in the two consumers. Supported business paths and schemas remain explicit; discovery of a brand-new service does not automatically generate a custom UI form. S7 only has an authenticated diagnostic in the supplied source.

## Subscribe sequence

```mermaid
sequenceDiagram
    participant B as Browser EventSource
    participant C as Consumer SSE proxy
    participant R as Registry replica
    participant D as Shared durable event log
    B->>C: GET /api/service-events (Last-Event-ID on reconnect)
    C->>R: GET /v1/events (same cursor)
    R->>D: Read ordered events after cursor
    D-->>R: Lifecycle events
    R-->>C: SSE id, event, data
    C-->>B: SSE lifecycle notification
    B->>C: Refresh search results
    Note over R,D: Another replica can resume from the same cursor
```

Events: `service.registered`, `service.deregistered`, `service.expired`, `service.updated`. Heartbeat-only renewals do not emit lifecycle events. IDs are monotonic (gaps allowed); PostgreSQL write serialization is designed to avoid a later commit overtaking a lower event ID. SQLite supports local single-node testing. No automatic log retention yet; consumer also polls every 15 seconds. No endpoint or credential is in SSE payloads.

## Security and limitations

Registry management continues to require the existing API key; consumers do not send bearer tokens to the registry. Registry registrations are trusted control-plane data; the shared management key is a trust boundary, not per-instance ownership authorization. Endpoint origins disallow credentials/query/fragment, and HTTP redirects are not followed. Keep registry/database on private networks; further hardening should include per-service credentials, stronger network egress restrictions and TLS inside the production cluster. Directly exposing the Docker daemon or registry administration to browsers is prohibited. The cloud manifests and PostgreSQL events have not been exercised on a running GKE/PG installation here.
