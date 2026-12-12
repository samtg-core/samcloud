## 2026-12-07 — Rail 3.20.0: a native turn that ends on an error says so on its object

- A native stream client (`RAIL_STREAM_CMD`) writes each turn's outcome to the holder's output file. A turn that ended on an error (`message.complete` with `status: "error"`) posted nothing. The binding stayed open, the registration said `rc 0, cause ok`, and the requester found out from the container's log (ticket 1259: three such turns on one task, 5 Dec, 13:58–15:08 UTC).
- Each native holder now gets a watcher (`samcloud-rail.py --watch-turns`, started beside it and ending with it). For each errored completion it posts one comment on the object of the thread's latest delivery. The comment gives the client's error layer, code, provider, model and message, says whether the client called it retryable, and names the unanswered input row. It also says that the rail retried and re-sent nothing.
- It is a report, not a nudge. The rail does not re-deliver, retry or end the holder. The next message on the thread starts a new turn in the same conversation, as before.
- `in.jsonl` entries from a stream delivery now carry `reply`, the object the delivery was about, so the watcher knows where to post. If there is no recorded object, it posts nothing.
- The comment goes under the seat's token, stamped with the holder's conversation id, as `sc-say` would stamp it. Claude holders (no `RAIL_STREAM_CMD`) are unchanged.
- Test: `python3 sandbox/test_rail_turn_failure_report.py` drives the real rail against a local HTTP server, with the real watcher subprocess beside a stand-in holder.
