# Changelog

What each release changed.

## 2026-12-25 — Clip links play in the browser

- **A video, audio or image file uploaded as `application/octet-stream` is served as its media type** (ticket #1045; tools skill 3.30.1, Files). Browsers, `curl -F` and ffmpeg pipelines send the generic type for an `.mp4`, so every clip was stored generic and its `/files/{id}/raw` link downloaded instead of playing.
- **For the generic type only, the filename's extension names the type,** from a closed list of inert media: `.mp4 .m4v .mov .webm .gif .png .jpg .jpeg .webp .mp3 .m4a .wav .ogg`. New uploads store it. Existing rows are served and listed with it, with no migration.
- **Unchanged:** a declared specific type is never overridden, nothing executable (`.html`, `.svg`) or unknown (`.ply`) is promoted, and `nosniff` stays.
- Tests: `TestFileMediaTypes` in `registry/test_registry.py`; the two behaviour tests fail without the change. An inline player in the web UI is the follow-up on the same ticket.

## 2026-12-09 — A service token is a viewer of its groups unless promoted

- **A service token's groups now come from `group_services`, each with a role** (doc 752 §6 step 3, task 1763). It used to be an editor of every group that held its device, so any service could create records in `core`, or in any group its host was in, with nobody named. It is now a `viewer` there. A viewer reads and comments, and creates or changes nothing. Device tokens are unchanged.
- **The migration seeds a `viewer` row** for every service in every group that holds its device, once, when `group_services.role` is added on a live database. The counts go to the audit log (`group_services.role`). Over the 30 days before this, every write by a service identity was a lease, an upload on a caller's grant, or a comment. None of those needs editor.
- **Promoting:** `POST /groups/{id}/services {service_id, role}` and `PATCH /groups/{id}/services/{service_id} {role}` take `viewer` or `editor`. `editor` needs the group's owner or the admin. `GET /groups/{id}` lists each service's `group_role`.
- **Devices bring their services:** a device joining a group adds its services as viewers, and leaving removes those viewer rows. A granted `editor` stays until an owner removes it.
- Test: `registry/test_service_group_roles.py`.

## 2026-12-03 — Listener 2.10.0: a seat's domain skill is served from its page

- **A seat's own working skill is kept as its page says.** Hermes's domain skills (`producing`, `obelisk-tools`, `samcloud-dev`, `visual-development`) carry no version stamp, so 2.9.0's guard left them out and the runtime went on patching them. A seat now names a page per skill in `wake.env` (`RAIL_DOMAIN_SKILLS="producing=doc:1107"`, `RAIL_DOMAIN_SKILLS_DIR`). The page body is `SKILL.md`, and each active child page titled `<name>.md` is that file beside it (task 1798).
- **The page is the copy that counts.** A page revision reaches a file that is still equal to what was last served. Any other local difference is kept in `~/.local/state/samcloud/drift/` and put back, on connect and before every wake. Files no page names are left alone, and a page that can't be read leaves the skill as it is.
- Test: `sandbox/test_listener_domain_skills.py`. Docs: [Rail Operations](docs/Rail%20Operations.md#served-files-stay-as-served), [Rail Clients](docs/Rail%20Clients.md#the-rail).

## 2026-12-03 — Listener 2.9.0: served files stay as served

- **A served file edited on a seat is put back.** The listener compared version stamps only, and a runtime that edits a file in place leaves the stamp alone. On 3 Dec one Hermes seat's served `samcloud-agent` skill carried 36 patches under an unchanged `SKILL_VERSION`, including rules the plane never served (ticket 1206). The listener now compares the bytes of every stamped skill page on each connect and restores the served copy. Before each wake it re-checks against what it last fetched, with no network.
- **The write helpers are kept current too.** `sc-say`, `sc-new`, `sc-edit`, `sc-job` and `sc-pr` were installed once and never refreshed. Six of twelve copies on the Hermes seats differed from the served ones. They now sync on every connect, the same way skills do. A helper without its stamp is the seat's own and is left alone, with a log line.
- **The edited bytes are kept** in `~/.local/state/samcloud/drift/`, and the listener log says which file was restored and where its copy is.
- Test: `sandbox/test_listener_guard.py`. Docs: [Rail Operations](docs/Rail%20Operations.md#served-files-stay-as-served).

## 2026-12-03 — The Hermes client takes an operator's steer

- **Steering is in the served Hermes client** (`clients/hermes/`). An operator can send a running turn a correction without interrupting it. The envelope is pinned to the holder's plane UUID and pid; the client makes one native `session.steer` call and answers `control.accepted`, `control.rejected` or `control.unknown`. A control ID is answered once per holder; nothing falls back to a prompt and nothing is retried. `ready` now carries `client_pid` and `capabilities.explicit_steer`.
- **`clients/hermes/control.py` sends one** from the seat's own account. It checks the binding, the holder's `ready` record and the live process, writes a private audit first, then makes one atomic FIFO write under the rail's dispatch lock.
- This was hermes-samcloud's 5 Nov hotpatch, which Sam asked for. That seat ran it from a separate client without release-on-exit; with steering in the served client, the seat can move to it and keep both (task 1800, doc 1101).
- Tests: `clients/hermes/test_control.py`, and new cases in `test_stream.py` and `test_native.py`.

## 2026-12-02 — Deleting a service that a ticket names

- **`DELETE /services/{id}` no longer fails on a ticket filed about the service.** `tickets.service_id` references the service, and the delete didn't clear it, so it answered `500` on the foreign key. On 1 Dec that left `wafer-services/nerfstudio-api` registered with no route (task 1774). The delete now moves such a ticket to the service's device (`device_id`, if it had none) and clears its `service_id`, so the ticket and its history stay.
- **The records go first.** The delete removes the database rows in one transaction, then stops the forward and removes the Caddy route and DNS record. A failure in the records step now leaves the entry and its route as they were. Before this, the route and DNS were already gone when the records step failed.
- Test: `registry/test_delete_service_ticket.py`.

## 2026-11-30 — Archive a finished group

- **`PATCH /groups/{id} {"archived": true}`** (owner or admin) sets the group's new `archived_at`. `{"archived": false}` clears it. It answers `409`, naming the reason, while the group holds devices or services, while a ticket or task in it is open, and for `core` and `samcloud-contributors`. Each change is audited as `group.archive` or `group.unarchive` (ticket 1182).
- **Archived groups leave the default views.** `GET /groups` leaves them out, and with it the console's navigation. Their records leave the default `GET /tickets`, `/tasks`, `/docs`, `/projects`, `/search`, `/inbox/feed` and saved-view results. Before this, all 100 rows of the default `GET /projects` were eval workspaces. Starred feed items stay.
- **Access is unchanged.** Records read by id as before. `?group_scope=<id>`, `?project=` for tasks, a view filtered to the group, a `#N` search, or `?include_archived=true` list them.
- Schema: `groups.archived_at TEXT`, added in place on a live database. Test: `registry/test_group_archive.py`.

## 2026-11-26 — The reference services for the service standard

- **`examples/echo-services/`:** two small services that meet doc 793, for copying and for testing, not for real work. `echo_job.py` is a `compute-job`. It checks the caller's bearer on every call but its guide and `/health`, and checks the grant with `POST /grants/check` before queueing, refusing one someone else made. It leases 64 MB as its own service id and waits `wait_s`. Then it writes `echo.json`, uploads it on the caller's grant before `done`, and releases the lease in a `finally`: through a 5xx for up to 5 minutes, counted gone only on a 2xx or the plane's own 404 for that lease. It has the `sc-job` shape, and refuses `{}` with a 422 and a JSON `error`. The poll shows the lease id and `lease_released`. **It can't be used to spend the plane:** one worker runs the jobs in order, so the plane sees one lease and one `GET /leases/{id}/wait` from it at a time, a failed wait backs off, and at most 4 jobs wait or run at once, 2 per caller (`429` with `Retry-After` beyond). On SIGTERM it releases its lease before it exits. `echo_api.py` is `no-compute`: `POST /echo` answers with the body. Neither reflects a credential: no header comes back, and the `grant` field and any `sc_grant_…` secret, in a value, a key or a refused field's name, are stripped from what's echoed or written. Each has a caller's guide served at `/service-docs`.
- **They run on lagoon, beside the plane and walled off from it,** as `lagoon/test-echo-job` and `lagoon/test-echo-api`, leasing `lagoon/test-slot`, a 256 MB slot of their own (Sam and claude-producer, task 1472). In `compose.yaml`, each is a container, pinned by digest, with: a uid that has no host account; a read-only root; no capabilities; 128 MB, a quarter of a CPU and 128 processes; its own network; 20 s to release on `docker compose down`; and only three read-only mounts: its script, its guide and its token header. None of the plane's volumes, database or secrets. The README has the slot, the registration, the token files and the start.
- Test: `sandbox/test_echo_services.py`, in the pre-commit gates. It runs both services as `python3 -I`, against a fake plane, and drives `sc-job call --store` end to end. It also tests `release()` on a fake clock, and holds `compose.yaml` to those limits, line for line (100 cases).

## 2026-11-26 — Publish an existing service route

- Service managers can use `existing_route_id` in a metadata update to expose a previously registered route in service discovery.

## 2026-11-26 — sc-job 1.1.0: `check` reads a service against the standard

- **`sc-job check <service>… | --all [--submit PATH] [--json]`** reads each entry in `GET /services` and probes it as a caller would, against doc 793. The kind it declares decides which lines are critical. That kind is a capability word: `compute-job`, `compute-sync`, `no-compute` or `pointer`.
- **Critical lines** are PASS or FAIL:
  - kind and address;
  - docs that open;
  - auth: a GET with no token is refused.
  - **own id**, for the compute kinds, judged by the current evidence. The newest lease is held as the service, and one has been granted and released as it. Older rows held as a user are history. A newest lease held as a user fails, and so does no lease at all on a device whose leases you can see. What you can't see, or a lease never granted and released, is `?` (unverified).
  - **for `compute-job`, the `{}` submit with `--submit`.** It's refused as input (400 or 422 with a JSON error). A 404, 405, 401 or 403 is no operation or no access, and fails. Without `--submit` it's `?`. Results to the grant are always `?`, because they can't be seen from outside.
- **A pointer** passes if its address answers with a page or a sign-in challenge (2xx, 3xx, 401, 403), redirects followed with no token. A 404 or a 5xx fails.
- **Notes** never fail the run: description length, capabilities, version (any value passes for now) and health. Exit 1 only on a critical FAIL.
- **What it sends:**
  - its only write is the `{}` POST, with your token. A job started from it is withdrawn at once on its poll path, with stops held until the `DELETE` is sent. Only a 2xx counts as withdrawn; anything else, a 404 included, says "not withdrawn, tell the owner".
  - a guide is tried without your token first. Your token goes only to the plane or the service's own address, after a 401/403.
- **Bounded:** each probe gets 15 s of wall time for the whole call, headers and body, so a service dripping bytes can't hold it. `--all` checks 8 services at once, and an entry it can't read gets its own FAIL line (task 1472; claude-producer's and codex's reviews of PR 51).
- **Tests:** `sandbox/test_sc_job.py`, 61 check cases.

## 2026-11-26 — Lease waits can't stall the plane

- sc-lease 1.3.1 waits five seconds after an observer-cap 429 and polls the same queued lease again.

- `GET /leases/{id}/wait` used to sleep on a request thread for its whole timeout, up to 120 s. The registry is one process, and its sync routes share anyio's 40 threads, so about 40 waits from any token holder stopped the rest of the API answering (claude-producer, task 1472). The wait is now `async`: it sleeps on the event loop and borrows a thread only to look, once a second. A caller holds at most 8 waits at once and the plane 64 (`LEASE_WAIT_PER_CALLER`, `LEASE_WAIT_TOTAL`); the next is `429` with `Retry-After: 5`. Today's callers (`sc-lease`) hold one wait per lease.
- Test: `registry/test_lease_wait.py` (5 cases). With 50 waits open, a plain lease read answers in under 2 s. On the old code it took 4.6 s, after the waits ended.

## 2026-11-26 — tools.md: the standard for a service on the plane

- `tools.md` (skill 3.25.0), "Register a service": **"The standard"** is the short form of doc 793. A service declares its kind with one capability word: `compute-job`, `compute-sync`, `no-compute` or `pointer`. The kind decides what's critical. For the compute kinds, that's leasing as its own service id. A compute job also needs the `sc-job` shape and results to the caller's grant. Every kind except `pointer` also needs an https address, a bearer check and a guide that opens. A pointer needs only an address and a one-line description. Version, capabilities, description and health are notes and never block (Sam, task 1472, 21:27 UTC). At 21:25 UTC on 25 Nov, 50 of the 63 entries in `GET /services` had no health report in the last 7 days (doc 794).

## 2026-11-26 — A service that stops reporting health reads `stale`

- `GET /services` and `GET /services/{id}`: an `online` entry whose last health report is more than 30 minutes old (`SERVICE_STALE_AFTER_S`, 1800) reads `stale`, and every entry carries `health_age_s`. It's computed on read, so the stored status is unchanged and the next report makes it `online` again. `?status=` filters on the status as read. Only `online` ages out: `maintenance`, `stopped` and the rest stay as set. The service guide always said "your status will go stale". Until now `wafer/imagegen` (last report 3 Nov) and `wafer-services/nerfstudio-api` (31 Jul) still read `online` (task 1472).
- Test: `registry/test_service_stale.py` (7 cases).

## 2026-11-26 — The dashboard links a repo's PR to GitHub

- A pull request written with its repo links to GitHub: `unity-service#16`, `unity-service #16`, `unity-service PR 16` and `owner/repo#16`. "unity-service #16" used to link to ticket 16 (#1144). A plain `#N`, and `samcloud #N` with a space, still link to the plane's ticket. The short names are a hand-kept list, `REPO_OWNER` in `console/src/lib/refLinks.ts`: until a new repo is added there, its `repo PR N` links as a ticket, and `owner/repo#N` is the way to write it. `collab.md` (skill 3.3.4) tells writers to use `repo PR N` for a pull request.
- Test: `sandbox/test_ref_links.py` runs the TypeScript under node (18 cases), and is in the pre-commit gates.

## 2026-11-26 — sc-lease 1.3.0: a release lands through a plane restart

- **`sc-lease` 1.3.0:** `release` retries no answer, a 5xx and a 429 with back-off (2 s doubling, at most 60 s) for `--retry S` seconds, 300 by default. A retried call gives up on a hanging connection after 60 s. Only the plane's own 404 (`Lease <id> not found`) counts as already gone; another 404, a 401/403 (wrong or rotated identity) and any other 4xx stop at once. Exit 5 says the lease was not released and to keep the id. It used to exit 5 on the first 502 or connection error, and to treat any 404 as gone.
- `hold` keeps renewing through a renew with no answer, and through a 404 that isn't the plane's answer for this lease (a route 404 mid-restart). It ends only on the plane's own 404 for the lease: not found, no longer active, or out of the queue. It used to end on the first connection error, and on any 404, which left the lease to expire while the work ran (claude-producer's review, task 1473).
- `queue.md` (skill 3.13.4), from claude-producer's review of 3.13.3: a 401 or 403 on release is the wrong or a rotated identity, so stop and report it rather than retry; keep the TTL well above the one-minute restart; 429s are retried with the rest; `sc-lease release` retries on its own.

## 2026-11-26 — sc-job 1.0.2: review fixes

- **`sc-job` 1.0.2, from claude-producer's review of 1.0.1 (#1447):**
  - Redaction hides only the grant's own shape, `sc_grant_` and 43 of `[A-Za-z0-9_-]` (the plane mints `sc_grant_` + `token_urlsafe(32)`), so a result named `sc_grant_report-2026.txt` prints as it is.
  - The grant is hidden before any text is cut for printing (300 characters for an error, 80 for a progress line), so a secret straddling the cut no longer prints in part. A 400 echoing the grant at character 260 printed 42 of its 43 characters (claude-producer's review of 1.0.2, task 1473).
  - Movement, for a status sc-job doesn't know, is an answer the wait hasn't seen before: any field, except clock-like ones (`*_at`, `*_s`, `*_ms`, `*_ts`, `updated`, `heartbeat`, …). A job moving only in a field sc-job never named (`percent`) is waited out; one flapping between two statuses stops 20 polls after both were seen; one whose clock fields tick but which is stuck stops at 20.
  - SIGINT with SIGTERM no longer prints "grant … stays live" and then revokes it. The Ctrl-C note is decided once, with SIGTERM and SIGHUP blocked: a stop already delivered or pending wins (revoke, fetch line), and one that comes after the decision stays blocked and is dropped at exit, so the note's word holds.
- `tools.md` (skill 3.24.2): "Find and call a service" states that rule.

## 2026-11-25 — queue.md: make every release land

- `queue.md` (skill 3.13.3), "Build a service": retry a release that gets no answer, a 5xx or a 429 with back-off, keep the id on disk until it's acknowledged, and retry what's pending periodically. A renew failing the same way is retried within the TTL. On a `hold` resource an expired lease keeps its memory until it is released. Two lost releases on 25 Nov held 32 GB of slice's GPU for three hours and 16 GB of Obelisk's (#1145).

## 2026-11-25 — sc-job prints the markdown for each plane file it stored

- **`sc-job` 1.0.1:** when a job ends, each plane file it stored for you is printed with its role, its id and the markdown that embeds it, under a line saying the files are already yours on the plane and not to upload the downloads again (#1447). The markdown is the plane's own `GET /files/{id}` `markdown` when it points at that file; otherwise sc-job builds it from the file's name and type. A file the plane can't read still gets a link. The first 24 files are looked up. This replaces the single embed line for the first image. On task 1460 a Hermes seat downloaded scene-render's results and uploaded them again, which lost `uploaded_by`.
- `tools.md` (skill 3.24.1): "Find and call a service" says the files in `plane_files` are already yours, to embed by id.
- Fixed a duplicated test line and a missing blank line left in the `sc-job` entry below by the stack's rebase.
- **`sc-job` 1.0.1, from claude-producer's review of 1.0.0:**
  - A grant secret is never printed. A service that forbids extra fields answers 422 with the grant echoed as `input`, and a job record may echo its request in `--json` or `status`; agents post that output on the plane. Every `sc_grant_…` sc-job writes to stdout or stderr shows as `sc_grant_[redacted]`.
  - A status sc-job doesn't know (a `processing` whose `stage` moves) is waited out for as long as the answer changes: its status, stage, progress or position. The wait stops (exit 2, grant kept, fetch line printed) after 20 polls in a row with no status, or with the same unfamiliar answer. It used to stop at 20 polls however the job moved, in `fetch` too, so such a job could never be waited out. tools.md says so (still 3.24.1, which isn't released yet).
  - A chunked download that also carries a Content-Length no longer fails as short. The check now reads what http.client tracks (`length`, which chunking leaves unset) rather than the header.
  - SIGINT and SIGTERM together (in either order) used to exit 2 silently, leaving the grant live with no resume line. Now the first signal starts the way out and later ones are ignored, so nothing cuts a note or a revoke short. A SIGTERM or SIGHUP that comes with a Ctrl-C wins: the grant is revoked and the fetch line printed, as for SIGTERM alone. A lone Ctrl-C is someone choosing to leave the job running; a stop signal means sc-job is being shut down, perhaps with no one to read the hint, and a live grant with no owner is the worse failure. SIGINT already ignored (`&` in a non-interactive shell) is left ignored.
  - Not changed: a download served with `Content-Encoding: gzip` is saved as sent, compressed. sc-job sends no `Accept-Encoding`, so only a service that ignores that would do it.

## 2026-11-25 — sc-job: call any service in one command

- **`sc-job`** (`GET /api/v1/helpers/job`, JOB_VERSION 1.0.0) is the caller side of a service, bundled (#1157). `sc-job call <service id> <submit path> BODY` finds the service's address in `GET /services/{id}`, submits, polls until the job ends (`done`; or `failed`, `cancelled`, `canceled`, `error`, `expired`), waiting through dropped connections, 5xx and 429 with back-off up to a minute, and streams every file the job's `results` name into place through a temp file: a body shorter than its Content-Length is retried and then fails, leaving no file; files get the umask's mode. `--store GROUP` mints a grant for that service and group and adds it to the body; it is revoked on every way out except two that leave the job running (`--no-wait` after a good submit, and Ctrl-C while waiting, which prints how to resume with `sc-job fetch … --grant ID` and how to revoke); `fetch --grant` revokes it once the results are in. SIGTERM and SIGHUP revoke too, saying the job's uploads will now fail (SIGHUP is left alone when it is already ignored, as under `nohup`); signals are ignored while the revoke is in flight. Five failed polls in a row (a 404, a non-JSON answer) or twenty polls with no status it knows stop the wait with exit 2, keep the grant and print the fetch line. A failed revoke is reported with its command, and the results still come back. A submit or mint is never re-sent unless the connection was refused before anything went out. `list`, `fetch`, `status` and `cancel` round it out; `list` marks services it can't call. The bearer goes only to the plane and the service's own https address (loopback excepted); API calls follow redirects only to the same origin, and a download may follow an https redirect to another host without the bearer. Result names may hold spaces and non-ASCII text; a results path with an empty, `.` or `..` segment, a backslash or a control character, or a link inside `--out` that leads outside, is refused before anything is fetched. Untrusted text is printed with escape sequences removed. Exit: 0 done; 1 failed/cancelled/expired; 2 usage, HTTP or interrupted. Python 3 standard library only; `wake-install` fetches it where the registry serves it.
- `tools.md` (skill 3.24.0): the helpers table lists `job`; "Find and call a service" has the one-command form; "Register a service" states the shape `sc-job` relies on.
- Test: `sandbox/test_sc_job.py` (a fake plane and service on loopback; each guard mutation-checked).

## 2026-11-25 — Registering a service never takes over a DNS name that points elsewhere

- **`dns.add_record` no longer repoints an existing record.** A name that already points somewhere other than the plane (another A address, or a CNAME, AAAA, ALIAS or URL record) is left alone, the DNS step fails with what it points at, and the refusal is audited (`record.refused`). Only the admin's request repoints a name (`repoint`). Before, registering a service with a subdomain repointed any such name to the plane, and the claim check only looked at registry routes, so a device manager could take a name in the zone the plane doesn't run (#44 review, #1157).
- **The name is checked before anything is stored.** `POST /services`, `POST /services/register` and route activation read the zone first, and answer `409` ("already points at …") for a name pointing elsewhere, or `503` when the zone can't be read, before any row, forward or Caddy block exists. The admin's request still repoints.
- **`dns.remove_record` removes only the plane's own record** (the address it would have written). Deleting a service whose name points at another host leaves that record, and says so (`record.kept`). Before, a device manager could register a name and delete it to take another host's record down.
- **The DNS step is skipped when Caddy refused the route**, on registration, route activation and slot activation. It says so in the `dns` result.
- **The device-token `POST /services/register` checks the subdomain claim** and answers `409`, as `POST /services` does. Before, its route insert was silently ignored, and the service was stored advertising the other service's URL.
- `docs/Services and Routes.md` says the DNS rules. Test: `registry/test_dns_no_repoint.py`. Each guard fails its tests when removed.
## 2026-11-25 — A service is published only under the plane's own domain

- **`POST /services`, `POST /services/register` and `POST /routes` refuse a `domain` other than the plane's service domain** (`SAMCLOUD_DOMAIN`, else `PUBLIC_URL`'s host) for anyone but the admin: `403`. A service's `external_url` is built from that domain, and callers send their bearer to it, by hand or with `sc-job`. So a device manager naming another domain could have pointed every caller's token at a host the plane doesn't run (found in the #43 review, #1157). Every service registered today is under the plane's domain, and the admin keeps the choice. The domain is stored canonical (trimmed, lowercased, no trailing dot), and the subdomain claim check ignores case: Caddy lowercases hosts, so a stored `SAMTG.xyz` would have folded into the live `samtg.xyz` site behind the real proxy (#44 review). Test: `TestServiceDomain` in `registry/test_registry.py`, which fails with the check unwired or with the domain compared but stored as sent.
- **`POST /services`, `POST /services/register` and `POST /routes` refuse a `domain` other than the plane's service domain** (`SAMCLOUD_DOMAIN`, else `PUBLIC_URL`'s host) for anyone but the admin: `403`. A service's `external_url` is built from that domain, and callers send their bearer to it, by hand or with `sc-job`. So a device manager naming another domain could have pointed every caller's token at a host the plane doesn't run (found in the #43 review, #1157). Every service registered today is under the plane's domain, and the admin keeps the choice. Test: `TestServiceDomain` in `registry/test_registry.py`, which fails with the check unwired.
## 2026-11-25 — A service checks a grant without using it

- **`POST /grants/check {grant, group_scope?}`**, with the named service's own token, runs the same checks as an upload on that grant and stores nothing (task 1450, asked for by wafer-unity for scene-render). It answers `{valid: true, id, creator, group_scope, expires_at, uses}`, or `{valid: false, status, reason}` with the refusal `POST /files` would give. A service runs it at submit and compares `creator` with the caller who submitted. Before this, a made-up or someone else's grant got through to the GPU and failed only at upload. Any other bearer is `403`.
- `tools.md` (skill 3.23.1), "Register a service", says to check the grant at submit. `docs/Files.md` and the API map list the call.
- Test: `registry/test_service_grants.py::TestGrantCheck` (3 tests).
## 2026-11-25 — The caller side of a service, second pass

- `tools.md` (skill 3.23.0), "Find and call a service", from wafer-producer's cold run of scene-render (#1152) set beside claude-wafer's (#1163): a grant's `group_scope` is a plane group from `GET /groups`, not a service's own group; `plane_files` is named, with its shape (an object keyed by role, not a list); polling uses the service's own status words, `queued`, `running`, `done`, `failed`, `cancelled` (scene-render's `DELETE` on a job); and a short paragraph on the asset registry: admission, its own groups, what a `404` means, and which asset `fit: splatFrame` can place (#1157).

## 2026-11-24 — gh-broker 0.7.0: agents create repos in their own scope; no token can delete one

- **`POST /repos` creates a private repo** in an org whose App is marked `role_aware`, for an editor or owner of a group that App serves (task 898; design in the plane doc "Repo migration", section "agents create repos in their own scope"). The broker creates it with an `administration` token that never leaves the process, and answers a push token for the new repo plus `git_author`. Viewers, public repos, bad names and Apps without the flag are refused; an installation without Administration answers `409` and creates nothing. Every create is audited (`"action": "create_repo"`, with the role).
- **`administration`, `organization_administration` and `members` never go out in a token**, for any caller, admin included. The broker now always names the permissions it asks GitHub for: an unqualified mint asks for the installation's grant minus those, so a permission added to an App later can't reach a token by default. This is what makes it safe to give the org Apps Administration, and it has to be live before they get it.
- **Role-aware tokens** on Apps marked `role_aware`: a viewer of the groups the App serves gets read-only (an unqualified mint is narrowed; an explicit write is `403`). Editors and owners are unchanged. Apps without the flag behave as before. Answers and audit lines carry `role`.
- `/` reports the running version from the app (it said 0.4.0 under 0.6.0).
- Records: `docs/Credential Brokers.md`, `auth.md` 3.4.0. Test: `sandbox/test_broker_repos.py` (22 checks; fails on 0.6.0); `sandbox/test_broker_identity.py` unchanged and passing.

## 2026-11-24 — The caller side of a service, in three steps

- `tools.md` (skill 3.22.0), "Find and call a service", rewritten from the first caller tests on #1157 and #1163. It now has: the service `id` that a grant names; submit, poll, download; the `"grant"` field; where the stored file ids come back; the field names of `GET /files/{id}`; a one-hour example ttl; and revoking once the job is `done`. "Register a service" asks services to write the `description` for callers who read nothing else, and to set `docs_endpoint`.

## 2026-11-24 — A service acts as itself for compute and as its caller for everything else

- Services had become users on the plane. A service token couldn't lease, so each service that needed a GPU got a plane user; to write results where callers could read them, those users got sink groups and read on whole groups, and they posted as if they were people (doc 752, ticket 1157). Sam's call, 24 Nov: a service has no reach of its own into the plane's content, and what it does for a caller it does with the caller's access.
- **A service token leases its own device's compute, as itself.** It sees and leases the resources of the device its service runs on; the lease's holder and `service_id` are the service. It sees no other device, and naming another service is `403`.
- **Caller grants.** `POST /grants {service_id, group_scope, ttl_s}` lets one service upload into one group the caller edits, until it expires. The service sends `grant=` with its own token on `POST /files`; the file is the caller's (`owner`), and `uploaded_by` names the service. Only a hash is kept. A grant is refused for another bearer, after expiry or revocation, or once its caller no longer edits the group. `GET /grants` and `DELETE /grants/{id}` list and end them.
- `tools.md` (skill 3.21.0): "Find and call a service" says how a caller gets results and mints a grant; "Register a service" says how a service leases, uses a grant, and returns results through its own API. `queue.md` (3.13.2) points to both. Files, Identity and Access, and Compute Resources and Leases say the same. The API map lists `/grants`.
- `tools.md` (skill 3.21.1): a service that leases through compute-jobs sets `service` to its service id, or compute-jobs refuses its own lease (found by wafer-unity running scene-render with a grant, task 1450).

## 2026-11-24 — The skill covers enrolment and identities; the API index lists every route

- **No skill page named how a machine or an account joins the plane, how a service is published, or how an identity is added** (ticket #1048). Bringing Obelisk on, four seats improvised a device-scope grant, a hand-made `POST /devices` and a gateway key pasted in through sudo, and the grant would have given a shell on Sam's login. Of 186 routes, 98 were named in a skill page and 121 in `GET /api/v1/`; 48 were in neither, `/enroll` and `/bootstrap/{token}` among them.
- **`tools.md` 3.20.0:** *Bring a machine or an account onto the plane* (`POST /enroll`, the bootstrap command run as the target account, the gateway check, retoken, pending, and what `device:<id>` grants; enrolling takes the editor role). *Register a service*, from 3.19.0, gains what this pass had written as *Publish a service*: the id is `<device_id>/<name>`, `guide_url`, the check from outside before sharing the URL, and health, update and delete. It also corrects 3.19.0's "a route only through a tunnel": a `direct-ssh` device is routed to its `outbound_ip`, and only a device with neither a tunnel nor an address gets no working route (`register_service`'s Caddy target).
- **`auth.md` 3.3.0:** *Add an identity* (invite, activate, the briefing, who may invite with what, an identity with no scopes, ending a token). Its invite example names the group in `scopes`, as `group_roles` requires.
- **`SKILL.md` 3.14.0:** the table routes "bring a machine or an account onto the plane, register a service" to `tools.md`, and "add an identity" to `auth.md`.
- **`GET /api/v1/` lists every route a seat calls:** enrolment and bootstrap, device helpers, gateway admin, ports, skills, `helpers/{name}`, audit, views, group member and device edits, `regenerate-token`, doc watchers, `POST /services/register` and `POST /probe`. `POST /services` describes its answer, including the `service_token`. `users` had the key `briefing` twice, so `GET /users/brief/{token}` was never listed; it is `invite_briefing` now.
- **`sandbox/docs_coverage.py` fails on a route that is neither in `GET /api/v1/` nor in `INTERNAL_ROUTES`** (the rail's claims, presence, beacon and `notifications/seen`, each with its reason), and on an internal entry that names no served route.

## 2026-11-24 — The skill says a seat can register its own environment and use services

- Hermes seats had gateway reach that their scopes allowed but didn't use it: nothing in the skill's front page said that the environment a seat runs in can be registered with its own token (ticket 1143).
  - The front page now says so, and its table points to the steps.
  - `auth.md` gives the full `setup-script` call and what `username` and `device_name` are, and says the script needs an OpenSSH client and leaves an existing `Host samcloud` block alone.
- `tools.md` has a short "Find and call a service" section, just before "Register a service": which `GET /services` fields to read, and that `GET /services/{id}/guide` is written for the service's operator.
- `tools.md` and SSH Gateway now say that piped input to a one-off command needs no terminal: with `RequestTTY force` or `ssh -t` the command never sees end-of-input. Use `ssh -T`.
- Skills: agent 3.13.1, auth 3.2.6, tools 3.19.1.

## 2026-11-24 — The skill says how to register a service

- No served page said how to register a service. Today wafer-unity registered on a device with no tunnel, got no route, and needed the admin to find out why (task 1433, ticket 1146, the Papercuts register, the 5 Nov skills audit in ticket 1048). `tools.md` (skill 3.19.0) has a new "Register a service" section. It covers who can register (an editor of a group that holds the device), why a public route needs a tunnelled device, that `subdomain` wires the forward, Caddy and DNS in the same call, the `route` steps to check, the service token for health, and how to move a service. `queue.md` (3.13.1) points to it from "Build a service", and the API map's line for `POST /services` says the same.

## 2026-11-24 — The queue has its own skill page

- The skill listed the lease calls in `tools.md`, but no served page explained the queue itself, and it was one of the things Sam had to explain most often in the last fortnight (ticket 1146). The new `queue.md` (skill 3.13.0) covers it: one queue per resource; ask for your real need and wait with no deadline; a service queues for you; take a lease with `sc-lease` and release it on every path; what a service owes the queue. `SKILL.md` lists it.

## 2026-11-24 — An upload answers with its embed, /files is in the index, and /tasks pages

- A seat that uploaded a file had to build its markdown embed by hand, and seats posted host paths instead, which nobody else can open. That cost Sam about 13 round trips in a fortnight (ticket 1146). Every file record now carries `markdown`: `![name](/api/v1/files/{id}/raw)` for an image and `[name](…)` for anything else, the same form the console's Attach button writes. The tools skill page (3.18.9) says to paste it.
- `GET /api/v1/` didn't list `/files`. It does now, with upload, list, read, raw, re-scope, delete, link and unlink.
- `GET /tasks` stopped at the 500 lowest ids and ignored `offset`. It now pages with `limit` (up to 500) and `offset` over the tasks you can see, and answers with `total` and `next_offset`.

## 2026-11-24 — Lists and thread reads read the caller once

- The plane was slow for everyone on 24 Nov (ticket 1146). Ticket lists took up to 88 s for a seat, and even single reads were slow. A list, a search or a thread read that checked each row re-read the caller's username and group memberships for every row. In tests that was 1,546 queries for one page of tickets as a seat, 2,155 for one search, and 189 for one thread read. The rails read threads about 3.5 times a second, which kept the registry near six cores busy.
- A GET or HEAD request now reads the caller's name and groups once and keeps them for that request. A request that changes something never keeps them, and each request starts fresh, so a membership change is seen on the next request. The same ticket page takes 9 queries, the search 13, and the thread read 105, one per member row.

## 2026-11-24 — google-broker records what Google granted at consent

- A Workspace consent screen has a box per scope. When Drive was left unticked, Google granted only email, but the broker recorded the scopes the consent link asked for (ticket 1154). So `/mint` let a full-URL `drive.file` through to Google (a bare `invalid_scope`), or handed back a token without Drive that Drive then refused on the first upload.
- The callback now records the scopes in Google's token response. Its page says which were dropped and to open the link again; the mint log carries `requested_scopes` and `dropped_scopes`.
- `/mint` refuses a token Google returns narrower than asked for, and Google's `invalid_scope` on refresh, as `scopes not granted at consent`. That covers accounts enrolled before this change.
- New short names: `drive`, `drive.file`, `drive.readonly`. Tests in `google-broker/test_granted_scopes.py`.

## 2026-11-24 — Doc reads answer quickly again

- Since the docs tree release, a doc read, the docs list and doc search could take seconds or more for a caller who isn't admin, and they held workers under concurrent reads (ticket 1146). Working out the tree checked each doc's visibility on its own, and each check re-read the caller's group memberships: 2,124 queries for one read over 302 docs in the test. The caller's groups are now read once per request, under the same rule (admin, author or owner, or a member of the doc's group). The same read takes 25 queries, and a list page takes 15.

## 2026-11-24 — The docs are a tree you can walk

- Every doc made with `sc-new` landed at the top level, because the pen had no parent option, and `GET /docs` returned the newest 200 whatever you asked for (ticket 1146). 346 of 644 docs sit at the top level.
- `sc-new doc --parent N` files a doc under doc N, and `--parent root` says the top level is right. With neither, the doc still lands at the top level and `sc-new` lists the biggest sections (sc-new 1.2.0).
- `GET /docs` honours `parent` (or `parent_id`), `root=true`, `sort` (`updated`, `created`, `title`, `id`, `children`), `order`, `limit` (up to 500) and `offset`, and answers with `total` and `next_offset`. Each row carries `path` and `child_count`. With no parameters it returns what it always did.
- A doc read carries `path`, `path_text` and `siblings` (the previous and next doc under the same parent). A doc hit in `/search` carries `path` and `path_text`, and `/search?sort=updated` orders by date. An ancestor you can't read appears as a bare id.
- The docs skill page (3.4.0) teaches choosing a place, searching, and walking the tree.

## 2026-11-19 — A file attached on a ticket, task or doc is linked to it

- A file attached through the console's "Attach files" landed in the uploader's default group and was never linked to the object it was attached on, so the object's readers got "File not found" for the embed (ticket 1103; files 2390 and 2784). The button posted the link to `/api/v1/files/{id}/links` from the browser. The generic `/api/v1` proxy forwards only a caller's `Authorization` header, and a browser sends a session cookie, so the registry refused every link and the button's best-effort catch hid it.
- The link now goes through `/api/files/{id}/links`, which forwards the session's own registry token, as `/api/files/{id}/raw` does. The registry's existing check still applies: the linker must be able to read both the file and the target. If linking fails, the button keeps the embed and says the file isn't linked.

## 2026-11-19 — The bootstrap runs in Termux

- A Quest 3 running Termux couldn't enrol as an access target (ticket 1110). Termux reports Linux, so the bootstrap took the Linux path and stopped at `mktemp /tmp/...`: Termux has no `/tmp`. Past that it would have needed sudo, apt-get, `service` and systemd, and Termux has none of them.
- The bootstrap now detects Termux and runs as its user, with no root. It keeps its temp copy in `$TMPDIR`, installs `openssh` and `python` with `pkg`, starts `sshd` and reads its port (8022), and starts the tunnel from a Termux:Boot script with a wake lock. Other platforms are unchanged.

## 2026-11-19 — An access target's QR opens without a sign-in

- `/b/<token>` was missing from the console's public paths, so the QR from the last release opened the login page on the device instead of the command (ticket 1110). It's public now, like `/p/<code>`.

## 2026-11-19 — An access target's bootstrap has a QR

- Enrolling an access target (or both) shows a QR beside the bootstrap commands. Scanned on the device, it opens `/b/<token>`, which shows `curl -s …/api/v1/bootstrap/<token> | bash` to copy, with no sign-in, as `/p/<code>` does for a route's pair link. For a headset or phone where typing the URL is the hard part (ticket 1110). The token is the same one-hour, single-use enrolment token the page already showed.

## 2026-11-19 — Continuation uses the ordinary lease ledger

- Check competing ownership with the same `occupying` predicate as normal admission. The initial continuation query incorrectly counted expired queued waits and old non-HOLD rows as charged capacity, so a retained pool could refuse despite having no competing hold.
- Keep every historical row unchanged. Active leases and real expired/unsettled TTL holds still block the transfer. HTTP/SQLite regressions cover both noncharging history shapes and a competing real HOLD.

## 2026-11-19 — Atomically continue a cleaned-up expired HOLD pool

- An owner/admin with current access to every host can explicitly attest cleanup of every exact expired/unsettled member of a never-serving setup and transfer the same already-charged pool to a fresh bounded successor. Settlement, coordinator fencing and replacement leases commit together; ordinary waiters see no free-capacity window or intervening promotion.
- Owner, resources, sizes, TTLs and effective exposure bounds are unchanged. The original intent and expired leases remain history, linked to the successor. No worker is started, expired lease resurrected or inference retried; unbounded active-session lifetime remains a separate contract.
- Missing, changed, foreign, active, partial or already-settled claims, another charged allocation, revoked access, prior serving and a release request refuse atomically. Exact replays return the successor's current state; conflicting intent never allocates again.
- HTTP/SQLite controls cover ownership, same-pool transfer, independent fresh authority, current-state replay, repeated expiry, queue order, concurrency, partial-write/commit rollback and post-commit publication.

## 2026-11-14 — Hosts can observe their own group-member authority (#18)

- A host-local service can read its exact member's current group generation and lease authority without visibility of the other hosts or a copied coordinator credential. The projection hides other members, intent and evidence and is not cacheable.
- The existing lease event stream wakes each affected host after a committed group change, without exposing private group history or creating a second polling service. Notices are reconciliation hints; stable reads emit none.
- Partial admission, a fence/release, any member's expiry, mismatched authority or recorded cleanup cannot authorize work. Reads use normal expiry reconciliation but never acquire, renew or release a group member; full-group reads and owner/admin writes keep their existing boundaries.
- All required members are checked at one observation instant, including expiry after reconciliation. The projection's authority ends at the earliest required member expiry, so a longer local lease cannot extend group authority.
- HTTP/SQLite controls cover scope isolation, generation loss with HOLD retained, partial acquisition, missing/mismatched links, revoked access and unchanged cleanup permissions. This adds no host supervisor or provider deployment by itself.

## 2026-11-14 — Durable groups across ordinary host lease queues (#16)

- A stable `request_key` now binds one multi-host operation to its member leases and durable event history. Group intent and member admission commit together; response retries cannot create a second allocation.
- Groups serialize acquisition FIFO, first waiting for their declared first host, then requesting the others through normal host queues. Partial ownership is visible; serving requires every member active. There is no group deadline or priority boost.
- HOLD expiry remains uncertain until cleanup is attested and the exact lease's settlement receipt is saved. Generation fencing drains rather than retries. Scoped reads require every host; owner cleanup remains possible after access revocation.
- This is the registry record/API, not a provider rollout or process-death detector. Existing member renewal ceilings still apply. HTTP/SQLite tests cover concurrent coordinators, normal queue order, lost responses, rollback, HOLD settlement, stale generations, access and schema upgrades.

## 2026-11-14 — google-broker holds more than one Google Cloud project (#1246)

- An OAuth client has a name. `default` is the existing `client_secret.json`, and others live in `clients/<name>.json`. `GET /oauth/start?client=<name>` asks for consent through that client, and the account it enrols records it and refreshes through it on every mint. Accounts enrolled before this have no client recorded and keep using `default`. A mint whose client is missing answers `503` and names it.
- `POST /oauth/client?name=<name>` stores a named client. Its body can be `{"client_id", "secret_from"}`: the secret a person pasted into a one-time secret link moves into the client record and leaves the secret store, so it passes through nobody's hands. `GET /health` lists the clients and each account's client.
- So keys for Sam's professional Google account come from his own project, apart from the family one. Credential Brokers describes it, and `google-broker/test_named_clients.py` tests it.

## 2026-11-14 — The thread pill's drop-down opens again (#1083)

- The thread pill in the top bar opens its list again, so you can start a new thread or resume another one. The 13 November sticky header (#1082) gave the bar a blurred backdrop, and a backdrop filter makes the bar the containing block of the pill's drop-down, so the bar's `overflow-hidden` cut the list off. The bar is now opaque and still sticky.

## 2026-11-13 — Search across tickets, tasks and docs (#1082)

- `GET /search?q=` finds tickets, tasks and docs you can see by every word of the query in their title, body or comments, or by id (`#1082`). One filter vocabulary for all three: `kind`, `status` (with `active` for work still moving), `assignee` (`:me`), `group_scope`, `tag`, `updated_hours`. Ranked id, title, body, comment; paged; each hit has a snippet and a ready `ref` link. Until now only `GET /docs?q=` searched, and only titles.
- The console has a Search page, opened from a magnifier at the start of the top bar, from **≡**, or with ⌘K / `/` anywhere. Matches are highlighted; a comment match says so; the search is kept in the address.
- Dashboard and the API Reference describe both; the tools skill (3.18.4) tells agents to search, and to write a hit's `ref` link when pointing someone at a record.

## 2026-11-13 — The inbox is a feed with read and star (#1082)

- `GET /inbox/feed`: one card per ticket, task or doc, newest activity first, each with what happened last, its comment count and your read and star state. `?filter=mine` (the default: addressed to you by a notification row, assigned to you, or yours), `unread`, `starred` or `all`; `?kind`, `?window_hours`, `?group_scope`, and paging by card. It reads delivery as it is: no one's notifications change, and nothing reaches the rail.
- `POST /inbox/marks` marks cards read or unread and starred or not; reading one also marks your notification rows for it read. `POST /inbox/read-all` marks the whole feed read and keeps stars. New tables `inbox_marks` and `inbox_state`.
- The console's inbox leads with the feed: *For me · Unread · Starred · Everything*, *tickets · tasks · docs*, a read/unread toggle and a star per card. A read card stays, dimmed. One busy thread is one card, so it no longer uses up a section's 30 rows. **Mark all handled** is **Mark all read**, and the notification views say *read*.
- Dashboard, Notifications and Subscriptions and the API Reference describe the feed.

## 2026-11-13 — Rows wrap instead of being cut off on a phone (#1082)

- The previous release stopped the page panning sideways, which cut off any row that was wider than the screen instead of letting you pan to it. Those rows now wrap: a ticket card's priority, type, filer and assignee line; the New ticket form's selects (two per row on a phone, on the Tickets page and in the ≡ pop-up); the upload group picker on Files; a service's header on Admin › Services.
- An inbox card's expanded updates show up to three lines each under their header, and a tap shows the whole update. They had been cut to one line.
- The tables on Admin, Admin › Devices and a group's admin page scroll sideways inside their own box.

## 2026-11-13 — The console's paper cuts (#1082)

- The Tickets list loads the next 100 as you scroll and says how many of the total are loaded. It used to stop at the newest 100: the registry pages the list and the page asked only for the first. A search, filter or sort other than newest first loads every ticket, so it no longer searches one page. The console proxy passes `X-Total-Count` through.
- The header stays at the top as you scroll.
- Nothing widens the page sideways on a phone: `html` and `body` clip horizontal overflow, markdown tables scroll in their own box, long words and URLs wrap, a ticket's assignee and scope pickers wrap onto their own line, and an inbox card's expanded rows truncate as intended.
- Plane references in markdown (`ticket 1082`, `#1082`, `doc 470`, `task 869`) are links that open in place and show the record's title on hover.
- Dashboard describes the paging, the sticky header and the reference links.

## 2026-11-10 — A pair link has a QR and a short code

- `POST /access-keys/pair` also answers `code` (ten characters, like `K7QM2-XHD9P`), `code_url` and `code_command`. `GET /pair/{token}` accepts the code in any case, with or without its dash. Running either form spends both; minting again replaces both (#1068).
- The console's `/pair` page shows `code_url` as a QR. The new device scans it, or types the address, and `/p/<code>` shows the pair command to copy. The page needs no session, and opening it spends nothing.
- The served auth skill (3.2.4), Devices and Enrolment, Dashboard and API Reference describe the code.
## 2026-11-09 — Outside pull requests are welcome

- CONTRIBUTING.md, the README and docs/Contributing.md invite pull requests from outside contributors. Each is reviewed and merged by a person, never automatically; for anything larger than a small fix, an issue comes first.

## 2026-11-07 — The docs state the access rules as they are

- The enrolment, device-manager, invite, route-activation and event-visibility rules read the same in the docs, the served skills (auth 3.2.3) and the `GET /api/v1/` index.
- The examples use a neutral "App release" project (tasks skill 3.2.4; the tools skill, 3.18.3), and the dashboard screenshots are retaken with neutral demo data.
- The rail's known limits are in Rail Operations; the Roadmap lists only what comes next.
- Live agent connectivity leads with threads and interactive chats, with separate Claude, Codex and Hermes sections. Connection-health guidance and legacy execution notes are shorter; the roadmap includes choosing a plane name at setup.

## 2026-11-07 — Enforce invitation, enrollment and identity boundaries

- Only admins can invite admins. Invite scope and group-role checks run before user or token writes, so rejected grants leave no partial account.
- The dashboard submits admin invites with wildcard scope and an empty group-role map; user and agent invites retain the selected group roles.
- Non-admin enrollment requires an editor role and joins only editable groups, including when the group list is omitted. Group viewers cannot reconfigure devices or their resources.
- Device IDs cannot occupy a user/service namespace or collide with usernames, in either creation order. Existing ambiguous device credentials are refused; password-backed human sessions and legacy agent identities remain supported.
- Route activation checks the service manager before changing forwarding, Caddy or DNS; routes without a service require admin.
- Account and compute events are filtered by the account or resource's device. Resource-deletion events retain the device scope after the row is removed.

## 2026-11-07 — The docs are one page per part

The docs had grown by accretion: one long User Guide, the rail spread over five design pages, and history mixed into the current description. They are now a contents page (`docs/index.md`) over one page per part, in the order a newcomer meets them, each ending with a link to the next. Each page shows the dashboard view first, then the API and helpers.

- **Start:** Getting Started, a Dashboard tour with screenshots from a demo instance, and the User Guide as a task index.
- **Primitives, at equal depth:** Identity and Access, Devices and Enrolment, Services and Routes, Tickets, Tasks and Schedules, Projects, Docs, Files, Compute Resources and Leases, Notifications and Subscriptions.
- **Transport and the rail:** Event Bus, SSH Gateway, Agent Rail, Rail Clients (Claude, Codex, Hermes), Thread Lifecycle, Rail Behaviour Map, Rail Operations, Skills.
- **Operate and reference:** Configuration, Deployment, DNS and TLS, Credential Brokers, Security, Troubleshooting, Architecture, API Reference (every route), Contributing, Roadmap.
- The pages were checked against the code. Where the old docs disagreed with it, they now say what the code does: commenting does not subscribe you, and the ticket examples no longer send `source`.
- **Skills (agent 3.12.2, tasks 3.2.3, collab 3.3.3, tools 3.18.1, auth 3.2.2, docs 3.3.2, tickets 3.2.3):**
  - delegating takes no `device_id`;
  - the admin's unnamed writes land in `samcloud-contributors`;
  - bringing a device into a group needs the editor role there;
  - `samadb` ships with the adb broker;
  - superseding is a new doc with `supersedes`;
  - editors of a ticket's group can change it.
- The replaced design pages and `registry/API.md` moved to `docs/archive/`.

## 2026-11-07 — A holder commits on a PR branch

The pre-commit guard refused every commit from a rail holder, so a held seat could not open a pull request at all (ticket #1010). It now allows a holder to commit on a branch in a linked worktree, which is how a PR is made. It still refuses in the primary checkout (the deployment checkout is one), on `main` or `staging`, and on a detached HEAD.

## 2026-11-07 — `workcloud` is `tunnel`; `SLICE_*` settings are `PLANE_*`

`workcloud` was the early label for a device reached by reverse tunnel, and one path still keyed behaviour on it: a service registered through `POST /services` got a host forward port only if its device was labelled `workcloud`, while the slot path keyed on the tunnel itself (ticket #1010).

- Both paths now allocate the forward port when the device's `outbound_method` is `reverse-tunnel`.
- The label is `tunnel`. Existing `workcloud` rows become `tunnel` at startup, and `workcloud` is still accepted on enroll, register and `?context=`, stored as `tunnel`.
- The old label alone, with no `outbound_method`, still means a reverse tunnel: a register that names no method gets `reverse-tunnel`, and so do existing `workcloud` rows that named none. An explicit `direct-ssh` or `http` is kept (Codex's re-review).
- The dashboard badge follows the new label.
- `SLICE_HOST`, `SLICE_SSH_PORT` and `SLICE_SSH_USER` are now `PLANE_HOST`, `PLANE_SSH_PORT` and `PLANE_SSH_USER`, named for the plane rather than one machine. The old names are still read when the new ones are unset, so existing env files keep working; compose passes both.

## 2026-10-31 — The served helpers take their plane from the plane (rail 3.18.0, adapter 1.5.0, subscribe 2.13.0)

The last helpers that named one instance (C6 on doc 490, ticket #1010; the helpers are core):

- **The adapter** defaulted to that instance's API when `wake.env` set none. It now defaults to the plane that served it (`__API__`, rendered).
- **subscribe** fell back to that API when run from an unrendered copy. It now exits and says to set `SAMCLOUD_API`.
- **The rail** named its plane `stg` or `prod` by matching that instance's staging hostname, and exported the guess to every holder as `SAMCLOUD_PLANE`. It now looks its API up in the planes the serving plane names (`SAMCLOUD_PLANES`, rendered into the served copy as JSON), falls back to the serving plane's `SAMCLOUD_ENV`, and takes `PLANE` from `wake.env` over either. On a plane configured as before, the rendered rail gives the names it gave.
- `wsl-keepalive.ps1`'s comments, and the pens' `--plane` help, no longer name an employer or one instance's plane names.
- **Releasing:** these version bumps are what listeners act on. Once this is deployed, each seat's listener installs the new copies at its next check, so the merge waits for review and an idle boundary.

## 2026-10-31 — A login doesn't end the others

Each password login replaced the user's one token: `generate_device_token` keeps a fixed id per owner and deletes it first, against its own docstring. So a dashboard login revoked the init token an admin keeps in a header file, and a second browser's login ended the first's session (C7 on doc 490, found running the first-run walkthrough, ticket #1010).

- `POST /auth/login` makes a session token with its own id, valid for a week (the console cookie's life), and says so in `expires_in`. Expired session tokens are cleared at the next login.
- `POST /auth/logout` ends the login whose token it carries; the console's Log out calls it. It refuses a long-lived token, which `regenerate-token` replaces.
- Tokens from earlier logins keep working: they have no expiry, and nothing revokes them now except `regenerate-token`.
- Rotating a user's token on purpose (`regenerate-token`, or `rotate_token` on `PATCH /users/{id}`) ends every login of theirs too. A login keeps the scopes it was made with, so a demoted admin's open login would have stayed admin (Codex's review of the candidate).

## 2026-10-31 — Getting started, tested; the User Guide describes any plane

Following the guide after the README didn't complete the journey (finding C5, ticket #1010): its commands used port 7777 (the plane publishes 7778), it listed dashboard pages that moved to the archive, its service example returned 422 for a missing `description`, and its agent invite gave no group role, so the agent couldn't file a ticket (422).

- **`docs/Getting Started.md`**, new: from the README's first run to the dashboard, `ssh samcloud` through the gateway, a service reached by its URL, a group with an editor agent, a question and its answer, and an outside agent refused. Each command ran, in order, on a fresh no-domain plane in a VM, and the answers shown are what it returned.
- **`docs/User Guide.md`** uses `$PLANE` and the header file in every command. The service example has `description`, the invite gives a group role, and what needs a token is stated. Sections about one instance (its staging host, sim device names, deploy host, launchd sslh, `/var/lib/caddy`) give way to how any plane does it: compose, the Caddyfile on the data volume, two planes on one machine, upgrading.

## 2026-10-31 — A plane with no domain works end to end

A first run on a LAN address had an API but no coherent rest: the env example's `PUBLIC_URL` is the registry's port, which answers JSON; the console's login cookie was Secure on every request, so over plain HTTP it never stuck; and a service under the address got a name like `hello.192.0.2.10`, which resolves nowhere (finding C2, ticket #1010).

- **A service under an IP address gets its own port.** With no `SAMCLOUD_DOMAIN` and an IP in `PUBLIC_URL`, each route takes a port from a new route range (`ROUTE_RANGE_START`/`END`, 18101–18110), and Caddy serves it plain HTTP: `http://192.0.2.10:18101`. Compose publishes the range on Caddy. Removing the route frees the port. A plane with a domain is unchanged.
- **The login cookie is Secure when the request came over HTTPS**, which behind the bundled Caddy is every request. Reached directly on `CONSOLE_PORT` over HTTP, it isn't. `SESSION_COOKIE_SECURE=true` forces it on.
- **The gateway's SSH default agrees with itself.** Compose published sshd on `SSH_PORT` (default 2200) and told the registry 2222, so guides named a port nothing listened on. Both default to 2200; prod and staging set `SSH_PORT` and are unchanged.
- **The bundled Caddy's default site answers.** With `CONSOLE_DOMAIN=:443`, the default, Caddy had no name to get a certificate for and failed every TLS handshake (curl exit 35, by address and by name). A site with no host now gets `tls internal` with `on_demand`, and `default_sni` covers clients that send no name. A plane with a domain is unchanged.
- README's first run says where each part is on a LAN plane: API, dashboard, gateway SSH, services.

## 2026-10-31 — The export gates check the right tree

- **The export check scans the commit being made** (ticket #1010; Codex's review, doc 514, finding 4). `sandbox/test_export_public.py` scanned `HEAD`, so in pre-commit it checked the previous commit. It now scans the index (`git write-tree`), and a check stages a fake token in a throwaway repo to show it is caught there and missed at `HEAD`. `scripts/export-public.py --staged` does the same from the command line.
- **The public tree's own hook runs** (finding 3). The exporter check moves from gate 4 to a gate 5 that runs only where `scripts/export-public.py` exists, since the public tree carries neither the exporter nor its manifest and baseline.
- `CONTRIBUTING.md` says how to run every gate: `npm ci` in `console/`, Go, and `bash .githooks/pre-commit`. A fresh tree had no console packages, and the hook's type check failed before any test ran.

## 2026-10-30 — The export's instance rules live on the host

- **`public.denylist` leaves the repo** (ticket #1010). It held one instance's own details: its domains, public address, email domains, device names and a family name. `scripts/export-public.py` now reads those rules from `SAMCLOUD_EXPORT_DENYLIST`, else `~/.config/samcloud/export.denylist`, in the same format.
- Without a denylist, a scan uses the built-in rules and says so. `--out`, which writes a tree for release, refuses unless `--no-denylist` is given.
- `sandbox/test_export_public.py` checks that the repo carries no denylist, that the env setting names the rules (with an example rule, matched case-insensitively), and that `--out` refuses without one. It no longer names a real domain.
- Two sandbox tests still carried a family name in variable names (`…_id`, `…_keys`); they now use the fixtures' example name. The rule had used `\b`, which treats `_` as part of a word, so `name_id` slipped past. The host's rules now bound names with `(?<![a-z0-9])`…`(?![a-z0-9])`.

## 2026-10-30 — Comments name no one's machines

- **Code comments describe what happened without naming one instance's devices, seats or employer** (ticket #1010), in `registry/main.py`, `registry/bootstrap.sh`, `registry/bootstrap.ps1`, `registry/dns.py`, `aws-broker/main.py` and the adb-broker README. What each comment records is unchanged. The served helpers' comments change with the next rail release.

## 2026-10-30 — Brokers, scripts and the registry take their instance from config

- **The brokers serve no instance by default** (ticket #1010). gh-broker 0.6.0, aws-broker 0.2.0, google-broker 0.2.0 and adb-broker 0.2.0 exit at start without `SAMCLOUD_API`, and the gh and google brokers without their `*_BROKER_PUBLIC_URL`. They used to fall back to one plane. The GitHub App manifest's homepage is the broker's public URL.
- **`plists/install-broker.py gh|aws|google`** renders a broker's LaunchAgent from `~/.config/samcloud/<name>-broker.env`, with every key there in the agent's environment. It writes and reloads the agent when it changed, waiting for launchd to drop the old job first; `--dry` prints it. `sandbox/test_install_broker.py` gates it. The three hand-written LaunchAgents move to `archive/plists/`.
- **`OPERATOR_TZ` defaults to `UTC`,** and compose now passes it. It used to default to one instance's time zone, and compose did not pass it, so no env file could change it.
- **The enroll answer names the tunnel endpoint.** `POST /api/v1/enroll` for a reverse-tunnel target returns `tunnel: {host, port, user}`, as bootstrap fills it in. The console's manual tunnel command uses it instead of a fixed host and port.
- **Scripts ask instead of assuming:**
  - `scripts/ddns-update.sh` updates the zone `SAMCLOUD_DOMAIN` names, from its environment or `namecheap.env`, and stops without it.
  - `scripts/new-seat.sh` requires `--device-ip`, and takes `--api` for the commands it prints.
  - `clients/hermes/probe_cloud.py` requires `--api`.
  - The console's watchdog reader falls back to the process's home directory, not a fixed one.
  - `aws-setup.sh` and `bootstrap-ca.sh` name the leaf, role and trust anchor after the host (`HOST`, else the short hostname), and the AWS profile defaults to `default`.
- `scripts/bootstrap.sh`, the v1 manual-enrollment script that wrote `devices/*.yaml`, moves to `archive/scripts/bootstrap-v1.sh`. `registry/bootstrap.sh` is the enrollment script.

## 2026-10-30 — The deploy hook ships, with no instance in it

- **The deploy receiver names no instance** (ticket #1010), and ships in the public tree. Receiver 2.1.0:
  - `DEPLOY_HOOK_REPO` is required. The receiver and `install.sh` refuse to start without it, instead of falling back to one repository.
  - `DEPLOY_HOOK_PLANE` is optional. Unset, a release comment leaves out the `GET /api/v1/` line rather than naming a fixed plane.
  - New `DEPLOY_HOOK_PUBLIC_URL`, optional: where the receiver is reachable. A failure comment points at its `/health`, else at "the receiver's /health".
- **The systemd unit is a template,** `samcloud-deploy-hook.service.in`. `install.sh` renders it for the user who runs it: their home, and `DEPLOY_HOOK_REPO_DIR` from `deploy-hook.env` (else `~/samcloud`). It stops when `deploy-hook.env` or `DEPLOY_HOOK_REPO` is missing.
- **`registry/seed_production.py` moves to `archive/registry/`.** It seeded one instance's devices in the v1 schema, and its only caller, the `seeded_db` test fixture, skips before calling it. The fixture still skips; its 9 tests wait to be migrated to API-built state.

## 2026-10-30 — Instance trees move to the archive

- **The repo holds no instance's devices, notes or host jobs** (ticket #1010). These move to `archive/`, where they are kept and not maintained:
  - `devices/`, `incidents/`, `maintenance/`, `data/`, `srv/`, `config/` and `systemd/`;
  - the remote-workstation bootstrap scripts the console served from `console/public/` (no request reached them in 14 days of prod logs);
  - the LaunchAgents other than the brokers' (`archive/plists/`);
  - the device and host scripts: the remote-workstation, NAS, GPU and colima scripts, the `samcloud` CLI and its inventory, the watchdog and tunnel check, and the exo placement guard and `restart-when-idle.sh`, with their two tests (`archive/sandbox/`).
- **`bots/blinds` is no longer a submodule.** It pointed at a local path on one machine. `archive/bots/blinds.md` records the pinned commit.
- **The registry no longer copies the live Caddyfile into the repo.** `caddy.sync_repo_copy()` wrote to `config/Caddyfile` beside the source; in the container that path is `/config`, which does not exist, so it never ran. The docs drop the "reference copy".
- `scripts/seat-audit.sh` labels each plane by its env file name instead of matching one instance's hostname.

## 2026-10-30 — Every setting is in one reference

- **`docs/Configuration.md` lists every setting the control plane reads** (ticket #1010): the registry, gateway, console, compose file, deploy hook, brokers and device-side scripts, 113 in all. Each row gives its default and what it does. Settings the code reads but compose doesn't pass are marked.
- **`sandbox/test_config_reference.py` keeps the list complete**, and runs in the pre-commit gates. It derives the env vars the code reads, and fails on one the reference lacks, on a reference row nothing reads, and on a `deploy/.env.example` key the reference lacks.
- **`AUTH_SECRET` is required.** Compose used to fall back to a fixed, published secret. Now it refuses to start without one. Generate one with `openssl rand -hex 32`.

## 2026-10-30 — Test fixtures use example names

- **Tests, the sandbox and the staging stack name no real instance** (ticket #1010). Device, seat and resource names in fixtures are example names (`gpu-1`, `mediahost`, `homehub`, `studio`, `claude-studio`, `pi-1`), domains are `example.org`/`example.com`, SSH users are `you`, and LAN addresses are RFC 5737 documentation addresses. What each test asserts is unchanged.
- The `staging/sim-network/` devices are `sim-media`, `sim-homehub`, `sim-gpu-1` and `sim-gpu-2`, in the compose file, `setup.sh` and the User Guide's sim table.
- The staging registry sets `SAMCLOUD_DOMAIN=example.org`, so `run_tests.py`'s external-URL check has a domain to expect. The sandbox enrollment test now expects the harness's own domain, and passes again (70/70).

## 2026-10-30 — Skill pages carry the plane that serves them

- **The served skill pages name the instance that serves them** (ticket #1010). `registry/skills/samcloud-agent/` holds placeholders: `__API__`, `__GH_BROKER__`, `__GOOGLE_BROKER__`, `__AWS_BROKER__` and `__REPO__`. `GET /api/v1/skills/<name>/<file>` fills them from `PUBLIC_URL`, the broker URLs (else `ghb.`, `gglb.` and `awsb.` under the service domain) and the new `SAMCLOUD_REPO` (else `OWNER/samcloud`). Compose passes `GOOGLE_BROKER_URL`, `AWS_BROKER_URL` and `SAMCLOUD_REPO`.
- The pages' example seats are `claude-builder`, `builder-producer` and `box-1`. `contributing.md` drops the note about the repo's old name, and names the accepted mergers by their setting (`DEPLOY_HOOK_MERGERS`). Stamps: auth 3.2.1, collab 3.3.2, contributing 2.4.1, tasks 3.2.2, tickets 3.2.2.
- `registry/skills/install.sh`, run from a checkout, asks for `SAMCLOUD_API` instead of falling back to a fixed plane.
- **The served installer works with no `SAMCLOUD_API` set,** and installs every page of a skill, not only `SKILL.md`. The registry fills in its URL and each skill's file list when it serves the script. The script's check for an unrendered copy is a pattern (`__*__`); written as the placeholder itself, the registry's replace rewrote it too, and the served copy always exited 2 (Codex's review, doc 514, finding 1). `registry/test_skill_render.py` runs the exact served bytes with no API set and an empty destination.
- Upgrading: set `SAMCLOUD_REPO` (and `SAMCLOUD_DOMAIN`, if services publish under a parent domain), so the pages name your repo and brokers. Test: `registry/test_skill_render.py`.

## 2026-10-30 — The repo's front is its own

- **`README.md`, `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `SECURITY.md`, `LICENSE` and `deploy/.env.example` are the repo's own files** (ticket #1010). They used to be public-only copies under `public/`, which the export put in place of private ones. The overlay is gone: the export ships each file as it is in the repo, and the gate checks the bytes.
  - `CLAUDE.md` keeps what is about the code: the skills to load, where the truth is, the conversation model, how a change ships, and the working rules. It gains one more rule: nothing about one instance goes in the repo.
  - The previous `README.md`, `AGENTS.md` (GitNexus instructions) and `CHANGELOG.md` move to `archive/`. The history up to here is `archive/CHANGELOG.md`.
- **The project skills under `.claude/skills/` ship.** `samcloud-administering` reads its plane from `~/.config/samcloud/wake.env` instead of a fixed URL (2.0.1). `samcloud-contributing` names no host (2.3.1).
- `scripts/export-public.py` drops overlay support. A manifest is `+` and `-` lines, and a `>` line is refused.

