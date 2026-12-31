"""A route can keep trying an upstream that refuses a connection (ticket 1607).

Some upstreams refuse connections under a burst, and a page load is a burst. The
setting is kept on the route, off by default, and bounded. Changing or removing a
route must not touch its neighbours, nested settings or not.
"""
import http.server
import re
import shutil
import socket
import socketserver
import subprocess
import threading
import time
import urllib.error
import urllib.request
from unittest.mock import patch

import pytest

import caddy
from test_registry import client, _register_device, _register_service  # noqa: F401

D = "example.org"
HEAD = "{\n    admin 127.0.0.1:2019\n}\n\n(x-snippet) {\n    header {\n        X-Kept yes\n    }\n}\n"
OK = patch.object(caddy, "reload_caddy", return_value=(True, "ok"))


@pytest.fixture
def path(tmp_path, monkeypatch):
    p = tmp_path / "Caddyfile"
    p.write_text(HEAD)
    monkeypatch.setenv("CADDYFILE_PATH", str(p))
    return p


def _three(client):
    _register_device(client, "d1", "host1", ip="192.0.2.50")
    for i, name in enumerate(("before", "app", "after")):
        r = _register_service(client, name, "d1", 8080 + i, subdomain=name, domain=D)
        assert r.status_code == 200, r.text


def _record(client, name="app"):
    return next(r for r in client.get("/api/v1/routes").json() if r["subdomain"] == name)


def test_the_retry_is_off_until_set_and_only_that_block_changes(client, path):
    with OK:
        _three(client)
        plain = path.read_text()
        assert "lb_try" not in plain and _record(client)["caddy_extra"] is None
        r = client.patch(f"/api/v1/routes/app?domain={D}", json={"retry_seconds": 3})
        assert r.status_code == 200, r.text
        text = path.read_text()
        was = "    reverse_proxy http://192.0.2.50:8081\n"
        # rewritten from the recorded target, which leaves out the default http://
        now = ("    reverse_proxy 192.0.2.50:8081 {\n        lb_try_duration 3s\n"
               "        lb_try_interval 100ms\n    }\n")
        assert text == plain.replace(was, now)
        assert _record(client)["caddy_extra"] == '{"retry_seconds": 3}'
        assert client.patch(f"/api/v1/routes/app?domain={D}", json={"retry_seconds": 0}).status_code == 200
        assert path.read_text() == plain.replace(was, was.replace("http://", ""))
        assert _record(client)["caddy_extra"] is None


@pytest.mark.parametrize("bad", [-1, 11, None, "x"])
def test_the_window_is_bounded(client, path, bad):
    with OK:
        _three(client)
        plain = path.read_text()
        assert client.patch(f"/api/v1/routes/app?domain={D}", json={"retry_seconds": bad}).status_code == 422
        assert client.patch(f"/api/v1/routes/none?domain={D}", json={"retry_seconds": 1}).status_code == 404
        assert path.read_text() == plain


def test_a_hand_edited_block_is_adopted_and_can_be_removed(client, path):
    with OK:
        _three(client)
        plain = path.read_text()
        hand = plain.replace("reverse_proxy http://192.0.2.50:8081\n",
                             "reverse_proxy http://192.0.2.50:8081 {\n            lb_try_duration 9s\n    }\n")
        path.write_text(hand)
        assert client.patch(f"/api/v1/routes/app?domain={D}", json={"retry_seconds": 3}).status_code == 200
        assert "lb_try_duration 3s" in path.read_text() and "9s" not in path.read_text()

        path.write_text(hand)
        r = client.delete("/api/v1/services/d1/app")
        assert r.json()["route"]["caddy"]["success"], r.text
        start = plain.index(f"# app.{D}")
        assert path.read_text() == plain[:start] + plain[plain.index(f"# after.{D}"):]


def test_a_refused_reload_changes_neither_the_file_nor_the_record(client, path):
    with OK:
        _three(client)
    plain = path.read_text()
    with patch.object(caddy, "reload_caddy", return_value=(False, "no")):
        assert client.patch(f"/api/v1/routes/app?domain={D}", json={"retry_seconds": 3}).status_code == 409
    assert path.read_text() == plain and _record(client)["caddy_extra"] is None


def test_activating_again_brings_the_setting_back(client, path):
    with OK:
        _three(client)
        client.patch(f"/api/v1/routes/app?domain={D}", json={"retry_seconds": 3})
        path.write_text(HEAD)
        assert client.post(f"/api/v1/routes/app/activate?domain={D}").status_code == 200
        assert "lb_try_duration 3s" in path.read_text()
        path.write_text(HEAD)
        assert client.post("/api/v1/routes/activate-all").status_code == 200
        assert path.read_text().count("lb_try_duration") == 1 and path.read_text().count("registry-managed") == 3


