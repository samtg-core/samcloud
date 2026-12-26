import { NextRequest, NextResponse } from 'next/server';
import { getSession } from '@/lib/auth';

/**
 * Speech to text for the composers (#1507): the browser's recording goes to the
 * voice-input service named by VOICE_URL and its words come back. The service
 * is instance config; without it GET says so and the mic is never drawn.
 *
 * Audio passes through memory for the length of the call. Nothing is stored,
 * and nothing is posted: the words go into the text box for the person to send.
 */
const VOICE_URL = (process.env.VOICE_URL || '').replace(/\/+$/, '');
const MAX_BYTES = 16 * 1024 * 1024;
const TYPES = ['audio/webm', 'audio/ogg', 'audio/mp4', 'audio/mpeg', 'audio/wav', 'audio/x-wav', 'audio/aac'];

export async function GET() {
  const session = await getSession();
  if (!session.isLoggedIn || !session.apiToken) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });
  }
  return NextResponse.json({ enabled: !!VOICE_URL });
}

export async function POST(request: NextRequest) {
  const session = await getSession();
  if (!session.isLoggedIn || !session.apiToken) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });
  }
  if (!VOICE_URL) {
    return NextResponse.json({ error: "Voice isn't set up here.", whisper: false }, { status: 503 });
  }
  const type = (request.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
  if (!TYPES.includes(type)) {
    return NextResponse.json({ error: 'Send audio (webm, ogg, mp4, mpeg, aac or wav).' }, { status: 415 });
  }
  if (Number(request.headers.get('content-length') || 0) > MAX_BYTES) {
    return NextResponse.json({ error: 'That recording is too long.' }, { status: 413 });
  }
  const audio = await request.arrayBuffer();
  if (audio.byteLength > MAX_BYTES) {
    return NextResponse.json({ error: 'That recording is too long.' }, { status: 413 });
  }

  // The person's own token: the service checks it, and its scopes, with the plane.
  const headers: Record<string, string> = { 'Content-Type': type, Authorization: `Bearer ${session.apiToken}` };
  if (process.env.VOICE_HINT) headers['X-Voice-Hint'] = encodeURIComponent(process.env.VOICE_HINT);
  try {
    const res = await fetch(`${VOICE_URL}/transcribe`, { method: 'POST', headers, body: audio, cache: 'no-store' });
    const data = await res.json().catch(() => ({}));
    if (res.ok) return NextResponse.json({ text: String(data.text || '').trim() });
    if (res.status === 413 || res.status === 422 || res.status === 400) {
      return NextResponse.json({ error: data.error || "Couldn't make out that recording." }, { status: res.status });
    }
    if (res.status === 403) {
      return NextResponse.json({ error: "Your account doesn't have voice. Type it instead." }, { status: 403 });
    }
    console.error(`voice: the speech service answered ${res.status}`);
  } catch (error) {
    console.error('voice: the speech service is unreachable:', String(error));
  }
  return NextResponse.json({ error: "Couldn't reach the speech service. Try again, or type it." }, { status: 502 });
}
