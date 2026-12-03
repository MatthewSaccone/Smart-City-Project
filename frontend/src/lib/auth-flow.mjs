// The local deployment shares a loopback hostname. Cloud embedding requires explicit opt-in and a single trusted HTTPS origin.
export function flowConfig(mode, publicUrl, frontendUrl, env = process.env) {
  const provider = new URL(publicUrl), app = new URL(frontendUrl);
  const slug = mode === 'login' ? (env.AUTHENTIK_LOGIN_FLOW || 'default-authentication-flow')
    : mode === 'signup' ? (env.AUTHENTIK_ENROLLMENT_FLOW || 'default-enrollment-flow') : null;
  if (!slug || !/^[a-z0-9][a-z0-9-]{0,127}$/.test(slug)) return null;
  const local = provider.hostname === app.hostname && provider.protocol === app.protocol &&
    ['localhost', '127.0.0.1', '[::1]'].includes(provider.hostname) && ['http:', 'https:'].includes(provider.protocol) &&
    provider.pathname === '/' && app.pathname === '/';
  const cleanOrigin = u => u.protocol === 'https:' && u.pathname === '/' && !u.username && !u.password && !u.search && !u.hash;
  let sameInternal = false;
  try { const upstream = new URL(env.AUTHENTIK_INTERNAL_URL || publicUrl); sameInternal = cleanOrigin(upstream) && upstream.origin === provider.origin; } catch {}
  const cloud = env.AUTHENTIK_EMBEDDED_HTTPS === '1' && cleanOrigin(provider) && cleanOrigin(app) && provider.origin === app.origin && sameInternal;
  const supported = local || cloud;
  return { supported, path: `/api/v3/flows/executor/${slug}/`, fallback: mode === 'login' ? '/api/auth/login' : new URL(`/if/flow/${slug}/`, provider).href };
}
const cookieNames = new Set(['authentik_session', 'authentik_csrf', 'authentik_device']);
export function selectCookies(header = '') {
  return header.split(';').map(v => v.trim()).filter(v => cookieNames.has(v.split('=', 1)[0])).join('; ');
}
export function csrfCookie(header = '') {
  return selectCookies(header).split('; ').find(v => v.startsWith('authentik_csrf='))?.slice('authentik_csrf='.length) || '';
}
export function allowedSetCookie(value) {
  return cookieNames.has(value.split('=', 1)[0]);
}
// The app and identity provider share a trusted origin in cloud mode. Keep
// the executor cookies host-only and Secure; never broaden the cookie domain.
export function providerSetCookie(value, cloud = false) {
  if (!allowedSetCookie(value)) return null;
  if (!cloud) return value;
  const [pair, ...attributes] = value.split(';');
  const name = pair.split('=', 1)[0];
  const kept = attributes.map(a => a.trim()).filter(a => !/^(domain|path|secure)(?:=|$)/i.test(a));
  if (name === 'authentik_session' && !kept.some(a => /^httponly$/i.test(a))) kept.push('HttpOnly');
  return [pair, ...kept, 'Path=/', 'Secure'].join('; ');
}
export function allowedRequest(request, frontendUrl) {
  const origin = request.headers.get('origin');
  return request.headers.get('x-smart-city-flow') === '1' &&
    (!origin || origin === new URL(frontendUrl).origin) &&
    request.headers.get('sec-fetch-site') !== 'cross-site' &&
    (request.method !== 'POST' || origin === new URL(frontendUrl).origin);
}
export function safeFlowRedirect(location, path, publicUrl, internalUrl) {
  if (!location) return false;
  try {
    const target = new URL(location, publicUrl);
    return [new URL(publicUrl).origin, new URL(internalUrl).origin].includes(target.origin) &&
      target.pathname === path && (!target.search || target.search === '?query=') && !target.hash;
  } catch { return false; }
}
export function validPayload(data) {
  if (!data || typeof data !== 'object' || Array.isArray(data)) return false;
  if (!['ak-stage-identification', 'ak-stage-password', 'ak-stage-prompt', 'ak-stage-authenticator-validate'].includes(data.component)) return false;
  // Never permit arbitrary nested objects, stage names or user privilege attributes.
  const standard = new Set(['component', 'uid_field', 'password', 'code', 'username', 'email', 'name', 'first_name', 'last_name', 'password_repeat']);
  const byStage = { 'ak-stage-identification': ['uid_field','password'], 'ak-stage-password': ['password'], 'ak-stage-authenticator-validate': ['code'], 'ak-stage-prompt': ['username','email','name','first_name','last_name','password','password_repeat'] };
  return Object.entries(data).every(([key, value]) => standard.has(key) && (key === 'component' || byStage[data.component].includes(key)) && typeof value === 'string' && value.length <= 4096);
}