def _free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.skipif(not shutil.which("caddy"), reason="needs the caddy binary")
def test_a_real_caddy_through_create_edit_reload_and_removal(tmp_path, monkeypatch):
    admin, front, near_port, late_port = (_free() for _ in range(4))
    path = tmp_path / "Caddyfile"
    path.write_text(f"{{\n    admin 127.0.0.1:{admin}\n    http_port {front}\n    auto_https off\n"
                    f"    persist_config off\n    storage file_system {tmp_path}/st\n}}\n")
    monkeypatch.setenv("CADDYFILE_PATH", str(path))
    monkeypatch.setenv("CADDY_ADMIN_HOST", "127.0.0.1")
    monkeypatch.setenv("CADDY_ADMIN_PORT", str(admin))
    monkeypatch.setattr(caddy, "audit", lambda *a, **k: None)
    seen = []
    # 2.10.2 tries a refused write again without its body; 2.11.9 sends it whole
    version = subprocess.run(["caddy", "version"], capture_output=True, text=True).stdout
    found = tuple(int(n) for n in re.findall(r"\d+", version.split()[0])[:3])
    payload = b"written once" if found >= (2, 11, 9) else b""

    class Up(http.server.BaseHTTPRequestHandler):
        def _answer(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            seen.append((self.server.server_port, self.command, body))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")
        do_GET = do_POST = _answer

        def log_message(self, *a):
            pass

    class Server(http.server.ThreadingHTTPServer):
        def server_bind(self):          # HTTPServer looks its own name up, which can take seconds
            socketserver.TCPServer.server_bind(self)
            self.server_name, self.server_port = self.server_address[:2]

    def serve(port):
        s = Server(("127.0.0.1", port), Up)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        return s

    def ask(host, method="GET"):
        req = urllib.request.Request(f"http://127.0.0.1:{front}/", method=method, headers={"Host": host},
                                     data=payload if method == "POST" else None)
        try:
            return urllib.request.urlopen(req, timeout=10).status
        except urllib.error.HTTPError as e:
            return e.code

    near = serve(near_port)
    proc = subprocess.Popen(["caddy", "run", "--config", str(path), "--adapter", "caddyfile"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    late = None
    # example names under http://, so no certificate is involved
    real = caddy.generate_block
    monkeypatch.setattr(caddy, "generate_block", lambda *a, **k: "http://" + real(*a, **k))
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{admin}/config/", timeout=1).read()
                break
            except OSError:
                time.sleep(0.1)
        for name, port in (("near", near_port), ("app", late_port), ("far", near_port)):
            ok, msg = caddy.append_route(name, D, f"127.0.0.1:{port}")
            assert ok, msg
        assert ask(f"near.{D}") == 200 and ask(f"app.{D}") == 502        # nothing listens yet
        before = path.read_text()

        ok, msg = caddy.replace_route("app", D, f"127.0.0.1:{late_port}", {"retry_seconds": 3})
        assert ok, msg
        for method in ("GET", "POST"):
            got = []
            t = threading.Thread(target=lambda: got.append(ask(f"app.{D}", method)))
            t.start()
            time.sleep(0.6)                                             # refused all this while
            late = serve(late_port)
            t.join()
            assert got == [200], method
            sent = [s for s in seen if s[:2] == (late_port, method)]     # once, and whole
            assert sent == [(late_port, method, payload if method == "POST" else b"")]
            late.shutdown()
            late.server_close()
            late = None
            time.sleep(0.2)
        start = time.time()
        assert ask(f"app.{D}") == 502 and 2.5 < time.time() - start < 6  # the wait ends

        ok, msg = caddy.replace_route("app", D, f"127.0.0.1:{late_port}")
        assert ok and path.read_text() == before, msg
        assert caddy.replace_route("app", D, f"127.0.0.1:{late_port}", {"retry_seconds": 3})[0]
        ok, msg = caddy.remove_route("app", D)
        assert ok, msg
        assert path.read_text().count("registry-managed") == 2 and "lb_try" not in path.read_text()
        assert ask(f"near.{D}") == 200 and ask(f"far.{D}") == 200
        assert "app." not in urllib.request.urlopen(f"http://127.0.0.1:{admin}/config/").read().decode()
    finally:
        proc.terminate()
        proc.wait(10)
        near.shutdown()
        if late:
            late.shutdown()
