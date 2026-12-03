#!/usr/bin/env python3
"""Experimental local streaming client. No Samcloud API, auto-post or retry.

    stream.py --home PROFILE --session-id UUID -- GATEWAY ARG ...
    stream.py --home PROFILE --resume UUID -- GATEWAY ARG ...
    stream.py --home PROFILE --release UUID -- GATEWAY ARG ...

stdin: the rail's user/message/content JSONL. stdout: native events plus local
ready/accepted records. A ready record proves the mapping, accepted proves RPC
acceptance, and neither proves a reply. --oneshot accepts plain text through EOF
and waits for the native terminal event. Streaming EOF closes this client and
its child; it does not mean work finished. No production rail selects this yet.

When the Hermes child is gone, its conversation's model-service queue stints
are handed back (yielded, never released or cancelled; queue_release.py),
under this conversation's writer lock. --release does only that, for a client
that died without doing it itself. The exit is the trigger; there is no timer.
"""
import argparse
import hashlib
import json
import os
import queue
import re
import select
import shlex
import signal
import sys
import threading

from binding import Binding, BindingError
from native import Conversation, Gateway, ProtocolError, RpcError
import queue_release


def message_text(frame):
    if (not isinstance(frame, dict) or set(frame) != {"type", "message"}
            or frame["type"] != "user" or not isinstance(frame["message"], dict)
            or set(frame["message"]) != {"role", "content"}
            or frame["message"]["role"] != "user"
            or not isinstance(frame["message"]["content"], str)
            or not frame["message"]["content"].strip()):
        raise ProtocolError("Expected a user/message/content input envelope")
    return frame["message"]["content"]


