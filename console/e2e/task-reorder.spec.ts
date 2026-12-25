/**
 * Drag to reorder tasks (#1183)
 *
 * On a project page in board order, each task row has a handle. Dragging it
 * with a mouse or a finger, or pressing the arrow keys on it, moves the row
 * among its siblings, and the order is still there after a reload. Checked at
 * phone width, where a touch on the handle must move the row, not the page.
 *
 * Prerequisites: staging console on :3010, staging registry on :7778
 * (REGISTRY_URL overrides the registry).
 *
 * Run: cd console && npx playwright test e2e/task-reorder.spec.ts
 */

import { test, expect, Page } from '@playwright/test';

const REGISTRY = process.env.REGISTRY_URL || 'http://localhost:7778';

test.use({ viewport: { width: 390, height: 800 }, hasTouch: true });

async function adminToken(): Promise<string> {
  await fetch(`${REGISTRY}/api/v1/init`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: 'admin', password: 'admin123' }),
  }).catch(() => {});
  const login = await fetch(`${REGISTRY}/api/v1/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: 'admin', password: 'admin123' }),
  });
  return (await login.json()).token;
}

async function api(token: string, method: string, path: string, body?: unknown) {
  const res = await fetch(`${REGISTRY}/api/v1${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  });
  return res.json();
}

async function signIn(page: Page) {
  await page.goto('/login');
  await page.getByLabel('Username').fill('admin');
  await page.getByLabel('Password').fill('admin123');
  await page.getByLabel('Password').press('Enter');
  await page.waitForURL((url) => !url.pathname.includes('/login'), { timeout: 10000 });
}

async function project(token: string, titles: string[]) {
  const p = await api(token, 'POST', '/projects', { name: `Reorder ${Date.now()} ${Math.random().toString(36).slice(2, 7)}` });
  for (const title of titles) await api(token, 'POST', `/projects/${p.slug}/tasks`, { title });
  return p.slug as string;
}

async function saved(token: string, slug: string): Promise<string[]> {
  const p = await api(token, 'GET', `/projects/${slug}`);
  return p.tasks.map((t: { title: string }) => t.title);
}

const handle = (page: Page, title: string) => page.getByRole('button', { name: `Reorder ${title}:` });

async function middle(page: Page, title: string) {
  const box = await handle(page, title).boundingBox();
  if (!box) throw new Error(`no handle for ${title}`);
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

test('a mouse drag moves a task, and the order survives a reload', async ({ page }) => {
  const token = await adminToken();
  const slug = await project(token, ['alpha', 'bravo', 'charlie', 'delta']);
  await signIn(page);
  await page.goto(`/projects/${slug}`);

  const from = await middle(page, 'delta');
  const to = await middle(page, 'alpha');
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x, (from.y + to.y) / 2, { steps: 4 });
  await page.mouse.move(to.x, to.y - 12, { steps: 4 });
  await page.mouse.up();

  await expect.poll(() => saved(token, slug)).toEqual(['delta', 'alpha', 'bravo', 'charlie']);
  await page.reload();
  await expect(page.locator('a[href^="/tasks/"]').first()).toHaveText('delta');
});

test('a finger on the handle moves the task and not the page', async ({ page }) => {
  const token = await adminToken();
  const slug = await project(token, ['alpha', 'bravo', 'charlie', 'delta']);
  await signIn(page);
  await page.goto(`/projects/${slug}`);

  const from = await middle(page, 'alpha');
  const to = await middle(page, 'charlie');
  const cdp = await page.context().newCDPSession(page);
  const touch = (type: string, y?: number) => cdp.send('Input.dispatchTouchEvent', {
    type: type as 'touchStart', touchPoints: y == null ? [] : [{ x: from.x, y }],
  });
  await touch('touchStart', from.y);
  for (let i = 1; i <= 6; i++) await touch('touchMove', from.y + ((to.y + 12 - from.y) * i) / 6);
  await touch('touchEnd');

  await expect.poll(() => saved(token, slug)).toEqual(['bravo', 'charlie', 'alpha', 'delta']);
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
});

test('the arrow keys move a task, and stop at the ends', async ({ page }) => {
  const token = await adminToken();
  const slug = await project(token, ['alpha', 'bravo', 'charlie']);
  await signIn(page);
  await page.goto(`/projects/${slug}`);

  await handle(page, 'alpha').focus();
  await page.keyboard.press('ArrowUp');          // already first: nothing to do
  await page.keyboard.press('ArrowDown');
  await expect.poll(() => saved(token, slug)).toEqual(['bravo', 'alpha', 'charlie']);
});

test('with a filter on, the hidden tasks keep their places', async ({ page }) => {
  const token = await adminToken();
  const slug = await project(token, ['alpha', 'bravo', 'charlie', 'delta']);
  const tasks = (await api(token, 'GET', `/projects/${slug}`)).tasks;
  await api(token, 'PATCH', `/tasks/${tasks[1].id}`, { status: 'done' });   // bravo
  await signIn(page);
  await page.goto(`/projects/${slug}`);
  await page.getByRole('button', { name: 'hide done' }).click();
  await expect(handle(page, 'bravo')).toHaveCount(0);

  await handle(page, 'delta').focus();
  await page.keyboard.press('ArrowUp');
  await expect.poll(() => saved(token, slug)).toEqual(['alpha', 'bravo', 'delta', 'charlie']);
});

test('nothing on the task list reaches past a phone screen', async ({ page }) => {
  const token = await adminToken();
  const slug = await project(token, ['a task with a title long enough to wrap onto a second line on a phone', 'bravo']);
  await signIn(page);
  await page.goto(`/projects/${slug}`);
  await expect(handle(page, 'bravo')).toBeVisible();
  // Past the right edge with no scrolling ancestor to contain it (#1216).
  const out = await page.evaluate(() => {
    const vw = document.documentElement.clientWidth + 0.5;
    return [...document.querySelectorAll('body *')].filter((el) => {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.right <= vw) return false;
      for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
        if (getComputedStyle(a).overflowX !== 'visible' && a.getBoundingClientRect().right <= vw) return false;
      }
      return true;
    }).length;
  });
  expect(out).toBe(0);
});
