"""Queue release on exit: real identity store, loopback fake queue service."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socketserver
import sqlite3
import tempfile
import threading
import unittest

import queue_release


class _LoopbackServer(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer.server_bind does a reverse DNS lookup (getfqdn), measured
        # at 35 s on this host; a loopback fixture does not need a name.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class FakeQueue:
    """Loopback stand-in for POST /v1/inference/grants/yield. `probe` is
    called per request to record facts about the caller at that moment."""

    def __init__(self, probe=None):
        self.requests, self.status, self.probe = [], 200, probe
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                record = {"path": self.path, "body": body,
                          "auth": self.headers.get("Authorization")}
                if fake.probe:
                    record.update(fake.probe())
                fake.requests.append(record)
                if fake.status == 307:
                    self.send_response(307)
                    self.send_header("Location", "/elsewhere")
                    self.end_headers()
                    return
                self.send_response(fake.status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                if fake.status == 200:
                    self.wfile.write(json.dumps({"grants": [
                        {"grant_key": k, "outcome": "yielded"} for k in body["grant_keys"]]}).encode())
                else:
                    self.wfile.write(b'{"detail":"private service text"}')

            def log_message(self, *_):
                pass

        self.http = _LoopbackServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.http.server_port}"

    def close(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join(3)


def make_store(home, rows):
    """identity.sqlite as the provider writes it: work_identity(scope, boundary, key)."""
    directory = Path(home) / "samcloud-queue"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "identity.sqlite"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS work_identity (scope TEXT NOT NULL, boundary TEXT NOT NULL, "
               "key TEXT NOT NULL UNIQUE, PRIMARY KEY(scope,boundary))")
    db.executemany("INSERT INTO work_identity VALUES(?,?,?)", rows)
    db.commit()
    db.close()
    os.chmod(path, 0o600)
    return path


def stint_row(home, session, key, model="qwen"):
    scope = queue_release.owner_scope(queue_release.profile_scope(home), session)
    return (scope, "conversation-stint:" + model, key)


class QueueRelease(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "profile"
        self.home.mkdir()
        self.fake = FakeQueue()
        self.addCleanup(self.fake.close)
        self.env = {"SAMCLOUD_QUEUE_API_KEY": "seat-key", "SAMCLOUD_QUEUE_BASE_URL": self.fake.url + "/v1"}

    def test_scope_formula_matches_samcloud_services(self):
        # Computed with ollama.hermes_queue_source.owner_scope at samcloud-services
        # 3666694; the live hermes-producer identity.sqlite holds the same scope.
        self.assertEqual(
            queue_release.owner_scope("/home/agent/.hermes/profiles/rail", "20261130_040604_217f48"),
            "hermes:d83023dedeaea93c20cb4d837a1d494fd9afa451033f40158bb4cae81ee87cfd")
        with self.assertRaises(ValueError):
            queue_release.owner_scope("/home/agent/.hermes/profiles/rail", "")

    def test_reads_only_this_sessions_stints_without_writing(self):
        scope = queue_release.owner_scope(queue_release.profile_scope(self.home), "s1")
        path = make_store(self.home, [
            stint_row(self.home, "s1", "mine-a"), stint_row(self.home, "s1", "mine-b", "other"),
            stint_row(self.home, "s2", "sibling"), (scope, "rows:abc", "execution-grant")])
        before = path.read_bytes()
        self.assertEqual(queue_release.stint_keys(self.home, "s1"), ("mine-a", "mine-b"))
        self.assertEqual(path.read_bytes(), before)
        empty = Path(self.tmp.name) / "empty"
        empty.mkdir()
        self.assertEqual(queue_release.stint_keys(empty, "s1"), ())
        self.assertFalse((empty / "samcloud-queue").exists())

    def test_yields_by_key_with_the_providers_credential(self):
        make_store(self.home, [stint_row(self.home, "s1", f"k{i:03}", f"m{i}") for i in range(130)]
                   + [stint_row(self.home, "s2", "sibling")])
        outcomes = queue_release.yield_stints(self.home, "s1", environ=self.env)
        self.assertEqual(len(outcomes), 130)
        self.assertEqual([len(r["body"]["grant_keys"]) for r in self.fake.requests], [64, 64, 2])
        self.assertTrue(all(r["path"] == "/v1/inference/grants/yield" and r["auth"] == "Bearer seat-key"
                            for r in self.fake.requests))
        self.assertNotIn("sibling", sum((r["body"]["grant_keys"] for r in self.fake.requests), []))

    def test_no_stints_no_request_and_no_credential_needed(self):
        self.assertEqual(queue_release.yield_stints(self.home, "s1", environ={}), [])
        self.assertEqual(self.fake.requests, [])

    def test_refusal_and_redirect_raise_without_the_body(self):
        make_store(self.home, [stint_row(self.home, "s1", "k")])
        self.fake.status = 500
        with self.assertRaises(queue_release.ReleaseError) as caught:
            queue_release.yield_stints(self.home, "s1", environ=self.env)
        self.assertNotIn("private", str(caught.exception))
        self.fake.status = 307
        with self.assertRaises(queue_release.ReleaseError):
            queue_release.yield_stints(self.home, "s1", environ=self.env)
        self.assertEqual([r["path"] for r in self.fake.requests], ["/v1/inference/grants/yield"] * 2)

    def test_service_url_keeps_a_proxy_prefix_and_never_doubles_v1(self):
        for base, url in (("https://q.invalid/v1", "https://q.invalid/v1/inference/grants/yield"),
                          ("https://q.invalid/v1/", "https://q.invalid/v1/inference/grants/yield"),
                          ("https://q.invalid/proxy/v1", "https://q.invalid/proxy/v1/inference/grants/yield"),
                          ("https://q.invalid", "https://q.invalid/v1/inference/grants/yield")):
            with self.subTest(base=base):
                self.assertEqual(queue_release.yield_url(base), url)

    def test_credentials_are_the_providers_own(self):
        (self.home / ".env").write_text('# profile\nexport SAMCLOUD_QUEUE_API_KEY="from-dotenv"\n'
                                        "SAMCLOUD_QUEUE_BASE_URL='https://dotenv.invalid/v1'\n")
        self.assertEqual(queue_release.credentials(self.home, {}),
                         ("from-dotenv", "https://dotenv.invalid/v1"))
        self.assertEqual(queue_release.credentials(self.home, {"SAMCLOUD_QUEUE_API_KEY": "from-env"}),
                         ("from-env", "https://dotenv.invalid/v1"))
        (self.home / ".env").unlink()
        self.assertEqual(queue_release.credentials(self.home, {"SAMCLOUD_QUEUE_API_KEY": "k"}),
                         ("k", queue_release.DEFAULT_BASE_URL))
        self.assertEqual(queue_release.credentials(self.home, {"OPENAI_API_KEY": "seat",
                                                               "OPENAI_BASE_URL": "https://seat.invalid/v1"}),
                         ("seat", "https://seat.invalid/v1"))
        with self.assertRaises(queue_release.ReleaseError):
            queue_release.credentials(self.home, {"OPENAI_API_KEY": "unrelated"})


if __name__ == "__main__":
    unittest.main()
