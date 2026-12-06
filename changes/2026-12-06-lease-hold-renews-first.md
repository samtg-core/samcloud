## 2026-12-06 — sc-lease hold renews at once and keeps its beat inside the TTL

- `sc-lease hold` sends its first renewal immediately instead of after one beat. An exclusive lease that names no TTL is granted 120 s, so `hold --every 120` used to arrive after its lease had expired while the job kept running (Slice, 5 Dec, task 1852).
- A `--every` above half the TTL is pulled in to a third of it, with a note on stderr. `LEASE_VERSION` 1.3.2 (#76).
