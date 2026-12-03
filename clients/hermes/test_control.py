"""control.py against a real FIFO and a real pinned process; no Hermes, no network."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid

from control import ControlError, send_control, target_paths


class ControlTest(unittest.TestCase):
    """A fake rail state dir: threads.json, the holder's output log and its FIFO.

    The pinned "client" is a sleeping process whose argv carries the plane id, as
    the rail's holder does. A reader thread plays the client's half: it reads one
    envelope from the FIFO and appends the receipt the real client would emit.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "rail"
        self.root.mkdir(mode=0o700)
        (self.root / "dispatch.lock").touch(mode=0o600)
        self.plane = str(uuid.uuid4())
        self.client = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)",
                                        "--resume", self.plane])
        self.addCleanup(self.client.wait)
        self.addCleanup(self.client.kill)
        self.target = {"plane_id": self.plane, "client_pid": self.client.pid}
        self.key = "thread-42"
        self.dir = self.root / "threads" / self.key
        self.dir.mkdir(parents=True)
        os.mkfifo(self.dir / "in.fifo")
        self.out = self.dir / "out-1.jsonl"
        self.write_registry()
        self.write_ready({"explicit_steer": True, "steer_envelope_version": 1})
        self.received = []

    def write_registry(self, **change):
        row = dict(dict(holder="stream", state="open", sid=self.plane, pid=self.client.pid,
                        out="out-1.jsonl"), **change)
        (self.root / "threads.json").write_text(json.dumps({self.key: row}))

    def write_ready(self, capabilities):
        self.out.write_text(json.dumps({"type": "ready", "plane_id": self.plane,
                                        "client_pid": self.client.pid,
                                        "capabilities": capabilities}) + "\n")

    def serve_once(self, receipt_type="control.accepted"):
        def read():
            with open(self.dir / "in.fifo") as fifo:
                frame = json.loads(fifo.readline())
            self.received.append(frame)
            with open(self.out, "a") as out:
                out.write(json.dumps({"type": receipt_type, "control_id": frame["control_id"],
                                      "requested_action": "steer", "native_status": "queued"}) + "\n")
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        return reader

    def test_check_only_proves_the_pinned_live_client(self):
        directory, output = target_paths(self.root, self.key, self.target)
        self.assertEqual((directory, output), (self.dir, self.out))

    def test_refuses_a_client_that_does_not_advertise_steering(self):
        self.write_ready({})
        with self.assertRaisesRegex(ControlError, "advertise"):
            target_paths(self.root, self.key, self.target)

    def test_refuses_when_the_binding_names_another_holder(self):
        self.write_registry(pid=self.client.pid + 1)
        with self.assertRaisesRegex(ControlError, "live binding"):
            target_paths(self.root, self.key, self.target)
        self.write_registry(state="closed")
        with self.assertRaisesRegex(ControlError, "live binding"):
            target_paths(self.root, self.key, self.target)

    def test_refuses_a_dead_client(self):
        self.client.kill()
        self.client.wait()
        with self.assertRaisesRegex(ControlError, "not confirmed alive"):
            target_paths(self.root, self.key, self.target)

    def test_refuses_shared_rail_state(self):
        self.root.chmod(0o755)
        with self.assertRaisesRegex(ControlError, "private"):
            send_control(self.root, self.key, self.target, "c-1", "hello", wait_seconds=0)

    def test_send_writes_one_envelope_and_audits_before_and_after(self):
        reader = self.serve_once()
        receipt = send_control(self.root, self.key, self.target, "c-1", "read the review", wait_seconds=5)
        reader.join(5)
        self.assertEqual(receipt["type"], "control.accepted")
        frame, = self.received
        self.assertEqual(frame, {"type": "steer", "target": self.target, "control_id": "c-1",
                                 "message": {"role": "user", "content": "read the review"}})
        phases = [json.loads(line)["phase"] for line in (self.dir / "controls.jsonl").read_text().splitlines()]
        self.assertEqual(phases, ["prepared", "outcome"])

    def test_rerunning_a_control_id_never_sends_again(self):
        self.serve_once()  # one reader only: a second write would have no reader
        send_control(self.root, self.key, self.target, "c-1", "read the review", wait_seconds=5)
        again = send_control(self.root, self.key, self.target, "c-1", "read the review", wait_seconds=0)
        self.assertTrue(again["cached"])
        self.assertEqual(again["type"], "control.accepted")
        self.assertEqual(len(self.received), 1)
        with self.assertRaisesRegex(ControlError, "already bound"):
            send_control(self.root, self.key, self.target, "c-1", "another text", wait_seconds=0)

    def test_invalid_envelope_is_refused_before_any_state_is_touched(self):
        with self.assertRaises(Exception):
            send_control(self.root, self.key, self.target, "bad id", "hello", wait_seconds=0)
        self.assertFalse((self.dir / "controls.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
