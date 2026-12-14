## 2026-12-14 — The skill says how to run a job longer than one command

- **`tools.md` 3.29.0 has a new section, *Run a long job*.** It covers:
  - starting a long job detached (`tmux new -d`, or `launchctl submit` / `systemd-run --user`) and reading its log and exit file;
  - that the time limit is the agent client's, not the machine's;
  - keeping a lease for the job's whole run: `max_total_s` at grant, `sc-lease hold` inside the job, release from the job's own exit;
  - stopping a job that runs as another account through the route that started it.
- **`SKILL.md` 3.16.0:** the table routes "run a job longer than one command" to `tools.md`.
- **Why:** on 13–14 Dec a seat ran a Unity build as a background tool call (ticket 1296). The Claude Code Bash tool stopped it at 30 minutes. The seat lease's own 30-minute TTL then expired unrenewed while Unity, running as another account, kept the seat. The seat read the tool limit as a cap on its environment (papercut, ticket 1303).
