# Repository Policy Sections

## Database Access

- TimescaleDB stores the map layers and weather observations. Nominatim owns a separate database that application code never accesses directly.
- Application-authored SQL remains in the refresh pipeline, the loaders, the weather tile function, and the smoke suite. Issue `I004` replaces it with an ORM.
- Add no new application-authored SQL while `I004` is open.

## Repository CI Requirements

- The complete integration suite is `tests/smoke/run.sh`. It builds the containers, imports fixtures, and checks the map in Chromium.
- The repository has no `make` targets yet. Issue `I001` adds them.
- `.github/workflows/ci.yml` still runs the complete integration suite for pushes and pull requests to `master`. This is a known governance defect. Issue `I002` corrects it.
- For changes confined to governance files, run the Governor check and `git diff --check`, and review the changed prose.
