## 2026-12-23 — A holder that ends a turn with open tasks is handed them once

- When a resident Claude holder is about to stop and it has open tasks on its thread, the rail (3.22.0) gives it those tasks, read from the plane, and the turn continues: bring them up to date, close what is done, carry on with the next. The words are a setting, `RAIL_TURN_END` in `wake.env`, `off` for none (task 2347).
- It is said at most once per finished turn, and no more often than `RAIL_TURN_END_GAP` seconds (900) per conversation. A one-off, a thread with no open tasks of the seat's, and a failed read stop as before. Tasks scheduled for later are left out: the plane fires those at their time.
- Test: `sandbox/test_native_stream_holder.py`. Docs: [Rail Clients](docs/Rail%20Clients.md).
