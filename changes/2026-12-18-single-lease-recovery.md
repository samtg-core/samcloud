## 2026-12-18 — Recover a single lease after a lost response

Callers can save a request key before asking for compute. If the response
is lost, they can look up the original reservation by repeating that request.
An abandoned job can set `recover_only` to prevent an outstanding request
from acquiring capacity later. Existing clients can continue without a key.
