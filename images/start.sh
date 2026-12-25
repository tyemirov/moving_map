#!/bin/bash
# Start the map. Its tables are prepared before pg_tileserv reads them. After a failure, the
# other services still start, and the command reports the failure at the end.
set -uo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." || exit
environment=$PWD/.venv
status=0

bash images/compose.sh up -d --build --wait timescale &&
    make --no-print-directory install &&
    "$environment/bin/python" data/refresh.py prepare || status=$?
bash images/compose.sh up -d --build --wait || status=$?
exit "$status"
