## 2026-12-18 — Rail 3.19.1 keeps native one-shots from competing for one conversation

A scheduled native turn can still be working after the resident stream has closed. The rail now leaves new rows pending while the one-shot wrapper owns that conversation. It can serve other conversations during that time. Existing delivery receipts and retry rules are unchanged. The new lock applies to one-shots started after the update.
