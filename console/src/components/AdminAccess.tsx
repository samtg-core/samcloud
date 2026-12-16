'use client';

import { useEffect, useRef, useState } from 'react';

type Account = { id: number; username: string; role: string; scopes: string | null };
const proxy = '/api/registry?path=/api/v1/';

function access(user: Account) {
  let scopes: unknown;
  try { scopes = JSON.parse(user.scopes ?? '[]'); } catch { return null; }
  if (!Array.isArray(scopes) || !scopes.every(s => typeof s === 'string')) return null;
  const admin = scopes.includes('*') || scopes.includes('admin');
  if (user.role !== (admin ? 'admin' : 'user')) return null;
  return admin
    ? { role: 'user', scopes: scopes.filter(s => s !== '*' && s !== 'admin') }
    : { role: 'admin', scopes: [...scopes, '*'] };
}

export default function AdminAccess({ user, onSaved }: { user: Account; onSaved: () => void }) {
  const [allowed, setAllowed] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const pending = useRef(false);
  useEffect(() => {
    let active = true;
    fetch(proxy + 'auth/verify?scope=admin', { cache: 'no-store' })
      .then(async r => r.ok ? r.json() : null)
      .then(me => {
        if (active && me?.valid && Number.isInteger(me.user_id) && me.user_id !== user.id &&
            Array.isArray(me.scopes) && (me.scopes.includes('*') || me.scopes.includes('admin'))) {
          setAllowed(true);
        }
      }).catch(() => {});
    return () => { active = false; };
  }, [user.id]);

  const change = access(user);
  if (!allowed || !change) return null;
  const grant = change.role === 'admin';
  const label = grant ? 'Grant admin access' : 'Remove admin access';

  async function save() {
    if (!change || name !== user.username || pending.current) return;
    pending.current = true;
    setSaving(true);
    const url = proxy + 'users/' + user.id;
    try {
      const read = await fetch(url, { cache: 'no-store' });
      if (!read.ok) throw new Error();
      const current = await read.json();
      if (current.id !== user.id || current.username !== user.username ||
          current.role !== user.role || current.scopes !== user.scopes) {
        setError('Account changed. Refresh the users list before continuing.');
        return;
      }
      const res = await fetch(url, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...change, rotate_token: false }),
      });
      if (!res.ok || (await res.json()).token_rotated !== false) throw new Error();
      const check = await fetch(url, { cache: 'no-store' });
      if (!check.ok) throw new Error();
      const updated = await check.json();
      if (updated.id !== user.id || updated.username !== user.username || updated.role !== change.role ||
          JSON.stringify(JSON.parse(updated.scopes)) !== JSON.stringify(change.scopes)) throw new Error();
      onSaved();
    } catch {
      setError('Could not verify access. Refresh the users list and check the account before retrying.');
    } finally {
      setSaving(false);
      pending.current = false;
    }
  }

  if (error) return <p role="alert" className="text-sm text-amber-300">{error}</p>;
  if (!confirm) return <button type="button" className="text-sm text-sky-400 hover:underline"
    onClick={() => setConfirm(true)}>{label}…</button>;
  return (
    <section className="space-y-3 rounded-md border border-amber-700/60 bg-amber-950/20 p-4 text-sm text-zinc-200">
      <h3 className="font-semibold">{label} for {user.username} (ID {user.id})?</h3>
      <p>{grant ? 'All existing sessions and account tokens will have full control of this plane.'
        : 'Existing sessions and account tokens will lose administrator access.'}
        {' '}Other scopes and group memberships stay in place. Tokens stay valid.</p>
      <label className="block">Type <strong>{user.username}</strong> to confirm
        <input value={name} onChange={e => setName(e.target.value)} autoComplete="off" disabled={saving}
          className="mt-1 block w-full rounded border border-zinc-600 bg-zinc-950 px-3 py-2" />
      </label>
      <div className="flex items-center gap-4">
        <button type="button" disabled={saving || name !== user.username} onClick={save}
          className="rounded bg-amber-300 px-3 py-2 font-semibold text-zinc-950 disabled:opacity-40">
          {saving ? 'Verifying…' : label}
        </button>
        <button type="button" disabled={saving} onClick={() => { setName(''); setConfirm(false); }}>Cancel</button>
      </div>
    </section>
  );
}
