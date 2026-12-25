# Moving Map governance gaps

Audit date: December 24, 2026.
Audited source: `master` at `910f169`, plus the uncommitted edits to `README.md` and `images/docker-compose.yml`.
Standard: MPR Lab Governor from `MarcoPoloResearchLab/Smith` at `f427167`.

The audit was read-only. No application command, test, or container was run.

The evidence describes the repository at the audit date. `.mprlab/ISSUES.md` tracks the current status of the work. Issue `I009` runs all of it in order.

"Governor check" marks findings from the normalizer's dry run. Every other finding comes from reading the source against the policy.

## Final audit

Audit date: December 24, 2026. Audited source: `I001` to `I008` on `master`, and the pull request that adds the deployment files of `F001`.
Each item was compared with the source, not only with its issue.

| Items | Result | Evidence |
| --- | --- | --- |
| D1, D2 | Complete | `I004` uses the ORM. `P001` records the hosts. |
| D3 | Partly complete | `P002` is decided, and the primary checkout is on `master`. The worktree stays until `F001` is complete. |
| G1 to G7 | Complete | The Governor check passes. `uv` 0.14.0 runs `uv run --script`. |
| T1 | Complete | The `Makefile` has every target. A unit test checks that `deploy` calls `fwd deploy --app-root`. |
| T2 to T6 | Complete | `make test` needs no containers, and one workflow runs it. `make test-integration` selects tests by name. |
| O1 to O8 | Complete | No tracked file from these items remains, and `requirements.txt` has only the ORM libraries. |
| S1 to S7 | Complete | No tracked file has the extension `.sql`, no source has a checksum, and Alembic owns the tables. |
| C1 to C5 | Complete | The configuration and the Dockerfiles have each change. The integration test `startup` starts nginx and `pg_tileserv` without the other services and stops the database. |
| F1 to F11 | Complete | The source has each change. Unit tests and the integration test `map` cover the behavior. |
| R1 | **Open** | `make deploy` exists, but `fwd` and its operator configuration are not installed. |
| R2 | Complete | FWD and Governor accept the manifest, which selects calendar versions. |
| R3 | Partly complete | The manifest declares the Pages site with its release marker. Pages still serves the root of `master` until the first deployment. |
| R4 | Partly complete | The published page uses `movingmap-api.tyemirov.net`. The hostname answers only after the first deployment. |
| W1 to W3 | Complete | A unit test compares the README with the source and rejects machine names. `TERMINOLOGY.md` has the project terms. |

The audit finds two open subjects: the worktree of D3, and the installation and first use of `fwd` (`F001` with R1, R3, and R4). `I009` therefore stays open.

## Decisions

| ID | Decision | Recommendation |
| --- | --- | --- |
| D1 | **Decided December 24, 2026: comply, use an ORM.** The core policy bans all application-authored SQL, and a repository section cannot relax it. 33 tracked files contain SQL, including the refresh pipeline and the weather tile function. | Section 4 follows this decision. The policy in Smith stays unchanged. |
| D2 | **Decided December 24, 2026: production includes the tile servers, TimescaleDB, and Nominatim, hosted on `computercat`.** The live site has no backend today. | The service hostname is `movingmap-api.tyemirov.net`. |
| D3 | The primary checkout is detached at `51cd679` with uncommitted work. `master` is checked out in `.worktrees/master`. Governor allows work only in the primary checkout. 15 modified or untracked files there have contents that exist in no commit or stash. | Review and preserve those files, then check out `master` in the primary checkout and remove the worktree. |

## 1. Governance scaffold

Status: G1 to G7 are complete.

| ID | Change | Evidence |
| --- | --- | --- |
| G1 | Create root `AGENTS.md`. | Governor check: missing |
| G2 | Create `.mprlab/` with `POLICY.md`, `PLANNING.md`, `TERMINOLOGY.md`, `ISSUES.md`, and the Deployment, Docker, Docs, Frontend, Git, Product, Python, and STE guides. | Governor check: 12 missing files |
| G3 | Synchronize `.mprlab/issues-md-format.md` and its source record with `--sync-issue-format`. | Governor check: the only plan error. It clears with the flag. |
| G4 | Add the managed `.gitignore` block, including `/_scratch/` and `/.mprlab/*-PLAN.md`. | Governor check: content differs |
| G5 | Record repository facts in `.mprlab/POLICY.REPOSITORY.md`: database ownership, focused test targets, and CI contents. | Absent |
| G6 | File the items below as issues in `.mprlab/ISSUES.md`. | No tracker exists |
| G7 | Upgrade `uv`. The installed 0.4.17 rejects `uv run --script`, so Governor's commands fail as shipped. | Audit used a temporary Python environment instead |

