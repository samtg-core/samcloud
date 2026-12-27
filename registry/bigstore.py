"""Large files on a bigger disk (doc 1486): the plane's side of blob-store/.

An upload lands on the server's volume as it always has. `move_pass` then copies large blobs to the store,
has them checked there by sha256, marks their rows `store = 'big'`, and only then removes the server's copy.
So an upload never waits on the store, and never fails because it is away. Reads look at the server's volume
first; a blob that isn't there and is marked is streamed from the store.

Off unless REGISTRY_BIG_URL is set. REGISTRY_BIG_TOKEN_FILE holds the bearer the store expects.
REGISTRY_BIG_MIN_MB (50) is the size from which a blob moves. REGISTRY_BIG_GROUPS names, comma-separated, the
groups whose files may leave the server; none by default, because a moved file has only the store's own disk
behind it. A blob used by files in several groups moves only when every one of them is named.
"""
import os
from pathlib import Path

import httpx

import db

CHUNK = 1 << 20
TIMEOUT = httpx.Timeout(60, connect=5)


class Unavailable(Exception):
    """The store can't be reached, or refused. Nothing was changed."""


class BigStore:
    def __init__(self, url="", token="", min_bytes=50 << 20, groups=(), transport=None):
        self.url, self.token = url.rstrip("/"), token
        self.min_bytes, self.groups = min_bytes, frozenset(groups)
        self._transport = transport

    @classmethod
    def from_env(cls, env=os.environ):
        url, token = env.get("REGISTRY_BIG_URL", ""), ""
        if url:
            token = Path(env["REGISTRY_BIG_TOKEN_FILE"]).read_text().strip()
        return cls(url, token, int(env.get("REGISTRY_BIG_MIN_MB", "50")) << 20,
                   [g.strip() for g in env.get("REGISTRY_BIG_GROUPS", "").split(",") if g.strip()])

    @property
    def on(self) -> bool:
        return bool(self.url)

    def _client(self):
        return httpx.Client(timeout=TIMEOUT, transport=self._transport,
                            headers={"Authorization": f"Bearer {self.token}"})

    def _path(self, sha):
        return f"{self.url}/blobs/{sha}"

    def size(self, sha):
        """The stored blob's size, or None when the store hasn't got it."""
        try:
            with self._client() as c:
                r = c.head(self._path(sha))
        except httpx.HTTPError as e:
            raise Unavailable(type(e).__name__) from e
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise Unavailable(f"HTTP {r.status_code}")
        return int(r.headers["Content-Length"])

    def put(self, sha, path: Path):
        """Store a file. The store checks the bytes against the sha256 before it keeps them."""
        size = path.stat().st_size
        have = self.size(sha)                        # asked first: a big body isn't sent for nothing
        if have is None:
            def body():
                with open(path, "rb") as f:
                    while part := f.read(CHUNK):
                        yield part
            try:
                with self._client() as c:
                    r = c.put(self._path(sha), content=body(), headers={"Content-Length": str(size)})
            except httpx.HTTPError as e:
                raise Unavailable(type(e).__name__) from e
            if r.status_code not in (200, 201):
                raise Unavailable(f"HTTP {r.status_code}")
            have = self.size(sha)
        if have != size:
            raise Unavailable(f"the store holds {have} bytes, not {size}")

    def open(self, sha, range_header=None):
        """(status, headers, chunks) for a stored blob. The answer is known before the first byte is sent on."""
        c = self._client()
        try:
            r = c.send(c.build_request("GET", self._path(sha), headers={"Range": range_header} if range_header else {}), stream=True)
        except httpx.HTTPError as e:
            c.close()
            raise Unavailable(type(e).__name__) from e
        if r.status_code not in (200, 206, 404, 416):
            r.close(); c.close()
            raise Unavailable(f"HTTP {r.status_code}")

        def chunks():
            try:
                yield from r.iter_raw(CHUNK)
            finally:
                r.close(); c.close()
        return r.status_code, {k: r.headers[k] for k in ("Content-Length", "Content-Range") if k in r.headers}, chunks()

    def delete(self, sha):
        try:
            with self._client() as c:
                r = c.delete(self._path(sha))
        except httpx.HTTPError as e:
            raise Unavailable(type(e).__name__) from e
        if r.status_code not in (204, 404):
            raise Unavailable(f"HTTP {r.status_code}")


def holds(sha) -> bool:
    """Whether any file row says the store has this blob."""
    return bool(db.query_one("SELECT 1 FROM files WHERE sha256 = ? AND store = 'big'", (sha,)))


def move_pass(big: BigStore, blobs, limit=20) -> dict:
    """Move up to `limit` large blobs, largest first. Stops at the first failure: the store is probably away."""
    out = {"moved": 0, "bytes": 0, "error": None}
    if not big.on or not big.groups:
        return out
    marks = ",".join("?" * len(big.groups))
    rows = db.query(
        f"SELECT sha256, MAX(bytes) AS bytes FROM files GROUP BY sha256 "
        f"HAVING MAX(bytes) >= ? AND SUM(CASE WHEN group_scope IN ({marks}) THEN 0 ELSE 1 END) = 0 ORDER BY 2 DESC",
        (big.min_bytes, *big.groups))
    for row in rows:
        if out["moved"] >= limit:
            break
        sha = row["sha256"]
        path = blobs.path(sha)
        if not path.exists():
            continue                                 # already moved
        try:
            big.put(sha, path)
        except (Unavailable, OSError) as e:
            out["error"] = f"{type(e).__name__}: {e}"
            break
        if not db.execute_count("UPDATE files SET store = 'big' WHERE sha256 = ?", (sha,)):
            try:                                     # its last file was deleted while it was being copied
                big.delete(sha)
            except Unavailable:
                pass
            continue
        blobs.delete(sha)
        out["moved"] += 1
        out["bytes"] += row["bytes"]
    return out
