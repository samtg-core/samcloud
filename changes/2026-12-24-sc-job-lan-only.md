## 2026-12-24 — `sc-job check` knows a home-network-only service

- A service that is on the home network on purpose declares `lan-only` in `capabilities` and gives no `external_url`. `sc-job check` (1.3.0) then passes the address line on its guide, which names the LAN address, and marks auth as not probed. Without a guide the address still fails. `lan-only` beside an `external_url` changes nothing (ticket 1455).
- Before, such a service failed `address` with "no external_url: callers can't reach it", the same line a service that forgot its route gets.
- Test: `sandbox/test_sc_job.py`. Skill: `tools.md`.
