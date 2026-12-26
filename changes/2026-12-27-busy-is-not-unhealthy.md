## 2026-12-27 — A busy GPU reads green; an idle one with work waiting doesn't

- A resource's `health` comes from memory alone: amber over 85%, red over 95%. Compute use no longer counts, so a GPU at full load isn't shown as a problem.
- `GET /resources/dashboard` turns amber, with a `health_reason`, when requests are waiting and no lease is active. The console shows the reason and draws the compute bar in one colour.
