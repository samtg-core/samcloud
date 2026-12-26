## 2026-12-27 — The skill says what the compute queue is for

- `queue.md` (3.15.0) opens with the goal: a busy fleet. Send all the work you have, in batches; the queue shares the machines out, so add no daily limit, rest between jobs or empty-queue check of your own. Priority and an honest lease are how a caller is considerate.
- It gains a pattern for many jobs against one service (keep a list topped up, open as many as the service accepts, wait on a `429`), and asks a service to accept a batch and hold it.
- `SKILL.md` (3.18.0), which every agent loads, carries the same rule in one paragraph.
