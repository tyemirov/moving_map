#!/usr/bin/env bash
set -euo pipefail

smoke_dir=$(cd -- "$(dirname -- "$0")" && pwd)
root=$(cd -- "$smoke_dir/../.." && pwd)

# Run the named tests, or the complete suite when no name is given.
available_tests=(imports refresh migrations startup deployment map)
selected_tests=("$@")
if (( $# == 0 )); then
    selected_tests=("${available_tests[@]}")
fi

is_selected() {
    [[ " ${selected_tests[*]} " == *" $1 "* ]]
}

for test_name in "${selected_tests[@]}"; do
    case "$test_name" in
        imports|refresh|migrations|startup|deployment|map) ;;
        *)
            printf 'Unknown integration test: %s\nAvailable tests: %s\n' "$test_name" "${available_tests[*]}" >&2
            exit 2
            ;;
    esac
done
printf 'Integration tests: %s\n' "${selected_tests[*]}"

if is_selected map; then
    npm ci --prefix "$root/frontend"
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
# The deployment test writes its own Compose project here.
export DEPLOYMENT_PROJECT_FILE="$scratch/deployment.json"
export DEPLOYMENT_TILE_RELEASE="$scratch/deployed-tile-release"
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
    if [[ -f "$DEPLOYMENT_PROJECT_FILE" ]] &&
        ! docker compose --project-name "$MOVING_MAP_PROJECT-deployment" \
            -f "$DEPLOYMENT_PROJECT_FILE" down --volumes --rmi local --timeout 10; then
        status=1
    fi
    rm -r -- "$scratch"
    exit "$status"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mkdir -p -- "$MOVING_MAP_DATA/src" "$MOVING_MAP_TLS_DIR" "$DEPLOYMENT_TILE_RELEASE"
chmod a+rx -- "$MOVING_MAP_DATA" "$DEPLOYMENT_TILE_RELEASE"
certificate="$MOVING_MAP_TLS_DIR/moving-map.pem"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=localhost' \
    -addext 'subjectAltName=IP:127.0.0.1' \
    -out "$certificate" -keyout "$MOVING_MAP_TLS_DIR/moving-map-key.pem" \
    2>"$scratch/openssl.log" || { cat "$scratch/openssl.log" >&2; exit 1; }

python=${INTEGRATION_PYTHON:-$root/.venv/bin/python}
export PYTHONDONTWRITEBYTECODE=1

if is_selected deployment; then
    "$python" -m pytest -c "$smoke_dir/pytest.ini" "$smoke_dir/test_deployment.py"
    if (( ${#selected_tests[@]} == 1 )); then exit 0; fi
fi

if is_selected map; then
    compose build
else
    images=(timescale)
    if is_selected startup; then images+=(pg_tileserv); fi
    compose build "${images[@]}"
fi
compose up -d --no-build --wait --wait-timeout 120 timescale

database_tests=()
for test_name in "${selected_tests[@]}"; do
    if [[ "$test_name" != map && "$test_name" != startup && "$test_name" != deployment ]]; then
        database_tests+=("$smoke_dir/test_$test_name.py")
    fi
done
if (( ${#database_tests[@]} > 0 )); then
    "$python" -m pytest -c "$smoke_dir/pytest.ini" "${database_tests[@]}"
fi
# This test restarts the database, which then listens on another port, and it needs the other
# services stopped. It runs after the database tests and before the geocoder starts.
if is_selected startup; then
    "$python" -m pytest -c "$smoke_dir/pytest.ini" "$smoke_dir/test_startup.py"
fi
if ! is_selected map; then
    exit 0
fi

compose up -d --no-build --wait --wait-timeout 120 nominatim
"$python" "$root/data/refresh.py" prepare
PYTHONPATH="$root/data" "$python" "$smoke_dir/map_fixture.py" "$MOVING_MAP_DATA"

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
