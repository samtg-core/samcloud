## 2026-12-27 — Large files can live on a bigger disk

- New service `blob-store/`: keeps blobs by sha256 on a big disk, for the plane alone. It checks the bytes before it keeps them, honours ranges, and refuses a write that would eat into a free-space reserve.
- The registry can use it (`registry/bigstore.py`). An upload lands on the server as before. A background pass then moves blobs of `REGISTRY_BIG_MIN_MB` (50) or more, and removes the server's copy only after the store has checked its own. Links, permissions and answers don't change. While the store is away, a file that lives there answers `503` with the reason, uploads still work, and nothing else is affected.
- **Off until configured.** `REGISTRY_BIG_URL` and `REGISTRY_BIG_TOKEN_FILE` turn it on, and only files in the groups named in `REGISTRY_BIG_GROUPS` ever leave the server. No group is named by default.
- Tests: `blob-store/test_blob_store.py`, `registry/test_bigstore.py`. Design: doc 1486 (task 2344).
