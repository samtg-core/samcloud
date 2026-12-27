"""Archived groups (#1182): finished work leaves the default views and stays
reachable by id, by its group and with include_archived."""
import db
from test_registry import client, AuthedClient  # noqa: F401  (fixture)
from test_inbox_feed import user


def ids(rows):
    return {r["id"] for r in rows}


def _eval_workspace(c, gid="eval-x-r1"):
    """An isolated eval attempt: a group with a ticket, a project and task, a doc."""
    assert c.post("/api/v1/groups", json={"id": gid, "name": gid}).status_code == 200
    t = c.post("/api/v1/tickets", json={"summary": f"{gid} brief", "group_scope": gid}).json()
    p = c.post("/api/v1/projects", json={"name": f"{gid} work", "group_scope": gid}).json()
    k = c.post(f"/api/v1/projects/{p['slug']}/tasks", json={"title": f"{gid} case"}).json()
    d = c.post("/api/v1/docs", json={"title": f"{gid} evidence", "body": "b", "group_scope": gid}).json()
    return t["id"], p, k["id"], d["id"]


def _finish(c, tid, task_id):
    assert c.patch(f"/api/v1/tickets/{tid}", json={"status": "resolved"}).status_code == 200
    assert c.patch(f"/api/v1/tasks/{task_id}", json={"status": "done"}).status_code == 200


def test_open_work_devices_and_the_planes_own_groups_block_archiving(client):
    tid, p, kid, did = _eval_workspace(client)
    r = client.patch("/api/v1/groups/eval-x-r1", json={"archived": True})
    assert r.status_code == 409 and "1 ticket(s) and 1 task(s)" in r.json()["detail"]
    for g in ("core", "samcloud-contributors"):
        r = client.patch(f"/api/v1/groups/{g}", json={"archived": True})
        assert r.status_code == 409 and "plane's own" in r.json()["detail"]
    _finish(client, tid, kid)
    db.execute("INSERT INTO devices (id, name, hostname) VALUES ('prod-box', 'prod-box', 'prod-box')")
    db.execute("INSERT INTO group_devices (group_id, device_id) VALUES ('eval-x-r1', 'prod-box')")
    r = client.patch("/api/v1/groups/eval-x-r1", json={"archived": True})
    assert r.status_code == 409 and "1 device(s)" in r.json()["detail"]
    db.execute("DELETE FROM group_devices WHERE group_id = 'eval-x-r1'")
    r = client.patch("/api/v1/groups/eval-x-r1", json={"archived": True})
    assert r.status_code == 200 and r.json()["archived_at"]


def test_an_archived_group_is_hidden_by_default_and_its_evidence_stays_reachable(client):
    tid, p, kid, did = _eval_workspace(client, "eval-old-r1")
    live_t, live_p, live_k, live_d = _eval_workspace(client, "eval-new-r2")
    _finish(client, tid, kid)
    assert client.patch("/api/v1/groups/eval-old-r1", json={"archived": True}).status_code == 200

    # default views: gone
    assert "eval-old-r1" not in ids(client.get("/api/v1/groups").json())
    assert "eval-new-r2" in ids(client.get("/api/v1/groups").json())
    assert tid not in ids(client.get("/api/v1/tickets").json())
    assert live_t in ids(client.get("/api/v1/tickets").json())
    assert p["id"] not in ids(client.get("/api/v1/projects").json()["projects"])
    assert kid not in ids(client.get("/api/v1/tasks").json()["tasks"])
    assert live_k in ids(client.get("/api/v1/tasks").json()["tasks"])
    assert did not in ids(client.get("/api/v1/docs").json()["docs"])
    hits = client.get("/api/v1/search", params={"q": "eval"}).json()["items"]
    assert not {("ticket", tid), ("doc", did)} & {(h["kind"], h["id"]) for h in hits}
    feed = client.get("/api/v1/inbox/feed", params={"filter": "all"}).json()["items"]
    assert ("ticket", tid) not in {(i["kind"], i["id"]) for i in feed}
    assert ("ticket", live_t) in {(i["kind"], i["id"]) for i in feed}

    # still reachable: by id, by its group, with include_archived, by #id search
    g = client.get("/api/v1/groups/eval-old-r1").json()
    assert g["archived_at"]
    assert client.get(f"/api/v1/tickets/{tid}").status_code == 200
    assert client.get(f"/api/v1/docs/{did}").status_code == 200
    assert client.get(f"/api/v1/tasks/{kid}").status_code == 200
    assert "eval-old-r1" in ids(client.get("/api/v1/groups?include_archived=true").json())
    assert tid in ids(client.get("/api/v1/tickets?group_scope=eval-old-r1").json())
    assert tid in ids(client.get("/api/v1/tickets?include_archived=true").json())
    assert did in ids(client.get("/api/v1/docs?group_scope=eval-old-r1").json()["docs"])
    assert kid in ids(client.get(f"/api/v1/tasks?project={p['slug']}").json()["tasks"])
    assert p["id"] in ids(client.get("/api/v1/projects?include_archived=true").json()["projects"])
    hits = client.get("/api/v1/search", params={"q": f"#{tid}", "kind": "ticket"}).json()["items"]
    assert ("ticket", tid) in {(h["kind"], h["id"]) for h in hits}

    # restoring is one call
    assert client.patch("/api/v1/groups/eval-old-r1", json={"archived": False}).json()["archived_at"] is None
    assert tid in ids(client.get("/api/v1/tickets").json())


