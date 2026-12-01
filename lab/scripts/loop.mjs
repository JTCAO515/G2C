// Laptop stand-in for Vercel Cron: call /api/tick over and over while `npm run dev` (or start) is running.
//   LAB_URL=http://localhost:3100 CRON_SECRET=... node scripts/loop.mjs
// On Vercel this script is not needed; vercel.json schedules /api/tick.
const base = process.env.LAB_URL || 'http://localhost:3100';
const pause = Number(process.env.LAB_LOOP_PAUSE_MS || 5000);
const headers = process.env.CRON_SECRET ? { authorization: `Bearer ${process.env.CRON_SECRET}` } : {};

for (;;) {
  const started = Date.now();
  try {
    const response = await fetch(`${base}/api/tick`, { method: 'POST', headers });
    const body = await response.json().catch(() => ({}));
    console.log(new Date().toISOString(), response.status, JSON.stringify(body));
    if (response.status === 401) process.exit(1);
  } catch (error) {
    console.error(new Date().toISOString(), 'tick failed:', error.message);
  }
  await new Promise((r) => setTimeout(r, Math.max(pause, 1000 - (Date.now() - started))));
}
