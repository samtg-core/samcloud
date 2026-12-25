## 2026-12-22 — Rail 3.19.2: a refused close no longer stops a seat's deliveries

- When the plane refuses to record a holder's ending because another conversation of the same identity holds the object, the rail closes its own entry and carries on. Before, the refusal ended the whole pass and every pass after it: one seat delivered nothing for three minutes on 22 December.
- A thread that could not be read this pass starts no holder. Its messages stay undelivered and the next pass tries again. Before, a failed read skipped both checks against a second holder.
- A weekly usage limit that names a date ("resets Dec 21 at 8am") is now read, so its holder is asked to carry on after the reset. Before, only a time of day was read and those messages were never answered.
