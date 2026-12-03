// Server-side bridge for allowlisted Authentik flow stages; never log credentials or return raw provider cookies unchecked.
import { issuerBase, frontendUrl } from '@/lib/auth';
import { flowConfig, selectCookies, csrfCookie, providerSetCookie, allowedRequest, safeFlowRedirect, validPayload } from '@/lib/auth-flow.mjs';

const internal = process.env.AUTHENTIK_INTERNAL_URL || issuerBase;
function reply(data: unknown, status = 200, upstream?: Response) {
  const headers = new Headers({ 'Cache-Control': 'no-store', 'Content-Type': 'application/json' });
  for (const cookie of upstream?.headers.getSetCookie() || []) {
    const safeCookie = providerSetCookie(cookie, process.env.AUTHENTIK_EMBEDDED_HTTPS === '1' && frontendUrl.startsWith('https:'));
    if (safeCookie) headers.append('Set-Cookie', safeCookie);
  }
  return new Response(JSON.stringify(data), { status, headers });
}
async function execute(request: Request) {
  if (!allowedRequest(request, frontendUrl)) return reply({ message: 'Forbidden' }, 403);
  const mode = new URL(request.url).searchParams.get('mode');
  const config = flowConfig(mode, issuerBase, frontendUrl);
  if (!config) return reply({ message: 'Invalid authentication flow.' }, 400);
  const fallback = config.fallback;
  if (!config.supported) return reply({ component: 'sc-fallback', fallback, message: 'Use the secure identity provider on this deployment.' });
  let body: string | undefined;
  if (request.method === 'POST') {
    if (request.headers.get('content-type')?.split(';')[0] !== 'application/json') return reply({ message: 'Invalid content type.' }, 415);
    // Bound the body before parsing, including requests without Content-Length.
    const reader = request.body?.getReader();
    const chunks: Uint8Array[] = []; let size = 0;
    if (!reader) return reply({ message: 'Invalid response.' }, 400);
    while (true) {
      const { done, value } = await reader.read(); if (done) break;
      size += value.length; if (size > 16384) { await reader.cancel(); return reply({ message: 'Response too large.' }, 413); }
      chunks.push(value);
    }
    try { body = Buffer.concat(chunks).toString('utf8'); if (!validPayload(JSON.parse(body))) return reply({ message: 'Unsupported response. Use the secure identity provider.' }, 400); }
    catch { return reply({ message: 'Invalid response.' }, 400); }
  }
  const cookie = selectCookies(request.headers.get('cookie') || '');
  const headers = new Headers({ Accept: 'application/json', Host: new URL(issuerBase).host,
    'X-Forwarded-Proto': new URL(issuerBase).protocol.slice(0, -1) });
  if (cookie) headers.set('Cookie', cookie);
  if (request.method === 'POST') {
    headers.set('Content-Type', 'application/json');
    headers.set('Origin', new URL(issuerBase).origin);
    headers.set('Referer', new URL('/if/flow/', issuerBase).href);
    const csrf = csrfCookie(cookie); if (csrf) headers.set('X-authentik-CSRF', csrf);
  }
  try {
    const url = new URL(config.path, internal);
    // The Flow Executor API specifies query on both GET and POST.
    url.searchParams.set('query', '');
    const upstream = await fetch(url, { method: request.method, headers, body,
      cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(15000) });
    if ([301,302,303,307,308].includes(upstream.status)) {
      // Let the browser persist rotated session cookies before requesting the next challenge.
      if (safeFlowRedirect(upstream.headers.get('location'), config.path, issuerBase, internal)) return reply({ component: 'sc-next' }, 200, upstream);
      return reply({ component: 'sc-fallback', fallback, message: 'Continue with the identity provider.' }, 200, upstream);
    }
    if (!upstream.ok) {
      // Only record non-sensitive metadata: never log credentials, cookies or provider bodies.
      console.warn('[smart-city-auth] Flow executor returned', { mode, method: request.method, status: upstream.status });
      const message = upstream.status === 404
        ? 'The configured Authentik flow was not found.'
        : upstream.status === 403
          ? 'Authentik rejected the flow request (HTTP 403). Check flow access and session configuration.'
          : `Authentication could not continue (HTTP ${upstream.status}). Use the identity provider.`;
      return reply({ component: 'sc-fallback', fallback, message }, 200, upstream);
    }
    const result = await upstream.json();
    if (result.component === 'xak-flow-redirect') return reply({ component: 'sc-complete' }, 200, upstream);
    if (result.component === 'ak-stage-access-denied') return reply({ component: 'sc-denied', message: 'Access denied by Authentik. Check your account permissions or contact an administrator.', fallback }, 200, upstream);
    if (!['ak-stage-identification','ak-stage-password','ak-stage-prompt','ak-stage-authenticator-validate'].includes(result.component)) return reply({ component: 'sc-fallback', fallback, message: 'This authentication step needs the secure identity provider.' }, 200, upstream);
    // Return only UI-relevant challenge fields; never follow a provider-supplied URL.
    return reply({ component: result.component, password_fields: result.password_fields,
      fields: Array.isArray(result.fields) ? result.fields.map((f: { field_key?: string; label?: string; type?: string; required?: boolean }) => ({ field_key: f.field_key, label: f.label, type: f.type, required: f.required })) : undefined, device_challenges: result.device_challenges?.map((d: { device_class?: string }) => ({ device_class: d.device_class })),
      response_errors: result.response_errors && typeof result.response_errors === "object" ? Object.fromEntries(Object.keys(result.response_errors).map(key => [key, [{string: "Invalid value"}]])) : undefined, fallback }, 200, upstream);
  } catch { return reply({ component: 'sc-fallback', fallback, message: 'Authentication service is temporarily unavailable.' }); }
}
export const GET = execute;
export const POST = execute;
