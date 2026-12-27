## 2026-12-24 — A comment's author, or an admin, can change it

- `PATCH /tasks/{id}/comments/{comment_id}` and `PATCH /tickets/{id}/comments/{comment_id}` take `{body}` and replace the comment's text. Only the author or an admin may. Before this nobody could take back a sentence written on the wrong object (ticket 1415).
- The old text is not kept. The audit log (`comment.edited`) records who changed it, whose comment it was, and a hash and length of what was there.
- Nothing is delivered again, so a notification already sent still carries the old words. Doc comments are unchanged.
- Test: `registry/test_registry.py`.
