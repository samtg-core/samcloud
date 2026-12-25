"""Reordering sibling tasks is one quiet write (#1183)."""
import db
from fastapi.testclient import TestClient
from test_registry import client, _get_app, _invite_and_activate


def _project(client, n=4, **extra):
    slug = client.post("/api/v1/projects", json={"name": "order"}).json()["slug"]
    ids = [client.post(f"/api/v1/projects/{slug}/tasks",
                       json={"title": f"t{i}", **extra}).json()["id"] for i in range(n)]
    return slug, ids


def _top(client, slug):
    return [t["id"] for t in client.get(f"/api/v1/projects/{slug}").json()["tasks"]]


def test_order_rearranges_top_level_tasks(client):
    slug, (a, b, c, d) = _project(client)
    r = client.post(f"/api/v1/projects/{slug}/tasks/order", json={"order": [d, a, c, b]})
    assert r.status_code == 200, r.text
    assert r.json()["order"] == [d, a, c, b] and r.json()["changed"] is True
    assert _top(client, slug) == [d, a, c, b]
    rows = db.query("SELECT id, position FROM tasks WHERE id IN (?, ?, ?, ?)", (a, b, c, d))
    assert {x["id"]: x["position"] for x in rows} == {d: 1, a: 2, c: 3, b: 4}


def test_a_partial_order_leaves_the_other_siblings_in_place(client):
    """A filtered list sends only what it shows: b and d swap, a and c stay."""
    slug, (a, b, c, d) = _project(client)
    r = client.post(f"/api/v1/projects/{slug}/tasks/order", json={"order": [d, b]})
    assert r.status_code == 200, r.text
    assert _top(client, slug) == [a, d, c, b]


def test_order_of_subtasks_stays_under_their_parent(client):
    slug, (a, b) = _project(client, n=2)
    kids = [client.post(f"/api/v1/projects/{slug}/tasks",
                        json={"title": f"k{i}", "parent_task_id": a}).json()["id"] for i in range(3)]
    r = client.post(f"/api/v1/projects/{slug}/tasks/order",
                    json={"parent_task_id": a, "order": list(reversed(kids))})
    assert r.status_code == 200, r.text
    tree = client.get(f"/api/v1/projects/{slug}").json()["tasks"]
    assert [t["id"] for t in tree] == [a, b]
    assert [t["id"] for t in tree[0]["subtasks"]] == list(reversed(kids))


def test_order_refuses_tasks_that_are_not_siblings_there(client):
    slug, (a, b) = _project(client, n=2)
    kid = client.post(f"/api/v1/projects/{slug}/tasks",
                      json={"title": "kid", "parent_task_id": a}).json()["id"]
    other_slug, (x,) = _project(client, n=1)
    for body in ({"order": [b, kid]}, {"order": [a, x]}, {"order": [a, a]},
                 {"parent_task_id": a, "order": [b]}):
        r = client.post(f"/api/v1/projects/{slug}/tasks/order", json=body)
        assert r.status_code == 400, (body, r.text)
    assert _top(client, slug) == [a, b]
    assert db.query_one("SELECT position FROM tasks WHERE id = ?", (a,))["position"] is None


def test_order_is_quiet(client):
    """No notification, and updated_at stays: order is not a change to the work.
    The same move as PATCHes of position tells the assignee once per task."""
    with TestClient(_get_app()) as raw:
        _invite_and_activate(client, raw, "order-reader", [])
    slug, ids = _project(client, n=3, assignee="order-reader")
    db.execute("DELETE FROM notifications WHERE recipient = 'order-reader'")
    before = {t["id"]: t["updated_at"] for t in client.get(f"/api/v1/projects/{slug}").json()["tasks"]}
    r = client.post(f"/api/v1/projects/{slug}/tasks/order", json={"order": list(reversed(ids))})
    assert r.status_code == 200, r.text
    after = {t["id"]: t["updated_at"] for t in client.get(f"/api/v1/projects/{slug}").json()["tasks"]}
    assert after == before
    assert db.query("SELECT id FROM notifications WHERE recipient = 'order-reader'") == []


def test_order_needs_an_editor(client):
    slug, ids = _project(client, n=2)
    with TestClient(_get_app()) as raw:
        token, _ = _invite_and_activate(client, raw, "order-outsider", ["device:none"])
        r = raw.post(f"/api/v1/projects/{slug}/tasks/order", json={"order": list(reversed(ids))},
                     headers={"Authorization": f"Bearer {token}"})
    assert r.status_code in (403, 404), r.text
    assert _top(client, slug) == ids
