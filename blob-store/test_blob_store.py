#!/usr/bin/env python3
"""blob-store against a real listener on a temp folder. No network, no plane."""
import hashlib, http.client, os, socket, sys, tempfile, threading, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import main  # noqa: E402

main.Handler.log_message = lambda *a: None
TOKEN = "plane-secret"
sha = lambda b: hashlib.sha256(b).hexdigest()


class BlobStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.s = main.make_server(self.root, sha(TOKEN.encode()), port=0, max_bytes=5_000_000, reserve=0)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()

    def tearDown(self):
        self.s.shutdown(); self.s.server_close(); self.tmp.cleanup()

    def call(self, method, path, body=None, token=TOKEN, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.s.server_port, timeout=10)
        if token: headers["Authorization"] = "Bearer " + token
        c.request(method, path, body, headers); r = c.getresponse(); data = r.read(); c.close()
        return r.status, data, r

    def files(self):
        return sorted(p.name for p in self.root.rglob("*") if p.is_file())

    def test_round_trip_and_second_put(self):
        b = os.urandom(3_000_000); p = "/blobs/" + sha(b)
        self.assertEqual(self.call("PUT", p, b)[0], 201)
        self.assertEqual(self.call("GET", p)[1], b)
        st, data, r = self.call("HEAD", p); self.assertEqual((st, data, r.getheader("Content-Length")), (200, b"", "3000000"))
        self.assertEqual(self.call("PUT", p, b)[0], 200)
        self.assertEqual(self.files(), [sha(b)])
        self.assertEqual(self.call("DELETE", p)[0], 204)
        self.assertEqual([self.call(m, p)[0] for m in ("GET", "HEAD", "DELETE")], [404] * 3)

    def test_only_the_plane(self):
        b = b"x" * 100; p = "/blobs/" + sha(b)
        for token in (None, "wrong", ""):
            for m in ("PUT", "GET", "HEAD", "DELETE"):
                self.assertEqual(self.call(m, p, b if m == "PUT" else None, token=token)[0], 401)
        self.assertEqual(self.files(), [])
        self.assertEqual(self.call("GET", "/health", token=None)[0], 200)

    def test_nothing_wrong_or_partial_is_kept(self):
        b = b"right bytes"; p = "/blobs/" + sha(b)
        self.assertEqual(self.call("PUT", p, b"other bytes")[0], 422)
        self.assertEqual(self.call("PUT", p, b"x" * 5_000_001)[0], 413)
        with socket.create_connection(("127.0.0.1", self.s.server_port), timeout=10) as c:     # the caller dies half way
            c.sendall(f"PUT {p} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {TOKEN}\r\nContent-Length: 11\r\n\r\nright".encode())
            c.shutdown(socket.SHUT_WR); self.assertIn(b"400", c.recv(200).split(b"\r\n")[0])
        self.assertEqual(self.files(), [])
        self.assertEqual(self.call("PUT", p, b)[0], 201)

    def test_full_disk_is_507(self):
        self.s.reserve = 1 << 62; b = b"no room"
        self.assertEqual(self.call("PUT", "/blobs/" + sha(b), b)[0], 507)
        self.assertEqual(self.files(), [])

    def test_an_early_answer_arrives_while_a_big_body_is_still_being_sent(self):
        """Closing on an unread body resets the connection: the caller sees a network error, not the reason."""
        b = os.urandom(4_900_000); p = "/blobs/" + sha(b)
        self.assertEqual(self.call("PUT", p, b, token="wrong")[0], 401)
        self.assertEqual(self.call("PUT", p, b)[0], 201)
        for _ in range(5): self.assertEqual(self.call("PUT", p, b)[0], 200)
        self.s.reserve = 1 << 62
        self.assertEqual(self.call("PUT", "/blobs/" + "a" * 64, b)[0], 507)

    def test_ranges(self):
        b = bytes(range(256)) * 10; p = "/blobs/" + sha(b); self.call("PUT", p, b)
        for spec, want in (("bytes=0-9", b[:10]), ("bytes=2550-", b[2550:]), ("bytes=-5", b[-5:]), ("bytes=2555-9999", b[2555:])):
            st, data, r = self.call("GET", p, Range=spec); self.assertEqual((st, data), (206, want), spec)
            self.assertTrue(r.getheader("Content-Range").endswith("/2560"))
        self.assertEqual(self.call("GET", p, Range="bytes=2560-")[0], 416)
        self.assertEqual(self.call("GET", p, Range="bytes=0-1,4-5")[1], b)      # several ranges: the whole blob, as the RFC allows

    def test_paths_cannot_leave_the_root(self):
        for p in ("/blobs/../main.py", "/blobs/" + "a" * 63, "/blobs/" + "A" * 64, "/blobs/" + "a" * 64 + "/x", "/", "/blobs/%2e%2e"):
            self.assertEqual(self.call("GET", p)[0], 404, p)

    def test_start_refuses_a_missing_disk_and_clears_leftovers(self):
        with self.assertRaises(SystemExit): main.make_server(self.root / "not-mounted", "0" * 64, port=0)
        (self.root / ".incoming-old").write_bytes(b"half"); main.make_server(self.root, "0" * 64, port=0).server_close()
        self.assertEqual(self.files(), [])

    def test_two_writers_of_one_blob(self):
        b = os.urandom(2_000_000); p = "/blobs/" + sha(b); got = []
        t = [threading.Thread(target=lambda: got.append(self.call("PUT", p, b)[0])) for _ in range(4)]
        [x.start() for x in t]; [x.join() for x in t]
        self.assertTrue(set(got) <= {200, 201}, got); self.assertEqual(self.files(), [sha(b)]); self.assertEqual(self.call("GET", p)[1], b)


if __name__ == "__main__":
    unittest.main(verbosity=1)
