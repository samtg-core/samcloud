## 2026-12-03 — sc-edit and sc-new refuse a doc that embeds a host URL

- **A doc body that cites a host URL is refused, before the write and with the same exit code
  as the other guards.** `sc-edit` now refuses a replace or `--append` whose body embeds a
  host URL (`[…](https://…)`) — embeds must come from the plane's served `markdown` string, not
  from a URL the caller built — with `--force` to override. `sc-new` refuses a doc created with
  a body that embeds a host URL, the same refusal and the same `--force` override.
- **One pen per verb, not two.** The publish helper (a new `samcloud-publish` pens beside
  `sc-edit`) was dropped: `samcloud-publish` copied `sc-edit`'s guards plus one refusal, and
  two pens that revise docs would drift. The refusal lives where the writes already go.
- **The three properties a pen cannot check are now on the docs page** (`docs.md`, 3.5.0):
  a title on every record link (from the record's `ref`), an embed from each upload's
  `markdown`, and `group_scope` re-read after the upload — not before, and not assumed.
  Re-reading `group_scope` belongs with the upload, not the doc write.
- Test: `sandbox/test_doc_edit_pen.py` — host-URL refused on replace, append and `sc-new doc`;
  the override; a clean body passing; a guard-presence check that fails against `origin/main`'s
  pen (verified against the pre-change pen).
