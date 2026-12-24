"""Doc 752 §6 step 3: a service token's groups come from group_services, each with a role.

A service token used to be an editor of every group that held its device, so any service could write
into `core` (or any group its host was in) with nobody named. Now a service is a viewer of the groups
it is listed in unless the group's owner or the admin promotes it; a viewer reads and answers (comments),
and creates nothing. Device tokens keep their device's groups as before.
"""
import sqlite3

import db
import enrollment
import scope as groupscope
from test_registry import client, AuthedClient, _register_device, _register_service  # noqa: F401
from test_auth_boundaries import user


def _setup(client):
    """boss owns `work`; ed edits it. box is in `work` and runs box/render."""
    boss, _ = user(client, 'boss', {'work': 'owner'})
    ed, _ = user(client, 'ed', {'work': 'editor'})
    assert _register_device(client, 'box').status_code == 200
    assert client.post('/api/v1/groups/work/devices', json={'device_id': 'box'}).status_code == 200
    assert _register_service(client, 'render', 'box', 8798).status_code == 200
    svc = AuthedClient(client._client, enrollment.generate_service_token('box/render'))
    return boss, ed, svc


def _ticket(c, group='work'):
    return c.post('/api/v1/tickets', json={'summary': 's', 'body': 'b', 'group_scope': group})


def test_a_service_is_a_viewer_of_its_devices_group(client):
    boss, _, svc = _setup(client)
    assert groupscope.memberships_of_username('box/render') == {'work': 'viewer'}
    t = _ticket(boss).json()['id']
    assert svc.get(f'/api/v1/tickets/{t}').status_code == 200               # it reads
    assert svc.post(f'/api/v1/tickets/{t}/comments', json={'body': 'done'}).status_code in (200, 201)   # and answers
    assert _ticket(svc).status_code == 403                                     # it no longer creates
    assert svc.patch(f'/api/v1/tickets/{t}', json={'priority': 'high'}).status_code == 403


def test_the_groups_owner_promotes_it_and_an_editor_cannot(client):
    boss, ed, svc = _setup(client)
    assert ed.patch('/api/v1/groups/work/services/box/render', json={'role': 'editor'}).status_code == 403
    assert boss.patch('/api/v1/groups/work/services/box/render', json={'role': 'owner'}).status_code == 422
    r = boss.patch('/api/v1/groups/work/services/box/render', json={'role': 'editor'})
    assert r.status_code == 200 and r.json()['role'] == 'editor', r.text
    assert _ticket(svc).status_code in (200, 201)
    assert db.query_one("SELECT detail FROM audit_log WHERE action = 'group.service.role'") is not None
    listed = client.get('/api/v1/groups/work').json()['services']
    assert [s['group_role'] for s in listed if s['id'] == 'box/render'] == ['editor']


def test_adding_a_service_names_its_role(client):
    boss, ed, _ = _setup(client)
    assert _register_service(client, 'other', 'box', 8799).status_code == 200
    assert client.post('/api/v1/groups', json={'id': 'side', 'name': 'side'}).status_code == 200
    r = client.post('/api/v1/groups/side/services', json={'service_id': 'box/other'})
    assert r.status_code == 200 and r.json()['role'] == 'viewer', r.text
    assert groupscope.memberships_of_username('box/other') == {'work': 'viewer', 'side': 'viewer'}


def test_a_device_joining_and_leaving_brings_its_services_as_viewers(client):
    boss, _, _ = _setup(client)
    assert client.post('/api/v1/groups', json={'id': 'late', 'name': 'late'}).status_code == 200
    assert client.post('/api/v1/groups/late/devices', json={'device_id': 'box'}).status_code == 200
    assert groupscope.memberships_of_username('box/render') == {'work': 'viewer', 'late': 'viewer'}
    assert client.patch('/api/v1/groups/work/services/box/render', json={'role': 'editor'}).status_code == 200
    assert client.delete('/api/v1/groups/late/devices/box').status_code == 200
    assert client.delete('/api/v1/groups/work/devices/box').status_code == 200
    assert groupscope.memberships_of_username('box/render') == {'work': 'editor'}   # a granted role stays


def test_a_device_token_keeps_its_devices_groups(client):
    _setup(client)
    dev = AuthedClient(client._client, enrollment.generate_device_token('box'))
    assert _ticket(dev).status_code in (200, 201)


def test_the_migration_seeds_viewers_once(client, tmp_db):
    _setup(client)
    conn = sqlite3.connect(tmp_db)
    conn.row_factory = sqlite3.Row
    # Back to the old table: no role column, no rows.
    conn.executescript("""
        CREATE TABLE gs_old (group_id TEXT NOT NULL REFERENCES groups(id),
                             service_id TEXT NOT NULL REFERENCES services(id),
                             added_at TEXT NOT NULL DEFAULT (datetime('now')), PRIMARY KEY (group_id, service_id));
        DROP TABLE group_services;
        ALTER TABLE gs_old RENAME TO group_services;
    """)
    db._migrate(conn)
    rows = [tuple(r) for r in conn.execute("SELECT group_id, service_id, role FROM group_services")]
    assert rows == [('work', 'box/render', 'viewer')]
    conn.execute("DELETE FROM group_services")            # an owner removed it
    db._migrate(conn)                                        # a restart does not put it back
    assert conn.execute("SELECT COUNT(*) FROM group_services").fetchone()[0] == 0
    conn.commit(); conn.close()


def test_the_scope_check_agrees_with_the_groups_it_reports(client):
    """#1388: a service that asks `verify?scope=group:<g>` about its caller refused a service token
    whose `group_services` row was in that same reply."""
    _, _, svc = _setup(client)
    assert client.post('/api/v1/groups', json={'id': 'side', 'name': 'side'}).status_code == 200
    r = svc.get('/api/v1/auth/verify?scope=group:work')
    assert r.status_code == 200 and r.json()['groups'] == {'work': 'viewer'}, r.text
    assert 'group:work' not in r.json()['scopes']                                # the brokers read these: unchanged
    assert svc.get('/api/v1/auth/verify?scope=group:side').status_code == 403    # a group it is not in
    assert svc.get('/api/v1/auth/verify?scope=group:nope').status_code == 403
    assert svc.get('/api/v1/auth/verify?scope=device:box').status_code == 403    # a role in a group is not its devices
    assert client.delete('/api/v1/groups/work/services/box/render').status_code == 200
    assert svc.get('/api/v1/auth/verify?scope=group:work').status_code == 403    # and it ends with the row
