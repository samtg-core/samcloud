/**
 * Phone-width layout (#1216)
 *
 * A markdown table keeps its natural width and scrolls inside its own box,
 * and nothing on a ticket page reaches past the right edge of the screen.
 * Before the fix the table squeezed every cell to a word or two to fit the
 * box, so the box never scrolled. html/body clip horizontal overflow, so the
 * document width alone cannot catch an element that sticks out (iOS Safari
 * still pans to it); the test looks for any such element.
 *
 * Prerequisites: staging console on :3010, staging registry on :7778
 * (REGISTRY_URL overrides the registry).
 *
 * Run: cd console && npx playwright test e2e/narrow-viewport.spec.ts
 */

import { test, expect, Page } from '@playwright/test';

const REGISTRY = process.env.REGISTRY_URL || 'http://localhost:7778';

const BODY = [
  'A table wider than a phone:',
  '',
  '| id | service | device | status | notes | owner | updated |',
  '|---|---|---|---|---|---|---|',
  '| 1 | cs-model-service | claude-services-slice | running | holds the gpu-0 lease for the recorder while the model runs back to back | codex | 2026-12-02 21:21 |',
  '| 2 | slice-image-service | slice | parked | waiting on provisioning | hermes-samcloud | 2026-12-01 |',
].join('\n');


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

async function signIn(page: Page) {
  await page.goto('/login');
  await page.getByLabel('Username').fill('admin');
  await page.getByLabel('Password').fill('admin123');
  await page.getByLabel('Password').press('Enter');
  await page.waitForURL((url) => !url.pathname.includes('/login'), { timeout: 10000 });
}

// Elements past the right edge that no scrolling ancestor contains. html/body
// clip, so the document stays screen-wide; iOS Safari still pans to these.
async function sticksOut(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const vw = document.documentElement.clientWidth + 0.5;
    return [...document.querySelectorAll('body *')].filter((el) => {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.right <= vw) return false;
      for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
        if (getComputedStyle(a).overflowX !== 'visible' && a.getBoundingClientRect().right <= vw) return false;
      }
      return true;
    }).map((el) => `${el.tagName.toLowerCase()}.${String(el.className).slice(0, 60)}`);
  });
}

test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

test('a ticket with a wide table fits the screen and the table scrolls', async ({ page }) => {
  const token = await adminToken();
  const created = await fetch(`${REGISTRY}/api/v1/tickets`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify({ summary: 'narrow viewport check', type: 'bug', priority: 'low', body: BODY }),
  });
  const { id } = await created.json();

  await signIn(page);

  await page.goto(`/tickets/${id}`);
  const table = page.locator('table').first();
  await expect(table).toBeVisible();
  // Let the ticket's live fetches settle (selects fill in after users/groups load).
  await page.waitForTimeout(2000);

  const m = await table.evaluate((t) => {
    const box = t.parentElement!;
    const rows = t.querySelectorAll('tr');
    return {
      viewport: document.documentElement.clientWidth,
      page: document.documentElement.scrollWidth,
      boxOverflowX: getComputedStyle(box).overflowX,
      boxRight: box.getBoundingClientRect().right,
      tableWidth: t.getBoundingClientRect().width,
      boxWidth: box.clientWidth,
      rowHeight: rows[1].getBoundingClientRect().height,
      headerHeight: rows[0].getBoundingClientRect().height,
    };
  });

  // Nothing pushes past the screen.
  expect(m.page).toBe(m.viewport);
  expect(await sticksOut(page)).toEqual([]);
  // The table is wider than its box and the box scrolls it.
  expect(m.boxOverflowX).toBe('auto');
  expect(m.boxRight).toBeLessThanOrEqual(m.viewport);
  expect(m.tableWidth).toBeGreaterThan(m.boxWidth);
  // Short cells stay on one line: the second row is no taller than two header lines.
  expect(m.rowHeight).toBeLessThanOrEqual(m.headerHeight * 2.5);
});

test('the group page add forms stay on screen', async ({ page }) => {
  // Each add form is a flex row: a flex-1 select, then a button. Without
  // min-w-0 the select cannot shrink below its longest option and pushes the
  // button past the edge.
  const token = await adminToken();
  await fetch(`${REGISTRY}/api/v1/users`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify({ username: 'a-user-with-a-rather-long-name-for-a-phone', password: 'pw-123456789', role: 'user' }),
  }).catch(() => {});
  await signIn(page);
  await page.goto('/admin/groups/core');
  await expect(page.getByRole('button', { name: 'Add Member' })).toBeVisible();
  await page.waitForTimeout(1000);
  expect(await sticksOut(page)).toEqual([]);
});
