# Shared Kubernetes demo

This folder captures the separate shared demo deployed in the `smart-city`
namespace. It does not replace the team's existing application deployments.

## Access

https://cornflake-capably-wavy.ngrok-free.dev/api/auth/login

Users sign in with their own Authentik accounts and need membership in
the existing `sc-users` group. Dashboard users do not need an ngrok token.
Cloud Shell does not need to remain open.

## Resources

- ConfigMap: smart-city-shared-demo
- Deployment: smart-city-shared-demo (frontend and Nginx proxy)
- Service: smart-city-shared-demo (ClusterIP, port 18080)
- Deployment: smart-city-demo-tunnel (ngrok)

The frontend includes startup and liveness probes.
The proxy includes a readiness probe.

## Secret handling

The tunnel references the Kubernetes Secret `smart-city-demo-tunnel`,
key `authtoken`, in namespace `smart-city`.

The Secret and its value are intentionally excluded from Git.
The existing cluster already has this Secret. Do not replace it unnecessarily.

For a new cluster, an authorized administrator must create the Secret securely
before starting the tunnel. Do not put the token in manifests, command history,
screenshots, or pull requests. An independent deployment should use its own
ngrok account and domain.

## Dependencies and restore scope

These manifests are not a complete cluster or database backup.
They require the existing namespace, Authentik, registry, analytics services,
database data, and access to the referenced container images.

Authentik must retain the Smart City provider/application, client ID
`smart-city-api`, sc-users binding, and exact permitted callback:
https://cornflake-capably-wavy.ngrok-free.dev/api/auth/callback

The internal identity-provider address must remain consistent with the
JWT issuer expected by the analytics APIs.

Do not start a second tunnel claiming the same domain while the existing
tunnel is active.

## Validation and deployment

From the repository root, confirm the correct kubectl context first:

    kubectl config current-context
    kubectl apply --dry-run=server -f deployment/shared-demo/

Only an authorized operator should apply these resources:

    kubectl apply -f deployment/shared-demo/
    kubectl rollout status deployment/smart-city-shared-demo -n smart-city
    kubectl rollout status deployment/smart-city-demo-tunnel -n smart-city

Applying changes can briefly interrupt this single-replica demo.
After deployment, verify sign-in, parking search, sign-out, and that a
signed-out parking request requires authentication.

## Logout compatibility

The ConfigMap contains the running demo's compiled logout patch.
It is mounted into the specific frontend image captured by the deployment.
This preserves the working demo without modifying the team's frontend source.

Do not change the frontend image without reviewing the compiled chunk path
and replacing or rebuilding the patch. It is not a general patch for every
frontend build.

Logout clears application tokens and uses Authentik's invalidation flow.
The proxy's signed-out marker returns the browser to the login flow.
Ending the Authentik session may also sign out the admin UI in that browser.

## Review and operations

Existing source files and CI/CD workflows are unchanged by this addition.
The current workflow runs tests on pull requests and gates VM deployment
to main with DEPLOY_ENABLED=true. A reviewer must consider that deployment
before merging. These Kubernetes manifests are applied manually.

No new nodes, load balancers, or persistent disks are defined here.
Existing cloud charges and network usage still apply.
Free ngrok quotas, provider outages, and single-node failures remain risks.
Health probes improve recovery; they do not guarantee uninterrupted service.
