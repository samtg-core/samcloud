## 2026-12-22 — Reconciling forwards no longer stalls the registry

- The forward reconcile ran ssh on the event loop, so no request was answered until a pass finished: about 10 s in every 128 with 29 forwarded services (#605). A pass now runs in a worker thread.
- A pass reads the sshd container's listening ports in one ssh call instead of one per service. If that read fails it retries at the next interval, where it used to try to restart every forward.
- A service deleted while a pass is running does not get its forward back.
