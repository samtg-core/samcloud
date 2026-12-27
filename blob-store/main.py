#!/usr/bin/env python3
"""blob-store: keeps large plane files on a big disk, by content hash. Design: samcloud doc 1486.

The plane is its only caller. It knows nothing about names, owners or permissions: the plane checks those
and asks for bytes by sha256. Standard library only.

    PUT    /blobs/<sha256>   body with Content-Length -> 201 stored, 200 already there, 422 the bytes don't match
    GET    /blobs/<sha256>   the bytes; honours one Range (video seeking)      HEAD  the same, no body
    DELETE /blobs/<sha256>   204, or 404
    GET    /health           no token: {"ok", "free_bytes"}

Settings (environment): BLOB_ROOT; BLOB_TOKEN_SHA256, the sha256 of the bearer the plane sends, so the secret
itself is never kept here; BLOB_BIND (127.0.0.1), BLOB_PORT (3320), BLOB_MAX_BYTES (20 GiB),
BLOB_RESERVE_BYTES (200 GiB: a write that would leave less free is refused with 507).
"""
import hashlib, hmac, json, os, re, shutil, sys, tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CHUNK = 1 << 20
DRAIN = 64 << 20
SHA = re.compile(r"/blobs/([0-9a-f]{64})")
RANGE = re.compile(r"bytes=(\d*)-(\d*)")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    unread = 0                                       # body bytes still on the wire when an answer is sent
    timeout = 120                                    # a silent peer doesn't hold a thread for ever

    def log_message(self, fmt, *args):               # method, path, status: never a header
        sys.stderr.write("%s %s\n" % (self.command, fmt % args))

    def reply(self, code, body=None, headers=()):
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(code)
        if code != 204:
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Type", "application/json")
        for k, v in headers:
            self.send_header(k, v)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)
        if self.unread:
            self.drain()

    def drain(self):
        """Read off a body answered early. Closing on unread bytes resets the connection, and the caller then sees
        a network error where the reason was. Bounded: for a big blob the plane asks HEAD first."""
        self.wfile.flush()
        self.connection.settimeout(5)
        left, self.unread = min(self.unread, DRAIN), 0
        try:
            while left > 0:
                part = self.rfile.read1(min(CHUNK, left))
                if not part:
                    return
                left -= len(part)
        except OSError:
            pass

    def blob(self):
        """The blob's path, or None after answering 401 or 404."""
        length = self.headers.get("Content-Length", "")
        self.unread = int(length) if length.isdigit() else 0
        kind, _, token = self.headers.get("Authorization", "").partition(" ")
        given = hashlib.sha256(token.strip().encode()).hexdigest()
        if kind.lower() != "bearer" or not hmac.compare_digest(given, self.server.token_sha256):
            self.close_connection = True
            return self.reply(401, {"detail": "the plane's token is needed"})
        m = SHA.fullmatch(self.path)
        if not m:
            self.close_connection = True
            return self.reply(404, {"detail": "no such path"})
        self.sha = m[1]
        return self.server.root / self.sha[:2] / self.sha

    def do_PUT(self):
        path = self.blob()
        if not path:
            return
        self.close_connection = True                 # until the whole body has been read
        length = self.headers.get("Content-Length", "")
        if not length.isdigit():
            return self.reply(411, {"detail": "Content-Length is needed"})
        size = int(length)
        if path.exists():
            return self.reply(200, {"sha256": self.sha, "bytes": path.stat().st_size, "stored": False})
        if size > self.server.max_bytes:
            return self.reply(413, {"detail": f"over the {self.server.max_bytes} byte limit"})
        if shutil.disk_usage(self.server.root).free - size < self.server.reserve:
            return self.reply(507, {"detail": "not enough room left on the disk"})
        code, body = self.receive(path, size)        # anything half-written is gone before the caller hears
        self.close_connection = code != 201
        self.reply(code, body)

    def receive(self, path, size):
        fd, tmp = tempfile.mkstemp(dir=self.server.root, prefix=".incoming-")
        try:
            digest, left = hashlib.sha256(), size
            with os.fdopen(fd, "wb") as out:
                while left:
                    part = self.rfile.read(min(CHUNK, left))
                    self.unread -= len(part)
                    if not part:
                        self.unread = 0
                        return 400, {"detail": f"the body ended {left} bytes early"}
                    digest.update(part)
                    out.write(part)
                    left -= len(part)
                out.flush()
                os.fsync(out.fileno())
            if digest.hexdigest() != self.sha:
                return 422, {"detail": "the bytes don't match the sha256 in the path"}
            path.parent.mkdir(exist_ok=True)
            os.replace(tmp, path)                    # whole or not there, never partial
            return 201, {"sha256": self.sha, "bytes": size, "stored": True}
        finally:
            Path(tmp).unlink(missing_ok=True)

    def do_GET(self):
        if self.path == "/health":
            try:
                free = shutil.disk_usage(self.server.root).free
            except OSError:
                return self.reply(503, {"ok": False, "detail": "the disk isn't there"})
            return self.reply(200, {"ok": True, "free_bytes": free})
        path = self.blob()
        if not path:
            return
        try:
            f = open(path, "rb")
        except FileNotFoundError:
            return self.reply(404, {"detail": "no such blob"})
        with f:
            size = os.fstat(f.fileno()).st_size
            start, end, code = 0, size - 1, 200
            m = RANGE.fullmatch(self.headers.get("Range", "").strip())
            if m and (m[1] or m[2]):
                if m[1]:
                    start, end = int(m[1]), min(int(m[2]) if m[2] else size - 1, size - 1)
                else:
                    start = max(size - int(m[2]), 0)
                if start > end:
                    return self.reply(416, {"detail": "range outside the blob"}, [("Content-Range", f"bytes */{size}")])
                code = 206
            self.send_response(code)
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Accept-Ranges", "bytes")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            f.seek(start)
            left = end - start + 1
            while left:
                part = f.read(min(CHUNK, left))
                if not part:                         # shorter than promised: cut the connection, don't pad
                    self.close_connection = True
                    return
                self.wfile.write(part)
                left -= len(part)

    do_HEAD = do_GET

    def do_DELETE(self):
        path = self.blob()
        if not path:
            return
        try:
            path.unlink()
        except FileNotFoundError:
            return self.reply(404, {"detail": "no such blob"})
        self.reply(204)


def make_server(root, token_sha256, bind="127.0.0.1", port=3320, max_bytes=20 << 30, reserve=200 << 30):
    root = Path(root)
    if not root.is_dir():                            # an unmounted disk must not become a folder on the system one
        raise SystemExit(f"BLOB_ROOT {root} isn't a directory: is the disk mounted?")
    if not re.fullmatch("[0-9a-f]{64}", token_sha256):
        raise SystemExit("BLOB_TOKEN_SHA256 must be 64 hex characters")
    for stale in root.glob(".incoming-*"):           # left by a crash or a power cut
        stale.unlink(missing_ok=True)
    server = ThreadingHTTPServer((bind, port), Handler)
    server.root, server.token_sha256, server.max_bytes, server.reserve = root, token_sha256, max_bytes, reserve
    return server


if __name__ == "__main__":
    e = os.environ
    make_server(e["BLOB_ROOT"], e["BLOB_TOKEN_SHA256"], e.get("BLOB_BIND", "127.0.0.1"), int(e.get("BLOB_PORT", "3320")),
                int(e.get("BLOB_MAX_BYTES", str(20 << 30))), int(e.get("BLOB_RESERVE_BYTES", str(200 << 30)))).serve_forever()
