# Moving Map

## Run the recovered stack

Initialize the pinned pg_tileserv checkout and configure `.env` using `.env.example`.
Use the credentials of the restored PostgreSQL and Nominatim databases. The
recovered Timescale image uses PostgreSQL 16, PostGIS 3.4, and TimescaleDB 2.16.1
on Linux amd64. Nominatim 4.4 uses PostgreSQL 14.

```sh
git submodule update --init images/CrunchyData/pg_tileserv
bash images/start.sh --build --wait timescale
bash images/compose.sh exec -T timescale \
    sh -c 'exec psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
    < data/sql/get_ws_days_by_temp_observations_range.sql
bash images/start.sh --build
```

The database update builds the weather lookup index and installs the tile function.
It expects `temperature_observations_by_year` and `temperature_weather_stations_areas`.
Use a database copy to verify a restore before pointing Compose at
the original files.

The map is served at `https://localhost:8443` with the certificates from
`images/nginx/certs`. The configuration expects `computercat+3.pem` and
`computercat+3-key.pem` in that directory. The default host binds use loopback.
For a separate preview set `MOVING_MAP_PROJECT` in the shell, and set distinct
ports and restored data paths in the environment file, which can be selected
with `MOVING_MAP_ENV_FILE`.

- `MOVING_MAP_TIMESCALE_DATA` defaults to `images/timescale/data`.
  Set `MOVING_MAP_TIMESCALE_USER` to the `uid:gid` that owns that directory to run
  PostgreSQL as that user. Otherwise the image changes the owner to its own user.
- `MOVING_MAP_NOMINATIM_DB` and `MOVING_MAP_NOMINATIM_FLATNODE` default to
  `images/nominatim-db` and `images/nominatim-flatnode`. A completed Nominatim
  import includes the `import-finished` marker. Replication is enabled by
  setting `NOMINATIM_REPLICATION_URL`.
- `MOVING_MAP_NOMINATIM_IMAGE` selects a Btrfs image file that holds a completed
  import in `postgres` and `flatnode`, in place of the two directories above.
  The Nominatim container then needs `SYS_ADMIN` and loop devices to mount it.
- `MOVING_MAP_DATA` defaults to `data` and must include `config.json` and the MBTiles
  files referenced there.
- `MOVING_MAP_TLS_DIR` selects the preview certificates.
- `MOVING_MAP_HTTPS_PORT`, `MOVING_MAP_TILESERVER_PORT`,
  `MOVING_MAP_NOMINATIM_PORT`, `MOVING_MAP_PG_TILESERV_PORT`, and
  `POSTGRES_PORT` override the published ports.

Stop the stack with `bash images/stop.sh` using the same `MOVING_MAP_PROJECT`.

## Tests

GitHub Actions runs `make test`, the unit suite, for every pull request and every
push to `master`. It needs Python 3.11 or later and Node.js 22, and it uses no
containers or live services.

The integration tests build the Docker images and use the small datasets in
`tests/smoke/fixtures`. They create and remove their own database volumes. Run
the tests that a change affects by name:

```sh
make test-integration TESTS="imports refresh"
```

- `imports` checks the data loaders and their rollback.
- `refresh` checks the map data refresh and a failed publication.
- `map` checks the HTTPS map, tiles, and geocoding in Chromium before and after a
  stack restart. It also installs the frontend packages and Chromium.

They need Linux amd64, Docker Compose, Python 3, curl, and OpenSSL. `map` also
needs Git, Node.js 22, and the system libraries for Chromium. Without `TESTS`, the
command runs the complete suite, which is reserved for an authorized delivery.

## Refresh map data

The refresh command loads NOAA daily temperatures and station locations,
Census TIGER/Line boundaries, and Natural Earth countries. It stages each
source with PostgreSQL `COPY`, rebuilds the map layers, and publishes the
validated tables in one transaction. By default it loads the weather history
from 2014 through the newest available NOAA archive. `status` shows the actual
last observation date, which depends on when stations report.

For the first refresh of a recovered installation, start Timescale with a
separate empty `MOVING_MAP_TIMESCALE_DATA` directory and review the results
before selecting the new database for the map. Python 3.11+, Docker, curl,
gzip, and awk are required. The refresh uses GDAL in a temporary container.

