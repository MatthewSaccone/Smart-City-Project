import { accessToken } from '@/lib/auth';
export async function GET() {
  return Response.json({ signedIn: Boolean(await accessToken()) }, { headers: { 'Cache-Control': 'no-store' } });
}
