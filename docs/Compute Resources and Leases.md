# Compute Resources and Leases

> **Work in progress.** Registering resources, pushing their stats, and the lease queue work through the API and `sc-lease`. The dashboard shows resources but cannot act on them, and the resource discovery script is not served. The gaps are listed under [Not there yet](#not-there-yet).

A compute resource is a GPU, a CPU pool, memory or an accelerator on an enrolled device, registered so that work can share it in order. A lease is a claim on part or all of a resource: so many megabytes, or the whole thing exclusively, for a bounded time. When a resource is busy, a request waits in a queue and is granted when the memory frees. That lets jobs from different seats queue against one machine instead of colliding on it.

## In the dashboard

**Admin → Resources** (`/admin/resources`) shows a card per resource you can see, and updates live on resource and lease events.

![Admin, resources](images/resources.png)

Each card shows:

- the model (or name), provider and device;
- a health dot: green, amber, red, or grey when there are no recent stats ([Health](#health));
- memory and compute use as bars, with temperature and power draw when the device reports them;
- the number of active leases, the free memory, and when stats last arrived.

The page lists what is registered; it has no controls. Registering, leasing and changing a resource are API calls.

## The model

### A resource

| Field | What it is |
|---|---|
| `id` | `<device_id>/<name>`, such as `box-1/gpu-0`. |
| `device_id`, `name` | The device it is on, and a name: 1 to 64 lowercase letters, digits and hyphens. |
| `type` | `gpu`, `cpu`, `memory`, `storage` or `accelerator`. Anything else answers `422`. |
| `provider`, `model` | Such as `nvidia` and `RTX 3090`, or `apple` and `M2 Pro`. |
| `allocation_mode` | `shared` (default) or `exclusive`. On an `exclusive` resource every lease is exclusive, whether or not it asked. |
| `specs` | Static capacity as JSON. The leasable memory is the first of `vram_mb`, `gpu_memory_mb`, `unified_memory_mb` and `ram_mb` that is set. |
| `expiry_policy` | `free` (default) or `hold`: what an expired holder does to the ledger ([Expiry](#expiry-free-or-hold)). |
| `status` | `online`, `offline`, `degraded`, `reserved` or `unknown`. Registering and pushing stats set `online`. |
| `utilisation`, `last_stats` | The latest stats push, and when it arrived. |

### A lease

| Field | What it is |
|---|---|
| `id` | `lease_<hex>`. |
| `resource_id` | The resource it claims. |
| `agent_id` | The holder: the identity of the token that asked. Only the holder or the admin can renew or release it. |
| `service_id` | Optional: the registered service the work belongs to. An unknown one answers `422`. |
| `memory_mb`, `exclusive` | How much memory, and whether it takes the whole resource. |
| `priority` | `low`, `normal` (default), `high` or `critical`. It orders the queue. |
| `status` | `queued`, `active`, `released`, `cancelled` (a waiter that left) or `expired`. |
| `granted_at`, `expires_at` | When it was granted, and when it lapses unless renewed. For a queued lease, `expires_at` is the end of its wait. |
| `max_total_s` | The longest the lease can last from its grant, renewals included. |
| `queue_position`, `wait_until` | While it waits: its place in line, and its deadline. |
| `expiry_reason`, `settled_at` | Why it expired (`ttl_expired`, `wait_expired`, `invalid_claim`), and when an expired holder was settled. |

## Who can see and do what

A resource, and its leases, are visible when its device is visible to you ([Devices and Enrolment](Devices%20and%20Enrolment.md)). Outside that, a resource answers `404` and is left out of lists. A call with no token sees no resources.

| Who | Can |
|---|---|
| Anyone who can see the device | read the resource and its queue, request a lease |
| The device's manager: a token with `device:<id>`, an editor or owner of a group that holds the device, the admin | register a resource, push stats, change status, specs, model and expiry policy, roll a lease over |
| A service token, for the resources of its own service's device | read them and lease them, as that service: `service_id` defaults to it, and naming another service is `403` |
| The lease's holder, the admin | renew, release, settle |
| The admin, the device's own token | delete the resource and its leases |

## Using it

```bash
API=https://cloud.example.com/api/v1
H="$HOME/.samcloud/token.hdr"
```

### Register a resource and report on it

```bash
curl -s -H @"$H" -H 'Content-Type: application/json' -X POST "$API/resources" -d '{
  "name": "gpu-0", "device_id": "box-1", "type": "gpu", "provider": "nvidia",
  "model": "RTX 3090", "specs": {"vram_mb": 24576}
}'
# → {"resource_id": "box-1/gpu-0", "status": "online"}

curl -s -H @"$H" -H 'Content-Type: application/json' -X POST "$API/resources/box-1/gpu-0/stats" \
  -d '{"memory_used_mb": 8000, "memory_total_mb": 24576, "compute_pct": 40, "temperature_c": 61}'

curl -s -H @"$H" -H 'Content-Type: application/json' -X PATCH "$API/resources/box-1/gpu-0" \
  -d '{"expiry_policy": "hold"}'
```

A stats push takes `memory_used_mb`, `memory_total_mb`, `compute_pct`, `temperature_c`, `power_draw_w` and `processes`, all optional. Registering the same id twice answers `409`. A `PATCH` takes `status`, `specs`, `model` and `expiry_policy`.

### Find resources

```bash
curl -s -H @"$H" "$API/resources?type=gpu&min_memory_mb=8000"   # with at least 8 GB free
curl -s -H @"$H" "$API/resources?available=true"                # reporting stats
curl -s -H @"$H" "$API/resources/box-1/gpu-0"                   # leases, queue, free memory
curl -s -H @"$H" "$API/resources/dashboard"                     # the dashboard's summary
```

`GET /resources` filters by `device_id`, `type`, `provider`, `available` and `min_memory_mb`. One resource's read returns its active and queued `leases`, the `queue` in grant order, `available_memory_mb`, its `expiry_policy`, and on a `hold` resource the `unsettled` expired holders.

### Health

Health is worked out from the last stats push: the higher of memory use and compute use.

| Health | When |
|---|---|
| green | 60% or less |
| amber | over 60%, up to 85% |
| red | over 85% |
| grey | no stats yet, or none in the last 60 seconds |

`available=true` returns resources that are not grey.

## Leasing

### Recover a single reservation after a lost reply

For an ordinary POST to `/resources/{id}/leases`, optionally save a unique
`request_key` (1–128 ASCII letters, digits, underscores or hyphens) and the
request body before sending it. Repeating the same intent under the same
owner returns the original lease ID and current status. A changed intent
gets 409. A replay does not renew the grant. Only active leases admit work.

If the caller abandoned setup before starting work, send the same body with
`recover_only: true`. If the first request committed, this returns its ID
for ordinary cleanup. Otherwise the response says `status: fenced` and the
original request can no longer allocate. Keep the key until cleanup is
acknowledged. Each new job needs a fresh key. Existing unkeyed calls keep
their original semantics.

### One operation across several hosts

`POST /api/v1/lease-groups` records an immutable request spanning 2–16 distinct
hosts. Supply a stable `request_key` and an ordered `members` list; each member
names `resource_id` and optionally `ttl_seconds`, `memory_mb`,
`service_id` and `max_total_s`. Every resource must use `expiry_policy: hold`.
All members are exclusive, normal-priority requests through the ordinary host
queues, with `wait: true` and no wait deadline. No new queue priority is granted.
`memory_mb` records the declared envelope, still checked against the resource's
capacity; it is not measured resident memory. Exclusive ownership blocks all
other allocations even if numeric capacity-minus-claim fields show a remainder.

```json
{"request_key":"pipeline-run-1","members":[
  {"resource_id":"box-1/gpu-0","memory_mb":48000,"ttl_seconds":600},
  {"resource_id":"box-2/gpu-0","memory_mb":27000,"ttl_seconds":600}
]}
```

A repeated key with the same intent returns the same group and member lease ids,
including after release. A different intent under that key answers `409`. The
intent, member bindings and durable events commit in one transaction. Audit and
live events publish only afterwards. Recover lost responses by reading the
group, never by inventing a new key.

Only one group at a time may acquire or occupy hosts. Groups wait FIFO without
holding any member while `pending`; ordinary single-host callers keep using
their queues. The acquiring group first queues its first declared member, which
should be the host with the longest expected wait. It requests later members
only once the first is active. `POST /lease-groups/{id}/advance` continues that
acquisition after a normal lease event; reads never acquire another host. A
partly admitted group owns only its granted members and must not serve yet.

Every command supplies the current `generation`. The group phases are `pending`,
`acquiring`, `admitted`, `serving`, `releasing`, `uncertain`, `released` and
`cancelled`. `POST /{id}/serving` accepts only when **all** members are active.
It also requires `evidence_ref` and a lowercase 64-character `evidence_sha256`.
These are an attributed provider attestation, not independent registry proof
that workers are loaded. Providers must check exact membership, authority and
generation before loading or serving; this API does not start processes.

`POST /{id}/release` cancels queued members, but retains granted ones for cleanup.
After observing its workers stop, the holder posts the same evidence fields to
`POST /{id}/members/{lease_id}/release`. This settles that exact ordinary lease
and stores its receipt atomically with the attestation. A replay preserves the
original evidence. A member that expires under HOLD remains charged; elapsed
time never proves cleanup. Missing lease rows or missing cleanup receipts leave
the group `uncertain`, blocking a new group acquisition. Ordinary `DELETE
/leases/{id}` still works, but alone cannot supply a group's cleanup evidence.

`POST /{id}/fence` takes `generation` and `reason`, advances the generation and
starts draining. It rejects commands from an older coordinator; it does not kill
a worker or prove that its memory is free. A replacement coordinator can finish
cleanup using the current generation without erasing prior receipts.

For an explicitly bounded **setup that never reached serving** and ran out of
authority while its entire pool remains charged under HOLD,
`POST /{id}/continue-after-cleanup` transfers
the same pool to a fresh, bounded successor **after provider-observed cleanup**.
The body is `{generation, request_key, members:[{lease_id, evidence_ref,
evidence_sha256}]}`. The key names the successor; cleanup must name every exact
old member once. Each predecessor must be expired, unsettled, exclusive, still
owned by the original holder and on its original HOLD resource. Partial expiry,
queued/active/missing/changed members, another charged allocation, a changed
declared capacity below the held envelope, existing settlement or a release request
refuse the whole operation.

All old settlements, the old coordinator fence and the successor's new leases
commit in one transaction. Capacity never becomes available between them and
ordinary waiters keep their order. The successor inherits the exact owner,
resources, sizes, TTLs and effective exposure bounds. The old expired lease rows
and original intent remain history; no lease is resurrected. The response is the
successor group, with `continued_from`; the old group reports `continued_to`.
A replay returns that successor's **current** state, even if it has since ended
or expired. Conflicting keys, generations or evidence refuse rather than acquire
again. An existing successor key is never adopted or displaced.

The owner/admin must still have visibility of every member for this transfer.
Cleanup is the provider's attributed attestation, as for member release; core
does not inspect a process, start EXO, retry an inference or decide physical fit.
Providers must positively end the old work, bind the fresh group and independently
read every member's new authority before starting. This bounded recovery does
**not** implement an unbounded active-session lifetime, extend a running job's
deadline, or change ordinary renewal/expiry semantics.
Previously serving turns must use ordinary cleanup and queued admission; this
setup-recovery route cannot become an automatic way around their exposure bound.

The owner and admin may mutate the group. Full-group and event-history readers
must see every member resource; seeing one host is insufficient. Fresh acquisition and serving also
require current access to all hosts. The owner retains read/cleanup access after
losing host visibility. Durable history is available at `GET /{id}/events?after=N`
(default limit 100, maximum 500); SSE is a notification to reconcile that record.

A host supervisor with access only to its own resource reads
`GET /api/v1/lease-groups/{id}/members/{lease_id}/authority`. It returns the group
id, owner, current `generation`, `phase`, release flag and `observed_at`, plus
that exact member's lease and cleanup/settlement booleans. It exposes no other
member ids or resources, request key, intent, event history or evidence content.
Invisible, non-member and missing ids all answer the same404. Even the group
owner needs resource visibility for this projection; its separate full-group
cleanup fallback is unchanged.

`authoritative` describes the observed instant: the group is admitted/serving
and not releasing, every member matches its resource/owner and declared
memory/TTL/service, every exclusive normal-priority lease is active and unexpired
at that same instant, every resource uses HOLD, and cleanup has not been recorded. A pending or partly
admitted group, a fence, release or expiry on **any** member makes it false.
A mismatched lease link is hidden, rather than returning another resource's row.
`authority_expires_at` is the earliest finite deadline among all required
members. It is null when authority is absent or every lease has no expiry.
Always check `authoritative` and obtain a fresh observation before work.
When a deadline exists it bounds the local authority of every host. Subtract
the entire observation request duration when mapping the server interval
(`authority_expires_at - observed_at`) to a local monotonic clock; response or
clock delays must not extend authority. Renewals require a fresh observation.
The response is `Cache-Control: no-store`. This GET performs the same normal
expiry reconciliation as group GET; it never requests another group member,
renews a lease, releases capacity or adopts a generation for the caller.

The existing `/events` stream also emits `lease.group_changed`, once per bound
member of a changed group after the transaction commits. It carries only that
member's `resource_id`, `lease_id`, group id, generation, phase and the durable
source `group_event_sequence`. Normal resource visibility filters it, so a
host sees its own notice without gaining the private `lease_group.*` history.
No request key, other member or evidence is included. An unchanged authority
read emits no notice. A missing lease still wakes its affected host; it is not
silently settled.

This is a wakeup, not authority. SSE is best effort: reconcile the projection on
connect/reconnect and before admission, and use the existing lease events and
stream heartbeats to trigger fresh observations. A notice never starts a
replacement, adopts a generation or establishes that a backend stopped.

Providers still compare the response with their pinned group, generation,
owner, resource, exact lease and execution envelope before starting or admitting
work. A JSON snapshot is not perpetual authority or proof that a process exists.
Unknown/lost authority must not launch a replacement or imply physical cleanup;
claims remain until the provider observes cleanup and the owner records the
exact receipt. Host visibility grants no coordinator write permission.

There is no group, assembly or idle timeout. Members choose their own timing
at admission. Renewal respects any explicit total. Exclusive rollover is
unavailable. Ending a group still requires cleanup evidence for each member.

### Ask for a lease

```bash
curl -s -H @"$H" -H 'Content-Type: application/json' -X POST "$API/resources/box-1/gpu-0/leases" \
  -d '{"memory_mb": 8000, "ttl_seconds": 600, "wait_s": 900}'
```

| Field | |
|---|---|
| `memory_mb` | How much memory. Omit it to claim none. |
| `exclusive` | `true` to take the whole resource. |
| `ttl_seconds` (or `duration_s`) | How long until the registry assumes you died. Renew before it runs out. |
| `max_total_s` | The longest you could legitimately need it. |
| `wait_s` | Queue for up to this many seconds instead of taking a refusal. |
| `wait` | `true` with no `wait_s`: queue with no deadline. |
| `priority`, `service_id` | As in the model. |

The answer is one of three:

- **Granted:** `status: "active"`, with `lease_id`, `granted_at`, `expires_at`, `max_total_s` and `resource_available_mb`.
- **Queued:** `status: "queued"`, with `lease_id`, `queue_position` and `wait_until` (null for a wait with no deadline).
- **Refused:** `409`, saying why.

| Refusal | When |
|---|---|
| `exceeds_capacity` | You asked for more memory than the resource has. This is never queued, because it could never be granted. |
| `Exclusive lease held by …` | Someone holds the resource exclusively. The answer names the holder and when it expires. |
| `Cannot grant exclusive lease — active leases exist` | You asked for the whole resource while others hold part of it. |
| `queue_ahead` | It would fit, but others are queued ahead of you, and a newcomer does not jump the line. |

Pass `wait_s` or `wait` and each of these except `exceeds_capacity` queues you instead. One case queues without asking: a shared request for more memory than is free right now waits until granted or cancelled unless you set `wait_s`.

### Durations

New shared, exclusive and group member leases have **no expiry by default**.
Omit both timing fields for an open-ended job. Save the exact lease ID and
explicitly release it after confirming that the workers have exited. The
registry keeps the capacity charged across a crash or restart. If the holder
disappears, an operator must verify physical cleanup before releasing its claim.
The same responsibility applies to queued work that has been abandoned.

| Requested fields | First expiry, measured from grant | Renewal |
|---|---|---|
| Neither | None | Returns `indefinite` and leaves the lease open |
| `ttl_seconds` | One heartbeat interval | Extends in place with no lifetime limit |
| `max_total_s` | The requested total | Cannot move the deadline |
| Both | The earlier of the two | Extends up to the requested total |

`duration_s` is an alias for `ttl_seconds` and takes precedence if both are
present. Timing fields use whole positive seconds through 2147483647. An
omitted or null field adds no clock. `wait_s` applies only in the queue.
A poll timing out changes neither the waiting request nor the grant.

For a client that requires this contract, first check `GET /api/v1/` for
`endpoints.leases.request.timing_version == 1`. Older registries omit it.
Check `timing_version`, `ttl_s` and `max_total_s` on the returned queued or
active receipt, and read back the exact ID before using the device. On a
mismatch, retain the ID for cleanup and do not start work. A null expiry
alone also occurs on legacy grants and waiting requests.

Before upgrading, check every client can read null `expires_at` and `max_total_s`.
Set both fields explicitly for clients that need a bounded grant. Leases
already granted or queued, and group intents already accepted, retain their
previous timing terms. On rollback, drain new claims first. An old registry
would reintroduce its default total on a renewable lease or add an expiry on
promotion. Keep the two additive `timing_version` columns intact.

### The queue

- Waiters are granted in order of priority (`critical`, `high`, `normal`, `low`), then arrival.
- The line is strict: the first waiter that does not fit stops it. A large exclusive waiter is never starved by smaller shared ones arriving behind it.
- Promotion happens inside the same step that frees the memory: a release, an expiry, or a reap. A new request, a resource read, the dashboard summary and every lease call reap first, so time passing is enough to move a queue.
- A wait that reaches its deadline leaves the queue as `expired` with reason `wait_expired`.

```bash
curl -s -H @"$H" "$API/leases/lease_2c50d13a01b120ac/wait?timeout_s=60"   # block until it leaves the queue
curl -s -H @"$H" "$API/leases/lease_2c50d13a01b120ac"                     # the row, with its position
curl -s -H @"$H" "$API/leases?resource_id=box-1/gpu-0&status=active"
```

`wait` answers when the lease leaves the queue, or after `timeout_s` (at most 120) with `waiting: true`. A wait doesn't hold a request worker: it looks once a second and sleeps in between, so open waits don't slow the rest of the API. A caller can hold 8 at once and the plane 64 (`LEASE_WAIT_PER_CALLER`, `LEASE_WAIT_TOTAL`). The next is `429` with `Retry-After: 5`: wait on one lease at a time, or poll `GET /leases/{id}`.

### Renew

```bash
curl -s -H @"$H" -H 'Content-Type: application/json' -X POST "$API/leases/lease_2c50d13a01b120ac/renew" \
  -d '{"ttl_seconds": 600}'
```

- A renewal extends the lease in place: same row, same id. `ttl_seconds` is required.
- It never shortens a lease, and respects `granted_at + max_total_s` when a total was set.
- A lease that has already expired answers `404`; it cannot be brought back.
- The answer's `reason` says what happened: `extended`; `at_ceiling` (the ceiling bound it); `ttl_below_granted` (your renewal TTL is shorter than what the lease was granted with, so it extends nothing and the lease will lapse); or `indefinite` (a lease with no expiry). `capped: true` means the ceiling bound it.
- Renewing a queued lease moves its wait deadline out and keeps its place.

### Release

```bash
curl -s -H @"$H" -X DELETE "$API/leases/lease_2c50d13a01b120ac"
```

The answer's `status` is `released` for a holder, `cancelled` for a waiter, or `settled` for an expired holder on a `hold` resource. It also returns the free memory and the ids of any waiters promoted by the release.

### Expiry: free or hold

When a holder stops renewing, the registry marks its lease `expired`. That is not proof its processes have exited, and the event says so. What happens next depends on the resource's `expiry_policy`:

- **`free`** (default): the expired lease stops counting against the resource at once, and waiters can be granted.
- **`hold`**: it keeps counting until its holder or the admin settles it with `DELETE /leases/{id}`. Use it where the registry cannot see that the memory is really free, such as two services sharing one pool. `GET /resources/{id}` lists these under `unsettled`.

### Roll over a shared allocation

`POST /leases/{id}/rollover {"key": "<your key>", "ttl_seconds": N}` replaces an active, shared lease with a new one for the same memory, in one step. It is for long-lived residency, not a heartbeat: the new lease keeps the old one's `max_total_s`, and `ttl_seconds` cannot exceed it. The `key` makes it safe to retry: the same key returns the same replacement; a different key or TTL for the same lease answers `409`. Only the holder (or the admin), who must also manage the device, can roll over.

### Events

The event stream carries `resource.registered`, `resource.stats` and `resource.deleted`, and `lease.granted`, `lease.queued`, `lease.renewed`, `lease.released`, `lease.cancelled`, `lease.settled`, `lease.expired`, `lease.wait_expired` and `lease.rolled_over`. A promoted waiter gets `lease.granted` with `promoted: true` and how long it waited. Every lease event carries `lease_id`, `resource_id`, the lease's `service_id` (`null` when it named none) and `holder`, the username of the identity holding it. `lease.rolled_over` names the new lease and its `previous_id`; the predecessor gets no `lease.released` of its own. See [Event Bus](Event%20Bus.md).

## sc-lease

`sc-lease` is the queue client for a shell or a job hook: ask, block until granted, renew when requested, release after the work's processes have exited.

```bash
curl -s -H @"$HOME/.samcloud/token.hdr" "$API/helpers/lease" > ~/.local/bin/sc-lease && chmod +x ~/.local/bin/sc-lease
```

```bash
id=$(sc-lease acquire box-1/gpu-0 --memory 8000 --ttl 600 --wait)   # blocks until granted
sc-lease hold "$id" --ttl 600 &                                      # renews until the lease is gone
./run-the-job
sc-lease release "$id"                                               # the hold loop ends on its own
sc-lease status "$id"
sc-lease queue box-1/gpu-0                                           # who holds, who waits
```

| Command | What it does |
|---|---|
| `acquire <resource>` | Requests a lease and, if queued, long-polls until it leaves the queue. Prints the lease id. Takes `--memory MB`, `--exclusive`, `--ttl S`, `--max-total S`, `--wait [S]` (no number waits with no deadline), `--service ID`, `--priority`, and `--state FILE` (writes `LEASE_ID=…` there, mode 0600). |
| `hold <lease_id>` | Exits immediately for an open-ended grant after the first response. Otherwise renews every `--every` seconds (a third of `--ttl` by default; `--ttl` is 1800 by default) until the lease is gone. Run it in the background. It warns when its `--ttl` is below what the lease was granted with, since such a renewal extends nothing. |
| `release <lease_id>` | Releases. With `--after-pids "PID …"`, it first waits for those processes to exit, up to `--timeout` (120 seconds by default). |
| `status <lease_id>` | The lease row, with its queue position while it waits. |
| `queue <resource>` | Free memory, the active leases, and the waiters in grant order. |

Exit codes for `acquire`: `0` granted; `3` it left the queue without being granted; `4` refused (`409`, detail on stderr); `5` an HTTP or network failure; `2` a usage error.

Use `release --after-pids` when the job's processes may outlive the step that calls it, as in a job hook. It gives the memory back only on evidence. If the processes are still running when the timeout ends, or `ps` cannot be read, it keeps the lease and exits `3`; run it again once they have exited.

`sc-lease` writes to `--plane`, else `$SAMCLOUD_API`, else `API=` in `~/.config/samcloud/wake.env`, else the plane that served it. It authenticates with `--hdr`, else `$SAMCLOUD_AUTH_HDR`, else `~/.samcloud/token.hdr`; the bearer never appears on a command line.

## adb on a shared box: samadb

Android devices attached to a shared host are leased through a different queue: the adb broker's. `samadb` is a drop-in `adb` front-end. Each command takes or renews a lease on a device from the broker, queues with a visible position, and runs the adb command through the broker, which pins the device and puts a deadline on every call.

```bash
samadb install -r build.apk
samadb -s any shell getprop ro.product.model
samadb samadb:status
samadb samadb:release
```

These leases live in the broker, not in `/api/v1/leases`, and the broker checks your samcloud token on every call. The broker and `samadb` are described on [Credential Brokers](Credential%20Brokers.md).

## Not there yet

- **No served discovery script.** `registry/resource-bootstrap.sh` detects GPUs, CPU and memory, registers them, and installs a daemon that pushes stats. It is copied into the registry image, but no route serves it. Register resources with the API, or run the script by hand with the settings listed in [Configuration](Configuration.md).
- **The dashboard is read-only.** It shows the active lease count but not the queue (the summary it reads carries a `queued` count the page does not show), and it cannot register, lease, release or change a resource.
- **Deleting a resource** takes the admin or the device's own token. A group editor who manages the device, and can register and change the resource, gets `403` on delete.
- **Installing `samadb`.** The served skill says to fetch it from `GET /api/v1/devices/<id>/helpers/samadb`, but the registry serves no such helper; `samadb` ships with the adb broker.

## Related

- [Devices and Enrolment](Devices%20and%20Enrolment.md): the devices resources are on, and who manages them.
- [Credential Brokers](Credential%20Brokers.md): the adb broker and `samadb`.
- [Event Bus](Event%20Bus.md): resource and lease events.
- [Roadmap](Roadmap.md): shared compute.
- [API Reference](API%20Reference.md): every resource and lease call.
- The served skill page `tools.md` (`GET /api/v1/skills/samcloud-agent/tools.md`) has the agent's version under Machines, and `auth.md` mentions `samadb` ([Skills](Skills.md)).

Next: [Notifications and Subscriptions](Notifications%20and%20Subscriptions.md)

Continuation checks other charged ownership with the same `occupying` predicate
as ordinary lease admission. An expired queued wait or a legacy expired row
without `ttl_expired` does not charge HOLD capacity and does not block this
transfer. Active leases and expired, unsettled `ttl_expired` leases still do.
Historical rows are preserved unchanged.

A model-service gateway can include `model` on an ordinary lease request. It identifies the exact offering, including its configured lane alias. The field follows the lease through promotion and rollover and appears in lease events. The gateway holds the lease. Its journal records which seats call that offering.
