## 2026-12-03 — sc-edit and sc-new refuse a doc that embeds the plane's own host by hand

- **A doc body that cites the plane's own host by hand is refused, before the write and with
  the same exit code as the other guards.** `sc-edit` refuses a replace or `--append` whose
  body links or embeds `cloud.samtg.xyz` by hand — a served `ref` or `markdown` exists for
  those and the relative form renders — with `--allow-plane-url` to override. `sc-new` refuses a
  doc created with a body that does the same, the same refusal and the same `--allow-plane-url`.
- **External links pass.** A GitHub PR, a Hugging Face model page or any outside reference
  carries a URL the caller chose; a ref exists only for the plane's own records. The first
  cut of this guard refused every absolute URL, which made most real docs need `--force`.
  The plane's host is taken from the base URL the pen already resolves; the guard compares
  host to host, not scheme to scheme.
- **One pen per verb, not two.** The publish helper (a new `samcloud-publish` beside
  `sc-edit`) was dropped: `samcloud-publish` copied `sc-edit`'s guards plus one refusal, and
  two pens that revise docs would drift. The refusal lives where the writes already go.
- **The plane-host refusal is its own flag** (`--allow-plane-url`), not `--force`. `--force` in
  `sc-edit` overrides the no-op refusal and the `--base-rev` probe only; the plane-host guard has
  never shared that flag, so forcing past a plane URL does not lose those two guards.
- **The three properties a pen cannot check are now on the docs page** (`docs.md`, 3.5.1):
  a title on every record link (from the record's `ref`), an embed from each upload's
  `markdown`, and `group_scope` re-read after the upload — not before, and not assumed.
  Re-reading `group_scope` belongs with the upload, not the doc write.
- Test: `sandbox/test_doc_edit_pen.py` — plane-host link refused on replace, append and
  `sc-new doc`; a GitHub link and a Hugging Face link pass; a relative `/api/v1/files/N/raw`
  embed passes; the override; a guard-presence check that fails against `origin/main`'s
  pen (verified against the pre-change pen).
