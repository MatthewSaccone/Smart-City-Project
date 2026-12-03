// Require the application origin before clearing the current browser session.
import { NextResponse } from "next/server";
import { cookies } from "next/headers";
import { clearTokens, frontendUrl, cookieOptions } from "@/lib/auth";

export async function POST(request: Request) {
  if (request.headers.get("origin") !== new URL(frontendUrl).origin) return new Response("Forbidden", { status: 403 });
  await clearTokens();
  // Clear the shared-origin browser session on app sign-out. This does not
  // revoke other IdP sessions or tokens; administrative sessions stay separate.
  if (process.env.AUTHENTIK_EMBEDDED_HTTPS === '1' && frontendUrl.startsWith('https:')) {
    const jar = await cookies();
    for (const name of ['authentik_session', 'authentik_csrf']) {
      jar.set(name, '', { ...cookieOptions, maxAge: 0 });
    }
  }
  return NextResponse.redirect(frontendUrl, 303);
}
