// Server-only OAuth token exchange, refresh and secure application cookie management.
import "server-only";
import { cookies } from "next/headers";
import { request as httpRequest } from "node:http";
import { request as httpsRequest } from "node:https";

export const issuerBase = process.env.AUTHENTIK_PUBLIC_URL || "http://localhost:8088";
export const clientId = process.env.AUTHENTIK_CLIENT_ID || "smart-city-api";
export const frontendUrl = process.env.FRONTEND_PUBLIC_URL || "http://localhost:3000";
export const redirectUri = `${frontendUrl}/api/auth/callback`;
export const cookieOptions = { httpOnly: true, sameSite: "lax" as const, secure: frontendUrl.startsWith("https:"), path: "/" };

// Node fetch can replace an explicit Host header with the internal URL host.
// The public Host is required for Authentik's issuer calculation in local Docker.
function requestToken(endpoint: URL, publicHost: string, body: string): Promise<unknown> {
  if (endpoint.protocol !== "http:" && endpoint.protocol !== "https:") {
    return Promise.reject(new Error("Invalid identity provider URL"));
  }
  return new Promise((resolve, reject) => {
    const transport = endpoint.protocol === "https:" ? httpsRequest : httpRequest;
    const req = transport(endpoint, {
      method: "POST",
      headers: {
        Host: publicHost,
        "Content-Type": "application/x-www-form-urlencoded",
        "Content-Length": Buffer.byteLength(body),
        Accept: "application/json",
      },
      signal: AbortSignal.timeout(10000),
    }, (response) => {
      response.on("error", reject);
      if (!response.statusCode || response.statusCode < 200 || response.statusCode >= 300) {
        response.resume();
        reject(new Error("Authentication failed"));
        return;
      }
      const chunks: Buffer[] = [];
      let size = 0;
      response.on("data", (chunk: Buffer) => {
        size += chunk.length;
        if (size > 1024 * 1024) {
          response.destroy(new Error("Token response too large"));
          return;
        }
        chunks.push(chunk);
      });
      response.on("end", () => {
        try { resolve(JSON.parse(Buffer.concat(chunks).toString("utf8"))); }
        catch { reject(new Error("Invalid token response")); }
      });
    });
    req.on("error", reject);
    req.end(body);
  });
}

export async function exchange(data: Record<string, string>) {
  const endpoint = new URL(`${process.env.AUTHENTIK_INTERNAL_URL || issuerBase}/application/o/token/`);
  const result = await requestToken(endpoint, new URL(issuerBase).host,
    new URLSearchParams({ ...data, client_id: clientId }).toString()) as {
      access_token?: unknown; token_type?: unknown; expires_in?: unknown; refresh_token?: unknown;
    } | null;
  if (!result || typeof result.access_token !== "string" || typeof result.token_type !== "string" || result.token_type.toLowerCase() !== "bearer" || typeof result.expires_in !== "number" || !Number.isFinite(result.expires_in) || result.expires_in <= 0) throw new Error("Invalid token response");
  // Local diagnostics only. Never log a bearer token, refresh token, code or user identity.
  if (["localhost", "127.0.0.1"].includes(new URL(issuerBase).hostname)) {
    try {
      const [h, p] = result.access_token.split(".");
      const header = JSON.parse(Buffer.from(h, "base64url").toString("utf8"));
      const claims = JSON.parse(Buffer.from(p, "base64url").toString("utf8"));
      console.info("[smart-city-auth] Issued token metadata", {
        algorithm: header.alg, keyId: header.kid,
        issuer: claims.iss, audience: claims.aud,
        scope: claims.scope, roles: claims.roles,
        missingRequiredClaims: ["exp", "iat", "iss", "aud", "sub", "scope"].filter(k => claims[k] === undefined),
        expired: typeof claims.exp === "number" ? claims.exp <= Date.now() / 1000 : null,
      });
    } catch { console.warn("[smart-city-auth] Access token is not a decodable JWT"); }
  }
  return { access_token: result.access_token, expires_in: result.expires_in,
    refresh_token: typeof result.refresh_token === "string" ? result.refresh_token : undefined };
}

export async function saveTokens(tokens: Awaited<ReturnType<typeof exchange>>) {
  const jar = await cookies();
  jar.set("sc_access", tokens.access_token, { ...cookieOptions, maxAge: Math.max(1, tokens.expires_in - 15) });
  if (typeof tokens.refresh_token === "string") jar.set("sc_refresh", tokens.refresh_token, { ...cookieOptions, maxAge: 3600 });
}

export async function clearTokens() {
  const jar = await cookies();
  for (const key of ["sc_access", "sc_refresh", "sc_oauth_state", "sc_oauth_verifier"]) jar.set(key, "", { ...cookieOptions, maxAge: 0 });
}

export async function accessToken() {
  const jar = await cookies();
  const token = jar.get("sc_access")?.value;
  if (token) return token;
  const refresh = jar.get("sc_refresh")?.value;
  if (!refresh) return null;
  try {
    const result = await exchange({ grant_type: "refresh_token", refresh_token: refresh });
    await saveTokens(result);
    return result.access_token;
  } catch {
    await clearTokens();
    return null;
  }
}
