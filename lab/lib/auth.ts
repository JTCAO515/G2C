// One shared password (LAB_PASSWORD). The session cookie is an HMAC of the password, so changing the
// password signs everyone out. Without a password the lab only opens on a laptop, never on Vercel.
import { createHmac, timingSafeEqual } from 'node:crypto';
import { cookies, headers } from 'next/headers';
import { redirect } from 'next/navigation';

export const COOKIE = 'lio_lab_session';

function token(): string | null {
  const password = process.env.LAB_PASSWORD;
  if (!password) return null;
  return createHmac('sha256', password).update('lio-lab-session-v1').digest('hex');
}

export function passwordRequired(): boolean {
  return !!process.env.LAB_PASSWORD || !!process.env.VERCEL;
}

export function checkPassword(candidate: string): string | null {
  const password = process.env.LAB_PASSWORD;
  if (!password) return null;
  const a = Buffer.from(candidate);
  const b = Buffer.from(password);
  return a.length === b.length && timingSafeEqual(a, b) ? token() : null;
}

export async function isSignedIn(): Promise<boolean> {
  if (!passwordRequired()) return true;
  const expected = token();
  if (!expected) return false;
  const value = (await cookies()).get(COOKIE)?.value ?? '';
  return value.length === expected.length && timingSafeEqual(Buffer.from(value), Buffer.from(expected));
}

export async function requireAuth() {
  if (!(await isSignedIn())) redirect('/login');
}

/** Cron calls carry `Authorization: Bearer $CRON_SECRET` (Vercel sends it); people use the session cookie. */
export async function isCronOrSignedIn(): Promise<boolean> {
  const secret = process.env.CRON_SECRET;
  const auth = (await headers()).get('authorization') ?? '';
  if (secret && auth === `Bearer ${secret}`) return true;
  return isSignedIn();
}
