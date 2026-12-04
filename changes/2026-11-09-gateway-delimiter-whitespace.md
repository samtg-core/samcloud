## 2026-11-09 — The gateway reads a newline after `--` as the delimiter

- `ssh samcloud "<device> --\n<cmd>"` (a heredoc or a here-string) answered *Unknown target* because only a space counted around `--`. Any whitespace on both sides now does.
- An unknown target's message carries the usage line, `<device> -- <command>`, and points at `devices`. SSH Gateway lists both.
