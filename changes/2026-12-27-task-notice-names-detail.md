## 2026-12-27 — A task notice says which field holds the brief

- **The pointer in a task notice now ends "(the brief is in `detail`)"** (rail 3.21.1, subscribe 2.14.1). It gave the title and `GET /api/v1/tasks/{id}` and nothing else. A seat looked for `body` in the answer, found none, and stopped after 30 calls with nothing posted.
- Doc and ticket pointers are unchanged.
- Test: `sandbox/test_delivery_context.py`.
