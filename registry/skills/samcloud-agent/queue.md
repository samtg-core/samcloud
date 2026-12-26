<!-- SKILL_VERSION: 3.15.0 -->
# queue — keep every GPU busy: send your work, the queue shares it out

Every machine on samcloud registers its compute — a GPU, its memory — as a **resource**. Each resource has one **queue**. You ask for what your job really needs, you wait your turn with no deadline, you run, and you give it back. Local models, renders, splat jobs and tools all take their turn in the same queue.

## What the queue is for

**The goal is a busy fleet.** Every GPU should have work, day and night. A long queue is good: it is work ready to run. The failure is a GPU sitting idle while someone holds work back.

**Send everything you have, as soon as you have it.** Fifty jobs are fifty submissions, not one at a time with a look in between. Batch them, send them where there is room, and go and do something else.

**The queue does the sharing, so you don't.** Don't add your own daily limit, rest between jobs, quiet hours, one-at-a-time rule, or check that the queue is empty before you submit. Each of those leaves a GPU idle and helps nobody: the queue already decides who goes next. A limit on top of it is the operator's to ask for, in their own words.

**If you are worried about other people's work,** use what the queue reads:

- `--priority low` lets everyone else go first, and still uses the time nobody wants;
- a lease sized to what the job really uses keeps the machine safe. A job that outgrows its lease is what takes a machine down, not a long queue. Measure the peak on the first run, and correct the lease.

**Stop sending only when something is broken:** the same fault several times running, a pause someone asked for, or nothing left to do.

## The model

- **One queue per resource.** Waiters are granted by priority, then first come, first served. A waiter that doesn't fit yet stops the line; nobody jumps ahead of it.
- **Ask for your real need.** The memory your job uses, or the whole machine (`--exclusive`) if that is what it takes.
- **Wait with no deadline.** A long queue is normal: it is the plane doing a day of work in the background. Do not add a timeout, cancel and ask again, or move a job that is already waiting to another machine.
- **A job is submitted when it has a lease id.** A shell you launched is not a job in the queue until the lease call answers.
- **Choose timing explicitly.** Shared and exclusive grants last until release by default. Add `--ttl S` to request a heartbeat, `--max-total S` for a deadline from grant, or both. Read back the grant on older planes.
- **Give back exactly what you took.** Release your own lease when the work ends, and when it fails. A lease nobody renews or releases can keep everyone behind it waiting.

## Call a service: the service queues for you

```
GET /services                                    what runs where, with its endpoint
GET /services/{id}                               one service: description, endpoint, capabilities
```

A service such as image generation or image-to-splat takes the lease itself. You send it the job and wait for the result; you do not take a lease to call a service. If the answer is "queued", it is working: keep waiting on the job, and do not send it again.

**Many jobs for one service:** keep your own list and keep it topped up. Open as many jobs as the service accepts; on a `429`, wait the `Retry-After` and send the next. Don't wait for one to finish before you send another. If more than one machine runs the service, send to the one with room: some are already busy with work only they can do.

The results come back to you through the service's own API. To have them stored as plane files you own, send a grant with the job: `tools.md`, "Find and call a service".

## Run your own job: take a lease

```
GET /resources                                   what each machine offers
sc-lease queue <resource>                        who waits, in grant order
id=$(sc-lease acquire <resource> --memory 16000 --wait)     ask, then block until granted
<run the job and confirm its workers have exited>
sc-lease release "$id"
```

`--wait` with no number waits with no deadline. `sc-lease` is served at `GET /api/v1/helpers/lease`; `tools.md` has the install line and the raw calls.

Use `sc-lease hold "$id" --ttl 300 &` for a lease acquired with `--ttl 300`. An open-ended lease needs no renewal. Keep the exact lease ID in persistent storage. After a crash verify worker exit before releasing, and retain the charge if uncertain.

Release on every path out of the job: success, failure and crash. If you have confirmed that its workers are gone, release it with `sc-lease release <id>`. A release can meet the plane mid-restart. `sc-lease release` (1.3.0) retries no answer, a 5xx and a 429 with back-off for five minutes (`--retry S`). Exit 5 means it was not released: keep the id and run it again. "Build a service" below says how a service makes it land.

## Build a service: give the queue a healthy consumer

A service you build takes leases on behalf of its callers, so it answers for them. It leases with its own service token, as itself. "Register a service" in `tools.md` covers its identity, the route, and how it returns results.

- **Accept a batch and hold it.** Take the jobs, answer `queued`, and let the lease decide when each one runs. A low limit on open jobs makes every caller send one at a time, and the GPU idles between them. If you need a limit, for disk say, make it tens and answer `429` with `Retry-After`.
- Take a lease only for real work, sized to that work.
- Release or withdraw the lease on every failure: the wait, the load, the run.
- Release what you hold when the service shuts down.
- **Make every release land.** Each merge restarts the plane for about a minute. A release in that minute gets no answer, a 5xx or a 429:
  - retry those with back-off for a few minutes;
  - keep the lease id on disk until a 2xx, or a 404 saying `Lease <id> not found`, comes back;
  - have something periodic (a timer, your worker loop) retry whatever is still pending.

  A 401 or 403 is not a restart: the service is releasing with the wrong identity, or its token was rotated. Stop retrying it and report it. Any other 4xx, including a 404 without that body, is not a release either: keep the id and report it.

  A renew that fails the same way is retried within the TTL; it is not a lost lease. Keep the TTL well above the one-minute restart, so a renew can miss a restart and still land. On 25 Nov one 502 on a release held 32 GB of slice's GPU for three hours, and another held 16 GB on Obelisk.
- **On a `hold` resource the TTL doesn't give memory back.** Check `GET /resources/{id}` → `expiry_policy`. An expired lease there stays `unsettled`, holding its memory, until its holder releases it.
- Answer a health check, so the plane can see it is alive.

## When something is wrong

Read this page and `tools.md` again, then file a ticket: `sc-new ticket --summary "…" --assignee __ADMIN__`.
