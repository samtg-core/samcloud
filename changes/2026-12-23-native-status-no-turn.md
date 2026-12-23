## 2026-12-23 — Marking a native seat's task done no longer starts a model turn

- On a seat with a native streaming client (`RAIL_STREAM_CMD`), a delivery made only of completion, priority or tag changes is saved and opens the client's next message, as the batch adapter already did (rail 3.22.0, ticket 1403). With no client running, it starts none.
- A change that ends the thread still reaches a running client as the wrap-up. Reopening, cancelling, assignments and comments are delivered as before.
