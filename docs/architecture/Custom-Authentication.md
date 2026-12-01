# Smart City custom authentication pages

The frontend renders `/sign-in` and `/sign-up`. The server-side `/api/auth/flow` endpoint forwards supported stage responses to a fixed Authentik Flow Executor URL. No management API token, resource-owner password grant, or new account database is used. Passwords pass through the local Next.js server only to Authentik; do not log request bodies or enable trace logging. Authentik retains password hashing, stage validation, group assignment and access policies. After a successful flow, the existing `/api/auth/login` route starts OAuth authorization code + PKCE; the existing callback verifies state and exchanges the code, storing tokens in HttpOnly cookies. The service APIs still validate JWTs independently. `/api/auth/session` returns a boolean only. It can indicate a locally held session; the individual APIs remain the authorization authority.

## Local configuration

- Use `http://localhost:3000` and `http://localhost:8088` consistently (not a mixture of localhost and 127.0.0.1). Authentik session cookies are host-scoped, not port-scoped. The custom proxy only enables itself for matching loopback hostnames/protocols and root URL paths. On a different-host/cloud deployment it falls back to hosted Authentik. A production custom executor needs a separately reviewed same-origin gateway, TLS, IP-aware security controls, and a live compatibility/security test.
- Keep the existing public OAuth client, strict `http://localhost:3000/api/auth/callback` redirect, scopes and implicit-consent authorization flow if that is the approved provider configuration. Do not disable required consent or MFA to avoid a redirect. The login flow slug must match the provider/brand authentication flow (`AUTHENTIK_LOGIN_FLOW`, default `default-authentication-flow`).
- Import Authentik's `example/flows-enrollment-2-stage.yaml` under Flows and Stages (slug normally `default-enrollment-flow`). Confirm the User Write stage creates an active internal user, assigns only `sc-users`, and the final User Login stage establishes a session. Set the enrollment flow to require unauthenticated users; link it from the identification stage. Configure password policies and, for public enrollment, email verification and abuse prevention. Set `AUTHENTIK_ENROLLMENT_FLOW` if a different slug is used. Confirm the application accepts the standard user group and that group bindings intended as alternatives use Any. Never automatically assign privileged roles.
- The custom form supports identification, password, ordinary enrollment text/email/password prompts and ordinary TOTP challenges. Unsupported stages (including passkeys, MFA enrollment and consent) use a provider-hosted fallback; they are not bypassed. The ordinary OAuth authorization redirect can still display Authentik if provider policy requires interaction or the session is not recognized. Signup fallback completes in Authentik; return to the Smart City sign-in page afterward. The existing dashboard sign-out clears application tokens, not the Authentik SSO session; use a private window or sign out from Authentik to test another user. Do not use simultaneous flow tabs; Authentik stores flow state in the shared session.
- The proxy accepts only the two configured flow slugs and ordinary stage payloads, checks origin/custom header, bounds bodies, strips application token cookies from forwarded requests, and forwards only Authentik cookies. It does not follow arbitrary upstream redirects. Local deployment only: the proxy does not preserve the remote browser's IP for provider rate-limit/device policies. Never expose this local proxy publicly without review. Keep the Authentik server and frontend loopback-bound.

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
