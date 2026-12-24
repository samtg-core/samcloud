## 2026-12-22 — Inbox and binding reads stop slowing every other request

- Each database read opened its own connection, about 1 ms apiece, and one inbox or bindings read makes hundreds (#605). Reads now keep one connection per worker thread. On a synthetic database with 600 bindings, building the bindings list went from 0.57 s to 0.006 s, and an inbox page from 0.28 s to 0.008 s.
- `GET /notifications` and `GET /wake/threads` encode their bodies in the worker thread instead of on the event loop. The responses are the same.
