"""Large files on a bigger disk (doc 1486): the registry against the real blob-store service on a temp folder."""
import hashlib
import importlib.util
import os
import threading
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import bigstore
from test_registry import AuthedClient, _create_group, _get_app, _invite_and_activate, client  # noqa: F401

_spec = importlib.util.spec_from_file_location("blob_store_service", Path(__file__).parents[1] / "blob-store/main.py")
service = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(service)
service.Handler.log_message = lambda *a: None
SECRET, MB = "plane-secret", 1 << 20


@pytest.fixture()
def stack(client, tmp_path):  # noqa: F811
    import main
    local, remote = tmp_path / "server", tmp_path / "tesseract"
    local.mkdir(); remote.mkdir()
    srv = service.make_server(remote, hashlib.sha256(SECRET.encode()).hexdigest(), port=0, reserve=0)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    big = bigstore.BigStore(f"http://127.0.0.1:{srv.server_port}", SECRET, min_bytes=MB, groups=["renders"])
    _create_group(client, "renders", "Renders"); _create_group(client, "family", "Family")

    class S:
        c, server, remote_srv, store = client, local, srv, big
        def upload(self, body, group="renders", name="clip.mp4"):
            r = client.post("/api/v1/files", files={"file": (name, body, "video/mp4")}, data={"group_scope": group})
            assert r.status_code == 200, r.text
            return r.json()["id"]
        def move(self): return bigstore.move_pass(big, main.blobs)
        def on_server(self): return {p.name for p in local.rglob("*") if p.is_file()}
        def on_store(self): return {p.name for p in remote.rglob("*") if p.is_file()}
        def stop(self): srv.shutdown(); srv.server_close()
    with patch.object(main.blobs, "root", local), patch.object(main, "big", big):
        yield S()
    srv.shutdown(); srv.server_close()


sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731


def test_a_large_file_moves_and_reads_the_same(stack):
    body, small = os.urandom(3 * MB), b"small"
    fid, sid = stack.upload(body), stack.upload(small)
    before = stack.c.get(f"/api/v1/files/{fid}/raw"); view = stack.c.get(f"/api/v1/files/{fid}").json()
    assert stack.move() == {"moved": 1, "bytes": 3 * MB, "error": None}
    assert stack.on_server() == {sha(small)} and stack.on_store() == {sha(body)}
    after = stack.c.get(f"/api/v1/files/{fid}/raw")
    assert after.content == before.content == body
    for h in ("content-type", "content-disposition", "content-length", "cache-control", "x-content-type-options"):
        assert after.headers[h] == before.headers[h], h
    assert stack.c.get(f"/api/v1/files/{fid}").json() == view, "a caller could tell where the bytes are"
    part = stack.c.get(f"/api/v1/files/{fid}/raw", headers={"Range": "bytes=100-199"})
    assert part.status_code == 206 and part.content == body[100:200] and part.headers["content-range"] == f"bytes 100-199/{3 * MB}"
    assert stack.c.get(f"/api/v1/files/{sid}/raw").content == small
    assert stack.move()["moved"] == 0


def test_only_named_groups_leave_the_server(stack):
    keep, shared = os.urandom(2 * MB), os.urandom(2 * MB)
    stack.upload(keep, "family"); stack.upload(shared, "renders"); stack.upload(shared, "family")
    assert stack.move()["moved"] == 0
    assert stack.on_server() == {sha(keep), sha(shared)} and stack.on_store() == set()


def test_with_the_store_away_nothing_is_lost_and_the_rest_carries_on(stack):
    moved, waiting = os.urandom(2 * MB), os.urandom(2 * MB)
    fid = stack.upload(moved); stack.move(); stack.stop()
    r = stack.c.get(f"/api/v1/files/{fid}/raw")
    assert r.status_code == 503 and "large-file store" in r.json()["detail"] and r.headers["retry-after"]
    wid = stack.upload(waiting)                                  # uploads don't wait on it
    out = stack.move()
    assert out["moved"] == 0 and out["error"]
    assert stack.c.get(f"/api/v1/files/{wid}/raw").content == waiting


def test_a_copy_that_does_not_check_out_leaves_the_server_copy(stack):
    body = os.urandom(2 * MB); fid = stack.upload(body)
    path = next(p for p in stack.server.rglob("*") if p.is_file())
    path.write_bytes(b"!" + body[1:])                            # damaged on the server's disk
    out = stack.move()
    assert out["moved"] == 0 and "422" in out["error"]
    assert path.exists() and stack.on_store() == set()
    assert stack.c.get(f"/api/v1/files/{fid}/raw").status_code == 200


def test_delete_clears_the_store_only_with_the_last_file(stack):
    body = os.urandom(2 * MB); a = stack.upload(body); b = stack.upload(body)
    stack.move()
    assert stack.c.delete(f"/api/v1/files/{a}").status_code == 200 and stack.on_store() == {sha(body)}
    assert stack.c.get(f"/api/v1/files/{b}/raw").content == body
    again = stack.upload(body)                                   # the same bytes land on the server again
    assert stack.c.delete(f"/api/v1/files/{b}").status_code == 200
    assert stack.c.delete(f"/api/v1/files/{again}").status_code == 200
    assert stack.on_server() == stack.on_store() == set()


def test_deleted_while_the_store_is_away_still_deletes(stack):
    fid = stack.upload(os.urandom(2 * MB)); stack.move(); stack.stop()
    assert stack.c.delete(f"/api/v1/files/{fid}").status_code == 200
    assert stack.c.get(f"/api/v1/files/{fid}").status_code == 404


def test_permissions_are_checked_before_the_store_is_asked(stack):
    fid = stack.upload(os.urandom(2 * MB)); stack.move(); asked = []
    with TestClient(_get_app()) as raw, patch.object(bigstore.BigStore, "open", lambda *a: asked.append(a)):
        token, _ = _invite_and_activate(stack.c, raw, "outsider", ["group:family"])
        assert AuthedClient(raw, token).get(f"/api/v1/files/{fid}/raw").status_code == 404
    assert asked == []


def test_off_by_default():
    big = bigstore.BigStore.from_env({})
    assert not big.on and bigstore.move_pass(big, None) == {"moved": 0, "bytes": 0, "error": None}
