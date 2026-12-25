# Moving Map

Moving Map shows United States counties, weather, and places on one web map. Each
weather station area has a color for its average number of mild days per year.

| Service | Purpose |
| --- | --- |
| nginx | Serves the web page and forwards each request to the matching service |
| TimescaleDB | Stores the map layers and the daily temperatures |
| pg_tileserv | Serves the database layers as vector tiles |
| TileServer GL | Serves the fonts and the tile archives |
| Nominatim | Finds places by name and by position |

## Requirements

- Linux amd64 with Docker Compose, Git, Make, and `curl`.
- Memory for a map database that reserves 16 GB. Change `shared_buffers` in
  `images/timescale/postgresql.timescale.conf` for a smaller computer.
- Python 3.11 or later. `make install` puts the libraries in `.venv`.
- `gzip` and `awk` for the map data refresh.
- Node.js 22 for the tests.

## Run the map

1. Copy `.env.example` to `.env` and set the passwords.

2. Create the TLS certificate. [mkcert](https://github.com/FiloSottile/mkcert) makes
   one that the browsers on this computer trust:

   ```sh
   mkcert -install
   mkdir -p images/nginx/certs
   mkcert -cert-file images/nginx/certs/moving-map.pem \
       -key-file images/nginx/certs/moving-map-key.pem localhost 127.0.0.1
   ```

3. Create the database directories, or select existing ones in `.env`:

   ```sh
   mkdir -p images/timescale/data images/nominatim-db images/nominatim-flatnode
   ```

   For an existing map database directory, also set `MOVING_MAP_TIMESCALE_USER`.
   Without it, the image changes the owner of the files.

   With an empty directory, Nominatim downloads and imports all of North America. This
   needs a lot of disk space and time. See [Geocoder](#geocoder).

4. Build the tile archives. TileServer GL does not start without them:

   ```sh
   make install
   .venv/bin/python data/refresh.py tiles --output data/src/tile-release
   ```

5. Start the map:

   ```sh
   make up
   ```

6. Load the data as described in [Refresh the map data](#refresh-the-map-data). Then
   open `https://localhost:8443`.

`make up` starts the database, prepares its tables, and starts the other services. The
preparation creates missing tables and migrates existing ones. It keeps the records and
stops if a table has an unknown shape. The `applied_migrations` table lists the
completed migrations. Before the first preparation of an existing database, stop the
map and copy the database directory.

If the database preparation fails or a service stops, the other services still run, and
`make up` ends with an error. A missing directory or a failed image build can stop the
command after it started and prepared the database.

A request to a stopped service gets an error that names the service.

`make down` stops the map and keeps its data.

## Settings

Set these variables in `.env`. A variable in the shell takes precedence.

| Variable | Default | Purpose |
| --- | --- | --- |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | None, required | The map database and its owner |
| `NOMINATIM_PASSWORD` | `POSTGRES_PASSWORD` | Password of the Nominatim database |
| `MOVING_MAP_TIMESCALE_DATA` | `images/timescale/data` | Map database directory |
| `MOVING_MAP_TIMESCALE_USER` | The user of the image | `uid:gid` that owns the map database directory |
| `MOVING_MAP_DATABASE_URL` | The TimescaleDB service | Database that `pg_tileserv` reads |
| `MOVING_MAP_DATA` | `data` | Directory with `config.json` and the tile archives |
| `MOVING_MAP_TLS_DIR` | `images/nginx/certs` | Directory with `moving-map.pem` and `moving-map-key.pem` |
| `MOVING_MAP_NOMINATIM_DB` | `images/nominatim-db` | Nominatim database directory |
| `MOVING_MAP_NOMINATIM_FLATNODE` | `images/nominatim-flatnode` | Nominatim node file directory |
| `MOVING_MAP_NOMINATIM_IMAGE` | None | Btrfs image that replaces the two Nominatim directories |
| `NOMINATIM_PBF_URL` | North America from Geofabrik | OpenStreetMap extract for a new import |
| `NOMINATIM_REPLICATION_URL` | None | OpenStreetMap update feed |
| `NOMINATIM_UPDATE_MODE` | `none` | `continuous`, `once`, or `catch-up` applies the update feed |
| `NOMINATIM_THREADS` | `16` | Nominatim worker threads |
| `MOVING_MAP_BIND_ADDRESS` | `127.0.0.1` | Address that publishes the ports |
| `MOVING_MAP_HTTPS_PORT` | `8443` | Port of the map |
| `POSTGRES_PORT` | `5432` | Port of the map database |
| `MOVING_MAP_PG_TILESERV_PORT` | `7800` | Port of pg_tileserv |
| `MOVING_MAP_TILESERVER_PORT` | `18082` | Port of TileServer GL |
| `MOVING_MAP_NOMINATIM_PORT` | `18083` | Port of Nominatim |

A relative path in `.env` starts at the `images` directory.

Two more variables work only in the shell. `MOVING_MAP_ENV_FILE` selects another
environment file, and `MOVING_MAP_PROJECT` names the Compose project. Set both, with
separate ports and data directories, to run a second map. Use the same values for
`make down` and for the data commands.

## Refresh the map data

```sh
.venv/bin/python data/refresh.py run
.venv/bin/python data/refresh.py status
```

`run` loads NOAA daily temperatures and stations, Census TIGER/Line boundaries, and
Natural Earth countries. The weather history starts in 2014. The command checks every
source and publishes the changes in one transaction. The map shows the previous data
until then, and a failed refresh leaves it unchanged. `status` shows the coverage and the
last observation date.

The refresh stops in these cases:

- The requested range leaves out a weather year that the database holds.
- The new observations end earlier than the published ones.
- A source has a missing, new, or wider field than the matching table. Older TIGER
  releases can have other fields.
- A weather station has an invalid number. A station with an empty field is skipped with a
  warning.

Progress goes to standard error, and results go to standard output. Only one command can
change a database at a time.

### Tile archives

```sh
.venv/bin/python data/refresh.py tiles --output data/src/tile-release
```

`tiles` builds the archives that TileServer GL serves. The default `data/config.json`
reads them from `data/src/tile-release`. For another release, choose a new directory and
set `MOVING_MAP_DATA` to it. Each release has its own `config.json`, and `sources.json`
records its sources. Restart the map after a change.

### ZIP codes and sales taxes

```sh
.venv/bin/python data/refresh.py postal
.venv/bin/python data/refresh.py sales-tax
```

`postal` loads the current
[PostalPro ZIP Locale workbook](https://postalpro.usps.com/ZIP_Locale_Detail).
`postal --file data/us_zip_codes.csv` loads the older copy in this repository.

`sales-tax` needs the ZIP boundaries of an earlier refresh. It reads the ZIP-level CSV
files of an [Avalara rate table](https://www.avalara.com/us/en/taxrates/download-tax-tables.html)
from `src/TAXRATES_ZIP5` in the `MOVING_MAP_DATA` directory of the shell, or from
`--directory`.

### Offline use

`--cache` selects a directory for the downloads that several checkouts can share.
`--offline` uses the files in that directory again:

- `run` also needs `--through-year` and `--tiger-year`.
- `tiles` also needs `--tiger-year`.
- `postal` also needs the recorded `--url`.

### Geocoder

Nominatim has its own database and does not take part in the refresh. A completed import
has the file `import-finished` in its database directory.

For a new import that stays current, choose empty directories and set
`NOMINATIM_REPLICATION_URL` to
`https://download.geofabrik.de/north-america-updates/` before the first start. Set
`NOMINATIM_UPDATE_MODE` to `continuous` to apply the updates while the map runs. Then
compare the import with the feed:

```sh
.venv/bin/python data/refresh.py geocoder-status
```

If the feed no longer has the updates that an old database needs, make a new import. See
the [Nominatim update documentation](https://nominatim.org/release-docs/4.4/admin/Update/).

`MOVING_MAP_NOMINATIM_IMAGE` selects a Btrfs image file that holds a completed import in
`postgres` and `flatnode`. The Nominatim container then needs `SYS_ADMIN` and loop devices
to mount it.

## Deployment

```sh
make deploy
```

`make deploy` runs the complete test suite, releases a calendar version, publishes it, and
deploys it with `fwd`. GitHub Pages serves the page at `https://movingmap.tyemirov.net`. The
services run on the service host, and the gateway host forwards
`https://movingmap-api.tyemirov.net` to them. The manifest `.mprlab/deploy/resources.yml`
declares every part and names both hosts.

The tile service applies the pending migrations before it serves the map layers. If a
migration fails, the deployment stops, and each request for a database layer gets an error
that names the database. The log of the tile service has the cause. The service tries the
migration again until it succeeds or a corrected release replaces it. The other services
continue.

### Before the first deployment

1. Create `.mprlab/deploy/.env` with a value for each variable in the `private_inputs` list of
   the manifest. The map database must accept these values. Git ignores the file.

2. Install `fwd` v9.3.56 or later. The installer reads the manifest and this file. Add the
   service host and the gateway host to its inventory.

3. Use a clean checkout of `master`. `fwd` refuses untracked files. A checkout from before
   the deployment files can still have the directory `images/CrunchyData`. Move your own files
   out of it, and then remove it.

4. Stop the local map with `make down` and copy the map database directory. The deployment
   removes the containers of the local map on its host, except `pg_tileserv`, and keeps their
   data. Its database image changes the owner of the database files. After that, do not run
   `make up` there with the same directories. Two servers on one database directory damage it.

5. Create the Docker volumes on the service host. Each one refers to an existing directory:

   ```sh
   docker volume create --driver local --opt type=none --opt o=bind \
       --opt device=/path/to/directory moving-map-database
   ```

   | Volume | Directory |
   | --- | --- |
   | `moving-map-database` | The map database |
   | `moving-map-tile-release` | A tile release with its `config.json` |
   | `moving-map-geocoder-database` | A completed Nominatim database |
   | `moving-map-geocoder-flatnode` | The Nominatim node file |

   For a Btrfs image, mount the image on the host at every start, and use its `postgres` and
   `flatnode` directories. `fwd` creates a missing volume without data. The map is then
   empty, and TileServer GL and Nominatim do not start.

6. Point the DNS name of the services at the gateway host.

The first deployment also changes GitHub Pages from the `master` branch to `gh-pages`.

## Tests

```sh
make test
make test-integration TESTS="imports refresh"
```

`make test` runs the unit suite without containers or live services. GitHub Actions runs it
for every pull request and every push to `master`.

The integration tests build the images, use the small datasets in `tests/smoke/fixtures`,
and remove their containers and volumes at the end. Name the tests that a change affects:

- `imports` checks the ZIP code and sales tax loaders and their rollback.
- `refresh` checks the map data refresh, damaged releases, and simultaneous use.
- `migrations` checks the preparation of empty and existing databases.
- `startup` checks that nginx and pg_tileserv start without the other services, that tiles
  return when the database starts, and that a stopped service affects only its own route.
- `deployment` starts the services of the deployment manifest. It checks that a pending
  migration runs before the layers are served, that a failed migration or an empty geocoder
  volume stops the deployment, and that the tile archives are served.
- `map` checks the HTTPS map in Chromium, including its failures and updates, before and
  after a restart. It installs the frontend packages and Chromium, which needs its system
  libraries.

They also need OpenSSL. Without `TESTS`, the command runs the complete suite, which is
reserved for an authorized delivery.
