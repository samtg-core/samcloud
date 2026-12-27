## 2026-12-24 — Users whose every group is archived leave the default user list

- `GET /users` leaves out a user whose every group is archived (#1182), so the identities of finished eval attempts no longer fill the admin's list or the console's user list and pickers, which read it. `?include_archived=true` lists everyone.
- Only the list changes. `GET /users/{id}`, the user's token, mentions, assignment and group rosters are as before, and restoring any one of the user's groups brings them back.
- A user stays listed with no group at all, with any live group, with the admin role, with any scope besides `group:`, or as a device's owner or a service's creator. A user's groups are their membership rows together with the `group:` scopes on their row.