def steer_input(frame):
    """Explicit operator envelope; peer text inside a user frame stays text."""
    if (not isinstance(frame, dict) or set(frame) != {"type", "control_id", "target", "message"}
            or frame.get("type") != "steer"
            or not isinstance(frame.get("control_id"), str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", frame["control_id"])):
        raise ProtocolError("Expected an explicit steer control envelope")
    target = frame["target"]
    if (not isinstance(target, dict) or set(target) != {"plane_id", "client_pid"}
            or not isinstance(target["plane_id"], str)
            or type(target["client_pid"]) is not int or target["client_pid"] <= 0):
        raise ProtocolError("A pinned conversation and client PID are required")
    text = message_text({"type": "user", "message": frame["message"]})
    return frame["control_id"], target, text


def handle_steer(frame, conversation, emit, receipts, *, target):
    """One RPC per control ID for this holder; errors never trigger prompt replay.

    Keep only hashes and outcome metadata in the receipt cache. A caller must
    retain its control ID across an ambiguous acknowledgement on this holder.
    This cache makes no claim about idempotency across holder restarts.
    """
    try:
        control_id, requested_target, text = steer_input(frame)
    except ProtocolError:
        emit({"type": "control.rejected", "reason": "invalid_envelope"})
        return
    if requested_target != target:
        emit({"type": "control.rejected", "control_id": control_id,
              "reason": "wrong_target"})
        return
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if control_id in receipts:
        prior_digest, receipt = receipts[control_id]
        if prior_digest != digest:
            emit({"type": "control.rejected", "control_id": control_id,
                  "reason": "id_conflict"})
        else:
            emit(dict(receipt, duplicate=True))
        return
    receipt = {"control_id": control_id, "requested_action": "steer"}
    try:
        result = conversation.steer(text)
        status = result["status"]
        receipt.update(type="control.accepted" if status == "queued" else "control.rejected",
                       native_status=status)
    except RpcError as error:
        code = error.error.get("code")
        # Known pre-action refusals. Internal errors may follow acceptance.
        definitive = type(code) is int and code in (4002, 4007, 4010, -32600, -32601, -32602)
        receipt.update(type="control.rejected" if definitive else "control.unknown",
                       reason="native_rpc_error")
        if type(code) is int:
            receipt["error_code"] = code
    except Exception as error:
        receipt.update(type="control.unknown", reason=type(error).__name__)
    receipts[control_id] = digest, receipt
    emit(receipt)


def input_lines(fd, gateway):
    """Do not hide runtime death behind a blocking readline on a quiet FIFO."""
    pending = b""
    while True:
        gateway.check_health()
        readable, _, _ = select.select([fd], [], [], .2)
        if not readable:
            continue
        chunk = os.read(fd, 65536)
        if not chunk:
            if pending:
                raise ProtocolError("Incomplete input envelope at EOF")
            return
        pending += chunk
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            yield line.decode("utf-8")


def release_stints(home, stored_id):
    """Hand back this conversation's queue stints; the caller holds its lock.

    Runs once its Hermes process is known to be gone. Failure is reported,
    never raised: it cannot change how the client ended. An unreleased stint
    stays held until the conversation's next turn ends it."""
    if not stored_id:
        return 0
    try:
        queue_release.yield_stints(home, stored_id)
    except Exception as error:
        print(f"Queue stints not handed back ({type(error).__name__}: {error})",
              file=sys.stderr, flush=True)
        return 1
    return 0


def release(args):
    """The client for this conversation died: release in its place.

    The writer lock is the proof that no client holds the conversation. A
    live one keeps it, so this refuses rather than yielding a working turn."""
    try:
        with Binding(args.home, args.release, resume=True) as binding:
            return release_stints(binding.home, binding.stored_id)
    except BlockingIOError:
        print("Conversation is held by a running client; nothing released", file=sys.stderr)
        return 3
    except BindingError:
        # No saved mapping: no native turn ran, so no stint exists.
        return 0


def run(args):
    plane_id = args.resume or args.session_id
    inherited = os.environ.get("SAMCLOUD_SESSION_ID")
    if inherited and inherited != plane_id:
        raise ValueError("Launch conversation differs from SAMCLOUD_SESSION_ID")
    if args.gateway_command and args.command:
        raise ValueError("Choose --gateway-command or an argv after --, not both")
    command = shlex.split(args.gateway_command) if args.gateway_command else (
        args.command[1:] if args.command[:1] == ["--"] else args.command)
    if not command:
        raise ValueError("An explicit native gateway argv is required")
    os.environ["SAMCLOUD_SESSION_ID"] = plane_id
    # A Hermes tool has its own terminal server parent; $PPID is not necessarily
    # this client. The rail's wrap-up names this exact process for shutdown.
    os.environ["SAMCLOUD_CLIENT_PID"] = str(os.getpid())
    output_lock = threading.Lock()
    terminal = queue.Queue()

    def emit(frame):
        with output_lock:
            print(json.dumps(frame, ensure_ascii=False), flush=True)

    def on_event(frame):
        emit(frame)
        params = frame.get("params")
        if (args.oneshot and frame.get("method") == "event" and isinstance(params, dict)
                and params.get("type") == "message.complete"):
            terminal.put(params)

    with Binding(args.home, plane_id, resume=bool(args.resume)) as binding:
        gateway = Gateway(command, args.home, on_event)
        try:
            conversation = Conversation(gateway, binding.stored_id)
            binding.save(conversation.stored_id)
            emit({"type": "ready", "plane_id": plane_id,
                  "stored_id": conversation.stored_id, "live_id": conversation.live_id,
                  "client_pid": os.getpid(),
                  "capabilities": {"explicit_steer": True, "steer_envelope_version": 1}})
            control_receipts = {}

            def submit(text):
                accepted = conversation.submit(text)
                emit({"type": "accepted", "plane_id": plane_id,
                      "stored_id": conversation.stored_id, "receipt": accepted})
                return accepted

            if args.oneshot:
                accepted = submit(sys.stdin.read())
                user_row_id = accepted.get("user_row_id")
                if (accepted["status"] != "streaming" or type(user_row_id) is not int
                        or user_row_id <= 0):
                    raise ProtocolError("One-shot input has no directly admitted native row")
                while True:
                    try:
                        event = terminal.get(timeout=.2)
                    except queue.Empty:
                        gateway.check_health()
                        continue
                    if event.get("session_id") != conversation.live_id:
                        continue
                    payload = event.get("payload")
                    if not isinstance(payload, dict) or payload.get("status") != "complete":
                        return 1
                    # A session event alone is not this input's completion.
                    # Hermes supplies committed row addresses; no text/timestamp
                    # matching and no successful exit on a partial receipt.
                    persisted = payload.get("persisted_turn")
                    if (not isinstance(persisted, dict) or persisted.get("complete") is not True
                            or type(persisted.get("user_row_id")) is not int
                            or persisted["user_row_id"] != user_row_id
                            or type(persisted.get("final_assistant_row_id")) is not int
                            or persisted["final_assistant_row_id"] <= 0):
                        raise ProtocolError("Native terminal event does not establish this input's completion")
                    # Even this committed completion is not proof of a public reply.
                    return 0
            for line in input_lines(sys.stdin.fileno(), gateway):
                frame = json.loads(line)
                if isinstance(frame, dict) and frame.get("type") == "steer":
                    handle_steer(frame, conversation, emit, control_receipts,
                                 target={"plane_id": plane_id, "client_pid": os.getpid()})
                else:
                    submit(message_text(frame))
            return 0
        finally:
            gateway.close()
            # close() reaps the child (wait, then terminate, then kill). Only a
            # child known to be gone hands its stints back, still under the lock.
            if gateway.process.poll() is not None:
                release_stints(binding.home, binding.stored_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--session-id")
    mode.add_argument("--resume")
    mode.add_argument("--release", metavar="UUID",
                      help="hand back a dead client's queue stints, then exit")
    parser.add_argument("--oneshot", action="store_true")
    parser.add_argument("--gateway-command", help="explicit native gateway argv, shell-quoted but not shell-executed")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    # A deliberate holder end closes only its child. No process-name killing.
    def end(_signum, _frame):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, end)
    try:
        return release(args) if args.release else run(args)
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        # Don't render runtime error bodies or inputs into operator diagnostics.
        print(f"Hermes client stopped ({type(error).__name__}); no replay or automatic reply", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
