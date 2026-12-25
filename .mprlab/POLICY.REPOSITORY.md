# Repository Policy Sections

## Database Access

- TimescaleDB stores the map layers and weather observations. Nominatim owns a separate database that application code never accesses directly.
- Database code uses SQLAlchemy, GeoAlchemy2, and Alembic. The models are in `data/map_database/models.py`.
- `MapDatabase.prepare` in `data/map_database/database.py` is the only code that prepares the map database. `data/refresh.py` runs it for the local map, and `data/serve_layers.py` runs it in each deployment. Every change to an existing table is a new migration in `data/map_database/migrations/versions`.
- Each migration defines the table shapes that it uses. It does not import the current models.
- The libraries have no structured operation that removes a function. The unused `get_ws_days_by_temp_range` function stays in older databases until the owner removes it.

## Repository CI Requirements

- The complete integration suite is `tests/smoke/run.sh`. It builds the containers, imports fixtures, and checks the map in Chromium.
- `make test` runs the full unit suite with pytest and the Node.js test runner. It needs Python 3.11 or later and Node.js 22. Its first run installs the Python libraries in `.venv`.
- Run part of the unit suite with `make test-python PYTEST_ARGS='-k <test name>'` or `make test-frontend`.
- Run the affected integration tests with `make test-integration TESTS="<names>"`. The names are `imports`, `refresh`, `migrations`, `startup`, `deployment`, and `map`.
- `make test-integration` without `TESTS` runs the complete integration suite, and `make ci` runs both suites.
- `make deploy` runs `fwd deploy --app-root`, which runs `make ci`. It needs an installed `fwd` and the private file `.mprlab/deploy/.env`.
- Validate a changed manifest with `fwd app-validate --app-root .` and the Governor check.
- `.github/workflows/unit-tests.yml` runs `make test` for every pull request and every push to `master`. No workflow runs the integration suite.
- For changes confined to governance files, run the Governor check and `git diff --check`, and review the changed prose.
