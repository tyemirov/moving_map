# Repository Policy Sections

## Database Access

- TimescaleDB stores the map layers and weather observations. Nominatim owns a separate database that application code never accesses directly.
- Application-authored SQL remains in the refresh pipeline, the loaders, the weather tile function, the smoke suite, and the obsolete files that `I003` removes. Issue `I004` replaces it with an ORM.
- Add no new application-authored SQL while `I004` is open.

## Repository CI Requirements

- The complete integration suite is `tests/smoke/run.sh`. It builds the containers, imports fixtures, and checks the map in Chromium.
- `make test` runs the full unit suite with pytest and the Node.js test runner. It needs Python 3.11 or later and Node.js 22. Its first run installs pytest in `.venv`.
- Run part of the unit suite with `make test-python PYTEST_ARGS='-k <test name>'` or `make test-frontend`.
- Run the affected integration tests with `make test-integration TESTS="<names>"`. The names are `imports`, `refresh`, and `map`.
- `make test-integration` without `TESTS` runs the complete integration suite, and `make ci` runs both suites.
- `make deploy` does not exist yet. Issue `F001` adds it.
- `.github/workflows/unit-tests.yml` runs `make test` for every pull request and every push to `master`. No workflow runs the integration suite.
- For changes confined to governance files, run the Governor check and `git diff --check`, and review the changed prose.