```sh
bash images/start.sh --build --wait timescale
python3 data/refresh.py run
python3 data/refresh.py status
python3 data/refresh.py postal
python3 data/refresh.py tiles --output data/src/tile-release
```

Point `MOVING_MAP_DATA` at the completed tile release when starting the map.
Use a new output directory for another tile release. The database records
source URLs and checksums in `public.map_refresh_status.sources`. The tile
release records its sources in `sources.json`. The PostalPro loader reports
the workbook URL and row count.

Pass `--cache` to share downloaded files between checkouts. Use
`--offline --through-year YEAR --tiger-year YEAR` to replay a captured map
release. The tile command requires `--tiger-year YEAR` for offline use, and
the postal command requires the recorded `--url`.

### Geocoding and sales tax

Nominatim reads OpenStreetMap extracts and applies Geofabrik replication
independently of the PostgreSQL map tables. For a fresh North America import,
choose new empty database and flatnode directories and set
`NOMINATIM_REPLICATION_URL=https://download.geofabrik.de/north-america-updates/`
before starting the Nominatim service. Once it is ready, compare its data
date with the feed using `python3 data/refresh.py geocoder-status`. A fresh
import is required when the feed has retired updates needed by an older
database. [Nominatim update documentation](https://nominatim.org/release-docs/4.4/admin/Update/)

The sales tax loader takes ZIP-level CSVs from Avalara in
`$MOVING_MAP_DATA/src/TAXRATES_ZIP5`. Use a current provider export and run
`bash data/scripts/upload_sales_taxes.sh` after loading ZIP boundary data.
[Avalara rate tables](https://www.avalara.com/us/en/taxrates/download-tax-tables.html)

## Legacy data tools

`bash data/scripts/dpsql.sh 'SELECT current_database()'` runs SQL in the selected
Compose project's Timescale service. The loaders use the same `MOVING_MAP_PROJECT`
and `MOVING_MAP_ENV_FILE` settings. Export `MOVING_MAP_DATA` when source data is
outside the checkout. Shapefile imports require `shp2pgsql` and `unzip` on the
host. Excel imports use the Python dependencies in `requirements.txt` and may
also take a CSV file as input.

The partitioned and Timescale weather importers target different table schemas.
The Timescale importer accepts `--resume` to use an existing
`weather_observations_staging` table. The active weather tile migration is the
one in the startup commands above. The earlier function is in `data/sql/archive`.

## Backend Setup

### Data sources

#### Taxes

1. [Quarterly Retail Sales Tax Data by County and City](https://catalog.data.gov/dataset/quarterly-retail-sales-tax-data-by-county-and-city)
1. [ZIP Codes by Area and District codes](https://postalpro.usps.com/ZIP_Locale_Detail)
1. [2023 TIGER/Line® Shapefiles: ZIP Code Tabulation Areas](https://www.census.gov/cgi-bin/geo/shapefiles/index.php?year=2023&layergroup=ZIP+Code+Tabulation+Areas)


### .env

To set up a .env file drop it in the top folder and put the following variables. Define your own values.

```shell
POSTGRES_PORT=5432
POSTGRES_DB=us_weather
POSTGRES_USER=pguser
POSTGRES_PASSWORD=<mysecretpassword>
```

### Self-signed SSL certificates

```shell
sudo apt install mkcert
mkcert -install
mkcert computercat localhost computercat.tyemirov.lan $(hostname -I | awk '{print $1}')
```

The `mkcert install` command will produce /home/tyemirov/.local/share/mkcert/rootCA.pem which needs to be added to the root CA of the browsers which will be accessing the site.

Add `~/.local/share/mkcert/rootCA.pem` certificate to your browser.

For Chromium-based browsers running on Linux:

```shell
sudo apt-get install libnss3-tools
certutil -A -n "My Root CA" -t "C,," -i ~/.local/share/mkcert/rootCA.pem -d sql:$HOME/.pki/nssdb
```

verify the installation

```shell
certutil -L -d sql:$HOME/.pki/nssdb
```

```shell
mkcert computercat localhost computercat.tyemirov.lan $(hostname -I | awk '{print $1}')
```

This command will produce a certificate to be added to the nginx configuration.
Move `computercat+3*.pem` certificates to `images/nginx/certs/`: `mv computercat+3* images/nginx/certs/`
