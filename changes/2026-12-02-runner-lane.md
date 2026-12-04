## 2026-12-02 — `runner-lane`: a compute lane reached through CI runners

- **A service can declare `runner-lane` beside `compute-job` or `compute-sync`** (doc 793, task 1761). It is for a lane whose callers are workflows that land on its runners, such as `claude-services-slice/unity-service`, not HTTP calls.
- **`sc-job check` reads such an entry by what it is.** Its `address` passes on a guide (`docs_endpoint`) that names the runner labels, and fails without one. `auth` reads "not applicable" and is not critical. There is no `submit` or `grant` line. `own id` stays critical: the lane leases and releases as its own service id. Before this, a runner lane failed `address` and `auth` for having no URL. `sc-job` is now 1.2.0.
- The standard in `tools.md` says the same. Test: `sandbox/test_sc_job.py` (`chk/lane`, `chk/lanebare`).