## 2. Commands, tests, and CI

Tracked as `I001` (T1 to T3) and `I002` (T4 to T6).

| ID | Change | Evidence |
| --- | --- | --- |
| T1 | Add a root `Makefile` with `test`, `test-integration`, `ci`, `up`, `down`, and `deploy`. `up` and `down` can wrap `images/start.sh` and `images/stop.sh`. | No Makefile |
| T2 | Add a unit suite: pytest for `data/refresh.py` and `data/scripts/parse_stations.py`, and a JavaScript runner for `frontend/public/js`. It must need no secrets, containers, or live services. | No unit tests. The only suite is `tests/smoke`. |
| T3 | Make the code testable. Pass subprocess, network, clock, and filesystem access as parameters. | `refresh.py` calls `subprocess`, `curl`, and `dt.date.today()` directly |
| T4 | Add `.github/workflows/unit-tests.yml` that runs `make test` with `contents: read`. Use an unfiltered `pull_request` trigger and `push` to `master`. | `ci.yml` filters `pull_request` to `master` |
| T5 | Stop running the smoke suite in GitHub Actions. Move it behind `make test-integration`, called from `make ci`. | `ci.yml` runs `tests/smoke/run.sh` on every push and pull request. Complete integration suites may run only inside an authorized delivery. |
| T6 | Let the integration suite select tests by name. | `tests/smoke/run.sh` runs everything in one pass |

T5 removes the current pull-request check, so T2 and T4 must land first.

## 3. Obsolete code

Tracked as `I003`.

The policy allows one current contract, with no legacy paths. About 3,100 tracked lines have no caller.

| ID | Change |
| --- | --- |
| O1 | Delete `frontend/archive/`, `data/scripts/archive/`, and `data/sql/archive/`. |
| O2 | Delete `backend/`. Nothing uses it, and it tracks `.env.local` and `.env.qa`. |
| O3 | Delete the scratch SQL in `data/sql/`. Keep only `refresh_*.sql` and `get_ws_days_by_temp_observations_range.sql` until section 4 replaces them. Delete `timescaleDB.session.sql`. |
| O4 | Delete the uncalled loaders: `create_*.sh`, `denormalize_us_weather_data.sh`, `shp_to_mbtile.sh`, `upload_shp_from_csv.sh` with `input_files.csv`, and the `dpsql.*timescale.sh` wrappers. |
| O5 | Retire the older weather and station importers. Two of them create different `weather_observations` schemas, and only the smoke test calls them. `data/refresh.py` is the current path. |
| O6 | Delete `images/tippecanoe/` and the unused files in `images/timescale/`. Keep `Dockerfile.postgis.16`, `.dockerignore`, and `postgresql.timescale.conf`. |
| O7 | Remove the old layer names kept for existing clients (`data/refresh.py:46`). Update the layer IDs and their consumers together. |
| O8 | Remove `psycopg2`, `python-dotenv`, and `matplotlib` from `requirements.txt`. Only the archived scripts use them. |

## 4. Data layer

Tracked as `I004`.

D1 selects the ORM. SQLAlchemy with GeoAlchemy2 is the proposed library choice, with Alembic for tracked migrations. The plan review confirms it before implementation.

| ID | Change | Evidence |
| --- | --- | --- |
| S1 | Define ORM models for the map tables. | Tables are defined in `refresh_stage.sql`, `refresh_layers.sql`, and loader scripts |
| S2 | Rewrite staging, layer building, validation, and publication through the ORM. Keep the atomic publication behavior. | `data/refresh.py`, `data/sql/refresh_*.sql` |
| S3 | Replace the SQL tile function with a precomputed table that `pg_tileserv` serves directly. Keep the current result: days with `tmin` above -100 and `tmax` below 300, averaged per year. The frontend never sends another range. A future temperature control would need a tile service on the ORM instead. | `get_ws_days_by_temp_observations_range.sql`, `mapConfig.js:10` |
| S4 | Rewrite the ZIP and sales tax loaders the same way. | `upload_us_zip_codes_data.sh`, `upload_sales_taxes.sh` |
| S5 | Give one process ownership of schema preparation, with tracked migrations. | A manual `psql` step in the README, `refresh.py`, and each loader all create schema. There is no migration history. |
| S6 | Stop identifying sources by checksum. Record the source URL, release year, modification time, and size. | `data/refresh.py:92` stores SHA-256 values in `map_refresh_status.sources` and `sources.json` |
| S7 | Convert the smoke-test fixtures and assertions that use SQL. | `tests/smoke/` |

