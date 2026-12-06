#!/usr/bin/env python3
"""A native turn that ends on an error says so on its object (rail 3.20.0, ticket 1259).

On 2026-12-05 hermes-obelisk failed three turns on task 1850 between 13:58 and
15:08 UTC. Its client wrote each outcome to the holder's output file as
`message.complete` with `status: "error"`, but nothing read it: the binding read
open, the registration said `rc 0, cause ok`, and the requester found out from
the container's log. A watcher beside each native holder now posts one comment
per errored turn on the object of the thread's latest delivery.

Drives the REAL registry/helpers/samcloud-rail.py with $HOME redirected and its
API pointed at a local HTTP server that records what is posted. The watcher runs
as the real `--watch-turns` subprocess beside a stand-in holder process. No
plane, no registry.

Run from repo root: python3 sandbox/test_rail_turn_failure_report.py
"""
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RAIL = Path(os.environ.get("RAIL_UNDER_TEST") or REPO / "registry/helpers/samcloud-rail.py")

PASS, FAIL = 0, 0


def check(desc, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"      \033[0;32m✓\033[0m {desc}")
    else:
        FAIL += 1
        print(f"      \033[0;31m✗\033[0m {desc}  {detail}")


POSTS = []


class Plane(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        POSTS.append({"path": self.path, "session": self.headers.get("X-Session-Id"),
                      "auth": self.headers.get("Authorization"), "body": json.loads(body)})
        self.send_response(201)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"id": 1}')

    def log_message(self, *args):
        pass


def load(home: Path, api: str):
    """Import the rail with a wake.env of our making and $HOME redirected."""
    (home / ".config/samcloud").mkdir(parents=True, exist_ok=True)
    (home / ".samcloud").mkdir(parents=True, exist_ok=True)
    (home / ".samcloud/token").write_text("sc_agent_test")
    (home / ".config/samcloud/wake.env").write_text(
        f"API={api}\nRAIL_STATE_DIR={home / '.samcloud/rail'}\n"
        "RAIL_STREAM_CMD=/bin/true\n")
    os.environ["HOME"] = str(home)
    os.environ["SAMCLOUD_WAKE_CONF"] = str(home / ".config/samcloud/wake.env")
    for k in list(os.environ):
        if k.startswith("RAIL_"):
            del os.environ[k]
    spec = importlib.util.spec_from_file_location("rail_turn_failure_test", RAIL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def event(kind, payload):
    return json.dumps({"jsonrpc": "2.0", "method": "event",
                       "params": {"type": kind, "session_id": "7ea2bea9", "payload": payload}}) + "\n"


# The 14:08 UTC terminal event, as hermes-obelisk's client wrote it (usage elided).
FAILED = {"text": "samcloud-queue-stint didn't respond in time on any of 3 attempts",
          "status": "error", "error": "Connection error.", "recoverable": True,
          "persisted_turn": {"row_ids": [32051, 32052], "complete": False, "user_row_id": 32051},
          "error_surface": {"layer": "provider", "code": "timeout", "retryable": True,
                            "provider": "samcloud-queue-stint",
                            "model": "inkling-2-mini:26b-splash-dflash2-128k"}}
DONE = {"text": "Task #1794 closed.", "status": "complete",
        "persisted_turn": {"complete": True, "user_row_id": 40, "final_assistant_row_id": 41}}


def wait(pred, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if pred():
            return True
        time.sleep(.05)
    return False


def main():
    server = HTTPServer(("127.0.0.1", 0), Plane)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory() as td:
        rail = load(Path(td), f"http://127.0.0.1:{server.server_port}/api/v1")
        key = "thread-2621"
        tdir = rail.STATE_DIR / "threads" / key
        tdir.mkdir(parents=True)

        print("  the notice")
        text = rail.turn_failure_notice(FAILED)
        check("it says there is no reply and why, in the client's own terms",
              text.startswith("**No reply on this one") and "`provider` / `timeout`" in text
              and "`samcloud-queue-stint`" in text and "Connection error." in text, text)
        check("it names the unanswered input row", "native row `32051`" in text)
        check("it says the rail retried and re-sent nothing", "retried and re-sent nothing" in text)
        check("a bare error event still renders", "unknown" in rail.turn_failure_notice({"status": "error"}))
        check("only an errored message.complete counts",
              rail._turn_failed(json.loads(event("message.complete", FAILED))) == FAILED
              and not rail._turn_failed(json.loads(event("message.complete", DONE)))
              and not rail._turn_failed(json.loads(event("status.update", {"status": "error"}))))

        print("  the delivery records its object")
        fifo = tdir / "in.fifo"
        os.mkfifo(fifo)
        reader = os.open(fifo, os.O_RDWR)          # stands in for the holder's stdin
        rail._FOOTER_OBJECT[key] = "task 1850"
        rail.deliver_stream(key, "the bare shell")
        os.close(reader)
        entry = json.loads((tdir / "in.jsonl").read_text().splitlines()[-1])
        check("in.jsonl carries the reply target", entry.get("reply") == "task 1850", entry)
        check("and _latest_reply reads it back", rail._latest_reply(tdir) == "task 1850")

        print("  the watcher, as the real subprocess beside a live holder")
        out = "out-1.jsonl"
        (tdir / out).write_text(event("message.complete", DONE))
        holder = subprocess.Popen(["sleep", "60"])
        rail._start_turn_watch(key, out, holder.pid, "conv-2621")
        time.sleep(1.5)
        check("a completed turn posts nothing", POSTS == [], POSTS)
        with open(tdir / out, "a") as f:
            half = event("message.complete", FAILED)
            f.write(half[:40])
            f.flush()
            time.sleep(1.5)
            check("half a line is not read as an event", POSTS == [], POSTS)
            f.write(half[40:])
        check("an errored turn posts one comment", wait(lambda: len(POSTS) == 1), POSTS)
        post = POSTS[0] if POSTS else {}
        check("on the latest delivery's object", post.get("path") == "/api/v1/tasks/1850/comments", post)
        check("stamped with the holder's conversation", post.get("session") == "conv-2621", post)
        check("under the seat's own token", post.get("auth") == "Bearer sc_agent_test", post)
        check("with the notice as its body", post.get("body", {}).get("body") == text)
        with open(tdir / out, "a") as f:
            f.write(event("message.complete", {**FAILED, "persisted_turn": {"user_row_id": 32060}}))
        holder.kill()
        holder.wait()
        check("a failure written just before the holder exits is still reported",
              wait(lambda: len(POSTS) == 2), POSTS)
        check("two failed turns are two different bodies",
              len(POSTS) == 2 and POSTS[0]["body"] != POSTS[1]["body"])
        time.sleep(2)
        watchers = subprocess.run(["pgrep", "-f", f"--watch-turns {key} {out}"],
                                  capture_output=True, text=True).stdout.split()
        check("the watcher ends with its holder", not watchers, watchers)

        print("  no object, no post")
        (tdir / "in.jsonl").write_text(json.dumps({"ts": 1, "chars": 3, "text": "old"}) + "\n")
        (tdir / "out-2.jsonl").write_text(event("message.complete", FAILED))
        before = len(POSTS)
        dead = subprocess.Popen(["true"])
        dead.wait()
        check("returns without posting", rail.watch_turns(key, "out-2.jsonl", dead.pid, "c", poll=.05) == 0
              and len(POSTS) == before)

    server.shutdown()
    print(f"\n  {PASS} passed, {FAIL} failed")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
