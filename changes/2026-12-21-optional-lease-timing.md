## 2026-12-21 — Let callers choose lease timing

New compute leases last until release by default, including whole-device
requests and group members. A heartbeat (`ttl_seconds`) and a deadline from
grant (`max_total_s`) are independent options. Untimed waits stay queued until
promotion or cancellation. Existing grants, waiters and groups keep their
original terms.

Operators should check clients accept null expiry and total, persist each
lease ID, verify worker exit and explicitly release on every exit path. An
abandoned open lease continues to charge capacity until reconciled.