## 5. Containers and startup

Tracked as `I005`.

| ID | Change | Evidence |
| --- | --- | --- |
| C1 | Let nginx start when a backend is down, and return an error for that route only. Resolve upstreams at request time. | Fixed `proxy_pass` hostnames in `nginx.conf:49`, `:61`, and `:70` are resolved at startup |
| C2 | Let `pg_tileserv` start without waiting for a healthy database, after confirming that it reconnects. | `docker-compose.yml:81` |
| C3 | Remove `USER 1001`, or record an explicit requirement for it. Governor's default is root. | `images/pg_tileserv.Dockerfile:15` |
| C4 | Name versions by release instead of commit hash. | `cc7f57f` tags the `pg_tileserv` image |
| C5 | Pin `maptiler/tileserver-gl`, and document base images and publish paths. | `images/tileserverGL/Dockerfile:22` has no tag |

## 6. Python and frontend code

Tracked as `I006` (F1 to F3) and `I007` (F4 to F11).

| ID | Change | Evidence |
| --- | --- | --- |
| F1 | Add type hints and validated domain types for releases, sources, and command options. | None of the 16 functions in `refresh.py` has a return type |
| F2 | Use `logging` for progress messages. | `print` calls in `refresh.py` |
| F3 | Report skipped station rows instead of dropping them silently. | `parse_stations.py` uses `continue` when a field is missing |
| F4 | Show search and location failures to the user. A failed search currently looks like "no results". | `geocoderControl.js` catches the error and returns an empty list. Location errors reach only the console. |
| F5 | Validate Nominatim responses once, in `nominatim.js`. | `app.js` and `geocoderControl.js` each check response shapes |
| F6 | Add `// @ts-check` and JSDoc types to each module. | None present |
| F7 | Remove `console.log`, and rename the `e` parameters. | `app.js:12`, `:31`, `:87` |
| F8 | Give the home button an accessible name and `type="button"`. | `homeControl.js:8` |
| F9 | Refresh map data after reconnection and when the user returns to the page. | No such handling |
| F10 | Use one source for browser libraries. Either load the webpack bundle or remove webpack. | `index.html` loads libraries from CDNs, with Turf unversioned. Nothing loads `public/dist`. |
| F11 | Add a working linter or remove `.eslintrc`. This is cleanup, not a direct policy rule. | ESLint is not in `package.json` |

## 7. Release and deployment (depends on D2)

Tracked as `F001`.

| ID | Change | Evidence |
| --- | --- | --- |
| R1 | Install `fwd`, and make `make deploy` call `fwd deploy --app-root`. | `fwd` is not on `PATH` |
| R2 | Add `.mprlab/deploy/resources.yml` with `owner`, `release`, and `lifecycle`. Set `release.scheme: calver`. | No manifest, tags, or releases |
| R3 | Publish the frontend as a GitHub Pages snapshot on `gh-pages`, with a release marker. | Pages builds from the root of `master`. `movingmap.tyemirov.net` shows the README and serves the repository files. |
| R4 | Put tile and geocoding services on a separate hostname, and make that origin configurable. | `mapConfig.js` builds every service URL from `window.location.origin` |

## 8. Documentation

Tracked as `I008` (W1 and W2). W3 is complete.

| ID | Change | Evidence |
| --- | --- | --- |
| W1 | Rewrite the README around the `make` commands and the current pipeline. Remove the "recovered" and "Legacy data tools" sections. | `README.md` |
| W2 | Remove machine-specific paths and hostnames, including the certificate names. | `README.md`, `images/nginx/nginx.conf`, `tests/smoke/run.sh` |
| W3 | Fill `.mprlab/TERMINOLOGY.md` with project terms such as layer, tile release, station area, and refresh. | Absent |

## Suggested order

1. Settle D3 (`P002`). D1 and D2 are decided.
2. Land the scaffold (section 1).
3. Land the Makefile, unit tests, and unit-test workflow, then move the smoke suite (T1 to T6).
4. Delete obsolete code (section 3). This shrinks the data-layer work.
5. Rewrite the data layer (section 4). Governor requires an independent review of that plan first.
6. Fix containers, code, and documentation (sections 5, 6, and 8).
7. Add release and deployment (section 7).

## Limits of the automated check

Governor reports application onboarding as `not_detected`. Its detector looks for a Compose file or browser entry point in specific root locations, and this repository keeps them in `images/` and `frontend/public/`. The source shows an owned Compose stack and browser application, so the onboarding rules apply. A clean Governor check alone would therefore not prove compliance.
