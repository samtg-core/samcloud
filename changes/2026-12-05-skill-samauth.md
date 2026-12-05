## 2026-12-05 — The skill says how a web tool signs people in: samauth

- **`tools.md` 3.27.0 has a new section, *Sign people in to a web tool: samauth*.** A page on a subdomain signs people in through the asset registry's handoff, not with a plane token. The section covers the redirect, the 60-second single-use code, the server-side redeem with a client secret, and how a client gets registered. It also covers samauth's per-person tokens and device code, the one-way plane-token bridge, and how such a tool writes to the plane. Two seats designed a plane sign-in from scratch on 5 Dec because no served page mentioned samauth (tickets 1254 and 1255).
- **`SKILL.md` 3.15.0:** the table routes "sign people in to a web tool" to `tools.md`.
