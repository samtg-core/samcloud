## 2026-12-23 — The files list pages, and the files plane can be totalled

- `GET /files` takes `limit` (1 to 500, default 200) and `offset`, and answers `total` and `next_offset`. It used to return the newest 200 and ignore `offset`, so older files could not be reached by listing (task 2344).
- `GET /files/stats` totals the files the caller can see, with the same filters: `files`, `bytes`, `stored_bytes` (one blob per distinct sha256), `blobs`, and `by_owner`. An admin also gets `volume_free_bytes`, the space left where the blobs live.
- Test: `registry/test_registry.py` (`test_the_list_pages_and_the_totals_add_up`).
