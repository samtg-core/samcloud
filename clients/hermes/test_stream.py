"""Real stream-client subprocesses; fake native transport, no network/inference."""
import json
import os
from pathlib import Path
import fcntl
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid

from binding import Binding
from native import ProtocolError
from stream import message_text
from test_queue_release import FakeQueue, make_store, stint_row


FAKE = r'''
import json, os, sys, threading
open(os.path.join(os.environ["HERMES_HOME"], "native.pid"), "w").write(str(os.getpid()))
def send(**frame):
    print(json.dumps(dict(jsonrpc="2.0", **frame)), flush=True)
for line in sys.stdin:
    req=json.loads(line)
    method,p=req["method"],req["params"]
    if method == "session.create":
        stored="native-first"
        result={"session_id":"live","stored_session_id":stored}
    elif method == "session.resume":
        if p.get("omit_messages") is not True:
            send(id=req["id"], error={"code":-32602,"message":"unexpected transcript request"})
            continue
        stored=p["session_id"]
        if stored == "missing-native-draft":
            send(id=req["id"],error={"code":4007})
            continue
        result={"session_id":"resumed","session_key":stored}
    elif method == "session.steer":
        open(os.path.join(os.environ["HERMES_HOME"], "steers.log"), "a").write(p["text"] + "\n")
        if p["text"] == "refused":
            send(id=req["id"],error={"code":4002})
            continue
        if p["text"] == "internal":
            send(id=req["id"],error={"code":-32000})
            continue
        result={"status":"queued","session_id":p["session_id"]}
    else:
        text=p["text"]
        if text == "exit": sys.exit(1)
        if text == "malformed":
            print("not json",flush=True)
            continue
        path=os.path.join(os.environ["HERMES_HOME"],".samcloud-client","conversations",os.environ["SAMCLOUD_SESSION_ID"]+".json")
        result={"status":"queued" if text == "busy" else "streaming", "user_row_id":41,
                "target":p["session_id"],"queued":p["queued"],"stored":stored,
                "map_before_input":json.load(open(path))["stored_id"],
                "stamp":os.environ["SAMCLOUD_SESSION_ID"],
                "client_pid":int(os.environ["SAMCLOUD_CLIENT_PID"])}
        # Terminal may precede the prompt.submit response; the client must not lose it.
        if text in ("complete","error","interrupted","unknown", "wrong-turn", "partial", "no-receipt"):
            status="complete" if text in ("wrong-turn","partial","no-receipt") else text
            persisted={"user_row_id":999 if text == "wrong-turn" else 41,
                       "complete":text != "partial", "final_assistant_row_id":42}
            payload={"status":status}
            if text != "no-receipt": payload["persisted_turn"]=persisted
            send(method="event",params={"type":"message.complete","session_id":p["session_id"],
                                         "payload":payload})
    send(id=req["id"],result=result)
    if method == "prompt.submit" and p["text"] == "die-later":
        threading.Timer(.15, lambda: os._exit(1)).start()
'''


class StreamTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sid = str(uuid.uuid4())
        self.home = self.tmp.name
        # The queue service, probed at the moment each release arrives.
        self.queue = FakeQueue(probe=self.probe)
        self.addCleanup(self.queue.close)

    def probe(self):
        lock = Path(self.home).resolve() / ".samcloud-client" / "conversations" / (self.sid + ".lock")
        with open(lock, "a") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                held = False
            except BlockingIOError:
                held = True
        try:
            os.kill(int((Path(self.home) / "native.pid").read_text()), 0)
            alive = True
        except (OSError, ValueError):
            alive = False
        return {"lock_held": held, "child_alive": alive}

    def keys(self):
        return [r["body"]["grant_keys"] for r in self.queue.requests]

    def launch(self, *, resume=False, oneshot=False, inherited=None, release=False):
        env = dict(os.environ, SAMCLOUD_QUEUE_API_KEY="seat-key",
                   SAMCLOUD_QUEUE_BASE_URL=self.queue.url + "/v1")
        env.pop("SAMCLOUD_SESSION_ID", None)
        if inherited:
            env["SAMCLOUD_SESSION_ID"] = inherited
        mode = "--release" if release else "--resume" if resume else "--session-id"
        command = [sys.executable, str(Path(__file__).with_name("stream.py")),
                   "--home", self.home, mode, self.sid]
        if oneshot:
            command.append("--oneshot")
        command += ["--", sys.executable, "-u", "-c", FAKE]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, env=env)
        frames = queue.Queue()
        def read():
            for line in process.stdout:
                frames.put(json.loads(line))
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        def cleanup():
            if process.poll() is None:
                process.terminate()
                process.wait(12)
            reader.join(2)
            for stream in (process.stdin, process.stdout, process.stderr):
                stream.close()
        self.addCleanup(cleanup)
        return process, frames

    def send(self, process, text):
        process.stdin.write(json.dumps({"type":"user", "message":{"role":"user","content":text}})+"\n")
        process.stdin.flush()

    def test_mapping_before_acceptance_exact_resume_and_stamp(self):
        first, frames = self.launch()
        self.assertEqual(frames.get(timeout=5)["type"], "ready")
        self.send(first, "busy")
        received = frames.get(timeout=5)
        self.assertEqual(received["type"], "accepted")
        receipt = received["receipt"]
        self.assertEqual(receipt["status"], "queued")
        self.assertEqual(receipt["map_before_input"], "native-first")
        self.assertEqual(receipt["stamp"], self.sid)
        self.assertEqual(receipt["client_pid"], first.pid)
        self.assertTrue(receipt["queued"])
        self.assertTrue(frames.empty())  # No fake answer or completed-work record.
        first.terminate()
        self.assertEqual(first.wait(12), 0)
        second, frames = self.launch(resume=True)
        self.assertEqual(frames.get(timeout=5)["stored_id"], "native-first")
        self.send(second, "continue")
        receipt = frames.get(timeout=5)["receipt"]
        self.assertEqual(receipt["target"], "resumed")
        self.assertEqual(receipt["stored"], "native-first")

    def test_native_missing_draft_refused_not_recreated(self):
        with Binding(self.home, self.sid, resume=False) as binding:
            binding.save("missing-native-draft")
        process, frames = self.launch(resume=True)
        self.assertEqual(process.wait(5), 1)
        self.assertTrue(frames.empty())
        with Binding(self.home, self.sid, resume=True) as binding:
            self.assertEqual(binding.stored_id, "missing-native-draft")

    def test_wrong_inherited_conversation_refused(self):
        process, frames = self.launch(inherited=str(uuid.uuid4()))
        self.assertEqual(process.wait(5), 1)
        self.assertTrue(frames.empty())
        self.assertFalse(list(Path(self.home).rglob("*.json")))

    def test_quiet_input_does_not_hide_dead_runtime(self):
        process, frames = self.launch()
        frames.get(timeout=5)
        self.send(process, "die-later")
        self.assertEqual(frames.get(timeout=5)["type"], "accepted")
        self.assertEqual(process.wait(5), 1)
        self.assertTrue(frames.empty())

    def test_malformed_response_not_accepted(self):
        process, frames = self.launch()
        frames.get(timeout=5)
        self.send(process, "malformed")
        self.assertEqual(process.wait(5), 1)
        self.assertTrue(frames.empty())

    def test_multiple_inputs_in_one_os_read(self):
        process, frames = self.launch()
        frames.get(timeout=5)
        body = lambda s: json.dumps({"type":"user","message":{"role":"user","content":s}})+"\n"
        process.stdin.write(body("first") + body("busy"))
        process.stdin.flush()
        self.assertEqual(frames.get(timeout=5)["receipt"]["status"], "streaming")
        self.assertEqual(frames.get(timeout=5)["receipt"]["status"], "queued")

    def test_oneshot_uses_terminal_status_not_acceptance(self):
        for status, expected in (("complete",0),("error",1),("interrupted",1),("unknown",1)):
            with self.subTest(status=status):
                self.sid = str(uuid.uuid4())
                process, frames = self.launch(oneshot=True)
                frames.get(timeout=5)
                process.stdin.write(status)
                process.stdin.close()
                self.assertEqual(process.wait(5), expected)

    def test_partial_envelope_and_context_only_request_refused(self):
        for data in ('{"type":', json.dumps({"type":"user","message":{"role":"user","content":"fact"},"infer":False})+"\n"):
            with self.subTest(data=data):
                self.sid = str(uuid.uuid4())
                process, frames = self.launch()
                frames.get(timeout=5)
                process.stdin.write(data)
                process.stdin.close()
                self.assertEqual(process.wait(5), 1)
                self.assertTrue(frames.empty())

    def test_oneshot_rejects_unowned_or_partial_terminal_receipt(self):
        for text in ("wrong-turn", "partial", "no-receipt", "busy"):
            with self.subTest(text=text):
                self.sid = str(uuid.uuid4())
                process, frames = self.launch(oneshot=True)
                frames.get(timeout=5)
                process.stdin.write(text)
                process.stdin.close()
                self.assertEqual(process.wait(5), 1)

    def test_exit_hands_stints_back_once_child_is_gone_under_the_lock(self):
        process, frames = self.launch()
        self.assertEqual(frames.get(timeout=5)["type"], "ready")
        make_store(self.home, [stint_row(self.home, "native-first", "mine"),
                               stint_row(self.home, "native-other", "sibling")])
        self.send(process, "busy")
        frames.get(timeout=5)
        self.assertEqual(self.queue.requests, [])  # nothing while the client lives
        process.stdin.close()
        self.assertEqual(process.wait(12), 0)
        request, = self.queue.requests
        self.assertEqual((request["body"], request["auth"], request["lock_held"], request["child_alive"]),
                         ({"grant_keys": ["mine"]}, "Bearer seat-key", True, False))

    def test_dead_runtime_and_failed_release_keep_the_clients_own_exit(self):
        make_store(self.home, [stint_row(self.home, "native-first", "mine")])
        process, frames = self.launch()
        frames.get(timeout=5)
        self.send(process, "exit")
        self.assertEqual(process.wait(12), 1)
        self.assertEqual(self.keys(), [["mine"]])
        self.assertFalse(self.queue.requests[0]["child_alive"])
        self.queue.status = 500
        self.sid = str(uuid.uuid4())
        process, frames = self.launch()
        frames.get(timeout=5)
        process.stdin.close()
        self.assertEqual(process.wait(12), 0)
        self.assertIn("not handed back", process.stderr.read())
        self.assertEqual(len(self.queue.requests), 2)

    def test_release_mode_runs_for_a_dead_client_only(self):
        make_store(self.home, [stint_row(self.home, "native-first", "mine")])
        unmapped, _ = self.launch(release=True)
        self.assertEqual(unmapped.wait(12), 0)
        self.assertEqual(self.queue.requests, [])  # no mapping: no native turn, no stint
        live, frames = self.launch()
        frames.get(timeout=5)
        refused, _ = self.launch(release=True)
        self.assertEqual(refused.wait(12), 3)
        self.assertEqual(self.queue.requests, [])
        live.stdin.close()
        self.assertEqual(live.wait(12), 0)
        again, _ = self.launch(release=True)
        self.assertEqual(again.wait(12), 0)
        self.assertEqual(self.keys(), [["mine"], ["mine"]])  # repeating is harmless at the service
        self.assertTrue(all(r["lock_held"] for r in self.queue.requests))

    def steer(self, process, control_id, text, *, target=None, **extra):
        frame = {"type": "steer", "control_id": control_id,
                 "target": target or {"plane_id": self.sid, "client_pid": process.pid},
                 "message": {"role": "user", "content": text}, **extra}
        process.stdin.write(json.dumps(frame) + "\n")
        process.stdin.flush()

    def steers(self):
        path = Path(self.home) / "steers.log"
        return path.read_text().splitlines() if path.exists() else []

    def test_ready_advertises_pinned_steering(self):
        process, frames = self.launch()
        ready = frames.get(timeout=5)
        self.assertEqual((ready["client_pid"], ready["capabilities"]),
                         (process.pid, {"explicit_steer": True, "steer_envelope_version": 1}))

    def test_steer_is_a_correction_not_a_prompt(self):
        process, frames = self.launch()
        frames.get(timeout=5)
        self.steer(process, "c-1", "read the review first")
        receipt = frames.get(timeout=5)
        self.assertEqual(receipt, {"type": "control.accepted", "control_id": "c-1",
                                   "requested_action": "steer", "native_status": "queued"})
        self.assertEqual(self.steers(), ["read the review first"])
        # The holder keeps taking ordinary input; the steer never became a prompt.
        self.send(process, "busy")
        self.assertEqual(frames.get(timeout=5)["type"], "accepted")
        self.assertTrue(frames.empty())

    def test_repeated_control_id_is_one_rpc(self):
        process, frames = self.launch()
        frames.get(timeout=5)
        self.steer(process, "c-1", "first")
        frames.get(timeout=5)
        self.steer(process, "c-1", "first")
        self.assertTrue(frames.get(timeout=5)["duplicate"])
        self.steer(process, "c-1", "different text")
        self.assertEqual(frames.get(timeout=5)["reason"], "id_conflict")
        self.assertEqual(self.steers(), ["first"])

    def test_wrong_target_or_envelope_is_refused_without_an_rpc(self):
        process, frames = self.launch()
        frames.get(timeout=5)
        self.steer(process, "c-1", "hello", target={"plane_id": self.sid, "client_pid": 1})
        self.assertEqual(frames.get(timeout=5)["reason"], "wrong_target")
        self.steer(process, "c-2", "hello", target={"plane_id": str(uuid.uuid4()),
                                                    "client_pid": process.pid})
        self.assertEqual(frames.get(timeout=5)["reason"], "wrong_target")
        self.steer(process, "c-3", "hello", extra_key=True)
        self.assertEqual(frames.get(timeout=5)["reason"], "invalid_envelope")
        self.steer(process, "bad id with spaces", "hello")
        self.assertEqual(frames.get(timeout=5)["reason"], "invalid_envelope")
        self.assertEqual(self.steers(), [])
        self.send(process, "busy")  # still serving
        self.assertEqual(frames.get(timeout=5)["type"], "accepted")

    def test_native_refusal_is_definitive_and_an_internal_error_is_unknown(self):
        process, frames = self.launch()
        frames.get(timeout=5)
        self.steer(process, "c-1", "refused")
        refused = frames.get(timeout=5)
        self.assertEqual((refused["type"], refused["error_code"]), ("control.rejected", 4002))
        self.steer(process, "c-2", "internal")
        unknown = frames.get(timeout=5)
        self.assertEqual((unknown["type"], unknown["error_code"]), ("control.unknown", -32000))

    def test_no_coercion_of_wrong_envelope(self):
        for frame in (None, [], {"type":"assistant","message":{"role":"user","content":"hi"}},
                      {"type":"user","message":{"role":"user","content":[]}}):
            with self.subTest(frame=frame), self.assertRaises(ProtocolError):
                message_text(frame)


if __name__ == "__main__":
    unittest.main()
