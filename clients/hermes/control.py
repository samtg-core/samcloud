#!/usr/bin/env python3
"""Send one explicit steer through a pinned, same-user rail client's public FIFO.

No credentials, new sessions, child-RPC writes, turn interruption or retries.
The private audit is fsynced before sending. Re-running a control ID observes its
original outcome; it never writes that request again, including after restart.
"""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

from stream import steer_input


class ControlError(RuntimeError):
    pass


def process_matches(pid, plane_id):
    try:
        result = subprocess.run(['ps', '-p', str(pid), '-o', 'command='],
                                capture_output=True, text=True, timeout=5)
        return result.returncode == 0 and plane_id in result.stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        return False


@contextmanager
def dispatch_lock(root):
    info = root.stat()
    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise ControlError('Rail state must be private and owned by this user')
    fd = os.open(root / 'dispatch.lock', os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0))
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            raise ControlError('Unexpected dispatch lock owner or type')
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def target_paths(root, key, target):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}', key):
        raise ControlError('Invalid thread key')
    registry = json.loads((root / 'threads.json').read_text())
    row = registry.get(key, {})
    if (row.get('holder') != 'stream' or row.get('state') != 'open'
            or row.get('sid') != target['plane_id'] or row.get('pid') != target['client_pid']):
        raise ControlError('Pinned holder does not match the live binding')
    out = row.get('out', '')
    if not isinstance(out, str) or not re.fullmatch(r'out-[0-9]+\.jsonl', out):
        raise ControlError('Unexpected per-generation output path')
    directory = root / 'threads' / key
    if directory.is_symlink() or directory.resolve().parent != (root / 'threads').resolve():
        raise ControlError('Unexpected thread directory')
    output = directory / out
    ready = None
    with output.open() as source:
        for line in source:
            try:
                frame = json.loads(line)
            except ValueError:
                continue
            if isinstance(frame, dict) and frame.get('type') == 'ready':
                ready = frame
                break
    if (not ready or ready.get('plane_id') != target['plane_id']
            or ready.get('client_pid') != target['client_pid']):
        raise ControlError('Ready record does not prove the pinned client')
    capabilities = ready.get('capabilities', {})
    if (capabilities.get('explicit_steer') is not True
            or type(capabilities.get('steer_envelope_version')) is not int
            or capabilities['steer_envelope_version'] != 1):
        raise ControlError('Client does not advertise pinned explicit steering')
    if not process_matches(target['client_pid'], target['plane_id']):
        raise ControlError('Pinned client process is not confirmed alive')
    return directory, output


def audit(path, row):
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise ControlError('Control audit must be private and owned by this user')
        with os.fdopen(fd, 'ab', closefd=False) as stream:
            stream.write((json.dumps(dict(row, at=time.time())) + '\n').encode())
            stream.flush()
            os.fsync(stream.fileno())
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        os.close(fd)


def previous_records(path, control_id):
    if not path.exists():
        return []
    if path.is_symlink():
        raise ControlError('Unexpected audit symlink')
    info = path.stat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) & 0o077):
        raise ControlError('Control audit must be private and owned by this user')
    try:
        return [row for line in path.read_text().splitlines()
                if (row := json.loads(line)).get('control_id') == control_id]
    except (ValueError, AttributeError):
        raise ControlError('Control audit needs reconciliation') from None


def observe_receipt(output, offset, control_id, wait_seconds):
    deadline = time.monotonic() + wait_seconds
    with output.open('rb') as source:
        source.seek(offset)
        while True:
            position = source.tell()
            line = source.readline()
            if line and line.endswith(b'\n'):
                try:
                    row = json.loads(line)
                except (ValueError, UnicodeError):
                    continue  # offset can start inside an older, unfinished event
                if (isinstance(row, dict) and row.get('control_id') == control_id
                        and row.get('type') in ('control.accepted', 'control.rejected', 'control.unknown')):
                    return {key: row[key] for key in ('type', 'control_id', 'requested_action',
                            'native_status', 'reason', 'error_code', 'duplicate') if key in row}
            else:
                source.seek(position)
                if time.monotonic() >= deadline:
                    return None
                time.sleep(.02)


