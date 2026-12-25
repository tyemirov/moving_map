# ISSUES

Entries record newly discovered requests or changes.

Read `AGENTS.md` and its task-specific references before changes.

Format: `- [ ] [B042] (P1) {I007} Title`

## BugFixes

- [ ] [B001] (P1) Show a basemap without the API key watermark
  Observed December 24, 2026: each basemap tile from CARTO shows the text "API KEY REQUIRED" instead of streets and places. The result is the same with and without a referring page.

  Expected:
  The map shows its basemap.

  Requirements:
  - Select a basemap: a CARTO API key, or another provider. This is the owner's decision, because it can need an account or a payment.
  - Keep an account key that must stay private out of the browser and the repository.

  Validation:
  - A basemap tile for the United States has map content.
  - The integration test `map` passes.

## Improvements

- [x] [I009] (P0) Make Moving Map compliant with MPR Lab governance
  Goal:
  Complete every change that Moving Map needs to meet the MPR Lab standards in one run.

  Requirements:
  - Treat this issue as the entry point. The listed issues define the scope and validation of each phase, and `docs/governance-gaps.md` gives the evidence.
  - Before the first phase, confirm that the governance files are committed, the Governor skill is available, and `uv` supports `uv run --script`.
  - Work in the primary checkout after `P002`, or in a worktree that the user explicitly selects for the run.
  - Run the phases in this order:
    1. `I001`: Make targets and a unit suite.
    2. `I002`: Unit tests only in GitHub Actions.
    3. `I003`: Removal of obsolete code.
    4. `I004`: ORM in place of application-authored SQL.
    5. `I005`: Container startup and versions.
    6. `I006`: Python types and logging.
    7. `I007`: Frontend behavior and code.
    8. `I008`: README.
    9. `F001`: Release and deployment through FWD.
  - Use one branch and one pull request for each phase. Stack each pull request on the previous one.
  - Pass the validation of each phase and close its issue before the next phase starts.
  - Resume an interrupted run at the first open phase.
  - If a phase is blocked, record the exact blocker, continue with the phases that do not depend on it, and keep this issue open.
  - `F001` needs an installed `fwd`. Complete the other phases while it is missing.
  - Use focused tests only. Do not run `make ci`, the complete integration suite, a release, a publication, or a deployment.

  Deliverables:
  - One reviewed pull request for each phase.
  - A final audit that compares the source with every item in `docs/governance-gaps.md`.

  Validation:
  - Every issue in the phase list is closed with its own validation evidence.
  - The Governor check and `git diff --check` pass.
  - The final audit finds no open gap. A clean Governor check alone does not satisfy this item.

  Result:
  - Every issue in the phase list is closed, and each phase has a merged pull request.
  - The final audit in `docs/governance-gaps.md` finds no open gap in the source. R3 and R4 take effect in production with the first deployment, which `F002` tracks.

- [x] [I001] (P0) Add root make targets and a unit suite
  Goal:
  Give the repository the standard commands and a fast unit suite.

  Requirements:
  - Complete T1 to T3 in `docs/governance-gaps.md`. `F001` adds `make deploy`.
  - Run the unit suite without secrets, containers, or live services.

  Validation:
  - `make test` passes from a clean checkout.
  - `make up` and `make down` start and stop only the local application and preserve its data.

- [x] [I002] (P0) {I001} Run only unit tests in GitHub Actions
  Goal:
  Validate each pull request with the unit suite and reserve the complete integration suite for authorized delivery.

  Requirements:
  - Complete T4 to T6 in `docs/governance-gaps.md`.
  - Add the unit-test workflow in the same change that removes the smoke suite from GitHub Actions.

  Validation:
  - The workflow runs `make test` for a pull request and a push to `master`.
  - No workflow reaches `make ci` or the complete integration suite.

- [x] [I003] (P1) {I002} Remove obsolete code
  Goal:
  Keep one current path for each operation.

  Requirements:
  - Complete O1 to O8 in `docs/governance-gaps.md`.
  - Update the layer IDs and their consumers together.
  - Remove the integration checks of a retired loader in the same change.

  Validation:
  - No tracked file refers to a removed file.
  - `make test` and the affected integration tests pass.

