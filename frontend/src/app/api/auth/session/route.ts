// Expose only a boolean session indicator; do not send access or refresh tokens to client code.
import { accessToken } from '@/lib/auth';
export async function GET() {
  return Response.json({ signedIn: Boolean(await accessToken()) }, { headers: { 'Cache-Control': 'no-store' } });
}