def send_control(root, key, target, control_id, text, *, wait_seconds=30):
    if (type(wait_seconds) not in (int, float) or not math.isfinite(wait_seconds)
            or wait_seconds < 0):
        raise ControlError('Invalid receipt observation window')
    frame = {'type': 'steer', 'target': target, 'control_id': control_id,
             'message': {'role': 'user', 'content': text}}
    steer_input(frame)  # validate before touching state or sending anything
    data = (json.dumps(frame, ensure_ascii=False) + '\n').encode()
    root = Path(root).expanduser().resolve(strict=True)
    digest = hashlib.sha256(text.encode()).hexdigest()
    with dispatch_lock(root):
        directory, output = target_paths(root, key, target)
        journal = directory / 'controls.jsonl'
        previous = previous_records(journal, control_id)
        if previous:
            prepared = next((row for row in previous if row.get('phase') == 'prepared'), None)
            if (not prepared or prepared.get('sha256') != digest
                    or prepared.get('target') != target or prepared.get('out') != output.name):
                raise ControlError('Control ID is already bound to another payload or holder')
            known = next((r['receipt'] for r in reversed(previous) if 'receipt' in r), None)
            if known and known.get('type') in ('control.accepted', 'control.rejected'):
                return dict(known, control_id=control_id, cached=True)
            receipt = observe_receipt(output, prepared['offset'], control_id, wait_seconds)
            if receipt is None:
                receipt = next((r['receipt'] for r in reversed(previous) if 'receipt' in r),
                               {'type': 'control.unknown', 'reason': 'ack_not_observed'})
            return dict(receipt, control_id=control_id, cached=True)
        fifo = directory / 'in.fifo'
        if not stat.S_ISFIFO(fifo.lstat().st_mode):
            raise ControlError('Input endpoint is not a FIFO')
        if len(data) > os.pathconf(fifo, 'PC_PIPE_BUF'):
            raise ControlError('Control exceeds the atomic FIFO limit; send a short review pointer')
        offset = output.stat().st_size
        audit(journal, {'phase': 'prepared', 'control_id': control_id, 'sha256': digest,
                        'target': target, 'out': output.name, 'offset': offset})
        try:
            fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK | getattr(os, 'O_NOFOLLOW', 0))
            try:
                if not process_matches(target['client_pid'], target['plane_id']):
                    raise ControlError('Pinned process disappeared before write')
                count = os.write(fd, data)  # one <=PIPE_BUF atomic write, under the rail's lock
            finally:
                os.close(fd)
        except OSError as error:
            receipt = {'type': 'control.rejected', 'reason': 'not_sent', 'error_type': type(error).__name__}
        else:
            receipt = (observe_receipt(output, offset, control_id, wait_seconds)
                       if count == len(data) else None)
            if receipt is None:
                receipt = {'type': 'control.unknown',
                           'reason': 'ack_not_observed' if count == len(data) else 'unexpected_short_write'}
        receipt = dict(receipt, control_id=control_id)
        audit(journal, {'phase': 'outcome', 'control_id': control_id, 'receipt': receipt})
        return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', required=True)
    parser.add_argument('--thread', required=True)
    parser.add_argument('--expect-plane-id', required=True)
    parser.add_argument('--expect-pid', type=int, required=True)
    parser.add_argument('--control-id')
    parser.add_argument('--send', action='store_true',
                        help='send explicitly; default only checks the pinned endpoint')
    parser.add_argument('--wait-seconds', type=float, default=30,
                        help='receipt observation only; expiry never cancels or resends input')
    args = parser.parse_args()
    try:
        target = {'plane_id': args.expect_plane_id, 'client_pid': args.expect_pid}
        if not args.send:
            root = Path(args.state).expanduser().resolve(strict=True)
            with dispatch_lock(root):
                target_paths(root, args.thread, target)
            print(json.dumps({'type': 'control.ready', 'target': target, 'sent': False}))
            return 0
        if not args.control_id:
            raise ControlError('--send requires a unique --control-id')
        result = send_control(args.state, args.thread,
                              target,
                              args.control_id, sys.stdin.read(), wait_seconds=args.wait_seconds)
    except Exception as error:
        reason = str(error) if isinstance(error, ControlError) else type(error).__name__
        print(json.dumps({'type': 'control.refused', 'reason': reason}))
        return 1
    print(json.dumps(result))
    return {'control.accepted': 0, 'control.rejected': 2}.get(result['type'], 3)


if __name__ == '__main__':
    raise SystemExit(main())
