"""Deleting a service that a ticket names (task 1774).

tickets.service_id references services(id), and DELETE /services/{id} didn't clear it, so the delete failed
with 500 on the foreign key, after it had already removed the Caddy route and DNS record. On 1 Dec
wafer-services/nerfstudio-api was left registered with no route: nrf-wafer was down until the admin
cleared ticket 131 by hand.
"""
from unittest.mock import patch

import db
import main
import ports as port_alloc
from test_registry import client, _register_device, _register_service  # noqa: F401


def test_a_ticket_about_the_service_does_not_block_its_delete(client, monkeypatch):
    removed = []
    monkeypatch.setattr(main.caddy, "remove_route", lambda *a, **k: removed.append(a) or (True, "removed"))
    with patch.object(port_alloc, "_port_in_use", return_value=False):
        _register_device(client, "tk-host", "tk-host")
        assert _register_service(client, "old-svc", "tk-host", 8420).status_code in (200, 201)
    t = client.post("/api/v1/tickets", json={"summary": "old-svc won't start", "body": "b",
                                             "service_id": "tk-host/old-svc"})
    assert t.status_code in (200, 201), t.text
    tid = t.json()["id"]
    r = client.delete("/api/v1/services/tk-host%2Fold-svc")
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/services/tk-host%2Fold-svc").status_code == 404
    row = db.query_one("SELECT service_id, device_id FROM tickets WHERE id = ?", (tid,))
    assert row["service_id"] is None and row["device_id"] == "tk-host"
    assert client.get(f"/api/v1/tickets/{tid}").status_code == 200


def test_a_failed_delete_leaves_the_route_up(client, monkeypatch):
    """Any reference the delete doesn't clear fails its records step; the route must still be there."""
    import sqlite3
    removed = []
    monkeypatch.setattr(main.caddy, "remove_route", lambda *a, **k: removed.append(a) or (True, "removed"))
    with patch.object(port_alloc, "_port_in_use", return_value=False):
        _register_device(client, "tk-host2", "tk-host2")
        assert _register_service(client, "kept", "tk-host2", 8421, subdomain="kept-sub").status_code in (200, 201)
    with db.transaction() as conn:
        conn.execute("CREATE TABLE zz_service_ref (service_id TEXT REFERENCES services(id))")
        conn.execute("INSERT INTO zz_service_ref VALUES ('tk-host2/kept')")
    try:
        r = client.delete("/api/v1/services/tk-host2%2Fkept")
        assert r.status_code >= 500, r.text
    except sqlite3.IntegrityError:
        pass
    assert removed == []                                # the route and DNS weren't touched
    assert client.get("/api/v1/services/tk-host2%2Fkept").status_code == 200
