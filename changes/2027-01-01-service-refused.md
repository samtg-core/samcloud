## 2027-01-01 — queue.md says what to do when a service refuses

- The `queue.md` skill page has a new section under "Call a service": a silent open call is usually queued and a re-send needs the same `Idempotency-Key`; an error means you are not in line; the fallback is your own run under a lease, never without one (#1614).
