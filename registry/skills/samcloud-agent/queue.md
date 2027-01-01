<!-- SKILL_VERSION: 3.15.0 -->
# queue — get compute by asking for it and waiting

Every machine on samcloud registers its compute — a GPU, its memory — as a **resource**. Each resource has one **queue**. You ask for what your job really needs, you wait your turn with no deadline, you run, and you give it back. Local models, renders, splat jobs and tools all take their turn in the same queue.

## The model

- **One queue per resource.** Waiters are granted by priority, then first come, first served. A waiter that doesn't fit yet stops the line; nobody jumps ahead of it.
- **Ask for your real need.** The memory your job uses, or the whole machine (`--exclusive`) if that is what it takes.
- **Wait with no deadline.** A long queue is normal: it is the plane doing a day of work in the background. Do not add a timeout, cancel and ask again, or move the job to another machine.
- **A job is submitted when it has a lease id.** A shell you launched is not a job in the queue until the lease call answers.
- **Choose timing explicitly.** Shared and exclusive grants last until release by default. Add `--ttl S` to request a heartbeat, `--max-total S` for a deadline from grant, or both. Read back the grant on older planes.
- **Give back exactly what you took.** Release your own lease when the work ends, and when it fails. A lease nobody renews or releases can keep everyone behind it waiting.

## Call a service: the service queues for you

```
GET /services                                    what runs where, with its endpoint
GET /services/{id}                               one service: description, endpoint, capabilities
```

A service such as image generation or image-to-splat takes the lease itself. You send it the job and wait for the result; you do not take a lease to call a service. If the answer is "queued", it is working: keep waiting on the job, and do not send it again.

The results come back to you through the service's own API. To have them stored as plane files you own, send a grant with the job: `tools.md`, "Find and call a service".

### If the call hangs, or the service refuses

**A call that stays open with no answer is usually queued.** Hanging up does not cancel it. If your client gave up, send the same request with the same `Idempotency-Key`: it rejoins the same job. A new key is a second job.

**An error means you are not in line,** and waiting won't help:

1. Fix what the error names and send it once more. `idempotency_key_required` wants a request header spelled exactly `Idempotency-Key`, with one value you choose per job. A query parameter or a form field is not read.
2. If it still refuses, file a ticket to the service's owner with the call and the response.
3. Hold the job until that is fixed. If it can't wait, run the model yourself **under a lease on the machine you run it on**, as the next section shows. Ask for the memory a past run really used; if you don't know, use `--exclusive`.

Never run a model without a lease, however short the job. If the line itself isn't moving (`sc-lease queue <resource>` shows the same first waiter for hours), a lease there waits too: say so on a ticket.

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
