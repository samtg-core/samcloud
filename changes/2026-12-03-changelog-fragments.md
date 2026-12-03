## 2026-12-03 — The changelog is one file per change

- **A pull request's changelog entry is now its own file**, `changes/YYYY-MM-DD-<slug>.md`, not an edit at the top of `CHANGELOG.md`. Every pull request used to add a same-day entry at the top of `CHANGELOG.md`, so whichever of two open pull requests merged second conflicted there: #61 against the steer release, then #64 against #61, on 3 Dec (task 1796). Two pull requests never share a file now.
- **`scripts/changelog.py`** checks the entries (`check`), prints the changelog with them folded in, newest first (`show`), and moves them into `CHANGELOG.md` (`fold`). The maintainer folds in a pull request of its own.
- The pre-commit sandbox gate runs the new test. The contributing docs, the served `contributing.md` (2.4.2), the maintainer's contributing skill and `CLAUDE.md` say where an entry goes.
- Test: `sandbox/test_changelog_fragments.py`.
