#!/usr/bin/env bash
set -euo pipefail

smoke_dir=$(cd -- "$(dirname -- "$0")" && pwd)
root=$(cd -- "$smoke_dir/../.." && pwd)

# Run the named tests, or the complete suite when no name is given.
available_tests=(imports refresh map)
selected_tests=("$@")
if (( $# == 0 )); then
    selected_tests=("${available_tests[@]}")
fi

is_selected() {
    [[ " ${selected_tests[*]} " == *" $1 "* ]]
}

for test_name in "${selected_tests[@]}"; do
    case "$test_name" in
        imports|refresh|map) ;;
        *)
            printf 'Unknown integration test: %s\nAvailable tests: %s\n' "$test_name" "${available_tests[*]}" >&2
            exit 2
            ;;
    esac
done
printf 'Integration tests: %s\n' "${selected_tests[*]}"

if is_selected map; then
    git -C "$root" submodule update --init images/CrunchyData/pg_tileserv
    npm ci --prefix "$root/frontend"
    npm run build --prefix "$root/frontend"
    (cd -- "$root/frontend" && npx --no-install playwright install --only-shell chromium)
fi

umask 077
scratch=$(mktemp -d)

unset "${!MOVING_MAP_@}" "${!POSTGRES_@}" "${!NOMINATIM_@}"
export MOVING_MAP_PROJECT="moving-map-smoke-$(openssl rand -hex 8)"
export MOVING_MAP_ENV_FILE="$scratch/moving-map.env"
export MOVING_MAP_DATA="$scratch/data"
export MOVING_MAP_TLS_DIR="$scratch/certs"
# Keep the base Compose binds away from any existing database files.
export MOVING_MAP_TIMESCALE_DATA="$scratch/unused-timescale"
export MOVING_MAP_NOMINATIM_DB="$scratch/unused-nominatim"
export MOVING_MAP_NOMINATIM_FLATNODE="$scratch/unused-flatnode"
password=$(openssl rand -hex 24)
printf 'POSTGRES_USER=smoke\nPOSTGRES_DB=smoke\nPOSTGRES_PASSWORD=%s\n' "$password" > "$MOVING_MAP_ENV_FILE"

compose() {
    bash "$root/images/compose.sh" -f "$smoke_dir/compose.yml" "$@"
}

cleanup() {
    local status=$?
    if (( status != 0 )); then
        compose logs --no-color --tail 40 2>&1 | sed "s/$password/[test password]/g" || true
    fi
    if ! compose down --volumes --rmi local --timeout 10; then
        status=1
    fi
    rm -r -- "$scratch"
    exit "$status"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mkdir -p -- "$MOVING_MAP_DATA/src" "$MOVING_MAP_TLS_DIR"
chmod a+rx -- "$MOVING_MAP_DATA"
certificate="$MOVING_MAP_TLS_DIR/computercat+3.pem"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=localhost' \
    -addext 'subjectAltName=IP:127.0.0.1' \
    -out "$certificate" -keyout "$MOVING_MAP_TLS_DIR/computercat+3-key.pem" \
    2>"$scratch/openssl.log" || { cat "$scratch/openssl.log" >&2; exit 1; }

# Use the loaders' shared psql entry point for all fixture SQL.
source "$root/data/scripts/common.sh"
source "$smoke_dir/imports.sh"
source "$smoke_dir/refresh.sh"

if is_selected map; then
    compose build
    compose up -d --no-build --wait --wait-timeout 120 timescale nominatim
else
    compose build timescale
    compose up -d --no-build --wait --wait-timeout 120 timescale
fi

if is_selected imports || is_selected map; then
    run_psql -f - < "$smoke_dir/fixtures/map.sql"
fi
if is_selected imports; then
    check_imports "$smoke_dir/fixtures" "$root/data/scripts"
fi
if is_selected refresh; then
    check_data_refresh "$root"
fi
if ! is_selected map; then
    exit 0
fi

# Installing the tile function again must succeed.
run_psql -f - < "$root/data/sql/get_ws_days_by_temp_observations_range.sql"
run_psql -f - < "$root/data/sql/get_ws_days_by_temp_observations_range.sql"

run_psql -Atq -c "
    SELECT encode(ST_AsMVT(tiles, 'us_counties'), 'hex')
    FROM (
        SELECT namelsad, ST_AsMVTGeom(ST_Transform(geom, 3857), ST_TileEnvelope(4, 3, 6)) AS geom
        FROM us_counties
    ) AS tiles
" | python3 "$smoke_dir/make_mbtiles.py" "$MOVING_MAP_DATA"

check_stack() {
    local origin deadline
    origin="https://$(compose port nginx 443)"
    deadline=$((SECONDS + 150))
    until curl --fail --silent --max-time 3 --cacert "$certificate" \
        "$origin/nominatim/status?format=json" >/dev/null; do
        if (( SECONDS >= deadline )); then
            printf 'Nominatim timed out at %s\n' "$origin" >&2
            return 1
        fi
        sleep 2
    done
    NODE_EXTRA_CA_CERTS="$certificate" node "$root/frontend/tests/smoke.cjs" "$origin"
}

compose up -d --no-build --wait --wait-timeout 120
check_stack
printf 'Checking the same data after restarting the stack.\n'
compose stop --timeout 10
compose up -d --no-build --wait --wait-timeout 120
check_stack
