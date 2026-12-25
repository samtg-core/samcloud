/**
 * Doc editor overwrite guard (#1182)
 *
 * Save sends the revision the editor's text started from. When someone else
 * revised the doc meanwhile the save is refused, the text stays in the
 * editor, and the writer chooses whether to save on top of the newer head.
 * Before the fix the page sent no base_rev, so the newer revision was
 * silently replaced as the live text.
 *
 * Prerequisites: staging console on :3010, staging registry on :7778
 * (REGISTRY_URL overrides the registry).
 *
 * Run: cd console && npx playwright test e2e/doc-edit-guard.spec.ts
 */

import { test, expect, Page } from '@playwright/test';

const REGISTRY = process.env.REGISTRY_URL || 'http://localhost:7778';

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

test('a save over a doc that changed meanwhile is refused, and the text is kept', async ({ page }) => {
  const token = await adminToken();
  const doc = await api(token, 'POST', '/docs', { title: `Edit guard ${Date.now()}`, body: 'first version' });

  await signIn(page);
  await page.goto(`/docs/${doc.id}`);
  await page.getByRole('button', { name: 'Edit', exact: true }).click();
  const editor = page.locator('form textarea').first();
  await editor.fill('my edit, started from v1');

  // Someone else revises the doc while the editor is open.
  await api(token, 'POST', `/docs/${doc.id}/revisions`, { body: 'their edit', base_rev: 1 });

  await page.getByRole('button', { name: 'Save changes' }).click();
  const alert = page.getByRole('alert').filter({ hasText: 'This doc changed' });
  await expect(alert).toContainText('now at v2');
  await expect(alert).toContainText('started from v1');
  await expect(editor).toHaveValue('my edit, started from v1');

  let head = await api(token, 'GET', `/docs/${doc.id}`);
  expect(head.current_rev).toBe(2);
  expect(head.body).toBe('their edit');

  // The writer has been shown the newer head and saves on top of it.
  await page.getByRole('button', { name: 'Save mine as v3' }).click();
  await expect(page.getByRole('button', { name: 'Edit', exact: true })).toBeVisible();
  head = await api(token, 'GET', `/docs/${doc.id}`);
  expect(head.current_rev).toBe(3);
  expect(head.body).toBe('my edit, started from v1');
  const kept = await api(token, 'GET', `/docs/${doc.id}?rev=2`);
  expect(kept.body).toBe('their edit');
});

test('an ordinary save still makes the next revision', async ({ page }) => {
  const token = await adminToken();
  const doc = await api(token, 'POST', '/docs', { title: `Edit plain ${Date.now()}`, body: 'first version' });

  await signIn(page);
  await page.goto(`/docs/${doc.id}`);
  await page.getByRole('button', { name: 'Edit', exact: true }).click();
  await page.locator('form textarea').first().fill('second version');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByRole('button', { name: 'Edit', exact: true })).toBeVisible();

  const head = await api(token, 'GET', `/docs/${doc.id}`);
  expect(head.current_rev).toBe(2);
  expect(head.body).toBe('second version');
});
