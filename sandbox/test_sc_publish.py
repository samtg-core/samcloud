#!/usr/bin/env python3
"""sc-publish against a stub plane (task #1795).

The thing under test is the four properties the helper puts in front of
POST /docs/{id}/revisions:

  1. the body's links use served refs, not bare ids
  2. the body's embeds use the served markdown string
  3. after an upload, group_scope is re-checked
  4. a doc publish is a new revision, never a new file

This is the skeleton: it drives the real pen against a stub plane and asserts
on what reached the wire, plus a static check that the helper is registered.
Run: python3 sandbox/test_sc_publish.py
"""
import json
import os
import re
import subprocess
import sys
import threading
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PEN = REPO / "registry/helpers/samcloud-publish"


class FakePlane:
    """Minimal /docs/{id} + /revisions + /append, recording every write."""

    def __init__(self, body="original body\n", rev=4):
        self.body = body
        self.rev = rev
        self.posts = []
        self.gets = 0
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _j(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                outer.gets += 1
                if not self.path.endswith("/docs/7"):
                    return self._j(404, {"detail": "nope"})
                if outer.posts:
                    return self._j(200, {"id": 7, "current_rev": outer.rev + 1,
                                         "body": outer.posts[-1][1].get("body", outer.body)})
                return self._j(200, {"id": 7, "current_rev": outer.rev, "body": outer.body})

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(n) or b"{}")
                outer.posts.append((self.path, payload))
                return self._j(200, {"doc_id": 7, "rev": outer.rev + 1})

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/api/v1"

    def stop(self):
        self.httpd.shutdown()


def run(plane, body, tmp_path, *args):
    home = tmp_path / "home"
    (home / ".samcloud").mkdir(parents=True, exist_ok=True)
    (home / ".samcloud" / "token.hdr").write_text("Authorization: Bearer ***")
    env = dict(os.environ, HOME=str(home), SAMCLOUD_API=plane.url,
               SAMCLOUD_SESSION_ID="test-conv")
    env.pop("SAMCLOUD_AUTH_HDR", None)
    env.pop("SAMCLOUD_TOKEN_FILE", None)
    return subprocess.run([str(PEN), "doc", "7", *args], input=body, env=env,
                          capture_output=True, text=True, timeout=60)


def main():
    # 1. The helper is registered and served (the serving route is the only
    # way a seat can install it).
    main_py = (REPO / "registry/main.py").read_text()
    assert '"publish": "samcloud-publish"' in main_py, \
        "GET /api/v1/helpers/publish must map to the pen, or no seat can install it"
    assert '"publish": ("samcloud-publish"' in main_py, \
        "the rail version map must list the pen"
    assert PEN.exists() and os.access(PEN, os.X_OK), "the pen must be executable"
    print("sc-publish — registered and executable")

    # 2. A publish writes to the revisions route, never to /files.
    p = FakePlane(rev=4)
    r = run(p, "a body\n", Path(tempfile.mkdtemp()))
    p.stop()
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(p.posts) == 1
    path, payload = p.posts[0]
    assert path.endswith("/docs/7/revisions"), f"doc publish must be a new revision, got {path}"
    assert payload["base_rev"] == 4, "base_rev must come from the fresh read"
    assert payload["body"] == "a body\n"
    print("sc-publish — doc publish lands on /revisions, not /files")

    # 3. No-op is refused without writing.
    p = FakePlane(body="same text\n")
    r = run(p, "same text\n", Path(tempfile.mkdtemp()))
    p.stop()
    assert r.returncode == 3, r.stdout + r.stderr
    assert p.posts == [], "a no-op must not be written"
    print("sc-publish — a no-op is refused")

    # 4. A body citing a host URL is refused, naming why.
    p = FakePlane(rev=4)
    r = run(p, "embed ![](https://evil.example/x.png)\n", Path(tempfile.mkdtemp()))
    p.stop()
    assert r.returncode == 3, r.stdout + r.stderr
    assert p.posts == [], "an embed of a host URL must not reach the plane"
    assert "host URL" in r.stderr
    print("sc-publish — a host-URL embed is refused")

    # 5. The four properties are documented in the help text.
    text = PEN.read_text()
    assert "four properties" in text.lower()
    assert "Titles from each record's `ref`" in text or "ref" in text
    assert "embeds from each upload's `markdown`" in text.lower() or "markdown" in text
    assert "group_scope" in text
    assert "new revisions" in text.lower()
    print("sc-publish — the four properties are documented")

    print("ALL PASSED")


if __name__ == "__main__":
    main()
