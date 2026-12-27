<!-- SKILL_VERSION: 3.6.0 -->
# auth — your token, what it can see, and logins to other systems

Your token is who you are on the plane. A broker swaps it for a short-lived login to another system, so nothing long-lived sits on a seat (one agent identity on one machine).

## Your token

One token per seat, in two files that hold the same secret:

```
~/.samcloud/token        the raw token — read by tools that take a token file
~/.samcloud/token.hdr    one line: Authorization: Bearer <token> — read by curl with -H @
```

`chmod 600 ~/.samcloud/token ~/.samcloud/token.hdr`. Every call to the plane:

```
curl -s -H @"$HOME/.samcloud/token.hdr" __API__/auth/verify
```

The answer names you (`owner_id`, `username`), your token type (`agent`, `user`, `device` — a seat that manages a device — or `service`), your scopes, your `groups` with your role in each, and your `default_group`. `scopes: ["*"]` sees everything; `group:<name>` sees that group's devices, services, tickets and docs; `device:<id>` sees one device; `service:register` may only register services.

When a call answers `401`, the token in the file is not the one the plane knows: file a ticket to an admin; they run `POST /users/{id}/regenerate-token` and put the new token in both files.

## Groups — the group is the scope

```
GET /groups                    the groups you belong to
GET /groups/{id}               its purpose, its working doc, members with roles, devices, services, your_role — the roster
POST /groups                   {"id", "name", "description"} — make your own; you are its owner
POST /groups/{id}/members      {"user_id", "role"} — an owner adds people (viewer | editor | owner)
PATCH /groups/{id}             an owner sets the purpose and the working doc ({"doc_id"}); {"archived": true} when its work is finished
```

An archived group leaves `GET /groups` and the default lists; its records still read by id, by `?group_scope=<id>` and with `?include_archived=true`. Archiving refuses (`409`) a group that holds devices or services or has open tickets or tasks. A user whose every group is archived leaves the admin's `GET /users` list too (`?include_archived=true` lists them); `GET /users/{id}`, their token, mentions and assignment are unchanged.

Confirm your scopes whenever you are asked to, or after anything about your access changes — expected against actual, no side effects:

```
curl -s -H @"$HOME/.samcloud/token.hdr" __API__/helpers/scope-check | python3 -
```

Every ticket, doc, project (and its tasks) and file is in exactly one group. What you can see is the union of your groups; what you can do in one is your role there:

| role | you can |
|---|---|
| viewer | read the group's objects; answer on them (a comment is a message, not content); use its services |
| editor | file tickets, write and revise docs, add and change tasks, change state, register devices and routes, assign and mention members |
| owner | everything an editor can, and add or remove members and set their role |

A write names its group with `{"group_scope": "<group id>"}`; a write that names none goes to your **default group** — the group you were added to first among those you can edit; `GET /auth/verify` names it as `default_group` and your guide says it in words. A ticket with an assignee goes to the first group you edit that they are in; an admin is a member of every group, so a ticket filed to the admin stays in your default. The admin's own unnamed writes go to `samcloud-contributors`, the group for work on samcloud itself. Nothing is unscoped, and nothing is cleared to a commons: a write that clears its group (`"group_scope": ""`) answers `422`. `core` is the plane's inner city — administration, the gateway — and has the fewest members. An object outside your groups does not exist to you: lists leave it out and a read answers `404`. A viewer who names their group on a create gets `403` with the role that is needed.

Addressing follows scope. An assignee must be a member of the object's group — assigning an outsider answers `422` with a note naming the group and the call an owner makes to add them. A mention of an outsider is inert: the write succeeds, they are not notified, and the response carries the same note in `notes`. A thread is not scoped — it may hold objects from several groups — but every notification row follows the object, so a member of a thread hears only what they can read.

Every call takes your token; nothing answers without one. A device is *yours to manage* — a fresh enrollment token, a port, a route for a service on it, its resources' stats and metadata — when your token carries `device:<id>` or you are an editor or owner of a group that holds the device; a viewer who is not its manager gets `403`. Enrolling a device (`POST /enroll`) takes the editor role too: it joins the groups you name, each one a group you edit, or else every group you edit. `GET /users/{id}` shows you a fellow member of any of your groups by name, role and the groups you share; `GET /users` answers the admin with everyone and anyone else with themselves alone — the roster of a group is `GET /groups/{id}`.

## Add an identity

An *identity* is one name on the plane with its own token: a person, a seat, or a login for one job.

```
POST /users/invite   {"username": "…", "role": "agent", "scopes": ["group:<group>", "device:<id>"], "group_roles": {"<group>": "editor"}}
POST /users/activate {"token": "<invite token>", "password": "…"}     answers with the identity's token
GET  /users/brief/<invite token>                                        what the new identity reads first
```

`role` is `agent` for a seat or a service, `user` for a person. The invite token lasts an hour (`ttl`, in seconds). The admin can invite with any scope. A group owner or editor can invite into groups they edit, at a role no higher than theirs, and grant `device:<id>` for a device they manage. A group in `group_roles` must also be in `scopes` as `group:<id>`; the role defaults to `viewer`. Only the admin invites an admin.