- [x] [I004] (P1) {I003} Replace application-authored SQL with an ORM
  Goal:
  Meet the mandatory database requirements without changing the published map.

  Requirements:
  - Complete S1 to S7 in `docs/governance-gaps.md`.
  - Obtain an independent review of the plan and library choice before implementation.
  - Preserve atomic publication and existing data.
  - Preserve the current weather layer values.

  Validation:
  - A migration test covers empty and populated databases, an interrupted run, and a repeat run.
  - The weather layer returns the same fixture values before and after the change.
  - A source review finds no application-authored SQL.

- [x] [I005] (P1) {I001} Align containers with the startup policy
  Goal:
  Keep independent map operations available when one service fails.

  Requirements:
  - Complete C1 to C5 in `docs/governance-gaps.md`.

  Validation:
  - With one backend stopped, nginx starts, serves the page, and returns an error only for the affected route.
  - `pg_tileserv` serves tiles after its database becomes available.

- [x] [I006] (P2) {I004} Add types and logging to the Python code
  Goal:
  Make the refresh code explicit about its inputs and results.

  Requirements:
  - Complete F1 to F3 in `docs/governance-gaps.md`.

  Validation:
  - Unit tests cover valid, invalid, and skipped station rows.

- [x] [I007] (P1) {I001} Bring the frontend in line with the browser guide
  Goal:
  Show failures to users and keep displayed data current.

  Requirements:
  - Complete F4 to F11 in `docs/governance-gaps.md`.

  Validation:
  - A test distinguishes a failed search from a search with no results.
  - A browser test covers the visible location error and the update after reconnection.

- [x] [I008] (P2) {I003,I004} Rewrite the README for the current contract
  Goal:
  Describe one way to run, test, and refresh the application.

  Requirements:
  - Complete W1 and W2 in `docs/governance-gaps.md`.
  - Make the default `data/config.json` match the files that `data/refresh.py tiles` builds. It names older archives that no current command creates.

  Validation:
  - Each documented command exists.
  - No machine-specific path or hostname remains.

- [ ] [I010] (P1) {F001} Refresh the deployed map data
  Goal:
  Load new source releases into the deployed map database.

  Requirements:
  - `data/refresh.py` finds the database only through the local Compose project. The deployed database has another project name and publishes no port.
  - Select how a refresh reaches the deployed database without a port on the private network.
  - Keep the atomic publication and the reload of the tile service.

  Validation:
  - An integration test refreshes a database of the deployed services.

## Maintenance

- [ ] [M400R] (P2) Backlog hygiene and archive
  Goal:
  Keep the issue tracker reliable, readable, and focused on active work while preserving resolved history in the appropriate archive.

  Requirements:
  - Cadence: run weekly during active development and before each release cut.
  - Validate section names, identifier prefixes, recurrence suffixes, priority markers, dependencies, and duplicate IDs against the current `issues-md-format.md`.
  - Reconcile stale statuses, duplicate issues, broken references, obsolete instructions, and entries filed in the incorrect section.
  - Before archival, update source documents with durable results from each resolved non-recurring issue.
  - Preserve the complete issue entry and its ID in the repository archive.
  - Keep active, blocked, planning, and recurring entries visible in `ISSUES.md`.

  Deliverables:
  - Normalized `ISSUES.md` structure and statuses.
  - Updated archive with complete entries removed from the active tracker.
  - A short `Last run:` note summarizing the cleanup and any follow-up issues filed.

  Validation:
  - Read `ISSUES.md` after edits and confirm that each issue is in the correct section.
  - Confirm that each issue has a unique section-aware ID.
  - Confirm recurring entries remain open and keep the `R` suffix.
  - Confirm no active, blocked, recurring, or planning work was archived.

- [ ] [M401R] (P2) Polish open issues
  Goal:
  Keep unresolved work executable by making each open issue concrete, ordered, and testable.

  Requirements:
  - Cadence: run weekly during active development and before handing a repo to automated execution.
  - Review every unresolved non-recurring issue for missing context, dependencies, repro steps, acceptance criteria, and validation expectations.
  - Make priorities concrete and make sure that each open issue has actionable deliverables.
  - Merge duplicate open issues or add explicit dependency links when separate entries must remain.
  - Do not close or implement issues as part of this polish pass unless that work is separately requested.

  Deliverables:
  - Open issues with enough detail for a person or agent to execute without rediscovery.
  - New or updated dependency markers where ordering matters.
  - A short `Last run:` note listing the number of issues polished and any blockers found.

  Validation:
  - Sample the open entries after the pass and confirm each has clear next actions and validation expectations.
  - Confirm that no recurring runbook has a closed status.
  - Confirm duplicates were merged or explicitly cross-referenced.

