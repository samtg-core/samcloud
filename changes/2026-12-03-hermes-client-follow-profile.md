## 2026-12-03 — A Hermes session follows its profile's route

- **New Hermes conversations follow the profile** (`clients/hermes/native.py`). The client passes `follow_profile_config: true` on `session.create`. On resume, stock Hermes then takes the model, provider and URL from the profile's `config.yaml`, not from the session row. Before this, each session kept the route it was created on, so moving a seat to another host left every open session behind on the old one (task 1796).
- **The launcher's `HERMES_MODEL` still wins over config**, so a seat that sets it keeps its route there. Remove it from the launcher to make the profile the one place a route lives.
- Test: `test_native.py` checks that create carries the marker.
