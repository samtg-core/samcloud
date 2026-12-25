## 2026-12-25 — The console doc editor no longer overwrites a newer revision

- Saving a doc in the console sends the revision the editor's text started from (`base_rev`). Before, it sent none, so a revision someone else saved while you were typing was replaced as the live text without a word (task 1182).
- When the doc has changed meanwhile, nothing is saved and the text stays in the editor. The page names the newer revision, links to it, and offers *Save mine as vN* to save on top of it.
- Cancel now reloads the doc, so a revision held back while you were typing shows straight away.