- [ ] [M402R] (P2) Architecture and policy review
  Goal:
  Catch architecture, policy, and workflow drift before it becomes hidden maintenance debt.

  Requirements:
  - Cadence: run monthly, before large refactors, and after major framework or runtime changes.
  - Review the codebase, docs, and workflow against `AGENTS.md`, `POLICY.md`, stack guides, and the current architecture notes.
  - Look for drift from forward-only contracts, edge-validation boundaries, smart-constructor usage, testing policy, and module ownership.
  - Classify each finding by its requested outcome. Record concrete scope, priority, and validation.
  - Close the pass with a no-action note only when the review finds no actionable drift.

  Deliverables:
  - Correctly classified issues for each actionable architecture or policy drift finding.
  - Updated notes on areas reviewed and areas intentionally left unchanged.
  - A short `Last run:` note with the review scope and outcome.

  Validation:
  - Confirm every finding is represented as an issue with owner-readable context and validation criteria.
  - Confirm no implementation changes were mixed into the review runbook unless separately requested.
  - Confirm all recurring runbooks remain open.

- [ ] [M403R] (P1) Dependency and security audit
  Goal:
  Keep third-party dependencies, runtime versions, and security-sensitive configuration within the current supported contract.

  Requirements:
  - Cadence: run weekly for active apps and before each release cut.
  - Inspect package managers, lockfiles, language toolchains, container bases, and generated clients for known vulnerabilities or stale direct dependencies.
  - Review auth, secret, CORS, CSP, SQL, network, and service-authorization configuration for drift from the current contract.
  - Prefer current supported dependencies.
  - Do not add compatibility shims for obsolete dependency behavior.
  - File each actionable vulnerability, unsupported runtime, or security-contract gap under its outcome-based issue section.

  Deliverables:
  - Documented audit commands or data sources used for the pass.
  - Updated issues for each actionable dependency or security finding.
  - A short `Last run:` note with clean result or follow-up issue IDs.

  Validation:
  - Rerun the repository-native audit, lint, or dependency checks used for the pass.
  - Confirm every finding is either filed, fixed under a separate issue, or explicitly marked not applicable with evidence.
  - Confirm no secrets or private payloads were written into the tracker.

- [ ] [M404R] (P1) CI, release, and artifact health
  Goal:
  Keep the repository's validation, release, publication, and generated artifact surfaces trustworthy.

  Requirements:
  - Cadence: run before every release, publish, or deploy, and weekly for critical services.
  - Verify repository-native CI, lint, format, coverage, release, publish, Docker image, Pages, and artifact workflows still match the documented contract.
  - Do a check of generated artifacts, release tags, published images, and Pages outputs for source-to-public drift.
  - File concrete follow-up issues for failing gates, stale artifacts, missing release prerequisites, or undocumented workflow changes.
  - Do a production deployment only when the operator explicitly requests it.

  Deliverables:
  - Recorded gate status and artifact surfaces inspected.
  - Follow-up issues for each reproducible CI, release, publish, or artifact drift problem.
  - A short `Last run:` note with commands run and any skipped surfaces.

  Validation:
  - Use repository-native `make` targets or documented release helpers for checks.
  - Confirm release and deployment ownership boundaries remain separate.
  - Confirm public or published artifacts match the intended source revision when that surface is inspected.

- [ ] [M405R] (P1) Code contract and static hygiene
  Goal:
  Keep source contracts explicit, current, and statically guarded against policy drift.

  Requirements:
  - Cadence: run monthly and before large refactors.
  - Scan for dead code, unused exports, duplicated literals, silent fallbacks, legacy aliases, compatibility reads, and zero-but-invalid domain states.
  - Do a check of static analysis, coverage, schema, and contract guards that prevent drift.
  - File each concrete violation under its outcome-based issue section.
  - Keep only the current canonical contract.
  - Preserve obsolete behavior only when a current product requirement explicitly specifies it.

  Deliverables:
  - Issue entries for each actionable static hygiene or contract violation.
  - Notes on static tools, searches, and contract guards used during the pass.
  - A short `Last run:` note with clean result or follow-up issue IDs.

  Validation:
  - Rerun the relevant static checks, contract tests, or repository searches used to identify drift.
  - Confirm every finding has a narrow follow-up issue and does not duplicate existing backlog work.
  - Confirm no implementation changes were mixed into the audit unless separately requested.

