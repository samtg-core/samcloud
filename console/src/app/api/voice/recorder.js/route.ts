import { NextResponse } from 'next/server';
import { getSession } from '@/lib/auth';

/**
 * The recorder module, served by the voice-input service itself so the page and
 * the server that hears it are always one version, here and in every other app
 * that uses the service (#1507).
 */
export async function GET() {
  const session = await getSession();
  if (!session.isLoggedIn || !session.apiToken) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });
  }
  const base = (process.env.VOICE_URL || '').replace(/\/+$/, '');
  if (!base) return NextResponse.json({ error: "Voice isn't set up here." }, { status: 404 });
  try {
    const res = await fetch(`${base}/recorder.js`, { cache: 'no-store' });
    if (!res.ok) throw new Error(`recorder.js: ${res.status}`);
    return new Response(await res.text(), {
      headers: {
        'Content-Type': 'text/javascript; charset=utf-8',
        'Cache-Control': 'private, no-cache',
        'X-Content-Type-Options': 'nosniff',
        'X-Voice-Version': res.headers.get('x-voice-version') || '',
      },
    });
  } catch (error) {
    return NextResponse.json({ error: 'Speech service unreachable', detail: String(error) }, { status: 502 });
  }
}