def test_a_member_keeps_read_access_to_an_archived_group(client):
    tid, p, kid, did = _eval_workspace(client, "eval-m-r1")
    seat = user(client, "eval-reader", {"eval-m-r1": "viewer"})
    _finish(client, tid, kid)
    assert client.patch("/api/v1/groups/eval-m-r1", json={"archived": True}).status_code == 200
    assert seat.get(f"/api/v1/tickets/{tid}").status_code == 200
    assert seat.get("/api/v1/groups/eval-m-r1").status_code == 200
    assert "eval-m-r1" not in ids(seat.get("/api/v1/groups").json())
    assert tid not in ids(seat.get("/api/v1/tickets").json())


def test_only_an_owner_archives(client):
    tid, p, kid, did = _eval_workspace(client, "eval-o-r1")
    _finish(client, tid, kid)
    seat = user(client, "eval-viewer", {"eval-o-r1": "editor"})
    assert seat.patch("/api/v1/groups/eval-o-r1", json={"archived": True}).status_code == 403


# --- users whose every group is archived leave the default user list -----------

def _uid(name):
    return db.query_one("SELECT id FROM users WHERE username = ?", (name,))["id"]


def _archive(c, gid):
    r = c.patch(f"/api/v1/groups/{gid}", json={"archived": True})
    assert r.status_code == 200, r.text


def test_a_user_with_only_archived_groups_leaves_the_default_user_list(client):
    for g in ("eval-u-r1", "eval-u-r2", "team-live"):
        assert client.post("/api/v1/groups", json={"id": g, "name": g}).status_code == 200
    gone = user(client, "eval-u-seat", {"eval-u-r1": "editor", "eval-u-r2": "viewer"})
    user(client, "eval-u-mixed", {"eval-u-r1": "editor", "team-live": "viewer"})
    user(client, "eval-u-nogroup", {})
    assert client.post("/api/v1/users", json={"username": "eval-u-admin", "password": "test-pw", "role": "admin",
                                              "scopes": ["group:eval-u-r1"]}).status_code == 200
    # a membership row alone (no stored scope) counts the same as a scope
    assert client.post("/api/v1/users", json={"username": "eval-u-rowonly", "password": "test-pw",
                                              "role": "agent"}).status_code == 200
    assert client.post("/api/v1/groups/eval-u-r2/members",
                       json={"user_id": _uid("eval-u-rowonly"), "role": "viewer"}).status_code == 200
    everyone = {"eval-u-seat", "eval-u-mixed", "eval-u-nogroup", "eval-u-admin", "eval-u-rowonly"}

    def names(q=""):
        return {u["username"] for u in client.get("/api/v1/users" + q).json()}

    _archive(client, "eval-u-r1")
    assert everyone <= names()                      # one of two groups archived: nobody hidden yet
    _archive(client, "eval-u-r2")

    assert everyone - names() == {"eval-u-seat", "eval-u-rowonly"}
    assert everyone <= names("?include_archived=true")

    # hidden means "not in the default list": the id still answers, and so does the seat's own token
    uid = _uid("eval-u-seat")
    got = client.get(f"/api/v1/users/{uid}")
    assert got.status_code == 200 and {g["id"] for g in got.json()["groups"]} == {"eval-u-r1", "eval-u-r2"}
    assert [u["username"] for u in gone.get("/api/v1/users").json()] == ["eval-u-seat"]
    assert gone.get("/api/v1/auth/verify").status_code == 200
    roster = client.get("/api/v1/groups/eval-u-r1").json()["members"]
    assert "eval-u-seat" in {m["username"] for m in roster}

    # restoring one group brings its users back with no other step
    assert client.patch("/api/v1/groups/eval-u-r2", json={"archived": False}).status_code == 200
    assert everyone <= names()


def test_a_scope_or_a_machine_keeps_a_user_listed_when_its_groups_are_archived(client):
    assert client.post("/api/v1/groups", json={"id": "eval-k-r1", "name": "eval-k-r1"}).status_code == 200
    user(client, "eval-k-plain", {"eval-k-r1": "viewer"})
    user(client, "eval-k-owner", {"eval-k-r1": "viewer"})
    user(client, "eval-k-maker", {"eval-k-r1": "viewer"})
    for name, extra in (("eval-k-device", "device:some-box"), ("eval-k-ghost", "group:never-made")):
        assert client.post("/api/v1/users", json={"username": name, "password": "test-pw", "role": "user",
                                                  "scopes": ["group:eval-k-r1", extra]}).status_code == 200
    db.execute("INSERT INTO devices (id, name, hostname, owner_id) VALUES ('k-box', 'k-box', 'k-box', ?)",
               (_uid("eval-k-owner"),))
    db.execute("INSERT INTO services (id, name, device_id, created_by) VALUES ('k-box/svc', 'svc', 'k-box', ?)",
               (f"user:{_uid('eval-k-maker')}",))
    _archive(client, "eval-k-r1")
    listed = {u["username"] for u in client.get("/api/v1/users").json()}
    assert "eval-k-plain" not in listed
    assert {"eval-k-owner", "eval-k-maker", "eval-k-device", "eval-k-ghost"} <= listed
