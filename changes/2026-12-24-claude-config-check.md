## 2026-12-24 — A Claude seat's model and build can be checked before its holders get them

- `samcloud-rail config-check` runs one short turn the way a holder is launched (pinned Claude, minted login, the seat's working directory and `MODEL`) and reads what the harness says it will use. It fails when the turn fails, another model answers, or the context window or output limit is under the floor (1,000,000 and 128,000 by default). `--model` and `--claude` try a candidate first; the exit code is the verdict (task 2346).
- On 22 Dec a build that did not know the configured model gave every holder on a seat a 200k window in place of a million, and it showed only as compactions (task 2300). That result is a test case here and fails.
- Test: `sandbox/test_native_stream_holder.py`. Docs: [Rail Clients](docs/Rail%20Clients.md).
