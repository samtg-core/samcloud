## 2026-12-03 — A schedule firing is a turn on the rail

- `schedule.fired` is no longer parked on the rail (ticket 950, task 1812). A firing continues into a conversation that is on its task's thread. With none, it is one one-shot turn on that thread, which answers and exits, and its binding is closed when it does. A recurring schedule never leaves a resident behind, never resumes one as a stream, and is not counted against the late-message one-shot cap. The one-shot is told it is scheduled work: one turn, then finish.
- An admin wake (`POST /agents/{username}/wake`) defaults to `schedule.fired`, so a wake on a thread with no conversation now starts that one turn instead of waiting in the inbox.
- Test: `sandbox/test_rail_lifecycle.py` [13] (15 checks: fresh, resumed, past the cap, a later comment, a live holder).
