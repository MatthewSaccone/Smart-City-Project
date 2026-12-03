# Smart City custom authentication pages

The frontend renders `/sign-in` and `/sign-up`. The server-side `/api/auth/flow` endpoint forwards supported stage responses to a fixed Authentik Flow Executor URL. No management API token, resource-owner password grant, or new account database is used. Passwords pass through the local Next.js server only to Authentik; do not log request bodies or enable trace logging. Authentik retains password hashing, stage validation, group assignment and access policies. After a successful flow, the existing `/api/auth/login` route starts OAuth authorization code + PKCE; the existing callback verifies state and exchanges the code, storing tokens in HttpOnly cookies. The service APIs still validate JWTs independently. `/api/auth/session` returns a boolean only. It can indicate a locally held session; the individual APIs remain the authorization authority.

## Local configuration

- Use `http://localhost:3000` and `http://localhost:8088` consistently (not a mixture of localhost and 127.0.0.1). Authentik session cookies are host-scoped, not port-scoped. The custom proxy only enables itself for matching loopback hostnames/protocols and root URL paths. Different-origin deployments fall back to hosted Authentik. The current source also supports an explicit same-origin HTTPS opt-in (see below).
- Keep the existing public OAuth client, strict `http://localhost:3000/api/auth/callback` redirect, scopes and implicit-consent authorization flow if that is the approved provider configuration. Do not disable required consent or MFA to avoid a redirect. The login flow slug must match the provider/brand authentication flow (`AUTHENTIK_LOGIN_FLOW`, default `default-authentication-flow`).
- Import Authentik's `example/flows-enrollment-2-stage.yaml` under Flows and Stages (slug normally `default-enrollment-flow`). Confirm the User Write stage creates an active internal user, assigns only `sc-users`, and the final User Login stage establishes a session. Set the enrollment flow to require unauthenticated users; link it from the identification stage. Configure password policies and, for public enrollment, email verification and abuse prevention. Set `AUTHENTIK_ENROLLMENT_FLOW` if a different slug is used. Confirm the application accepts the standard user group and that group bindings intended as alternatives use Any. Never automatically assign privileged roles.
- The custom form supports identification, password, ordinary enrollment text/email/password prompts and ordinary TOTP challenges. Unsupported stages (including passkeys, MFA enrollment and consent) use a provider-hosted fallback; they are not bypassed. The ordinary OAuth authorization redirect can still display Authentik if provider policy requires interaction or the session is not recognized. Signup fallback completes in Authentik; return to the Smart City sign-in page afterward. The existing dashboard sign-out clears application tokens, not the Authentik SSO session; use a private window or sign out from Authentik to test another user. Do not use simultaneous flow tabs; Authentik stores flow state in the shared session.
- The proxy accepts only the two configured flow slugs and ordinary stage payloads, checks origin/custom header, bounds bodies, strips application token cookies from forwarded requests, and forwards only Authentik cookies. It does not follow arbitrary upstream redirects. The proxy does not itself preserve the remote browser's IP for provider rate-limit/device policies. Review the public gateway and abuse controls before enabling cloud embedding; keep backend ports private.

## Cloud HTTPS mode

The source enables cloud embedding only when `AUTHENTIK_EMBEDDED_HTTPS=1`, the provider public URL, internal URL and application URL share the exact same clean HTTPS origin, and the configured flow slug is valid. The VM needs a separately reviewed Caddy route for provider requests on that origin; the private cloud overlay and Caddyfile remain server-owned. Use the application's HTTPS origin for `JWT_ISSUER` and the trusted HTTPS JWKS endpoint when using this arrangement. The separate Authentik admin hostname can remain available. Ensure Caddy does not forward Smart City token cookies to Authentik. Provider cookies are constrained to host-only, Secure, root-path cookies, with HttpOnly session protection. Unsupported stages retain hosted fallback. In embedded HTTPS mode application logout also clears the shared browser session cookies, but does not revoke other provider sessions. Review gateway rate limiting, MFA, public enrollment and cookie separation; the repository does not establish that the live cloud config is correct.

## Verification

From the repository root, using PowerShell:

```powershell
$Demo = @('-f','docker-compose.yml','-f','docker-compose.offline-demo.yml')
docker compose @Demo config --quiet
docker compose @Demo up -d --build frontend
Start-Process 'http://localhost:3000/sign-in'
```

In a fresh private window, sign in as a standard user, verify the dashboard changes to Sign out, and call a protected service. In a separate fresh private session open `/sign-up`, complete both enrollment stages, confirm the new user belongs only to `sc-users`, and verify service access. Try an incorrect password, an unauthorized account, and a duplicate username. Verify sign-out clears the dashboard session; test MFA/consent if configured. If a flow fails, inspect the Authentik events and flow configuration, not passwords or session cookies. These runtime checks require the actual Authentik instance and have not been executed in this environment.

Offline frontend tests: `node --test frontend/tests/*.test.mjs`; type check: `cd frontend; npx tsc --noEmit`.
