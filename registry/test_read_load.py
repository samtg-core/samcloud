"""#605: inbox and bindings reads slowed every other request. Each query opened
its own connection, and FastAPI encoded the body on the event loop."""

import os
import sqlite3

import pytest
from fastapi.testclient import TestClient

import db


@pytest.fixture()
def opened(monkeypatch):
    """Counts the connections db opens."""
    count, real = [], db.get_connection

    def counting():
        count.append(1)
        return real()
    monkeypatch.setattr(db, "get_connection", counting)
    return count


def test_reads_on_one_thread_share_a_connection(tmp_db, opened):
    for _ in range(20):
        db.query("SELECT 1 AS one")
    assert len(opened) <= 1


def test_a_read_sees_a_write_made_since_the_last_read(tmp_db):
    assert db.query_one("SELECT COUNT(*) AS n FROM users")["n"] == 0
    db.execute("INSERT INTO users (username) VALUES ('someone')")
    assert db.query_one("SELECT COUNT(*) AS n FROM users")["n"] == 1


def test_a_write_sent_to_query_is_dropped_and_holds_no_lock(tmp_db):
    """As when each query closed its own connection."""
    db.query("INSERT INTO users (username) VALUES ('stray')")
    other = sqlite3.connect(str(tmp_db), timeout=0)
    try:
        other.execute("INSERT INTO users (username) VALUES ('real')")   # no lock left behind
        other.commit()
    finally:
        other.close()
    assert [r["username"] for r in db.query("SELECT username FROM users")] == ["real"]


def test_a_replaced_database_file_is_opened_afresh(tmp_db, tmp_path):
    db.query("SELECT 1 AS one")
    restored = tmp_path / "restored.db"
    c = sqlite3.connect(str(restored))
    c.execute("CREATE TABLE marker (v TEXT)")
    c.execute("INSERT INTO marker VALUES ('restored')")
    c.commit()
    c.close()
    os.replace(restored, tmp_db)
    assert db.query_one("SELECT v FROM marker")["v"] == "restored"


@pytest.mark.parametrize("path", [
    "/api/v1/notifications", "/api/v1/wake/threads", "/api/v1/wake/threads?all=true"])
def test_large_reads_are_not_encoded_on_the_event_loop(tmp_db, monkeypatch, path):
    import main
    with TestClient(main.app) as c:
        token = c.post("/api/v1/init", json={"username": "admin", "password": "test"}).json()["token"]

        def on_loop(*a, **k):
            raise AssertionError("FastAPI encoded this body on the event loop")
        monkeypatch.setattr("fastapi.routing.jsonable_encoder", on_loop)
        r = c.get(path, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/json"
    assert isinstance(r.json(), dict)