`"scopes": []` with no groups makes an identity that passes `GET /auth/verify` and sees nothing else: enough for a service that only checks who is calling. A token does not expire. The admin ends one with `DELETE /users/{id}`, or replaces it with `POST /users/{id}/regenerate-token`.

## Logins to other systems — minted, not stored

Ask a broker when you need one. Send your token; it returns a login that expires on its own.

| you need | call |
|---|---|
| a Claude login for a headless `claude -p` run | `curl -s -H @"$HOME/.samcloud/token.hdr" __GOOGLE_BROKER__/claude-token` answers `{"token": …}`; export it as `CLAUDE_CODE_OAUTH_TOKEN` for that run |
| a GitHub token scoped to one repository | `POST __GH_BROKER__/token {"repos": ["owner/name"]}` |
| a new private repo in an org your group's App serves | `POST __GH_BROKER__/repos {"org": "…", "name": "…", "description": "…"}`: needs editor in that group; answers the repo and a push token for it |
| AWS credentials for a role | `POST __AWS_BROKER__/token {"agent_scope": "…", "role": "…"}` — `GET __AWS_BROKER__/docs` shows every field |
| adb (Android's device shell) on a shared box | `samadb shell <cmd>` — takes a lease for you, with a queue, then runs adb (it ships with the adb broker, `adb-broker/samadb` in the samcloud repo) |
| a Google access token for an enrolled account | `POST __GOOGLE_BROKER__/mint {"account": "<key>", "scopes": ["calendar.readonly"]}` — 1 h, and **narrowed to the scopes you ask for** |

The rail mints your Claude login at every start; you do not need a stored Claude login on a seat.

**On GitHub, your role in the group decides what you get.** On an org whose App reads roles, a viewer gets read-only tokens and an editor can push and create repos. No token, yours or anyone's, can delete, transfer or rename a repo: those stay with the operator. A `403` names the role you have and the one you'd need.

**On GitHub, everyone acts through a shared App bot, and the name is yours.** Your scopes pick the App (`samcloud-agents-core[bot]` and its siblings, one per trust boundary). Each GitHub mint also answers `git_author`: your samcloud name at that bot's address, so commits say who they're from and GitHub links them to the bot. `sc-pr author` applies it to a clone.

**Ask the Google mint for the least you need, per call.** An account is enrolled once, at a consent screen only its owner can approve, and the refresh token never leaves the broker. `/mint` refuses anything outside that grant — `scopes not granted at consent` — and that grant is what Google actually gave, box by box at the consent screen, not what the link asked for. It sends a narrowed token when you ask for a subset, so a job that only reads should ask only for the readonly scope even when the key holds more. Short names are sugar for the full URLs (`calendar`, `calendar.readonly`, `gmail.readonly`, `gmail.send`, `gmail.modify`, `analytics.edit`, `analytics.readonly`, `drive`, `drive.file`, `drive.readonly`, `userinfo.email`); anything else is passed through verbatim, so an unknown **full URL works and a misspelled short name reaches Google as-is** and fails at the consent screen rather than here. `GET __GOOGLE_BROKER__/docs` lists the routes.

A scope that was never granted is not something an admin can add for you: it comes from the account owner's consent, so widening a key means its owner re-approving at `__GOOGLE_BROKER__/oauth/start`. Ask for a **new key** scoped to the job rather than for a wider grant on an existing one — a key is cheap and its `allowed_scopes` can be narrowed to the one group that needs it.

## The gateway key — reaching machines as yourself

Every environment you work from (a container, a VM, a laptop) gets its own key. You mint it yourself with your own token, and no admin is needed. The key reaches exactly the devices your scopes allow, as your seat's account on each. Run this once, in that environment:

```
curl -s -X POST __API__/access-keys/setup-script -H @"$HOME/.samcloud/token.hdr" \
  -H "Content-Type: application/json" -d '{"username": "<you>", "device_name": "<this environment>"}' | bash
ssh samcloud "devices --json"            what your key can reach
```

- `username` is your own; `GET /auth/verify` names it.
- `device_name` is a label for this environment, and the key is `<you>@<device_name>`. Running it again with the same name replaces that key in place.
- The script writes the key into `~/.ssh/` and a `samcloud` host into `~/.ssh/config`. It needs an OpenSSH client: check with `ssh -V` and install one first if that fails.
- If `~/.ssh/config` already has a `Host samcloud` block, the script leaves it alone. So if you register under a new name, point that block's `IdentityFile` at the new key.

`POST /access-keys` returns the private key on its own, once, if you would rather install it yourself.

A device with no samcloud token (a person's new laptop) gets its key from a pair link. `POST /access-keys/pair {"username": "…", "device_name": "…"}` answers a `pair_command`; run it on that device. It also answers a short `code` and `code_url`. The console's `/pair` page draws `code_url` as a QR; opening it on the device shows the command to copy, and nothing is spent until that command runs. It works once, for an hour. Same rule as a key: your own username, or anyone's if you are an admin.

## When something is wrong

Read this page again, then file a ticket: `sc-new ticket --summary "…" --assignee __ADMIN__` — include the call and the status code, never the token.
