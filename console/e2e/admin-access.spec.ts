import { test, expect } from '@playwright/test';

// Use a disposable console. Only the UI is under test here. No registry writes.
for (const scenario of ['grant', 'remove', 'self', 'agent', 'member', 'stale', 'lost reply']) {
  test('existing user access: ' + scenario, async ({ page }) => {
    const remove = scenario === 'remove';
    const initial = ['device:test'];
    const user = { id: 7, username: 'operator', role: remove ? 'admin' : scenario === 'agent' ? 'agent' : 'user',
      scopes: JSON.stringify(remove ? [...initial, '*'] : initial), created_at: 'today' };
    const writes: unknown[] = [];
    await page.route(/\/api\/registry\?/, async route => {
      const req = route.request();
      const path = new URL(req.url()).searchParams.get('path');
      if (path === '/api/v1/auth/verify?scope=admin') {
        return route.fulfill({ json: { valid: true, user_id: scenario === 'self' ? 7 : 1,
          scopes: scenario === 'member' ? [] : ['*'] } });
      }
      if (path === '/api/v1/users') return route.fulfill({ json: [user] });
      if (path !== '/api/v1/users/7') return route.fulfill({ json: [] });
      if (req.method() === 'PATCH') {
        const body = req.postDataJSON();
        writes.push(body);
        if (scenario === 'lost reply') return route.abort();
        Object.assign(user, { role: body.role, scopes: JSON.stringify(body.scopes) });
        return route.fulfill({ json: { token_rotated: false } });
      }
      return route.fulfill({ json: scenario === 'stale' ? { ...user, scopes: '[]' } : user });
    });
    await page.goto('/admin');
    const verify = page.waitForResponse(r => r.url().includes('auth/verify'));
    await page.getByRole('cell', { name: 'operator' }).click();
    await verify;
    const open = page.getByRole('button', { name: /admin access…/ });
    if (['self', 'agent', 'member'].includes(scenario)) {
      await expect(open).toHaveCount(0);
      expect(writes).toEqual([]);
      return;
    }
    await open.click();
    const submit = page.getByRole('button', { name: remove ? 'Remove admin access' : 'Grant admin access', exact: true });
    const input = page.getByLabel('Type operator to confirm');
    await input.fill('wrong');
    await expect(submit).toBeDisabled();
    await page.getByRole('button', { name: 'Cancel', exact: true }).click();
    expect(writes).toEqual([]);
    await open.click();
    await expect(input).toHaveValue('');
    await input.fill('operator');
    await submit.click();
    if (scenario === 'stale' || scenario === 'lost reply') {
      await expect(page.getByRole('alert').filter({ hasText: 'Refresh the users list' })).toBeVisible();
      expect(writes).toHaveLength(scenario === 'stale' ? 0 : 1);
      return;
    }
    await expect(page.getByRole('cell', { name: remove ? 'user' : 'admin', exact: true })).toBeVisible();
    expect(writes).toEqual([{ role: remove ? 'user' : 'admin', scopes: remove ? initial : [...initial, '*'], rotate_token: false }]);
  });
}