- [ ] [M406R] (P1) Production drift and health
  Goal:
  Detect drift between runtime state and the intended repository contract.

  Requirements:
  - Cadence: run weekly for deployed services and after each publish or deploy.
  - Compare current source, runtime configuration, published images, public routes, scheduled jobs, and health checks for drift.
  - Inspect real operator-facing surfaces rather than assuming merged source is deployed.
  - File follow-up issues for stale images, stale Pages output, missing routes, failed monitors, invalid production config, or undocumented runtime differences.
  - Stop before production deploy or destructive operator actions unless the operator explicitly requests them.

  Deliverables:
  - Recorded source revision, public artifact, route, image, or health surfaces inspected.
  - Follow-up issues for each source-to-runtime drift finding.
  - A short `Last run:` note with evidence links or commands used.

  Validation:
  - Verify inspected production or public surfaces directly where access is available.
  - Confirm any deploy-required finding is filed with the exact publish/deploy boundary and owner.
  - Confirm no production state was changed by the audit unless explicitly requested.

- [ ] [M407R] (P2) Documentation and runbook hygiene
  Goal:
  Keep durable documentation and runbooks aligned with the current behavior users and operators actually rely on.

  Requirements:
  - Cadence: run before release cuts and after merge bursts that change user-facing or operator-facing behavior.
  - Review README, ARCHITECTURE, PRD, CHANGELOG, docs, runbooks, setup guides, and local workflow notes for stale behavior or missing new contracts.
  - Review changed English technical prose against `.mprlab/AGENTS.DOCS.md`. Use `.mprlab/AGENTS.STE.md` only for explicitly required formal compliance.
  - Add approved repository terms to `.mprlab/TERMINOLOGY.md`.
  - Update docs when closed issues changed durable behavior, public APIs, operator workflows, release semantics, or deployment expectations.
  - Remove or rewrite stale instructions instead of preserving obsolete alternatives.
  - File separate issues for documentation gaps that require product or implementation decisions.

  Deliverables:
  - Updated documentation or filed follow-up issues for each gap.
  - A short `Last run:` note listing docs inspected and changes made.
  - Cross-references from archived issue history to durable docs when useful.

  Validation:
  - Review changed prose against its sources, repository terminology, and the applicable documentation contract.
  - Check changed links, command names, paths, and public contract descriptions.
  - For explicitly selected formal STE scope, use the verified official reference and the language checker required by `.mprlab/AGENTS.STE.md`.
  - Within that formal scope, review Part 1 writing rules and the Part 2 dictionary.
  - Confirm that the producing agent completed the applicable review without end-user work.
  - Confirm docs describe the current canonical path only.
  - Confirm issue archive and active tracker references remain consistent.

## Features

