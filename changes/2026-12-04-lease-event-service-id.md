## 2026-12-04 — Every lease event names its service

- **`lease.renewed`, `lease.released`, `lease.cancelled`, `lease.settled` and `lease.rolled_over` now carry `service_id`**, as `lease.granted` and `lease.queued` already did. A reader of the event stream had only the lease ID after the grant, so compute-watch showed "Unattributed service · lease.renewed" (ticket 1235). The value is the lease row's own `service_id`, `null` when the lease named none. Group releases carry it too.
- Tests: `registry/test_lease_queue.py::test_every_lease_event_names_its_service`, `registry/test_lease_rollover.py::test_rollover_event_names_the_service_and_its_predecessor`.
