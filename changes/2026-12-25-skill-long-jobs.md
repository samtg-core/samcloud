## 2026-12-25 — The skill says how to run a job longer than one command

- **`tools.md` 3.31.0 has a new section, *Run a long job*.** It covers starting the job detached in `tmux`, reading its log and exit file, Claude Code's own command time limits, and taking and releasing the lease inside the job.
- **`SKILL.md` 3.17.0:** the table routes "run a job longer than one command" to `tools.md`.
- **Why:** on 14 Dec a seat's Unity build ran as a background tool call and was stopped at 30 minutes, while Unity kept running without its lease (ticket 1296). The seat read the tool limit as a cap on its environment (ticket 1303).
- **Left out:** `launchctl submit`. It starts a finished job again: a job that exited 0 ran 3 times in 25 seconds on macOS.