- [x] [F001] (P1) {P001,I002} Add release and deployment through FWD
  Goal:
  Release and deploy Moving Map with `make deploy`.

  Requirements:
  - Complete R1 to R4 in `docs/governance-gaps.md`.
  - Add `make deploy` and delegate it to `fwd deploy --app-root`.
  - Deploy the tile servers, TimescaleDB, and Nominatim on the `computercat` group, and the static frontend on GitHub Pages. Serve them at `movingmap-api.tyemirov.net` and `movingmap.tyemirov.net`, respectively.
  - Select a storage layout for the geocoder. FWD cannot declare the loop devices and the `SYS_ADMIN` capability that the Btrfs image needs.
  - Run `data/refresh.py prepare` on the production database in every deployment, before the new services start. Stop the deployment and report the failed migration if one does not apply.
  - Make each schema or data change to the production database a tracked Python migration in `data/map_database/migrations/versions`.
  - Use calendar versioning.
  - Keep production activation outside this issue.
  - Set the `service-origin` value of the published page to `https://movingmap-api.tyemirov.net`. The page already supports it. Each response of the services must have exactly one `Access-Control-Allow-Origin` header.

  Findings from FWD v9.3.56:
  - A service accepts only named volumes. The manifest check rejects `cap_add`, `devices`, `privileged`, and `shm_size` as unknown fields.
  - An existing named volume can refer to a directory that the host mounts from the Btrfs image. This keeps the image without the container capability.
  - TimescaleDB and Nominatim now use `shm_size: 4g`. In production, their PostgreSQL configuration must work without it.
  - A service always restarts, and the manifest has no one-time job. A service that uses the map database must run the migrations itself before it starts, so that a failure stops its readiness check.

  Result:
  - The manifest, `make deploy`, and the images of the deployed services exist. `fwd` v9.3.56 is installed.
  - `fwd app-plan-release` resolves the plan without errors in a clean clone of `master`, with placeholder private values. It needs no inventory. The plan prepares four images and the website, and publishes nothing.
  - The deployed tile service applies the pending migrations before it serves the layers. After a failure it answers with an error, writes the cause to its log, and tries again, because a service must not stop when a dependency fails. The integration test `deployment` starts the services of the manifest and covers a pending and a failed migration. For the geocoder it covers only an empty volume.
  - The manifest can order the start of two services, but it cannot make one wait until another is ready. TileServer GL, Nominatim, and the proxy do not use the map database, so they can start while the migrations run.
  - The geocoder uses named volumes and refuses to start without a completed import. A one-time check served a small import with the default 64 MB of shared memory.
  - FWD copies every tracked file and refuses a Git submodule. The `pg_tileserv` build now downloads its exact source commit instead. FWD also refuses untracked files, so the owner must first move the files in the old `images/CrunchyData` directory of the primary checkout.
  - `F002` tracks the first deployment. GitHub Pages and the service hostname change over then.

  Validation:
  - The Governor check accepts the manifest.
  - `fwd app-plan-release` resolves the plan without errors.
  - A deployment test shows that a pending migration is applied before the new services start, and that a failed migration stops the deployment.

- [ ] [F002] (P1) {F001} Activate the first production deployment
  Goal:
  Serve the map from its production hosts.

  Requirements:
  - Obtain the owner's approval for this release, publication, and deployment.
  - Complete the owner's steps in `README.md`. Use the authoritative operator directory of the existing deployments, because a second one would keep a conflicting record.

  Validation:
  - `make deploy` succeeds.
  - `movingmap.tyemirov.net` serves the page with its release marker, and `movingmap-api.tyemirov.net` serves each service route.

## Planning

- [x] [P001] (P1) Decide the production service hostname
  Goal:
  Select the production service hostname for the tile servers, TimescaleDB, and Nominatim.

  Requirements:
  - Decided December 24, 2026: production includes the tile servers, TimescaleDB, and Nominatim with the static frontend.
  - Decided December 24, 2026: these services run on the `computercat` group, which already holds the data. The geocoder image uses 148 GB and the map database uses 8 GB.
  - Decided December 24, 2026: the service hostname is `movingmap-api.tyemirov.net`. GitHub Pages keeps `movingmap.tyemirov.net`.

  Validation:
  - The decision identifies every delivery target that `F001` declares.

- [x] [P002] (P1) Decide what to keep from the primary checkout
  Goal:
  Decide which uncommitted work to keep, so that `master` can return to the primary checkout.

  Requirements:
  - Review the files whose contents exist in no commit or stash. A comparison on December 24, 2026 found 17.
  - Delete or replace nothing without the owner's approval.

  - Decided December 24, 2026: the owner discarded all 17 files. The primary checkout is on `master`.
  - The separate `images/CrunchyData/pg_tileserv` repository was not part of the comparison and is unchanged. It has an untracked `config/config.toml` and a renamed theme directory.

  Findings about the 17 files:
  - Ten files differ from commit `6b0a4c5` only in spaces and empty lines: `data/scripts/common.sh`, the three `create_temperature_observations*.sh` scripts, `denormalize_us_weather_data.sh`, the two `upload_us_weather_observations*.sh` scripts, and `Dockerfile`, `postgresql.conf`, and `postgresql copy.conf` in `images/timescale`.
  - `get_ws_days_by_temp_observations_range.sql` is an older version of the function in commit `ae99d10`. The `weather_station_days` table replaces both.
  - `mapConfig.js` has the weather layer turned off. `master` shows it.
  - `docker-compose.yml`, `nginx.conf`, `stop.sh`, and `Dockerfile.postgis.16` are older versions of files in `master`.
  - `images/timescale/start.sh` starts a container by hand. `make up` replaces it.

  Validation:
  - Each file has a recorded decision to keep or discard it.
