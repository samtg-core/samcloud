import { test, expect } from '@playwright/test';

// Use a disposable console. The speech service and the registry are both stubbed: this is the composer's side of #1507.
const RECORDER = `export const voiceMode = () => 'record';
export function listener(mode, { onText, onState }) {
  let on = false;
  return { get active() { return on; }, cancel() {},
    start() { on = true; onState('listening'); },
    stop() { on = false; onState('working'); setTimeout(() => { onState('idle'); onText('ask the lagoon seat', true); }, 50); } };
}`;
const ticket = { id: 1, summary: 'A ticket', body: 'Body', status: 'open', priority: 'low', type: 'bug', source: 'operator',
  assignee: null, tags: [], comments: [], created_at: '2026-01-01 00:00:00', updated_at: '2026-01-01 00:00:00' };

for (const enabled of [true, false]) {
  test(`speak into a ticket comment: ${enabled ? 'on' : 'off'}`, async ({ page }) => {
    const writes: string[] = [];
    await page.route(/\/api\/registry\?/, route => {
      const req = route.request();
      if (req.method() !== 'GET') { writes.push(req.url()); return route.fulfill({ json: {} }); }
      const path = new URL(req.url()).searchParams.get('path') || '';
      return route.fulfill({ json: /^\/api\/v1\/tickets\/1(\?|$)/.test(path) ? ticket : [] });
    });
    await page.route('**/api/voice', route => route.fulfill({ json: { enabled } }));
    await page.route('**/api/voice/recorder.js', route => route.fulfill({ contentType: 'text/javascript', body: RECORDER }));
    const asked = page.waitForResponse('**/api/voice');
    await page.goto('/tickets/1');
    await asked;
    const box = page.locator('#comment-box');
    await box.fill('Please');
    if (!enabled) {
      await expect(page.getByRole('button', { name: 'Speak', exact: true })).toHaveCount(0);
      return;
    }
    await page.getByRole('button', { name: 'Speak', exact: true }).click();
    await page.getByRole('button', { name: /^Stop/ }).click();
    await expect(box).toHaveValue('Please ask the lagoon seat');
    expect(writes).toEqual([]);
  });
}
