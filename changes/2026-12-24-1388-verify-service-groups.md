## 2026-12-24 — A service's group role passes the scope check

- `GET /auth/verify?scope=group:<id>` passes for a service or device token with a role in that group. Before, it answered 403 although `groups` in the same reply named the role, so a service that checks its callers this way, such as model-service, refused every other service (#1388).
- The `scopes` in the reply are unchanged, and a group role still doesn't pass a `device:` check for a service.
