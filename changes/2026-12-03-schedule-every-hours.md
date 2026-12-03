## 2026-12-03 — A schedule can repeat every few hours

- `recurrence` takes an interval, `every 1h` to `every 24h`, beside `daily`, `weekdays`, `weekly` and `monthly`. It steps in elapsed time, not on the operator's calendar, so a daylight-saving change neither skips a firing nor repeats one. After downtime it fires once and returns to its grid, like the calendar words (task 1812: the standing check-ins run every two hours).
